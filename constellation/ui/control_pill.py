"""Floating top-right frosted music & overlay controller pill."""
from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from constellation.ui.progress_bar import (
    MediaIconButton,
    draw_mini_equalizer,
    format_time_ms,
    paint_animated_progress_bar,
)
from constellation.ui.themes import (
    ANIMATION_BY_ID,
    ANIMATION_OPTIONS,
    BEAT_VISUALIZER_MODES,
    sparkle_star_path,
)


class _TrackChip(QWidget):
    """Compact Now Playing chip (album art, title, artist, timestamp, mini EQ)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._track_name: str = ""
        self._artist_name: str = ""
        self._art_pixmap: Optional[QPixmap] = None
        self._progress_ms: int = 0
        self._duration_ms: int = 0
        self._is_playing: bool = False
        self._primary_color = QColor("#208aff")
        self._accent_color = QColor("#74a4ff")
        self._title_font = QFont("Segoe UI Variable", 9, QFont.Bold)
        self._meta_font = QFont("Segoe UI Variable", 8, QFont.Medium)
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAccessibleName("Now playing track summary")
        self.hide()

    def set_theme_colors(self, primary: QColor, accent: QColor) -> None:
        self._primary_color = QColor(primary)
        self._accent_color = QColor(accent)
        self.update()

    def set_track(
        self,
        track_name: str,
        artist_name: str,
        art: Optional[QImage],
    ) -> bool:
        clean_track = track_name.strip()
        clean_artist = artist_name.strip()
        changed = (clean_track, clean_artist) != (self._track_name, self._artist_name)
        self._track_name = clean_track
        self._artist_name = clean_artist

        if art is not None and not art.isNull():
            scaled = art.scaled(52, 52, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._art_pixmap = QPixmap.fromImage(scaled)
        else:
            self._art_pixmap = None

        if clean_track:
            tip = f"{clean_track} — {clean_artist}" if clean_artist else clean_track
            self.setToolTip(tip)
            self.setFixedWidth(self.sizeHint().width())
        else:
            self.setFixedWidth(0)
        self.updateGeometry()
        self.update()
        return changed

    def set_playback(self, progress_ms: int, duration_ms: int, is_playing: bool) -> None:
        self._progress_ms = max(0, int(progress_ms))
        self._duration_ms = max(0, int(duration_ms))
        self._is_playing = bool(is_playing)
        self.update()

    def has_track(self) -> bool:
        return bool(self._track_name)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def sizeHint(self) -> QSize:
        if not self._track_name:
            return QSize(0, 30)
        fm_t = QFontMetricsF(self._title_font)
        fm_m = QFontMetricsF(self._meta_font)
        sub = self._subtitle_text()
        text_w = max(fm_t.horizontalAdvance(self._track_name), fm_m.horizontalAdvance(sub))
        clamped_text_w = max(72, min(152, int(round(text_w)) + 4))
        return QSize(26 + 8 + clamped_text_w + 16, 30)

    def _subtitle_text(self) -> str:
        if self._duration_ms > 0:
            time_str = f"{format_time_ms(self._progress_ms)} / {format_time_ms(self._duration_ms)}"
            if self._artist_name:
                return f"{self._artist_name} · {time_str}"
            return time_str
        return self._artist_name

    def paintEvent(self, _event) -> None:
        if not self._track_name:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        art_size = 26.0
        art_rect = QRectF(2.0, (self.height() - art_size) * 0.5, art_size, art_size)
        clip = QPainterPath()
        clip.addRoundedRect(art_rect, 6.5, 6.5)

        painter.save()
        painter.setClipPath(clip)
        if self._art_pixmap is not None:
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawPixmap(art_rect, self._art_pixmap, QRectF(self._art_pixmap.rect()))
        else:
            painter.fillRect(
                art_rect,
                QColor(self._primary_color.red(), self._primary_color.green(), self._primary_color.blue(), 150),
            )
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(246, 250, 255, 235))
            painter.drawPath(sparkle_star_path(art_rect.center(), 7.5, pinch=0.10))
        painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255, 58), 0.9))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(art_rect, 6.5, 6.5)

        eq_w = 12.0
        eq_rect = QRectF(self.width() - eq_w - 2.0, 9.0, eq_w, 12.0)
        draw_mini_equalizer(
            painter,
            eq_rect,
            self._progress_ms,
            self._is_playing,
            QColor(self._accent_color.red(), self._accent_color.green(), self._accent_color.blue(), 220 if self._is_playing else 115),
        )

        text_x = art_rect.right() + 8.0
        text_w = max(24.0, eq_rect.left() - text_x - 6.0)

        painter.setFont(self._title_font)
        fm_t = painter.fontMetrics()
        painter.setPen(QColor(246, 249, 255, 245))
        painter.drawText(
            QRectF(text_x, 1.0, text_w, 15.0),
            Qt.AlignLeft | Qt.AlignVCenter,
            fm_t.elidedText(self._track_name, Qt.ElideRight, int(text_w)),
        )

        sub = self._subtitle_text()
        if sub:
            painter.setFont(self._meta_font)
            fm_m = painter.fontMetrics()
            painter.setPen(QColor(202, 218, 248, 188))
            painter.drawText(
                QRectF(text_x, 15.0, text_w, 14.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                fm_m.elidedText(sub, Qt.ElideRight, int(text_w)),
            )


class OverlayControlPill(QWidget):
    """Floating top-right frosted music controller & overlay style switcher pill."""

    def __init__(
        self,
        on_exit: Callable[[], None],
        on_settings: Optional[Callable[[], None]] = None,
        on_animation_selected: Optional[Callable[[str], None]] = None,
        current_animation_id: str = "constellation",
        on_beat_visualizer_selected: Optional[Callable[[str], None]] = None,
        current_beat_visualizer_mode: str = "off",
        on_prev_track: Optional[Callable[[], None]] = None,
        on_play_pause: Optional[Callable[[], None]] = None,
        on_next_track: Optional[Callable[[], None]] = None,
    ):
        super().__init__()
        self.setWindowFlags(
            Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAccessibleName("Starlo Overlay Controls")
        self.setWindowOpacity(1.0)

        self._target_screen_index: int = 0
        self._collapsed: bool = False
        self._hovered: bool = False
        self._menu_open: bool = False
        self._collapsible_widgets: List[QWidget] = []

        self._primary_color = QColor("#208aff")
        self._secondary_color = QColor("#2e36ff")
        self._accent_color = QColor("#74a4ff")
        self._glow_intensity: float = 0.85
        self._show_progress_bar: bool = True
        self._progress_ms: int = 0
        self._duration_ms: int = 0
        self._is_playing: bool = False
        self._last_pill_paint_ms: int = -1

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(240)
        self._fade_anim.setEasingCurve(QEasingCurve.InOutCubic)

        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(1600)
        self._leave_timer.timeout.connect(self._on_idle_timeout)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 7)
        layout.setSpacing(6)

        self._track_chip = _TrackChip(self)
        layout.addWidget(self._track_chip)

        self._prev_btn: Optional[MediaIconButton] = None
        self._play_pause_btn: Optional[MediaIconButton] = None
        self._next_btn: Optional[MediaIconButton] = None
        self._transport_widgets: List[QWidget] = []

        if on_prev_track is not None:
            btn = MediaIconButton("prev", diameter=24, emphasized=False, parent=self)
            btn.setToolTip("Previous track")
            btn.setAccessibleName("Previous track")
            btn.clicked.connect(on_prev_track)
            layout.addWidget(btn)
            self._prev_btn = btn
            self._transport_widgets.append(btn)
            self._collapsible_widgets.append(btn)

        if on_play_pause is not None:
            btn = MediaIconButton("play", diameter=28, emphasized=True, parent=self)
            btn.set_accent_color(self._primary_color)
            btn.setToolTip("Play / Pause")
            btn.setAccessibleName("Play or pause playback")
            btn.clicked.connect(on_play_pause)
            layout.addWidget(btn)
            self._play_pause_btn = btn
            self._transport_widgets.append(btn)
            self._collapsible_widgets.append(btn)

        if on_next_track is not None:
            btn = MediaIconButton("next", diameter=24, emphasized=False, parent=self)
            btn.setToolTip("Next track")
            btn.setAccessibleName("Next track")
            btn.clicked.connect(on_next_track)
            layout.addWidget(btn)
            self._next_btn = btn
            self._transport_widgets.append(btn)
            self._collapsible_widgets.append(btn)

        self._divider: Optional[QFrame] = None
        if self._transport_widgets:
            div = QFrame(self)
            div.setFixedSize(1, 18)
            div.setStyleSheet("background: rgba(255, 255, 255, 34); border: none;")
            layout.addWidget(div)
            self._divider = div
            self._collapsible_widgets.append(div)

        pill_btn_qss = (
            'QPushButton { color: #eef3ff; background: rgba(255, 255, 255, 20); '
            'border: 1px solid rgba(255, 255, 255, 32); border-radius: 9px; '
            'padding: 4px 11px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(74, 144, 255, 110); border-color: rgba(145, 195, 255, 120); } '
            'QPushButton:focus { border: 1.5px solid #8fc1ff; } '
            'QPushButton::menu-indicator { width: 0px; }'
        )

        self._mode_btn: Optional[QPushButton] = None
        self._beat_vis_actions: dict[str, QAction] = {}
        if on_animation_selected is not None:
            mode_btn = QPushButton()
            mode_btn.setToolTip("Switch Lyric Animation Style & Beats Visualizer")
            mode_btn.setAccessibleName("Switch Lyric Animation Style")
            mode_btn.setCursor(Qt.PointingHandCursor)
            mode_btn.setStyleSheet(pill_btn_qss)
            menu_qss = (
                'QMenu { background: rgba(20, 23, 34, 245); color: #eef3ff; '
                'border: 1px solid rgba(255, 255, 255, 36); border-radius: 10px; padding: 5px; '
                'font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
                'QMenu::item { padding: 7px 14px; border-radius: 7px; } '
                'QMenu::item:selected { background: rgba(58, 134, 255, 150); }'
            )
            menu = QMenu(mode_btn)
            menu.setStyleSheet(menu_qss)
            for opt in ANIMATION_OPTIONS:
                act = menu.addAction(opt.name)
                act.triggered.connect(
                    lambda _checked=False, aid=opt.id: on_animation_selected(aid)
                )
            if on_beat_visualizer_selected is not None:
                menu.addSeparator()
                vis_menu = menu.addMenu("Beats Visualizer")
                vis_menu.setStyleSheet(menu_qss)
                for mode_id, mode_label in BEAT_VISUALIZER_MODES:
                    v_act = vis_menu.addAction(mode_label)
                    v_act.setCheckable(True)
                    v_act.triggered.connect(
                        lambda _checked=False, vid=mode_id: on_beat_visualizer_selected(vid)
                    )
                    self._beat_vis_actions[mode_id] = v_act
            menu.aboutToShow.connect(self._on_menu_about_to_show)
            menu.aboutToHide.connect(self._on_menu_about_to_hide)
            mode_btn.setMenu(menu)
            layout.addWidget(mode_btn)
            self._mode_btn = mode_btn
            self._collapsible_widgets.append(mode_btn)
            self.set_current_beat_visualizer(current_beat_visualizer_mode)

        self.set_current_animation(current_animation_id)

        if on_settings is not None:
            settings_btn = QPushButton("Settings")
            settings_btn.setToolTip("Open Starlo Setup & Customize")
            settings_btn.setAccessibleName("Open Starlo Settings")
            settings_btn.setCursor(Qt.PointingHandCursor)
            settings_btn.setStyleSheet(pill_btn_qss)
            settings_btn.clicked.connect(on_settings)
            layout.addWidget(settings_btn)
            self._collapsible_widgets.append(settings_btn)

        exit_btn = QPushButton("Exit")
        exit_btn.setToolTip("Quit Starlo")
        exit_btn.setAccessibleName("Exit Starlo")
        exit_btn.setCursor(Qt.PointingHandCursor)
        exit_btn.setStyleSheet(
            'QPushButton { color: #fff; background: rgba(255, 255, 255, 16); '
            'border: 1px solid rgba(255, 255, 255, 32); border-radius: 9px; '
            'padding: 4px 10px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(215, 72, 72, 220); '
            'border-color: rgba(255, 130, 130, 140); } '
            'QPushButton:focus { border: 1.5px solid #ffb2ad; } '
            'QPushButton:pressed { background: rgba(155, 45, 45, 245); }'
        )
        exit_btn.clicked.connect(on_exit)
        layout.addWidget(exit_btn)
        self._collapsible_widgets.append(exit_btn)

        toggle_btn = QPushButton("«")
        toggle_btn.setToolTip("Collapse overlay controls")
        toggle_btn.setAccessibleName("Collapse overlay controls")
        toggle_btn.setCursor(Qt.PointingHandCursor)
        toggle_btn.setStyleSheet(
            'QPushButton { color: #e8efff; background: rgba(255, 255, 255, 20); '
            'border: 1px solid rgba(255, 255, 255, 32); border-radius: 9px; '
            'padding: 4px 9px; min-width: 14px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(74, 144, 255, 110); } '
            'QPushButton:focus { border: 1.5px solid #8fc1ff; }'
        )
        toggle_btn.clicked.connect(self.toggle_collapsed)
        layout.addWidget(toggle_btn)
        self._toggle_btn = toggle_btn

        self._reposition()

    def set_theme_colors(
        self,
        primary_hex: str,
        secondary_hex: str,
        star_hex: str,
        glow_intensity: int = 85,
        show_progress_bar: bool = True,
    ) -> None:
        """Sync pill accent colors and progress visibility with the active theme."""
        self._primary_color = QColor(primary_hex)
        self._secondary_color = QColor(secondary_hex)
        self._accent_color = QColor(star_hex)
        self._glow_intensity = max(0.2, min(1.0, glow_intensity / 100.0))
        self._show_progress_bar = bool(show_progress_bar)
        self._track_chip.set_theme_colors(self._primary_color, self._accent_color)
        if self._play_pause_btn is not None:
            self._play_pause_btn.set_accent_color(self._primary_color)
        self.update()

    def set_track_info(
        self,
        track_name: str,
        artist_name: str,
        art: Optional[QImage] = None,
    ) -> None:
        """Update track metadata and album art shown inside the floating pill."""
        changed = self._track_chip.set_track(track_name, artist_name, art)
        should_show = (not self._collapsed) and self._track_chip.has_track()
        visibility_changed = (not self._track_chip.isHidden()) != should_show
        self._track_chip.setVisible(should_show)
        if changed or visibility_changed:
            self._reposition()

    def set_playback_state(
        self,
        progress_ms: int,
        duration_ms: int,
        is_playing: bool,
    ) -> None:
        """Update live playback progress and play/pause glyph state."""
        new_prog = max(0, int(progress_ms))
        new_dur = max(0, int(duration_ms))
        new_playing = bool(is_playing)

        state_changed = (
            new_dur != self._duration_ms or new_playing != self._is_playing
        )
        self._progress_ms = new_prog
        self._duration_ms = new_dur
        self._is_playing = new_playing

        if self._play_pause_btn is not None:
            self._play_pause_btn.set_playing(new_playing)
            self._play_pause_btn.setToolTip("Pause" if new_playing else "Play")
            self._play_pause_btn.setAccessibleName(
                "Pause playback" if new_playing else "Resume playback"
            )

        self._track_chip.set_playback(new_prog, new_dur, new_playing)

        if state_changed or (
            not self._collapsed
            and (abs(new_prog - self._last_pill_paint_ms) >= 32 or not new_playing)
        ):
            self._last_pill_paint_ms = new_prog
            self.update()

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        for widget in self._collapsible_widgets:
            widget.setVisible(not self._collapsed)
        self._track_chip.setVisible((not self._collapsed) and self._track_chip.has_track())
        if self._collapsed:
            self._toggle_btn.setText("✦")
            self._toggle_btn.setToolTip("Expand overlay controls")
            self._toggle_btn.setAccessibleName("Expand overlay controls")
        else:
            self._toggle_btn.setText("«")
            self._toggle_btn.setToolTip("Collapse overlay controls")
            self._toggle_btn.setAccessibleName("Collapse overlay controls")
        self._reposition()

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_target_screen(self, screen_index: int) -> None:
        self._target_screen_index = max(0, int(screen_index))
        self._reposition()

    def _animate_opacity(self, target: float) -> None:
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(max(0.0, min(1.0, float(target))))
        self._fade_anim.start()

    def _on_idle_timeout(self) -> None:
        if not self._hovered and not self._menu_open:
            self._animate_opacity(0.72)

    def _on_menu_about_to_show(self) -> None:
        self._menu_open = True
        self._leave_timer.stop()
        self._animate_opacity(1.0)

    def _on_menu_about_to_hide(self) -> None:
        self._menu_open = False
        if not self._hovered:
            self._leave_timer.start()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._leave_timer.stop()
        self._animate_opacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        if not self._menu_open:
            self._leave_timer.start()
        super().leaveEvent(event)

    def set_current_animation(self, animation_id: str) -> None:
        if self._mode_btn is not None:
            opt = ANIMATION_BY_ID.get(animation_id)
            label = opt.name if opt else "Style"
            self._mode_btn.setText(f"{label} ▾")
            self._mode_btn.setAccessibleName(f"Lyric style: {label}")
        self._reposition()

    def set_current_beat_visualizer(self, mode_id: str) -> None:
        for key, act in self._beat_vis_actions.items():
            act.setChecked(key == mode_id)

    def showEvent(self, event) -> None:
        self._reposition()
        self.raise_()
        self.setWindowOpacity(1.0)
        if not self._hovered and not self._menu_open:
            self._leave_timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._leave_timer.stop()
        self._fade_anim.stop()
        super().hideEvent(event)

    def _target_screen(self):
        screens = QApplication.screens()
        if screens:
            idx = max(0, min(len(screens) - 1, self._target_screen_index))
            return screens[idx]
        return QApplication.primaryScreen()

    def _reposition(self) -> None:
        self.adjustSize()
        screen = self._target_screen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.right() - self.width() - 16, geo.top() + 16)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 14.0, 14.0)

        shell_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        shell_grad.setColorAt(0.0, QColor(23, 27, 42, 232))
        shell_grad.setColorAt(1.0, QColor(14, 17, 28, 238))
        painter.fillPath(path, shell_grad)

        if self._is_playing or self._track_chip.has_track():
            sheen = QRadialGradient(rect.left() + 48.0, rect.top(), max(120.0, rect.width() * 0.45))
            sheen.setColorAt(
                0.0,
                QColor(
                    self._primary_color.red(),
                    self._primary_color.green(),
                    self._primary_color.blue(),
                    int(44 * self._glow_intensity),
                ),
            )
            sheen.setColorAt(1.0, QColor(14, 17, 28, 0))
            painter.fillPath(path, sheen)

        if (
            not self._collapsed
            and self._show_progress_bar
            and self._duration_ms > 0
        ):
            painter.save()
            painter.setClipPath(path)
            bar_rect = QRectF(
                rect.left() + 8.0,
                rect.bottom() - 3.2,
                max(10.0, rect.width() - 16.0),
                2.5,
            )
            paint_animated_progress_bar(
                painter,
                bar_rect,
                self._progress_ms,
                self._duration_ms,
                self._is_playing,
                self._primary_color,
                self._accent_color,
                glow_intensity=self._glow_intensity,
                draw_playhead=False,
            )
            painter.restore()

        border_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        border_grad.setColorAt(0.0, QColor(255, 255, 255, 48))
        border_grad.setColorAt(1.0, QColor(255, 255, 255, 24))
        painter.setPen(QPen(border_grad, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
