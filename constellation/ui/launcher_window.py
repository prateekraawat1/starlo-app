"""
Apple / macOS-inspired materialistic greeting, Spotify setup, and customization window.
"""
from __future__ import annotations

from datetime import datetime
from typing import Dict, Optional

from PySide6.QtCore import Qt, QPoint, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from constellation.config.models import (
    DEFAULT_REDIRECT_URI,
    AppearanceSettings,
    SpotifyCredentials,
    validate_redirect_uri,
)
from constellation.services.spotify_service import ConnectionVerifyWorker, SpotifyClient
from constellation.ui.styles import LAUNCHER_STYLESHEET
from constellation.ui.themes import (
    ANIMATION_BY_ID,
    ANIMATION_OPTIONS,
    BORDER_MODES,
    FONT_SCALES,
    STARLIGHT_SPEEDS,
    THEME_BY_ID,
    THEME_PRESETS,
    ThemePreset,
    build_app_icon,
)
from constellation.ui.widgets import (
    ColorSwatchButton,
    GlassShell,
    MiniPreviewWidget,
    SegmentedControl,
    SparkleIcon,
)


def _time_greeting() -> str:
    hour = datetime.now().hour
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


def _preset_dot_icon(preset: ThemePreset) -> QIcon:
    """Render a crisp dual-tone theme swatch dot for preset chips."""
    pix = QPixmap(12, 12)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(preset.border_primary))
    painter.drawEllipse(1, 1, 10, 10)
    painter.setBrush(QColor(preset.star_color))
    painter.drawEllipse(4, 4, 4, 4)
    painter.end()
    return QIcon(pix)


class LauncherWindow(QWidget):
    """Main desktop hub: greeting, Spotify connection, and live customization."""

    launch_requested = Signal(object, object)   # SpotifyCredentials, AppearanceSettings
    stop_overlay_requested = Signal()
    hide_to_overlay_requested = Signal()
    settings_changed = Signal(object)           # AppearanceSettings
    clear_cache_requested = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        initial_creds: SpotifyCredentials,
        initial_settings: AppearanceSettings,
        cache_path: str,
    ):
        super().__init__()
        self._creds = initial_creds
        self._settings = initial_settings
        self._cache_path = cache_path
        self._drag_offset: Optional[QPoint] = None
        self._verify_worker: Optional[ConnectionVerifyWorker] = None
        self._pending_verify_creds: Optional[SpotifyCredentials] = None
        self._launch_after_verify = False
        self._overlay_running = False
        self._syncing_controls = False
        self._preset_buttons: Dict[str, QPushButton] = {}

        self.setWindowTitle("Verci")
        self.setWindowIcon(build_app_icon())
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(720)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 22, 22, 22)
        outer.setSizeConstraint(QLayout.SetFixedSize)

        self.shell = GlassShell()
        shadow = QGraphicsDropShadowEffect(self.shell)
        shadow.setBlurRadius(38)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.shell.setGraphicsEffect(shadow)
        outer.addWidget(self.shell)

        self._build_ui()
        self.setStyleSheet(LAUNCHER_STYLESHEET)
        self._populate_credentials(initial_creds)
        self._populate_settings(initial_settings)
        self.adjustSize()
        self._center_on_screen()

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(
                geo.center().x() - self.width() // 2,
                geo.center().y() - self.height() // 2,
            )

    def _build_ui(self) -> None:
        root = QVBoxLayout(self.shell)
        root.setContentsMargins(28, 22, 28, 26)
        root.setSpacing(18)

        topbar = QHBoxLayout()
        topbar.setSpacing(9)

        self.close_dot = QPushButton("")
        self.close_dot.setObjectName("TrafficClose")
        self.close_dot.setFixedSize(13, 13)
        self.close_dot.setCursor(Qt.PointingHandCursor)
        self.close_dot.setToolTip("Quit Verci")
        self.close_dot.setAccessibleName("Quit Verci")
        self.close_dot.clicked.connect(self._on_close_dot_clicked)

        self.min_dot = QPushButton("")
        self.min_dot.setObjectName("TrafficMin")
        self.min_dot.setFixedSize(13, 13)
        self.min_dot.setCursor(Qt.PointingHandCursor)
        self.min_dot.setToolTip("Minimize")
        self.min_dot.setAccessibleName("Minimize Verci")
        self.min_dot.clicked.connect(self.showMinimized)

        topbar.addWidget(self.close_dot)
        topbar.addWidget(self.min_dot)
        topbar.addSpacing(10)

        self.tabs = SegmentedControl(["Connection", "Customize"])
        self.tabs.index_changed.connect(self._on_tab_changed)
        topbar.addWidget(self.tabs)
        topbar.addStretch()

        self.status_pill = QLabel("Setup Required")
        self.status_pill.setObjectName("StatusPill")
        self.status_pill.setAccessibleName("Connection status")
        topbar.addWidget(self.status_pill)
        root.addLayout(topbar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_connection_page())
        self.stack.addWidget(self._build_customize_page())
        root.addWidget(self.stack)

        actions = QHBoxLayout()
        actions.setSpacing(12)

        self.test_btn = QPushButton("Test Connection")
        self.test_btn.setObjectName("SecondaryButton")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_btn.setFixedHeight(48)
        self.test_btn.clicked.connect(self._on_secondary_clicked)

        self.launch_btn = QPushButton("Launch Verci Overlay")
        self.launch_btn.setObjectName("PrimaryButton")
        self.launch_btn.setCursor(Qt.PointingHandCursor)
        self.launch_btn.setFixedHeight(48)
        self.launch_btn.clicked.connect(self._on_launch_clicked)

        actions.addWidget(self.test_btn)
        actions.addWidget(self.launch_btn, 1)
        root.addLayout(actions)

        self.now_playing_label = QLabel(
            "Lyrics sync automatically via lrclib.net while Spotify plays on any device."
        )
        self.now_playing_label.setObjectName("FooterHint")
        self.now_playing_label.setAlignment(Qt.AlignCenter)
        self.now_playing_label.setWordWrap(True)
        root.addWidget(self.now_playing_label)

    def _build_connection_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 2)
        layout.setSpacing(18)

        hero = QHBoxLayout()
        hero.setSpacing(16)
        self.icon_badge = SparkleIcon(64)
        hero.addWidget(self.icon_badge, alignment=Qt.AlignTop)

        hero_text = QVBoxLayout()
        hero_text.setSpacing(5)
        self.greeting_label = QLabel("")
        self.greeting_label.setObjectName("HeroTitle")
        self.greeting_label.setWordWrap(True)

        self.subtitle_label = QLabel(
            "Connect your Spotify app to render live lyrics as glowing constellations, "
            "kinetic typography, or floating album art around your display."
        )
        self.subtitle_label.setObjectName("HeroSubtitle")
        self.subtitle_label.setWordWrap(True)

        hero_text.addWidget(self.greeting_label)
        hero_text.addWidget(self.subtitle_label)
        hero.addLayout(hero_text, 1)
        layout.addLayout(hero)

        self.conn_card = QFrame()
        self.conn_card.setObjectName("MaterialCard")
        card = QVBoxLayout(self.conn_card)
        card.setContentsMargins(20, 18, 20, 18)
        card.setSpacing(13)

        header = QHBoxLayout()
        header_text = QVBoxLayout()
        header_text.setSpacing(2)
        conn_title = QLabel("Spotify Connection")
        conn_title.setObjectName("CardTitle")
        self.conn_summary = QLabel("Enter your Spotify Developer credentials")
        self.conn_summary.setObjectName("CardSubtitle")
        header_text.addWidget(conn_title)
        header_text.addWidget(self.conn_summary)
        header.addLayout(header_text, 1)

        self.toggle_edit_btn = QPushButton("Edit Details")
        self.toggle_edit_btn.setObjectName("GhostButton")
        self.toggle_edit_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_edit_btn.clicked.connect(self._toggle_fields_visibility)
        header.addWidget(self.toggle_edit_btn)
        card.addLayout(header)

        self.form_container = QWidget()
        form = QVBoxLayout(self.form_container)
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(9)

        cid_lbl = QLabel("Client ID")
        cid_lbl.setObjectName("FieldLabel")
        self.client_id_input = QLineEdit()
        self.client_id_input.setObjectName("GlassInput")
        self.client_id_input.setAccessibleName("Spotify Client ID")
        self.client_id_input.setPlaceholderText("Paste your Spotify Client ID")
        self.client_id_input.returnPressed.connect(self._on_launch_clicked)
        form.addWidget(cid_lbl)
        form.addWidget(self.client_id_input)

        sec_lbl = QLabel("Client Secret")
        sec_lbl.setObjectName("FieldLabel")
        sec_row = QHBoxLayout()
        sec_row.setSpacing(8)
        self.client_secret_input = QLineEdit()
        self.client_secret_input.setObjectName("GlassInput")
        self.client_secret_input.setAccessibleName("Spotify Client Secret")
        self.client_secret_input.setEchoMode(QLineEdit.Password)
        self.client_secret_input.setPlaceholderText("Paste your Spotify Client Secret")
        self.client_secret_input.returnPressed.connect(self._on_launch_clicked)

        self.reveal_secret_btn = QPushButton("Show")
        self.reveal_secret_btn.setObjectName("InlinePillBtn")
        self.reveal_secret_btn.setCheckable(True)
        self.reveal_secret_btn.setAccessibleName("Toggle Client Secret visibility")
        self.reveal_secret_btn.setToolTip("Show or hide Client Secret")
        self.reveal_secret_btn.setCursor(Qt.PointingHandCursor)
        self.reveal_secret_btn.toggled.connect(self._on_toggle_secret)
        sec_row.addWidget(self.client_secret_input, 1)
        sec_row.addWidget(self.reveal_secret_btn)
        form.addWidget(sec_lbl)
        form.addLayout(sec_row)

        uri_lbl = QLabel("Redirect URI")
        uri_lbl.setObjectName("FieldLabel")
        uri_row = QHBoxLayout()
        uri_row.setSpacing(8)
        self.redirect_uri_input = QLineEdit()
        self.redirect_uri_input.setObjectName("GlassInput")
        self.redirect_uri_input.setAccessibleName("Spotify Redirect URI")
        self.redirect_uri_input.setPlaceholderText(DEFAULT_REDIRECT_URI)
        self.redirect_uri_input.returnPressed.connect(self._on_launch_clicked)

        self.copy_uri_btn = QPushButton("Copy")
        self.copy_uri_btn.setObjectName("InlinePillBtn")
        self.copy_uri_btn.setAccessibleName("Copy Redirect URI")
        self.copy_uri_btn.setToolTip("Copy Redirect URI to clipboard")
        self.copy_uri_btn.setCursor(Qt.PointingHandCursor)
        self.copy_uri_btn.clicked.connect(self._copy_redirect_uri)
        uri_row.addWidget(self.redirect_uri_input, 1)
        uri_row.addWidget(self.copy_uri_btn)
        form.addWidget(uri_lbl)
        form.addLayout(uri_row)

        opts = QHBoxLayout()
        self.remember_checkbox = QCheckBox("Remember credentials on this PC")
        self.remember_checkbox.setObjectName("GlassCheck")
        self.remember_checkbox.setToolTip(
            "Encrypts and saves your Spotify credentials in your Windows user profile"
        )
        self.remember_checkbox.setChecked(True)
        opts.addWidget(self.remember_checkbox)
        opts.addStretch()

        self.reset_auth_btn = QPushButton("Reset Sign-In")
        self.reset_auth_btn.setObjectName("LinkButton")
        self.reset_auth_btn.setToolTip("Clear cached Spotify OAuth token")
        self.reset_auth_btn.setCursor(Qt.PointingHandCursor)
        self.reset_auth_btn.clicked.connect(self._on_reset_cache)
        opts.addWidget(self.reset_auth_btn)

        dash_btn = QPushButton("Spotify Dashboard ↗")
        dash_btn.setObjectName("LinkButton")
        dash_btn.setToolTip("Open Spotify Developer Dashboard in your browser")
        dash_btn.setCursor(Qt.PointingHandCursor)
        dash_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://developer.spotify.com/dashboard"))
        )
        opts.addWidget(dash_btn)
        form.addLayout(opts)

        card.addWidget(self.form_container)
        layout.addWidget(self.conn_card)

        style_card = QFrame()
        style_card.setObjectName("MaterialCard")
        style_row = QHBoxLayout(style_card)
        style_row.setContentsMargins(20, 16, 20, 16)
        style_row.setSpacing(14)

        style_text = QVBoxLayout()
        style_text.setSpacing(3)
        style_hdr = QLabel("Active Visualizer Style")
        style_hdr.setObjectName("CardTitle")
        self.active_style_summary = QLabel("Constellation Stars · Needle Cobalt")
        self.active_style_summary.setObjectName("CardSubtitle")
        style_text.addWidget(style_hdr)
        style_text.addWidget(self.active_style_summary)
        style_row.addLayout(style_text, 1)

        open_cust_btn = QPushButton("Customize Style →")
        open_cust_btn.setObjectName("GhostButton")
        open_cust_btn.setCursor(Qt.PointingHandCursor)
        open_cust_btn.clicked.connect(lambda: self.tabs.set_current_index(1))
        style_row.addWidget(open_cust_btn)
        layout.addWidget(style_card)

        self.feedback_label = QLabel("")
        self.feedback_label.setObjectName("FeedbackBanner")
        self.feedback_label.setWordWrap(True)
        self.feedback_label.hide()
        layout.addWidget(self.feedback_label)

        layout.addStretch(1)
        return page

    def _build_customize_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 2)
        layout.setSpacing(16)

        self.preview_widget = MiniPreviewWidget(self._settings)
        layout.addWidget(self.preview_widget)

        preset_card = QFrame()
        preset_card.setObjectName("MaterialCard")
        preset_layout = QVBoxLayout(preset_card)
        preset_layout.setContentsMargins(20, 15, 20, 15)
        preset_layout.setSpacing(10)

        preset_hdr = QHBoxLayout()
        p_title = QLabel("Theme Presets")
        p_title.setObjectName("CardTitle")
        preset_hdr.addWidget(p_title)
        preset_hdr.addStretch()

        reset_theme_btn = QPushButton("Reset Defaults")
        reset_theme_btn.setObjectName("LinkButton")
        reset_theme_btn.setCursor(Qt.PointingHandCursor)
        reset_theme_btn.clicked.connect(self._reset_appearance_defaults)
        preset_hdr.addWidget(reset_theme_btn)
        preset_layout.addLayout(preset_hdr)

        preset_grid = QGridLayout()
        preset_grid.setHorizontalSpacing(8)
        preset_grid.setVerticalSpacing(8)
        for idx, preset in enumerate(THEME_PRESETS):
            btn = QPushButton(preset.name)
            btn.setObjectName("PresetChip")
            btn.setIcon(_preset_dot_icon(preset))
            btn.setCheckable(True)
            btn.setAccessibleName(f"{preset.name} theme preset")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda _checked=False, pid=preset.id: self._apply_preset(pid)
            )
            preset_grid.addWidget(btn, idx // 3, idx % 3)
            self._preset_buttons[preset.id] = btn
        preset_layout.addLayout(preset_grid)
        layout.addWidget(preset_card)

        color_card = QFrame()
        color_card.setObjectName("MaterialCard")
        color_grid = QGridLayout(color_card)
        color_grid.setContentsMargins(20, 15, 20, 15)
        color_grid.setHorizontalSpacing(18)
        color_grid.setVerticalSpacing(11)
        color_grid.setColumnStretch(1, 1)
        color_grid.setColumnStretch(3, 1)

        self.border_a_swatch = ColorSwatchButton(self._settings.border_primary_hex, "Border Hue A")
        self.border_b_swatch = ColorSwatchButton(self._settings.border_secondary_hex, "Border Hue B")
        self.star_swatch = ColorSwatchButton(self._settings.star_color_hex, "Star & Word Glow")
        self.line_swatch = ColorSwatchButton(self._settings.line_color_hex, "Constellation Lines")

        for swatch in (self.border_a_swatch, self.border_b_swatch, self.star_swatch, self.line_swatch):
            swatch.color_changed.connect(lambda _hex: self._on_custom_color_picked())

        color_specs = (
            ("Border Hue A", self.border_a_swatch, 0, 0),
            ("Border Hue B", self.border_b_swatch, 0, 2),
            ("Star & Word Glow", self.star_swatch, 1, 0),
            ("Constellation Lines", self.line_swatch, 1, 2),
        )
        for label_text, widget, row, col in color_specs:
            lbl = QLabel(label_text)
            lbl.setObjectName("FieldLabel")
            color_grid.addWidget(lbl, row, col)
            color_grid.addWidget(widget, row, col + 1)
        layout.addWidget(color_card)

        anim_card = QFrame()
        anim_card.setObjectName("MaterialCard")
        anim_grid = QGridLayout(anim_card)
        anim_grid.setContentsMargins(20, 15, 20, 15)
        anim_grid.setHorizontalSpacing(16)
        anim_grid.setVerticalSpacing(12)
        anim_grid.setColumnStretch(1, 1)
        anim_grid.setColumnStretch(3, 1)

        self.anim_combo = self._make_combo(
            [(opt.id, opt.name) for opt in ANIMATION_OPTIONS], "Lyric Animation", 156
        )
        self.border_mode_combo = self._make_combo(BORDER_MODES, "Border Hue Style", 148)
        self.speed_combo = self._make_combo(STARLIGHT_SPEEDS, "Starlight Speed", 156)
        self.scale_combo = self._make_combo(FONT_SCALES, "Lyric Size", 148)

        for r, (l_txt, combo, r_txt, combo2) in enumerate((
            ("Lyric Animation", self.anim_combo, "Border Hue Style", self.border_mode_combo),
            ("Starlight Speed", self.speed_combo, "Lyric Size", self.scale_combo),
        )):
            lbl1 = QLabel(l_txt)
            lbl1.setObjectName("FieldLabel")
            lbl2 = QLabel(r_txt)
            lbl2.setObjectName("FieldLabel")
            anim_grid.addWidget(lbl1, r, 0)
            anim_grid.addWidget(combo, r, 1)
            anim_grid.addWidget(lbl2, r, 2)
            anim_grid.addWidget(combo2, r, 3)

        self.glow_slider = QSlider(Qt.Horizontal)
        self.glow_slider.setObjectName("GlassSlider")
        self.glow_slider.setAccessibleName("Glow Intensity")
        self.glow_slider.setToolTip("Adjust Beat Glow border intensity (20% to 100%)")
        self.glow_slider.setRange(20, 100)
        self.glow_slider.valueChanged.connect(self._on_customization_modified)
        self.glow_val_lbl = QLabel("85%")
        self.glow_val_lbl.setObjectName("CardSubtitle")
        self.glow_val_lbl.setMinimumWidth(36)
        self.glow_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setObjectName("GlassSlider")
        self.opacity_slider.setAccessibleName("Backdrop Opacity")
        self.opacity_slider.setToolTip("Adjust overlay backdrop opacity (35% to 100%)")
        self.opacity_slider.setRange(35, 100)
        self.opacity_slider.valueChanged.connect(self._on_customization_modified)
        self.opacity_val_lbl = QLabel("94%")
        self.opacity_val_lbl.setObjectName("CardSubtitle")
        self.opacity_val_lbl.setMinimumWidth(36)
        self.opacity_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        g_lbl = QLabel("Glow Intensity")
        g_lbl.setObjectName("FieldLabel")
        anim_grid.addWidget(g_lbl, 2, 0)
        glow_box = QHBoxLayout()
        glow_box.addWidget(self.glow_slider, 1)
        glow_box.addWidget(self.glow_val_lbl)
        anim_grid.addLayout(glow_box, 2, 1)

        o_lbl = QLabel("Backdrop Opacity")
        o_lbl.setObjectName("FieldLabel")
        anim_grid.addWidget(o_lbl, 2, 2)
        op_box = QHBoxLayout()
        op_box.addWidget(self.opacity_slider, 1)
        op_box.addWidget(self.opacity_val_lbl)
        anim_grid.addLayout(op_box, 2, 3)

        layout.addWidget(anim_card)
        return page

    def _make_combo(self, items, accessible_name: str, min_width: int) -> QComboBox:
        combo = QComboBox()
        combo.setObjectName("GlassCombo")
        combo.setAccessibleName(accessible_name)
        combo.setCursor(Qt.PointingHandCursor)
        combo.setMinimumWidth(min_width)
        for item_id, label in items:
            combo.addItem(label, item_id)
        combo.currentIndexChanged.connect(self._on_customization_modified)
        return combo

    def _populate_credentials(self, creds: SpotifyCredentials) -> None:
        self.client_id_input.setText(creds.client_id)
        self.client_secret_input.setText(creds.client_secret)
        self.redirect_uri_input.setText(creds.redirect_uri or DEFAULT_REDIRECT_URI)
        self.remember_checkbox.setChecked(creds.remember_credentials)

        greeting = _time_greeting()
        if creds.is_complete:
            self.greeting_label.setText(f"{greeting}, welcome back")
            self.conn_summary.setText(
                f"Saved credentials · Client ID {creds.masked_client_id()}"
                if creds.remember_credentials
                else f"Active session · Client ID {creds.masked_client_id()}"
            )
            self.form_container.hide()
            self.toggle_edit_btn.setText("Edit Details")
            self.toggle_edit_btn.show()
            self.launch_btn.setText("Launch Verci Overlay")

            if SpotifyClient.has_cached_token_file(self._cache_path):
                self._set_status_pill("Spotify Linked", connected=True)
            else:
                self._set_status_pill("Credentials Ready", connected=True)
        else:
            self.greeting_label.setText(f"{greeting}, welcome")
            self.conn_summary.setText("Enter your Spotify Developer details to get started")
            self.form_container.show()
            self.toggle_edit_btn.hide()
            self.launch_btn.setText("Save && Launch Overlay")
            self._set_status_pill("Setup Required", connected=False)
        self._sync_stack_height()

    def _populate_settings(self, settings: AppearanceSettings) -> None:
        self._syncing_controls = True
        self._settings = settings

        for pid, btn in self._preset_buttons.items():
            btn.setChecked(pid == settings.theme_id)

        self.border_a_swatch.set_color_hex(settings.border_primary_hex)
        self.border_b_swatch.set_color_hex(settings.border_secondary_hex)
        self.star_swatch.set_color_hex(settings.star_color_hex)
        self.line_swatch.set_color_hex(settings.line_color_hex)

        self._select_combo_data(self.anim_combo, settings.animation_id)
        self._select_combo_data(self.border_mode_combo, settings.border_mode)
        self._select_combo_data(self.speed_combo, settings.starlight_speed)
        self._select_combo_data(self.scale_combo, settings.font_scale)

        self.glow_slider.setValue(settings.glow_intensity)
        self.glow_val_lbl.setText(f"{settings.glow_intensity}%")
        self.opacity_slider.setValue(settings.background_opacity)
        self.opacity_val_lbl.setText(f"{settings.background_opacity}%")

        self.preview_widget.set_settings(settings)
        self._update_style_summary(settings)
        self._syncing_controls = False
        self._sync_stack_height()

    def apply_external_settings(self, settings: AppearanceSettings) -> None:
        """Sync UI controls when animation/theme changes from the floating overlay pill."""
        self._populate_settings(settings)

    def _update_style_summary(self, settings: AppearanceSettings) -> None:
        anim_opt = ANIMATION_BY_ID.get(settings.animation_id)
        anim_name = anim_opt.name if anim_opt else "Constellation Stars"
        preset = THEME_BY_ID.get(settings.theme_id)
        theme_name = preset.name if preset else "Custom Colors"
        self.active_style_summary.setText(f"{anim_name} · {theme_name} (editable live while playing)")

    def set_overlay_running(self, running: bool) -> None:
        self._overlay_running = running
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, running)
        if was_visible:
            self.show()

        if running:
            self.test_btn.setText("Stop Overlay")
            self.launch_btn.setText("Back to Overlay")
            self.close_dot.setToolTip("Hide to Overlay")
            self.close_dot.setAccessibleName("Hide to Overlay")
        else:
            self.test_btn.setText("Test Connection")
            self.launch_btn.setText(
                "Launch Verci Overlay" if self._creds.is_complete else "Save && Launch Overlay"
            )
            self.close_dot.setToolTip("Quit Verci")
            self.close_dot.setAccessibleName("Quit Verci")

    def _sync_stack_height(self) -> None:
        current_idx = self.stack.currentIndex()
        for idx in range(self.stack.count()):
            page = self.stack.widget(idx)
            if page is not None:
                policy = QSizePolicy.Preferred if idx == current_idx else QSizePolicy.Ignored
                page.setSizePolicy(QSizePolicy.Preferred, policy)
                page.updateGeometry()
        self.stack.updateGeometry()
        self.shell.updateGeometry()
        self.adjustSize()

    @staticmethod
    def _select_combo_data(combo: QComboBox, value: str) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _on_tab_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.preview_widget.set_active(index == 1)
        self._sync_stack_height()

    def _apply_preset(self, preset_id: str) -> None:
        preset = THEME_BY_ID.get(preset_id)
        if not preset:
            return
        updated = AppearanceSettings(
            theme_id=preset.id,
            border_primary_hex=preset.border_primary,
            border_secondary_hex=preset.border_secondary,
            star_color_hex=preset.star_color,
            line_color_hex=preset.line_color,
            animation_id=self.anim_combo.currentData() or "constellation",
            border_mode=self.border_mode_combo.currentData() or "corner_roam",
            starlight_speed=self.speed_combo.currentData() or "balanced",
            glow_intensity=self.glow_slider.value(),
            background_opacity=self.opacity_slider.value(),
            font_scale=self.scale_combo.currentData() or "standard",
        )
        self._populate_settings(updated)
        self.settings_changed.emit(updated)

    def _on_custom_color_picked(self) -> None:
        if self._syncing_controls:
            return
        self._settings.theme_id = "custom"
        for btn in self._preset_buttons.values():
            btn.setChecked(False)
        self._on_customization_modified()

    def _on_customization_modified(self) -> None:
        if self._syncing_controls:
            return
        glow = self.glow_slider.value()
        opacity = self.opacity_slider.value()
        self.glow_val_lbl.setText(f"{glow}%")
        self.opacity_val_lbl.setText(f"{opacity}%")

        updated = AppearanceSettings(
            theme_id=self._settings.theme_id,
            border_primary_hex=self.border_a_swatch.color_hex(),
            border_secondary_hex=self.border_b_swatch.color_hex(),
            star_color_hex=self.star_swatch.color_hex(),
            line_color_hex=self.line_swatch.color_hex(),
            animation_id=self.anim_combo.currentData() or "constellation",
            border_mode=self.border_mode_combo.currentData() or "corner_roam",
            starlight_speed=self.speed_combo.currentData() or "balanced",
            glow_intensity=glow,
            background_opacity=opacity,
            font_scale=self.scale_combo.currentData() or "standard",
        )
        self._settings = updated
        self.preview_widget.set_settings(updated)
        self._update_style_summary(updated)
        self.settings_changed.emit(updated)

    def _reset_appearance_defaults(self) -> None:
        defaults = AppearanceSettings()
        self._populate_settings(defaults)
        self.settings_changed.emit(defaults)

    def set_now_playing_status(self, text: str) -> None:
        self.now_playing_label.setText(text)

    def _set_status_pill(self, text: str, connected: bool, tone: str = "neutral") -> None:
        self.status_pill.setText(text)
        self.status_pill.setProperty("connected", "true" if connected else "false")
        self.status_pill.setProperty("tone", tone)
        self.status_pill.style().unpolish(self.status_pill)
        self.status_pill.style().polish(self.status_pill)

    def _show_feedback(self, message: str, tone: str = "info") -> None:
        self.feedback_label.setText(message)
        self.feedback_label.setProperty("tone", tone)
        self.feedback_label.style().unpolish(self.feedback_label)
        self.feedback_label.style().polish(self.feedback_label)
        self.feedback_label.show()
        self._sync_stack_height()

    def _toggle_fields_visibility(self) -> None:
        visible = not self.form_container.isVisible()
        self.form_container.setVisible(visible)
        self.toggle_edit_btn.setText("Hide Details" if visible else "Edit Details")
        self._sync_stack_height()

    def _on_toggle_secret(self, checked: bool) -> None:
        self.client_secret_input.setEchoMode(
            QLineEdit.Normal if checked else QLineEdit.Password
        )
        self.reveal_secret_btn.setText("Hide" if checked else "Show")

    def _copy_redirect_uri(self) -> None:
        uri = self.redirect_uri_input.text().strip() or DEFAULT_REDIRECT_URI
        QApplication.clipboard().setText(uri)
        self.copy_uri_btn.setText("Copied")
        QTimer.singleShot(1400, lambda: self.copy_uri_btn.setText("Copy"))

    def _on_reset_cache(self) -> None:
        self.clear_cache_requested.emit()
        if self.client_id_input.text().strip() and self.client_secret_input.text().strip():
            self._set_status_pill("Sign-In Cleared", connected=False)
        else:
            self._set_status_pill("Setup Required", connected=False)
        self._show_feedback(
            "Cached Spotify sign-in cleared. Click Test Connection or Launch to sign in again.",
            tone="info",
        )

    def _collect_validated_creds(self) -> Optional[SpotifyCredentials]:
        cid = self.client_id_input.text().strip()
        secret = self.client_secret_input.text().strip()
        uri = self.redirect_uri_input.text().strip() or DEFAULT_REDIRECT_URI

        if not cid or not secret:
            self.tabs.set_current_index(0)
            if not self.form_container.isVisible():
                self.form_container.show()
                self.toggle_edit_btn.setText("Hide Details")
            self._show_feedback(
                "Please enter both your Spotify Client ID and Client Secret.",
                tone="error",
            )
            return None

        ok, err_msg = validate_redirect_uri(uri)
        if not ok:
            self.tabs.set_current_index(0)
            if not self.form_container.isVisible():
                self.form_container.show()
                self.toggle_edit_btn.setText("Hide Details")
            self._show_feedback(err_msg, tone="error")
            return None

        return SpotifyCredentials(
            client_id=cid,
            client_secret=secret,
            redirect_uri=uri,
            remember_credentials=self.remember_checkbox.isChecked(),
        )

    def _run_verification(self, creds: SpotifyCredentials, launch_after: bool) -> None:
        if self._verify_worker and self._verify_worker.isRunning():
            return
        self._launch_after_verify = launch_after
        self._pending_verify_creds = creds
        self.test_btn.setEnabled(False)
        self.launch_btn.setEnabled(False)
        self.tabs.set_current_index(0)
        self._show_feedback(
            "Checking Spotify authorization (a browser window may open on first sign-in)…",
            tone="info",
        )
        worker = ConnectionVerifyWorker(creds, self._cache_path)
        worker.finished_check.connect(self._on_verify_worker_done)
        worker.finished.connect(worker.deleteLater)
        self._verify_worker = worker
        worker.start()

    def _on_verify_worker_done(self, ok: bool, message: str) -> None:
        creds = self._pending_verify_creds or self._creds
        self._pending_verify_creds = None
        self._verify_worker = None
        self._on_verify_finished(ok, message, creds)

    def _on_verify_finished(
        self, ok: bool, message: str, creds: SpotifyCredentials
    ) -> None:
        self.test_btn.setEnabled(True)
        self.launch_btn.setEnabled(True)
        if ok:
            self._creds = creds
            self._set_status_pill("Spotify Connected", connected=True)
            self._show_feedback(message, tone="success")
            self.conn_summary.setText(
                f"Saved credentials · Client ID {creds.masked_client_id()}"
                if creds.remember_credentials
                else f"Active session · Client ID {creds.masked_client_id()}"
            )
            if self._launch_after_verify:
                self._launch_after_verify = False
                self.launch_requested.emit(creds, self._settings)
        else:
            self._launch_after_verify = False
            self._set_status_pill("Connection Issue", connected=False, tone="error")
            self._show_feedback(message, tone="error")

    def shutdown_workers(self) -> None:
        worker = self._verify_worker
        if worker is not None and worker.isRunning():
            worker.quit()
            if not worker.wait(1500):
                worker.terminate()
                worker.wait(500)
            self._verify_worker = None

    def _on_close_dot_clicked(self) -> None:
        if self._overlay_running:
            self.hide_to_overlay_requested.emit()
        else:
            self.quit_requested.emit()

    def _on_secondary_clicked(self) -> None:
        if self._overlay_running:
            self.stop_overlay_requested.emit()
            return
        creds = self._collect_validated_creds()
        if creds is None:
            return
        self._run_verification(creds, launch_after=False)

    def _on_launch_clicked(self) -> None:
        if self._overlay_running:
            self.hide_to_overlay_requested.emit()
            return
        creds = self._collect_validated_creds()
        if creds is None:
            return
        if SpotifyClient.has_cached_token_file(self._cache_path):
            self.launch_requested.emit(creds, self._settings)
        else:
            self._run_verification(creds, launch_after=True)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            if self._overlay_running:
                self.hide_to_overlay_requested.emit()
            else:
                self.showMinimized()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.preview_widget.set_active(self.stack.currentIndex() == 1)

    def hideEvent(self, event) -> None:
        self.preview_widget.set_active(False)
        super().hideEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
