"""
Apple / macOS-inspired materialistic greeting, Spotify setup, and customization window.
"""
from __future__ import annotations

import sys
from datetime import datetime
from typing import Dict, List, Optional
from uuid import uuid4

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from constellation import __version__
from constellation.config.models import (
    DEFAULT_REDIRECT_URI,
    AppearanceSettings,
    CustomThemePreset,
    SpotifyCredentials,
    validate_redirect_uri,
)
from constellation.services.smtc_service import is_smtc_supported
from constellation.services.spotify_service import ConnectionVerifyWorker, SpotifyClient
from constellation.services.update_service import UpdateCheckWorker
from constellation.ui.progress_bar import AnimatedProgressBar, MediaIconButton
from constellation.ui.styles import get_launcher_stylesheet
from constellation.ui.themes import (
    ANIMATION_BY_ID,
    ANIMATION_OPTIONS,
    AUTO_FADE_OPTIONS,
    BEAT_VISUALIZER_MODES,
    BORDER_GRADIENT_MODES,
    BORDER_MODES,
    FONT_SCALES,
    PLAYBACK_SOURCES,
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


def _preset_dot_icon_hex(border_primary_hex: str, star_color_hex: str) -> QIcon:
    """Render a crisp dual-tone theme swatch dot from hex colors."""
    pix = QPixmap(12, 12)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(border_primary_hex))
    painter.drawEllipse(1, 1, 10, 10)
    painter.setBrush(QColor(star_color_hex))
    painter.drawEllipse(4, 4, 4, 4)
    painter.end()
    return QIcon(pix)


def _preset_dot_icon(preset: ThemePreset) -> QIcon:
    """Render a crisp dual-tone theme swatch dot for preset chips."""
    return _preset_dot_icon_hex(preset.border_primary, preset.star_color)


def _format_offset_ms(offset_ms: int) -> str:
    """Format lyric offset in milliseconds as signed seconds (e.g. +0.00s)."""
    return f"{offset_ms / 1000:+.2f}s"


def _rounded_thumbnail_pixmap(art: QImage, size: int = 28, radius: float = 6.0) -> QPixmap:
    """Create a crisp rounded square thumbnail pixmap from `art`."""
    scaled = art.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x_off = max(0, (scaled.width() - size) // 2)
    y_off = max(0, (scaled.height() - size) // 2)
    cropped = scaled.copy(x_off, y_off, size, size)

    out = QPixmap(size, size)
    out.fill(Qt.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(0, 0, size, size, radius, radius)
    painter.setClipPath(clip)
    painter.drawImage(0, 0, cropped)
    painter.end()
    return out


class _CustomizeScrollArea(QScrollArea):
    """Compact bounded scroll area keeping Customize balanced on 768p and 1080p screens."""

    def __init__(self, target_height: int = 520, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._target_height = max(340, min(540, target_height))
        self.setObjectName("CustomizeScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.viewport().setAutoFillBackground(False)
        self.setMaximumHeight(self._target_height)

    def set_target_height(self, height: int) -> None:
        self._target_height = max(340, min(540, height))
        self.setMaximumHeight(self._target_height)
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(base.width(), self._target_height)


class LauncherWindow(QWidget):
    """Main desktop hub: greeting, Spotify connection, and live customization."""

    launch_requested = Signal(object, object)   # SpotifyCredentials, AppearanceSettings
    stop_overlay_requested = Signal()
    hide_to_overlay_requested = Signal()
    settings_changed = Signal(object)           # AppearanceSettings
    clear_cache_requested = Signal()
    quit_requested = Signal()
    save_custom_preset_requested = Signal(object)   # CustomThemePreset
    delete_custom_preset_requested = Signal(str)    # preset_id
    export_themes_requested = Signal(str)           # file_path
    import_themes_requested = Signal(str)           # file_path
    prev_track_requested = Signal()
    play_pause_requested = Signal()
    next_track_requested = Signal()
    seek_requested = Signal(int)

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
        self._update_worker: Optional[UpdateCheckWorker] = None
        self._available_release_url: str = ""
        self._pending_verify_creds: Optional[SpotifyCredentials] = None
        self._launch_after_verify = False
        self._overlay_running = False
        self._syncing_controls = False
        self._preset_buttons: Dict[str, QPushButton] = {}
        self._custom_preset_buttons: Dict[str, QPushButton] = {}
        self._custom_presets: Dict[str, CustomThemePreset] = {}

        self.setWindowTitle("Starlo")
        self.setWindowIcon(build_app_icon())
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(720)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 22, 22, 22)
        outer.setSizeConstraint(QLayout.SetFixedSize)

        self.shell = GlassShell()
        self.shell.setFixedWidth(720)
        shadow = QGraphicsDropShadowEffect(self.shell)
        shadow.setBlurRadius(38)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.shell.setGraphicsEffect(shadow)
        outer.addWidget(self.shell)

        self._build_ui()
        self._apply_launcher_theme(initial_settings.launcher_theme)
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
        self.close_dot.setToolTip("Quit Starlo")
        self.close_dot.setAccessibleName("Quit Starlo")
        self.close_dot.clicked.connect(self._on_close_dot_clicked)

        self.min_dot = QPushButton("")
        self.min_dot.setObjectName("TrafficMin")
        self.min_dot.setFixedSize(13, 13)
        self.min_dot.setCursor(Qt.PointingHandCursor)
        self.min_dot.setToolTip("Minimize")
        self.min_dot.setAccessibleName("Minimize Starlo")
        self.min_dot.clicked.connect(self.showMinimized)

        topbar.addWidget(self.close_dot)
        topbar.addWidget(self.min_dot)
        topbar.addSpacing(10)

        self.tabs = SegmentedControl(["Connection", "Customize"])
        self.tabs.index_changed.connect(self._on_tab_changed)
        topbar.addWidget(self.tabs)
        topbar.addStretch()

        self.theme_toggle_btn = QPushButton("Light")
        self.theme_toggle_btn.setObjectName("ThemeToggleBtn")
        self.theme_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.theme_toggle_btn.setAccessibleName("Switch launcher appearance")
        self.theme_toggle_btn.setToolTip("Switch launcher between Dark and Light glass")
        self.theme_toggle_btn.clicked.connect(self._on_toggle_launcher_theme)
        topbar.addWidget(self.theme_toggle_btn)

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

        self.launch_btn = QPushButton("Launch Starlo Overlay")
        self.launch_btn.setObjectName("PrimaryButton")
        self.launch_btn.setCursor(Qt.PointingHandCursor)
        self.launch_btn.setFixedHeight(48)
        self.launch_btn.clicked.connect(self._on_launch_clicked)

        actions.addWidget(self.test_btn)
        actions.addWidget(self.launch_btn, 1)
        root.addLayout(actions)

        footer_box = QVBoxLayout()
        footer_box.setSpacing(6)

        self.now_playing_card = QFrame()
        self.now_playing_card.setObjectName("NowPlayingCard")
        np_layout = QVBoxLayout(self.now_playing_card)
        np_layout.setContentsMargins(12, 8, 12, 8)
        np_layout.setSpacing(6)

        now_playing_row = QHBoxLayout()
        now_playing_row.setSpacing(10)
        now_playing_row.setAlignment(Qt.AlignCenter)

        self.now_playing_art_label = QLabel()
        self.now_playing_art_label.setObjectName("FooterArt")
        self.now_playing_art_label.setFixedSize(28, 28)
        self.now_playing_art_label.setAccessibleName("Current track album artwork")
        self.now_playing_art_label.hide()

        self.now_playing_label = QLabel(
            "Lyrics sync automatically via lrclib.net while Spotify plays on any device."
        )
        self.now_playing_label.setObjectName("FooterHint")
        self.now_playing_label.setAlignment(Qt.AlignCenter)
        self.now_playing_label.setWordWrap(True)
        self.now_playing_label.setMinimumWidth(80)
        self.now_playing_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        self.prev_track_btn = MediaIconButton("prev", diameter=24, emphasized=False)
        self.prev_track_btn.setToolTip("Previous track")
        self.prev_track_btn.setAccessibleName("Previous track")
        self.prev_track_btn.clicked.connect(self.prev_track_requested.emit)
        self.prev_track_btn.hide()

        self.play_pause_btn = MediaIconButton("play", diameter=28, emphasized=True)
        self.play_pause_btn.setToolTip("Play / Pause")
        self.play_pause_btn.setAccessibleName("Play or pause playback")
        self.play_pause_btn.clicked.connect(self.play_pause_requested.emit)
        self.play_pause_btn.hide()

        self.next_track_btn = MediaIconButton("next", diameter=24, emphasized=False)
        self.next_track_btn.setToolTip("Next track")
        self.next_track_btn.setAccessibleName("Next track")
        self.next_track_btn.clicked.connect(self.next_track_requested.emit)
        self.next_track_btn.hide()

        now_playing_row.addWidget(self.now_playing_art_label)
        now_playing_row.addWidget(self.now_playing_label, 1)
        now_playing_row.addWidget(self.prev_track_btn)
        now_playing_row.addWidget(self.play_pause_btn)
        now_playing_row.addWidget(self.next_track_btn)
        np_layout.addLayout(now_playing_row)

        self.now_playing_progress = AnimatedProgressBar()
        self.now_playing_progress.set_interactive(True)
        self.now_playing_progress.seek_requested.connect(self.seek_requested.emit)
        self.now_playing_progress.hide()
        np_layout.addWidget(self.now_playing_progress)

        footer_box.addWidget(self.now_playing_card)

        if sys.platform == "win32":
            hotkey_hint = "Hotkeys: Ctrl+Shift+V toggle overlay · Ctrl+Shift+M cycle style"
        elif sys.platform == "darwin":
            hotkey_hint = "Global hotkeys are not currently available on macOS."
        else:
            hotkey_hint = "Global hotkeys are only supported on Windows."
        self.hotkey_hint_label = QLabel(hotkey_hint)
        self.hotkey_hint_label.setObjectName("HotkeyHint")
        self.hotkey_hint_label.setAlignment(Qt.AlignCenter)
        footer_box.addWidget(self.hotkey_hint_label)

        root.addLayout(footer_box)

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

        source_row = QHBoxLayout()
        source_row.setSpacing(12)
        src_lbl = QLabel("Media Source")
        src_lbl.setObjectName("FieldLabel")
        self.playback_source_combo = self._make_combo(
            PLAYBACK_SOURCES, "Media Source", 210
        )
        self.playback_source_combo.setToolTip(
            "Choose zero-config Windows Media Session (SMTC) or Spotify Web API credentials"
        )
        source_row.addWidget(src_lbl)
        source_row.addWidget(self.playback_source_combo, 1)
        card.addLayout(source_row)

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
        self.remember_checkbox = QCheckBox("Remember credentials on this device")
        self.remember_checkbox.setObjectName("GlassCheck")
        if sys.platform == "darwin":
            self.remember_checkbox.setText("Remember credentials in Keychain")
            self.remember_checkbox.setToolTip(
                "Stores your Spotify Client Secret in the macOS login Keychain."
            )
        elif sys.platform == "win32":
            self.remember_checkbox.setToolTip(
                "Encrypts and saves your Spotify credentials in your Windows user profile."
            )
        else:
            self.remember_checkbox.setEnabled(False)
            self.remember_checkbox.setToolTip(
                "Secure credential storage is only available on Windows and macOS."
            )
        self.remember_checkbox.setChecked(sys.platform in {"win32", "darwin"})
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

    def _compute_customize_scroll_height(self) -> int:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return 520
        avail_h = screen.availableGeometry().height()
        return max(360, min(540, avail_h - 270))

    def _build_customize_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("CustomizeContent")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 8, 4)
        layout.setSpacing(13)

        self.preview_widget = MiniPreviewWidget(self._settings)
        layout.addWidget(self.preview_widget)

        # Card 1 — Shape the Light (Lumn-inspired ambient perimeter & beat motion)
        shape_card = QFrame()
        shape_card.setObjectName("MaterialCard")
        shape_layout = QVBoxLayout(shape_card)
        shape_layout.setContentsMargins(18, 13, 18, 13)
        shape_layout.setSpacing(10)

        shape_hdr = QVBoxLayout()
        shape_hdr.setSpacing(2)
        s_title = QLabel("Shape the Light")
        s_title.setObjectName("CardTitle")
        s_sub = QLabel("Tune Beat Glow sweep style, thickness, and beat motion reactivity")
        s_sub.setObjectName("CardSubtitle")
        s_sub.setWordWrap(True)
        shape_hdr.addWidget(s_title)
        shape_hdr.addWidget(s_sub)
        shape_layout.addLayout(shape_hdr)

        shape_grid = QGridLayout()
        shape_grid.setHorizontalSpacing(10)
        shape_grid.setVerticalSpacing(10)
        shape_grid.setColumnStretch(1, 1)
        shape_grid.setColumnStretch(3, 1)

        self.border_mode_combo = self._make_combo(BORDER_MODES, "Border Hue Style", 96)
        self.beat_vis_combo = self._make_combo(BEAT_VISUALIZER_MODES, "Beats Visualizer", 96)
        self.beat_vis_combo.setToolTip(
            "Add a beat-reactive equalizer or center pulse alongside Border Hue"
        )
        self.border_gradient_combo = self._make_combo(
            BORDER_GRADIENT_MODES, "Border Hue Mode", 96
        )
        self.border_gradient_combo.setToolTip(
            "Use Dual Hue for two-color ambient transitions or Single Hue for focused glow"
        )
        self.speed_combo = self._make_combo(STARLIGHT_SPEEDS, "Starlight Speed", 96)

        for r, (l_txt, combo, r_txt, combo2) in enumerate((
            ("Border Style", self.border_mode_combo, "Beats Visualizer", self.beat_vis_combo),
            ("Hue Mode", self.border_gradient_combo, "Starlight Speed", self.speed_combo),
        )):
            lbl1 = QLabel(l_txt)
            lbl1.setObjectName("FieldLabel")
            lbl2 = QLabel(r_txt)
            lbl2.setObjectName("FieldLabel")
            shape_grid.addWidget(lbl1, r, 0)
            shape_grid.addWidget(combo, r, 1)
            shape_grid.addWidget(lbl2, r, 2)
            shape_grid.addWidget(combo2, r, 3)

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

        self.border_thickness_slider = QSlider(Qt.Horizontal)
        self.border_thickness_slider.setObjectName("GlassSlider")
        self.border_thickness_slider.setAccessibleName("Rim Thickness")
        self.border_thickness_slider.setToolTip(
            "Adjust perimeter rim width and inner light spread (20% to 100%)"
        )
        self.border_thickness_slider.setRange(20, 100)
        self.border_thickness_slider.valueChanged.connect(self._on_customization_modified)
        self.border_thickness_val_lbl = QLabel("50%")
        self.border_thickness_val_lbl.setObjectName("CardSubtitle")
        self.border_thickness_val_lbl.setMinimumWidth(36)
        self.border_thickness_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        g_lbl = QLabel("Glow Intensity")
        g_lbl.setObjectName("FieldLabel")
        shape_grid.addWidget(g_lbl, 2, 0)
        glow_box = QHBoxLayout()
        glow_box.addWidget(self.glow_slider, 1)
        glow_box.addWidget(self.glow_val_lbl)
        shape_grid.addLayout(glow_box, 2, 1)

        t_lbl = QLabel("Rim Thickness")
        t_lbl.setObjectName("FieldLabel")
        shape_grid.addWidget(t_lbl, 2, 2)
        thick_box = QHBoxLayout()
        thick_box.addWidget(self.border_thickness_slider, 1)
        thick_box.addWidget(self.border_thickness_val_lbl)
        shape_grid.addLayout(thick_box, 2, 3)

        self.audio_beat_check = QCheckBox("Live system audio beat sync")
        self.audio_beat_check.setObjectName("GlassCheck")
        self.audio_beat_check.setAccessibleName("Live system audio beat sync")
        self.audio_beat_check.setToolTip(
            "React in real time to system playback audio frequencies (automatically falls back to lyric cadence when muted)"
        )
        self.audio_beat_check.setCursor(Qt.PointingHandCursor)
        self.audio_beat_check.toggled.connect(self._on_customization_modified)
        shape_grid.addWidget(self.audio_beat_check, 3, 0, 1, 4)

        shape_layout.addLayout(shape_grid)
        layout.addWidget(shape_card)

        # Card 2 — Pick the Colors (Album-sync-first, presets, custom hues & brightness)
        color_card = QFrame()
        color_card.setObjectName("MaterialCard")
        color_layout = QVBoxLayout(color_card)
        color_layout.setContentsMargins(18, 13, 18, 13)
        color_layout.setSpacing(10)

        preset_hdr = QHBoxLayout()
        c_title = QLabel("Pick the Colors")
        c_title.setObjectName("CardTitle")
        preset_hdr.addWidget(c_title)
        preset_hdr.addStretch()

        reset_theme_btn = QPushButton("Reset Defaults")
        reset_theme_btn.setObjectName("LinkButton")
        reset_theme_btn.setCursor(Qt.PointingHandCursor)
        reset_theme_btn.clicked.connect(self._reset_appearance_defaults)
        preset_hdr.addWidget(reset_theme_btn)
        color_layout.addLayout(preset_hdr)

        self.album_sync_check = QCheckBox("Match colors to album art (recommended)")
        self.album_sync_check.setObjectName("GlassCheck")
        self.album_sync_check.setAccessibleName("Match colors to album art")
        self.album_sync_check.setToolTip(
            "Automatically adapt overlay glow and lyric colors from album artwork"
        )
        self.album_sync_check.setCursor(Qt.PointingHandCursor)
        self.album_sync_check.toggled.connect(self._on_customization_modified)
        color_layout.addWidget(self.album_sync_check)

        self._preset_grid = QGridLayout()
        self._preset_grid.setHorizontalSpacing(8)
        self._preset_grid.setVerticalSpacing(8)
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
            self._preset_grid.addWidget(btn, idx // 3, idx % 3)
            self._preset_buttons[preset.id] = btn
        color_layout.addLayout(self._preset_grid)

        custom_actions = QHBoxLayout()
        custom_actions.setSpacing(8)

        self.save_preset_btn = QPushButton("Save Current...")
        self.save_preset_btn.setObjectName("InlinePillBtn")
        self.save_preset_btn.setAccessibleName("Save current theme as custom preset")
        self.save_preset_btn.setToolTip("Save current colors as a custom theme preset")
        self.save_preset_btn.setCursor(Qt.PointingHandCursor)
        self.save_preset_btn.clicked.connect(self._on_save_custom_preset_clicked)

        self.delete_preset_btn = QPushButton("Delete")
        self.delete_preset_btn.setObjectName("InlinePillBtn")
        self.delete_preset_btn.setAccessibleName("Delete selected custom preset")
        self.delete_preset_btn.setToolTip("Delete the currently selected custom preset")
        self.delete_preset_btn.setCursor(Qt.PointingHandCursor)
        self.delete_preset_btn.setEnabled(False)
        self.delete_preset_btn.clicked.connect(self._on_delete_custom_preset_clicked)

        self.import_presets_btn = QPushButton("Import")
        self.import_presets_btn.setObjectName("InlinePillBtn")
        self.import_presets_btn.setAccessibleName("Import custom themes from JSON")
        self.import_presets_btn.setToolTip("Import custom theme presets from a JSON file")
        self.import_presets_btn.setCursor(Qt.PointingHandCursor)
        self.import_presets_btn.clicked.connect(self._on_import_themes_clicked)

        self.export_presets_btn = QPushButton("Export")
        self.export_presets_btn.setObjectName("InlinePillBtn")
        self.export_presets_btn.setAccessibleName("Export custom themes to JSON")
        self.export_presets_btn.setToolTip("Export custom theme presets to a JSON file")
        self.export_presets_btn.setCursor(Qt.PointingHandCursor)
        self.export_presets_btn.clicked.connect(self._on_export_themes_clicked)

        custom_actions.addWidget(self.save_preset_btn)
        custom_actions.addWidget(self.delete_preset_btn)
        custom_actions.addStretch(1)
        custom_actions.addWidget(self.import_presets_btn)
        custom_actions.addWidget(self.export_presets_btn)
        color_layout.addLayout(custom_actions)

        color_grid = QGridLayout()
        color_grid.setHorizontalSpacing(10)
        color_grid.setVerticalSpacing(9)
        color_grid.setColumnStretch(1, 1)
        color_grid.setColumnStretch(3, 1)

        self.border_a_swatch = ColorSwatchButton(self._settings.border_primary_hex, "Border Hue A")
        self.border_b_swatch = ColorSwatchButton(self._settings.border_secondary_hex, "Border Hue B")
        self.star_swatch = ColorSwatchButton(self._settings.star_color_hex, "Star & Word Glow")
        self.line_swatch = ColorSwatchButton(self._settings.line_color_hex, "Constellation Lines")

        for swatch in (self.border_a_swatch, self.border_b_swatch, self.star_swatch, self.line_swatch):
            swatch.color_changed.connect(lambda _hex: self._on_custom_color_picked())

        for label_text, widget, row, col in (
            ("Border Hue A", self.border_a_swatch, 0, 0),
            ("Border Hue B", self.border_b_swatch, 0, 2),
            ("Star & Word", self.star_swatch, 2, 0),
            ("Star Lines", self.line_swatch, 2, 2),
        ):
            lbl = QLabel(label_text)
            lbl.setObjectName("FieldLabel")
            color_grid.addWidget(lbl, row, col)
            color_grid.addWidget(widget, row, col + 1)

        self.border_a_brightness_slider = QSlider(Qt.Horizontal)
        self.border_a_brightness_slider.setObjectName("GlassSlider")
        self.border_a_brightness_slider.setAccessibleName("Hue A Brightness")
        self.border_a_brightness_slider.setToolTip("Adjust Border Hue A brightness (30% to 100%)")
        self.border_a_brightness_slider.setRange(30, 100)
        self.border_a_brightness_slider.valueChanged.connect(self._on_customization_modified)
        self.border_a_brightness_lbl = QLabel("100%")
        self.border_a_brightness_lbl.setObjectName("CardSubtitle")
        self.border_a_brightness_lbl.setMinimumWidth(36)
        self.border_a_brightness_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.border_b_brightness_slider = QSlider(Qt.Horizontal)
        self.border_b_brightness_slider.setObjectName("GlassSlider")
        self.border_b_brightness_slider.setAccessibleName("Hue B Brightness")
        self.border_b_brightness_slider.setToolTip("Adjust Border Hue B brightness (30% to 100%)")
        self.border_b_brightness_slider.setRange(30, 100)
        self.border_b_brightness_slider.valueChanged.connect(self._on_customization_modified)
        self.border_b_brightness_lbl = QLabel("100%")
        self.border_b_brightness_lbl.setObjectName("CardSubtitle")
        self.border_b_brightness_lbl.setMinimumWidth(36)
        self.border_b_brightness_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        ba_lbl = QLabel("Hue A Level")
        ba_lbl.setObjectName("FieldLabel")
        color_grid.addWidget(ba_lbl, 1, 0)
        ba_box = QHBoxLayout()
        ba_box.addWidget(self.border_a_brightness_slider, 1)
        ba_box.addWidget(self.border_a_brightness_lbl)
        color_grid.addLayout(ba_box, 1, 1)

        bb_lbl = QLabel("Hue B Level")
        bb_lbl.setObjectName("FieldLabel")
        color_grid.addWidget(bb_lbl, 1, 2)
        bb_box = QHBoxLayout()
        bb_box.addWidget(self.border_b_brightness_slider, 1)
        bb_box.addWidget(self.border_b_brightness_lbl)
        color_grid.addLayout(bb_box, 1, 3)

        color_layout.addLayout(color_grid)
        layout.addWidget(color_card)

        # Card 3 — Lyrics & Display (Stage style, typography scale, opacity, sync offset, HUD)
        lyrics_card = QFrame()
        lyrics_card.setObjectName("MaterialCard")
        lyrics_layout = QVBoxLayout(lyrics_card)
        lyrics_layout.setContentsMargins(18, 13, 18, 13)
        lyrics_layout.setSpacing(10)

        l_title = QLabel("Lyrics & Display")
        l_title.setObjectName("CardTitle")
        l_sub = QLabel("Choose the stage animation, lyric timing offset, and floating HUD")
        l_sub.setObjectName("CardSubtitle")
        l_sub.setWordWrap(True)
        lyrics_layout.addWidget(l_title)
        lyrics_layout.addWidget(l_sub)

        lyrics_grid = QGridLayout()
        lyrics_grid.setHorizontalSpacing(10)
        lyrics_grid.setVerticalSpacing(10)
        lyrics_grid.setColumnStretch(1, 1)
        lyrics_grid.setColumnStretch(3, 1)

        self.anim_combo = self._make_combo(
            [(opt.id, opt.name) for opt in ANIMATION_OPTIONS], "Lyric Animation", 96
        )
        self.scale_combo = self._make_combo(FONT_SCALES, "Lyric Size", 96)

        lbl_anim = QLabel("Lyric Animation")
        lbl_anim.setObjectName("FieldLabel")
        lbl_scale = QLabel("Lyric Size")
        lbl_scale.setObjectName("FieldLabel")
        lyrics_grid.addWidget(lbl_anim, 0, 0)
        lyrics_grid.addWidget(self.anim_combo, 0, 1)
        lyrics_grid.addWidget(lbl_scale, 0, 2)
        lyrics_grid.addWidget(self.scale_combo, 0, 3)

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

        self.lyric_offset_slider = QSlider(Qt.Horizontal)
        self.lyric_offset_slider.setObjectName("GlassSlider")
        self.lyric_offset_slider.setAccessibleName("Lyric Sync Offset")
        self.lyric_offset_slider.setToolTip("Adjust lyric timing offset (-2.00s to +2.00s)")
        self.lyric_offset_slider.setRange(-2000, 2000)
        self.lyric_offset_slider.setSingleStep(50)
        self.lyric_offset_slider.setPageStep(250)
        self.lyric_offset_slider.valueChanged.connect(self._on_customization_modified)
        self.lyric_offset_val_lbl = QLabel("+0.00s")
        self.lyric_offset_val_lbl.setObjectName("CardSubtitle")
        self.lyric_offset_val_lbl.setMinimumWidth(46)
        self.lyric_offset_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        o_lbl = QLabel("Backdrop Opacity")
        o_lbl.setObjectName("FieldLabel")
        lyrics_grid.addWidget(o_lbl, 1, 0)
        op_box = QHBoxLayout()
        op_box.addWidget(self.opacity_slider, 1)
        op_box.addWidget(self.opacity_val_lbl)
        lyrics_grid.addLayout(op_box, 1, 1)

        sync_lbl = QLabel("Lyric Sync")
        sync_lbl.setObjectName("FieldLabel")
        lyrics_grid.addWidget(sync_lbl, 1, 2)
        sync_box = QHBoxLayout()
        sync_box.addWidget(self.lyric_offset_slider, 1)
        sync_box.addWidget(self.lyric_offset_val_lbl)
        lyrics_grid.addLayout(sync_box, 1, 3)

        lyrics_toggles = QGridLayout()
        lyrics_toggles.setHorizontalSpacing(14)
        lyrics_toggles.setVerticalSpacing(8)

        self.show_lyrics_check = QCheckBox("Show lyrics")
        self.show_lyrics_check.setObjectName("GlassCheck")
        self.show_lyrics_check.setAccessibleName("Show lyrics")
        self.show_lyrics_check.setToolTip(
            "Display synced lyrics on the overlay (uncheck for pure ambient Beat Glow)"
        )
        self.show_lyrics_check.setCursor(Qt.PointingHandCursor)
        self.show_lyrics_check.toggled.connect(self._on_customization_modified)

        self.show_album_card_check = QCheckBox("Floating track card")
        self.show_album_card_check.setObjectName("GlassCheck")
        self.show_album_card_check.setAccessibleName("Show floating track card")
        self.show_album_card_check.setToolTip(
            "Display the floating album art and track title card on the overlay"
        )
        self.show_album_card_check.setCursor(Qt.PointingHandCursor)
        self.show_album_card_check.toggled.connect(self._on_customization_modified)

        self.show_progress_bar_check = QCheckBox("Song progress bar")
        self.show_progress_bar_check.setObjectName("GlassCheck")
        self.show_progress_bar_check.setAccessibleName("Show song progress bar")
        self.show_progress_bar_check.setToolTip(
            "Display the animated song progress bar on the overlay and controller"
        )
        self.show_progress_bar_check.setCursor(Qt.PointingHandCursor)
        self.show_progress_bar_check.toggled.connect(self._on_customization_modified)

        lyrics_toggles.addWidget(self.show_lyrics_check, 0, 0)
        lyrics_toggles.addWidget(self.show_album_card_check, 0, 1)
        lyrics_toggles.addWidget(self.show_progress_bar_check, 1, 0)
        lyrics_toggles.setColumnStretch(2, 1)
        lyrics_grid.addLayout(lyrics_toggles, 2, 0, 1, 4)

        lyrics_layout.addLayout(lyrics_grid)
        layout.addWidget(lyrics_card)

        # Card 4 — System & Playback (Monitor, pause fade, keep screen awake)
        sys_card = QFrame()
        sys_card.setObjectName("MaterialCard")
        sys_layout = QVBoxLayout(sys_card)
        sys_layout.setContentsMargins(18, 13, 18, 13)
        sys_layout.setSpacing(10)

        sys_title = QLabel("System & Playback")
        sys_title.setObjectName("CardTitle")
        sys_layout.addWidget(sys_title)

        sys_grid = QGridLayout()
        sys_grid.setHorizontalSpacing(14)
        sys_grid.setVerticalSpacing(10)
        sys_grid.setColumnStretch(1, 1)
        sys_grid.setColumnStretch(3, 1)

        self.display_combo = self._make_combo([], "Target Display", 96)
        self.display_combo.setToolTip("Select which display shows the Starlo overlay")
        self.refresh_screens()
        self.auto_fade_combo = self._make_combo(AUTO_FADE_OPTIONS, "Pause Fade", 96)
        self.auto_fade_combo.setToolTip(
            "Automatically fade out overlay lyrics when playback is paused"
        )

        disp_lbl = QLabel("Display")
        disp_lbl.setObjectName("FieldLabel")
        fade_lbl = QLabel("Pause Fade")
        fade_lbl.setObjectName("FieldLabel")
        sys_grid.addWidget(disp_lbl, 0, 0)
        sys_grid.addWidget(self.display_combo, 0, 1)
        sys_grid.addWidget(fade_lbl, 0, 2)
        sys_grid.addWidget(self.auto_fade_combo, 0, 3)

        self.keep_awake_check = QCheckBox("Keep screen awake while playing")
        self.keep_awake_check.setObjectName("GlassCheck")
        self.keep_awake_check.setAccessibleName("Keep screen awake while playing")
        self.keep_awake_check.setToolTip(
            "Prevent display sleep while Starlo overlay is running and music is playing"
        )
        self.keep_awake_check.setCursor(Qt.PointingHandCursor)
        self.keep_awake_check.toggled.connect(self._on_customization_modified)
        sys_grid.addWidget(self.keep_awake_check, 1, 0, 1, 4)

        update_row = QHBoxLayout()
        update_row.setSpacing(10)
        self.version_label = QLabel(f"Starlo v{__version__}")
        self.version_label.setObjectName("CardSubtitle")
        self.check_updates_btn = QPushButton("Check for Updates...")
        self.check_updates_btn.setObjectName("LinkButton")
        self.check_updates_btn.setAccessibleName("Check for Starlo updates")
        self.check_updates_btn.setToolTip("Check GitHub Releases for a newer Starlo version")
        self.check_updates_btn.setCursor(Qt.PointingHandCursor)
        self.check_updates_btn.clicked.connect(self._on_check_updates_clicked)
        update_row.addWidget(self.version_label)
        update_row.addStretch(1)
        update_row.addWidget(self.check_updates_btn)
        sys_grid.addLayout(update_row, 2, 0, 1, 4)

        sys_layout.addLayout(sys_grid)
        layout.addWidget(sys_card)

        self.customize_scroll = _CustomizeScrollArea(self._compute_customize_scroll_height())
        self.customize_scroll.setWidget(page)
        return self.customize_scroll

    def _make_combo(self, items, accessible_name: str, min_width: int) -> QComboBox:
        combo = QComboBox()
        combo.setObjectName("GlassCombo")
        combo.setAccessibleName(accessible_name)
        combo.setCursor(Qt.PointingHandCursor)
        combo.setMinimumWidth(min_width)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(6)
        combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for item_id, label in items:
            combo.addItem(label, item_id)
        combo.currentIndexChanged.connect(self._on_customization_modified)
        return combo

    def _uses_smtc_source(self) -> bool:
        mode = self._settings.playback_source if self._settings else "auto"
        if mode == "spotify_api":
            return False
        if mode == "smtc":
            return is_smtc_supported()
        has_typed_creds = bool(
            hasattr(self, "client_id_input")
            and (self.client_id_input.text().strip() or self.client_secret_input.text().strip())
        )
        if has_typed_creds or self._creds.is_complete:
            return False
        return is_smtc_supported()

    def _populate_credentials(self, creds: SpotifyCredentials) -> None:
        self._creds = creds
        self.client_id_input.setText(creds.client_id)
        self.client_secret_input.setText(creds.client_secret)
        self.redirect_uri_input.setText(creds.redirect_uri or DEFAULT_REDIRECT_URI)
        can_remember = sys.platform in {"win32", "darwin"}
        self.remember_checkbox.setChecked(creds.remember_credentials and can_remember)

        greeting = _time_greeting()
        smtc_mode = self._uses_smtc_source()
        if creds.is_complete and not (self._settings and self._settings.playback_source == "smtc"):
            self.greeting_label.setText(f"{greeting}, welcome back")
            self.conn_summary.setText(
                f"Saved credentials · Client ID {creds.masked_client_id()}"
                if creds.remember_credentials
                else f"Active session · Client ID {creds.masked_client_id()}"
            )
            self.form_container.hide()
            self.toggle_edit_btn.setText("Edit Details")
            self.toggle_edit_btn.show()
            self.launch_btn.setText("Launch Starlo Overlay")

            if SpotifyClient.has_cached_token_file(self._cache_path):
                self._set_status_pill("Spotify Linked", connected=True)
            else:
                self._set_status_pill("Credentials Ready", connected=True)
        elif smtc_mode:
            self.greeting_label.setText(f"{greeting}, ready to glow")
            self.conn_summary.setText(
                "Zero-config Windows Media Session · works immediately with Spotify & music apps"
            )
            self.form_container.hide()
            self.toggle_edit_btn.setText("Spotify API Setup")
            self.toggle_edit_btn.show()
            self.launch_btn.setText("Launch Starlo Overlay")
            self._set_status_pill("Media Session Ready", connected=True)
        else:
            self.greeting_label.setText(f"{greeting}, welcome")
            self.conn_summary.setText("Enter your Spotify Developer details to get started")
            self.form_container.show()
            self.toggle_edit_btn.hide()
            self.launch_btn.setText("Save && Launch Overlay")
            self._set_status_pill("Setup Required", connected=False)
        self._sync_stack_height()

    def refresh_screens(self) -> None:
        """Populate the Display selector from connected monitors."""
        screens = QApplication.screens()
        primary = QApplication.primaryScreen()
        was_syncing = self._syncing_controls
        self._syncing_controls = True
        self.display_combo.blockSignals(True)
        self.display_combo.clear()
        if not screens:
            self.display_combo.addItem("Display 1 (Primary)", 0)
        else:
            if len(screens) > 1:
                self.display_combo.addItem(f"All Displays ({len(screens)})", -1)
            for idx, screen in enumerate(screens):
                geo = screen.geometry()
                suffix = " · Primary" if screen == primary else ""
                label = f"Display {idx + 1} ({geo.width()}×{geo.height()}{suffix})"
                self.display_combo.addItem(label, idx)
        target = self._settings.target_screen_index if self._settings else 0
        if self.display_combo.findData(target) < 0:
            target = 0
        self._select_combo_data(self.display_combo, target)
        self.display_combo.blockSignals(False)
        self._syncing_controls = was_syncing

    def set_custom_presets(self, presets: List[CustomThemePreset]) -> None:
        """Dynamically render saved custom theme preset chips in the preset grid."""
        for btn in self._custom_preset_buttons.values():
            self._preset_grid.removeWidget(btn)
            self._preset_buttons.pop(btn.property("_preset_id"), None)
            btn.hide()
            btn.setParent(None)
            btn.deleteLater()
        self._custom_preset_buttons.clear()
        self._custom_presets.clear()

        offset = len(THEME_PRESETS)
        for i, preset in enumerate(presets):
            idx = offset + i
            btn = QPushButton(preset.name)
            btn.setObjectName("PresetChip")
            btn.setProperty("_preset_id", preset.id)
            btn.setIcon(_preset_dot_icon_hex(preset.border_primary_hex, preset.star_color_hex))
            btn.setCheckable(True)
            btn.setChecked(preset.id == self._settings.theme_id)
            btn.setAccessibleName(f"{preset.name} custom theme preset")
            btn.setToolTip(f"Apply custom theme {preset.name}")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda _checked=False, pid=preset.id: self._apply_preset(pid)
            )
            self._preset_grid.addWidget(btn, idx // 3, idx % 3)
            self._preset_buttons[preset.id] = btn
            self._custom_preset_buttons[preset.id] = btn
            self._custom_presets[preset.id] = preset

        self.delete_preset_btn.setEnabled(self._settings.theme_id in self._custom_presets)
        self._update_style_summary(self._settings)
        self._sync_stack_height()

    def _populate_settings(self, settings: AppearanceSettings) -> None:
        self._syncing_controls = True
        self._settings = settings

        for pid, btn in self._preset_buttons.items():
            btn.setChecked(pid == settings.theme_id)
        self.delete_preset_btn.setEnabled(settings.theme_id in self._custom_presets)

        self.border_a_swatch.set_color_hex(settings.border_primary_hex)
        self.border_a_swatch.set_brightness(settings.border_primary_brightness)
        self.border_b_swatch.set_color_hex(settings.border_secondary_hex)
        self.border_b_swatch.set_brightness(settings.border_secondary_brightness)
        self.star_swatch.set_color_hex(settings.star_color_hex)
        self.line_swatch.set_color_hex(settings.line_color_hex)

        self._select_combo_data(self.anim_combo, settings.animation_id)
        self._select_combo_data(self.beat_vis_combo, settings.beat_visualizer_mode)
        self._select_combo_data(self.border_mode_combo, settings.border_mode)
        self._select_combo_data(self.border_gradient_combo, settings.border_gradient_mode)
        self._select_combo_data(self.speed_combo, settings.starlight_speed)
        self._select_combo_data(self.scale_combo, settings.font_scale)
        self._select_combo_data(self.display_combo, settings.target_screen_index)
        self._select_combo_data(self.auto_fade_combo, settings.auto_fade_paused_sec)
        self._select_combo_data(self.playback_source_combo, settings.playback_source)

        self.glow_slider.setValue(settings.glow_intensity)
        self.glow_val_lbl.setText(f"{settings.glow_intensity}%")
        self.border_thickness_slider.setValue(settings.border_thickness)
        self.border_thickness_val_lbl.setText(f"{settings.border_thickness}%")
        self.border_a_brightness_slider.setValue(settings.border_primary_brightness)
        self.border_a_brightness_lbl.setText(f"{settings.border_primary_brightness}%")
        self.border_b_brightness_slider.setValue(settings.border_secondary_brightness)
        self.border_b_brightness_lbl.setText(f"{settings.border_secondary_brightness}%")
        self.opacity_slider.setValue(settings.background_opacity)
        self.opacity_val_lbl.setText(f"{settings.background_opacity}%")
        self.lyric_offset_slider.setValue(settings.lyric_offset_ms)
        self.lyric_offset_val_lbl.setText(_format_offset_ms(settings.lyric_offset_ms))

        self.album_sync_check.setChecked(settings.album_sync_colors)
        self.show_album_card_check.setChecked(settings.show_album_card)
        self.show_progress_bar_check.setChecked(settings.show_progress_bar)
        self.show_lyrics_check.setChecked(settings.show_lyrics)
        self.keep_awake_check.setChecked(settings.keep_screen_awake)
        self.audio_beat_check.setChecked(settings.audio_reactive_beat)
        self._sync_dual_hue_state(settings.border_gradient_mode)
        self._apply_launcher_theme(settings.launcher_theme)

        self.now_playing_progress.set_theme_colors(
            settings.border_primary_hex,
            settings.star_color_hex,
            settings.glow_intensity,
        )
        self.play_pause_btn.set_accent_color(QColor(settings.border_primary_hex))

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
        custom = self._custom_presets.get(settings.theme_id)
        if preset is not None:
            theme_name = preset.name
        elif custom is not None:
            theme_name = custom.name
        else:
            theme_name = "Custom Colors"
        vis_label = dict(BEAT_VISUALIZER_MODES).get(settings.beat_visualizer_mode, "Off")
        vis_part = f" + {vis_label}" if settings.beat_visualizer_mode != "off" else ""
        self.active_style_summary.setText(
            f"{anim_name}{vis_part} · {theme_name} (editable live while playing)"
        )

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
                "Launch Starlo Overlay" if self._creds.is_complete else "Save && Launch Overlay"
            )
            self.close_dot.setToolTip("Quit Starlo")
            self.close_dot.setAccessibleName("Quit Starlo")

    def _sync_stack_height(self) -> None:
        if hasattr(self, "customize_scroll"):
            self.customize_scroll.set_target_height(self._compute_customize_scroll_height())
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
    def _select_combo_data(combo: QComboBox, value: object) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _on_tab_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.preview_widget.set_active(index == 1)
        if index == 1:
            self.refresh_screens()
        self._sync_stack_height()

    def _collect_settings_from_controls(
        self,
        theme_id: str,
        border_primary_hex: str,
        border_secondary_hex: str,
        star_color_hex: str,
        line_color_hex: str,
    ) -> AppearanceSettings:
        screen_data = self.display_combo.currentData()
        fade_data = self.auto_fade_combo.currentData()
        return AppearanceSettings(
            theme_id=theme_id,
            border_primary_hex=border_primary_hex,
            border_secondary_hex=border_secondary_hex,
            star_color_hex=star_color_hex,
            line_color_hex=line_color_hex,
            animation_id=self.anim_combo.currentData() or "constellation",
            border_mode=self.border_mode_combo.currentData() or "corner_roam",
            beat_visualizer_mode=self.beat_vis_combo.currentData() or "off",
            starlight_speed=self.speed_combo.currentData() or "balanced",
            glow_intensity=self.glow_slider.value(),
            background_opacity=self.opacity_slider.value(),
            font_scale=self.scale_combo.currentData() or "standard",
            target_screen_index=screen_data if screen_data is not None else 0,
            album_sync_colors=self.album_sync_check.isChecked(),
            auto_fade_paused_sec=fade_data if fade_data is not None else 30,
            lyric_offset_ms=self.lyric_offset_slider.value(),
            show_album_card=self.show_album_card_check.isChecked(),
            show_progress_bar=self.show_progress_bar_check.isChecked(),
            show_lyrics=self.show_lyrics_check.isChecked(),
            keep_screen_awake=self.keep_awake_check.isChecked(),
            border_thickness=self.border_thickness_slider.value(),
            border_gradient_mode=self.border_gradient_combo.currentData() or "dual",
            border_primary_brightness=self.border_a_brightness_slider.value(),
            border_secondary_brightness=self.border_b_brightness_slider.value(),
            launcher_theme=self._settings.launcher_theme if self._settings else "dark",
            playback_source=self.playback_source_combo.currentData() or "auto",
            audio_reactive_beat=self.audio_beat_check.isChecked(),
        )

    def _apply_launcher_theme(self, theme: str) -> None:
        normalized = "light" if theme == "light" else "dark"
        self.shell.set_theme_mode(normalized)
        self.setStyleSheet(get_launcher_stylesheet(normalized))
        if hasattr(self, "theme_toggle_btn"):
            self.theme_toggle_btn.setText("Dark" if normalized == "light" else "Light")
            next_label = "Dark" if normalized == "light" else "Light"
            self.theme_toggle_btn.setToolTip(f"Switch launcher to {next_label} glass")

    def _on_toggle_launcher_theme(self) -> None:
        current = self._settings.launcher_theme if self._settings else "dark"
        next_theme = "light" if current != "light" else "dark"
        self._settings.launcher_theme = next_theme
        self._apply_launcher_theme(next_theme)
        self._on_customization_modified()

    def _sync_dual_hue_state(self, gradient_mode: str) -> None:
        dual = gradient_mode != "single"
        self.border_b_swatch.setEnabled(dual)
        self.border_b_brightness_slider.setEnabled(dual)
        if not dual:
            self.border_b_swatch.setToolTip("Switch Hue Mode to Dual Hue to customize a second border color")

    def _apply_preset(self, preset_id: str) -> None:
        preset = THEME_BY_ID.get(preset_id)
        if preset is not None:
            updated = self._collect_settings_from_controls(
                theme_id=preset.id,
                border_primary_hex=preset.border_primary,
                border_secondary_hex=preset.border_secondary,
                star_color_hex=preset.star_color,
                line_color_hex=preset.line_color,
            )
        else:
            custom = self._custom_presets.get(preset_id)
            if custom is None:
                return
            updated = self._collect_settings_from_controls(
                theme_id=custom.id,
                border_primary_hex=custom.border_primary_hex,
                border_secondary_hex=custom.border_secondary_hex,
                star_color_hex=custom.star_color_hex,
                line_color_hex=custom.line_color_hex,
            )
        self._populate_settings(updated)
        self.settings_changed.emit(updated)

    def _on_save_custom_preset_clicked(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Custom Theme", "Preset name:")
        if not ok:
            return
        clean_name = name.strip()[:32]
        if not clean_name:
            return
        preset = CustomThemePreset(
            id=f"custom_{uuid4().hex[:10]}",
            name=clean_name,
            border_primary_hex=self.border_a_swatch.color_hex(),
            border_secondary_hex=self.border_b_swatch.color_hex(),
            star_color_hex=self.star_swatch.color_hex(),
            line_color_hex=self.line_swatch.color_hex(),
        )
        self._settings.theme_id = preset.id
        self.save_custom_preset_requested.emit(preset)

    def _on_delete_custom_preset_clicked(self) -> None:
        pid = self._settings.theme_id
        if pid not in self._custom_presets:
            return
        self.delete_custom_preset_requested.emit(pid)

    def _on_export_themes_clicked(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Custom Themes",
            "starlo-themes.json",
            "JSON Files (*.json)",
        )
        if path:
            self.export_themes_requested.emit(path)

    def _on_import_themes_clicked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Custom Themes",
            "",
            "JSON Files (*.json)",
        )
        if path:
            self.import_themes_requested.emit(path)

    def _on_custom_color_picked(self) -> None:
        if self._syncing_controls:
            return
        self._settings.theme_id = "custom"
        for btn in self._preset_buttons.values():
            btn.setChecked(False)
        self.delete_preset_btn.setEnabled(False)
        self._on_customization_modified()

    def _on_customization_modified(self) -> None:
        if self._syncing_controls:
            return
        glow = self.glow_slider.value()
        thickness = self.border_thickness_slider.value()
        bright_a = self.border_a_brightness_slider.value()
        bright_b = self.border_b_brightness_slider.value()
        opacity = self.opacity_slider.value()
        offset_ms = self.lyric_offset_slider.value()
        self.glow_val_lbl.setText(f"{glow}%")
        self.border_thickness_val_lbl.setText(f"{thickness}%")
        self.border_a_brightness_lbl.setText(f"{bright_a}%")
        self.border_b_brightness_lbl.setText(f"{bright_b}%")
        self.opacity_val_lbl.setText(f"{opacity}%")
        self.lyric_offset_val_lbl.setText(_format_offset_ms(offset_ms))

        self.border_a_swatch.set_brightness(bright_a)
        self.border_b_swatch.set_brightness(bright_b)

        updated = self._collect_settings_from_controls(
            theme_id=self._settings.theme_id,
            border_primary_hex=self.border_a_swatch.color_hex(),
            border_secondary_hex=self.border_b_swatch.color_hex(),
            star_color_hex=self.star_swatch.color_hex(),
            line_color_hex=self.line_swatch.color_hex(),
        )
        self._sync_dual_hue_state(updated.border_gradient_mode)
        source_changed = updated.playback_source != self._settings.playback_source
        self._settings = updated
        if source_changed:
            self._populate_credentials(self._creds)
        self.now_playing_progress.set_theme_colors(
            updated.border_primary_hex,
            updated.star_color_hex,
            updated.glow_intensity,
        )
        self.play_pause_btn.set_accent_color(QColor(updated.border_primary_hex))
        self.preview_widget.set_settings(updated)
        self._update_style_summary(updated)
        self.settings_changed.emit(updated)

    def _reset_appearance_defaults(self) -> None:
        defaults = AppearanceSettings()
        self._populate_settings(defaults)
        self.settings_changed.emit(defaults)

    def set_now_playing_status(self, text: str) -> None:
        self.now_playing_art_label.clear()
        self.now_playing_art_label.hide()
        self.now_playing_label.setAlignment(Qt.AlignCenter)
        self.now_playing_label.setText(text)
        self.set_playback_progress(0, 0, False, show_controls=False)

    def set_now_playing_track(
        self, track_name: str, artist_name: str, art: Optional[QImage] = None
    ) -> None:
        """Display the active track title, artist, and optional 28x28 rounded artwork."""
        clean_track = track_name.strip()
        clean_artist = artist_name.strip()
        if clean_track and clean_artist:
            self.now_playing_label.setText(f"{clean_track} — {clean_artist}")
        elif clean_track:
            self.now_playing_label.setText(clean_track)
        else:
            self.now_playing_label.setText("Spotify playback active")

        if art is not None and not art.isNull():
            self.now_playing_art_label.setPixmap(_rounded_thumbnail_pixmap(art, 28, 6.0))
            self.now_playing_art_label.show()
        else:
            self.now_playing_art_label.clear()
            self.now_playing_art_label.hide()
        self.now_playing_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

    def set_playback_progress(
        self,
        progress_ms: int,
        duration_ms: int,
        is_playing: bool,
        show_controls: bool = True,
    ) -> None:
        """Update the launcher footer music controller and animated song progress bar."""
        has_track = show_controls and duration_ms > 0
        for btn in (self.prev_track_btn, self.play_pause_btn, self.next_track_btn):
            if (not btn.isHidden()) != has_track:
                btn.setVisible(has_track)

        self.play_pause_btn.set_playing(is_playing)
        self.play_pause_btn.setToolTip("Pause" if is_playing else "Play")
        self.play_pause_btn.setAccessibleName(
            "Pause playback" if is_playing else "Resume playback"
        )

        show_bar = has_track and self._settings.show_progress_bar
        vis_changed = (not self.now_playing_progress.isHidden()) != show_bar
        self.now_playing_progress.set_playback(progress_ms, duration_ms, is_playing)
        if vis_changed:
            self.now_playing_progress.setVisible(show_bar)
            self._sync_stack_height()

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
        collapsed_lbl = "Spotify API Setup" if self._uses_smtc_source() else "Edit Details"
        self.toggle_edit_btn.setText("Hide Details" if visible else collapsed_lbl)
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
        worker = ConnectionVerifyWorker(creds, self._cache_path, parent=self)
        worker.finished_check.connect(self._on_verify_worker_done)
        worker.finished.connect(self._on_verify_thread_finished)
        worker.finished.connect(worker.deleteLater)
        self._verify_worker = worker
        worker.start()

    def _on_verify_worker_done(self, ok: bool, message: str) -> None:
        creds = self._pending_verify_creds or self._creds
        self._pending_verify_creds = None
        self._on_verify_finished(ok, message, creds)

    def _on_verify_thread_finished(self) -> None:
        # Clear reference only after Qt's QThread OS thread has fully finished.
        self._verify_worker = None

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

    def _on_check_updates_clicked(self) -> None:
        if self._available_release_url:
            QDesktopServices.openUrl(QUrl(self._available_release_url))
            return
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        self.check_updates_btn.setEnabled(False)
        self.check_updates_btn.setText("Checking...")
        worker = UpdateCheckWorker(__version__, parent=self)
        worker.check_finished.connect(self._on_update_check_done)
        worker.finished.connect(self._on_update_thread_finished)
        worker.finished.connect(worker.deleteLater)
        self._update_worker = worker
        worker.start()

    def _on_update_check_done(
        self, has_update: bool, latest_tag: str, release_url: str, message: str
    ) -> None:
        self.check_updates_btn.setEnabled(True)
        if has_update and release_url:
            self._available_release_url = release_url
            self.check_updates_btn.setText(f"Download {latest_tag} →")
            self._show_feedback(message, tone="info")
        else:
            self.check_updates_btn.setText("Check for Updates...")
            self._show_feedback(
                message,
                tone="success" if "up to date" in message.lower() else "info",
            )

    def _on_update_thread_finished(self) -> None:
        self._update_worker = None

    def shutdown_workers(self) -> None:
        for attr in ("_verify_worker", "_update_worker"):
            worker = getattr(self, attr, None)
            if worker is not None and worker.isRunning():
                worker.quit()
                if not worker.wait(1500):
                    worker.terminate()
                    worker.wait(500)
                setattr(self, attr, None)

    def _on_close_dot_clicked(self) -> None:
        if self._overlay_running:
            self.hide_to_overlay_requested.emit()
        else:
            self.quit_requested.emit()

    def _on_secondary_clicked(self) -> None:
        if self._overlay_running:
            self.stop_overlay_requested.emit()
            return
        if self._uses_smtc_source() and not (
            self.client_id_input.text().strip() or self.client_secret_input.text().strip()
        ):
            self._show_feedback(
                "Zero-config Windows Media Session is active. Play music in Spotify, Apple Music, or your browser and click Launch Starlo Overlay.",
                tone="success",
            )
            return
        creds = self._collect_validated_creds()
        if creds is None:
            return
        self._run_verification(creds, launch_after=False)

    def _on_launch_clicked(self) -> None:
        if self._overlay_running:
            self.hide_to_overlay_requested.emit()
            return
        if self._uses_smtc_source():
            creds = SpotifyCredentials(
                remember_credentials=self.remember_checkbox.isChecked()
            )
            self.launch_requested.emit(creds, self._settings)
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
