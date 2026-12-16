"""Bottom-docked Liquid Glass music controller with seeking, ±15s scrub, volume, and Lyrics toggle."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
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
    QLabel,
    QPushButton,
    QSlider,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from constellation.services.spotify_service import PlaybackAction
from constellation.ui.progress_bar import (
    AnimatedProgressBar,
    draw_media_glyph,
    draw_mini_equalizer,
)
from constellation.ui.themes import sparkle_star_path


class _TransportButton(QPushButton):
    """Liquid Glass vector transport/utility button."""

    def __init__(
        self,
        symbol: str,
        accessible_name: str,
        size: int,
        primary: bool = False,
    ):
        super().__init__()
        self._symbol = symbol
        self._primary = primary
        self._active_tint = False
        self._accent_color = QColor("#347fe8")
        self._hovered = False
        self._pressed = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(accessible_name)
        self.setToolTip(accessible_name)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0; }")

    def set_accent_color(self, color: QColor) -> None:
        self._accent_color = QColor(color)
        self.update()

    def set_active_tint(self, active: bool) -> None:
        self._active_tint = bool(active)
        self.update()

    def set_symbol(self, symbol: str) -> None:
        if self._symbol != symbol:
            self._symbol = symbol
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._pressed = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = rect.height() * 0.5

        if self._primary:
            if not self.isEnabled():
                bg = QColor(self._accent_color)
                bg.setAlpha(90)
                border = QColor(178, 211, 255, 40)
            else:
                if self._pressed:
                    bg = self._accent_color.darker(118)
                elif self._hovered:
                    bg = self._accent_color.lighter(114)
                else:
                    bg = QColor(self._accent_color)
                bg.setAlpha(228)
                border = QColor(255, 255, 255, 118 if self._hovered else 76)
        elif self._active_tint and self.isEnabled():
            bg = QColor(self._accent_color)
            bg.setAlpha(115 if self._hovered else 78)
            border = QColor(self._accent_color.lighter(135))
            border.setAlpha(185 if self._hovered else 135)
        else:
            if not self.isEnabled():
                bg = QColor(255, 255, 255, 8)
                border = QColor(255, 255, 255, 14)
            elif self._pressed:
                bg = QColor(255, 255, 255, 52)
                border = QColor(255, 255, 255, 76)
            elif self._hovered:
                bg = QColor(255, 255, 255, 36)
                border = QColor(255, 255, 255, 58)
            else:
                bg = QColor(255, 255, 255, 16)
                border = QColor(255, 255, 255, 28)

        if self.hasFocus():
            border = QColor("#8fc1ff")

        painter.setPen(QPen(border, 1.3 if self.hasFocus() else 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)

        icon_col = QColor(255, 255, 255, 245 if self.isEnabled() else 100)
        glyph_kind = "prev" if self._symbol == "previous" else self._symbol
        glyph_size = rect.height() * (0.48 if self._primary else 0.45)
        draw_media_glyph(painter, glyph_kind, rect.center(), glyph_size, icon_col)


class _VolumePopover(QWidget):
    """Floating Liquid Glass vertical volume slider popup."""

    volume_changed = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(46, 152)
        self._accent_color = QColor("#208aff")
        self._syncing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 9)
        layout.setSpacing(6)

        self._slider = QSlider(Qt.Vertical, self)
        self._slider.setRange(0, 100)
        self._slider.setValue(100)
        self._slider.setCursor(Qt.PointingHandCursor)
        self._slider.setAccessibleName("Playback volume")
        self._slider.valueChanged.connect(self._on_slider_changed)

        self._value_label = QLabel("100%", self)
        self._value_label.setAlignment(Qt.AlignCenter)
        self._value_label.setStyleSheet(
            'color: #eef4ff; font: 600 8pt "Segoe UI Variable", "Segoe UI"; background: transparent;'
        )

        layout.addWidget(self._slider, 1, Qt.AlignHCenter)
        layout.addWidget(self._value_label)
        self._apply_slider_qss()

    def _apply_slider_qss(self) -> None:
        hx = self._accent_color.name()
        self._slider.setStyleSheet(
            f"""
            QSlider::groove:vertical {{
                width: 5px;
                background: rgba(255, 255, 255, 32);
                border-radius: 2px;
            }}
            QSlider::add-page:vertical {{
                background: {hx};
                border-radius: 2px;
            }}
            QSlider::sub-page:vertical {{
                background: rgba(255, 255, 255, 22);
                border-radius: 2px;
            }}
            QSlider::handle:vertical {{
                height: 13px;
                width: 13px;
                margin: 0 -4px;
                border-radius: 6px;
                background: #f5f8ff;
                border: 1px solid rgba(40, 108, 240, 180);
            }}
            """
        )

    def set_accent_color(self, color: QColor) -> None:
        self._accent_color = QColor(color)
        self._apply_slider_qss()
        self.update()

    def set_volume(self, percent: int) -> None:
        clamped = max(0, min(100, int(percent)))
        self._syncing = True
        self._slider.setValue(clamped)
        self._value_label.setText(f"{clamped}%")
        self._syncing = False

    def _on_slider_changed(self, value: int) -> None:
        self._value_label.setText(f"{value}%")
        if not self._syncing:
            self.volume_changed.emit(int(value))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 13.0, 13.0)

        grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        grad.setColorAt(0.0, QColor(24, 29, 46, 244))
        grad.setColorAt(1.0, QColor(14, 17, 28, 248))
        painter.fillPath(path, grad)
        painter.setPen(QPen(QColor(255, 255, 255, 52), 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)


class _AlbumArtwork(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(46, 46)
        self.setAccessibleName("Album artwork")
        self._image: Optional[QImage] = None
        self._primary_color = QColor("#208aff")

    def set_image(self, image: Optional[QImage]) -> None:
        self._image = image if image is not None and not image.isNull() else None
        self.update()

    def set_primary_color(self, color: QColor) -> None:
        self._primary_color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, 9.0, 9.0)

        painter.save()
        painter.setClipPath(clip)
        if self._image is not None:
            pixmap = QPixmap.fromImage(self._image).scaled(
                self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            source_x = (pixmap.width() - self.width()) // 2
            source_y = (pixmap.height() - self.height()) // 2
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawPixmap(
                self.rect(),
                pixmap,
                pixmap.rect().adjusted(
                    source_x,
                    source_y,
                    -source_x,
                    -source_y,
                ),
            )
        else:
            painter.fillPath(
                clip,
                QColor(
                    max(24, self._primary_color.red() // 2),
                    max(30, self._primary_color.green() // 2),
                    max(48, self._primary_color.blue() // 2),
                    220,
                ),
            )
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(235, 245, 255, 225))
            painter.drawPath(sparkle_star_path(rect.center(), 11.5, pinch=0.10))
        painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255, 52), 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 9.0, 9.0)


class _EqualizerBadge(QWidget):
    """Compact animated 3-bar equalizer indicator."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedSize(14, 12)
        self._progress_ms = 0
        self._is_playing = False
        self._color = QColor("#74a4ff")

    def set_state(self, progress_ms: int, is_playing: bool, color: QColor) -> None:
        self._progress_ms = progress_ms
        self._is_playing = is_playing
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        col = QColor(self._color)
        col.setAlpha(225 if self._is_playing else 105)
        draw_mini_equalizer(painter, QRectF(self.rect()), self._progress_ms, self._is_playing, col)


class PlaybackControlCenter(QWidget):
    """Compact Liquid Glass playback deck with scrubbing, volume, and Lyrics toggle."""

    seek_requested = Signal(int)
    skip_delta_requested = Signal(int)
    volume_changed = Signal(int)
    lyrics_toggled = Signal(bool)

    _BASE_WIDTH = 548
    _COMPACT_HEIGHT = 78
    _EXPANDED_HEIGHT = 96

    def __init__(
        self,
        on_playback_action: Callable[[PlaybackAction], None],
        current_animation_id: str = "constellation",
        on_seek: Optional[Callable[[int], None]] = None,
        on_skip_delta: Optional[Callable[[int], None]] = None,
        on_volume_changed: Optional[Callable[[int], None]] = None,
        on_toggle_lyrics: Optional[Callable[[bool], None]] = None,
        show_lyrics: bool = True,
    ):
        super().__init__()
        self.setWindowFlags(
            Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAccessibleName("Spotify playback control center")
        self.setFixedSize(self._BASE_WIDTH, self._COMPACT_HEIGHT)

        self._target_screen_index = 0
        self._current_animation_id = current_animation_id
        self._is_playing: Optional[bool] = None
        self._busy = False
        self._show_progress_bar = True
        self._show_lyrics = bool(show_lyrics)
        self._progress_ms = 0
        self._duration_ms = 0
        self._volume_percent: Optional[int] = None
        self._supports_volume: bool = False
        self._primary_color = QColor("#208aff")
        self._secondary_color = QColor("#2e36ff")
        self._accent_color = QColor("#74a4ff")
        self._glow_intensity = 0.85

        if on_seek is not None:
            self.seek_requested.connect(on_seek)
        if on_skip_delta is not None:
            self.skip_delta_requested.connect(on_skip_delta)
        if on_volume_changed is not None:
            self.volume_changed.connect(on_volume_changed)
        if on_toggle_lyrics is not None:
            self.lyrics_toggled.connect(on_toggle_lyrics)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 9, 14, 9)
        root.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)

        self._artwork = _AlbumArtwork()
        top_row.addWidget(self._artwork)

        details = QVBoxLayout()
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)

        title_font = QFont()
        title_font.setFamilies(["Segoe UI Variable", "Segoe UI", "sans-serif"])
        title_font.setPointSize(11)
        title_font.setWeight(QFont.DemiBold)
        self._track_label = QLabel("Waiting for Spotify")
        self._track_label.setAccessibleName("Track title")
        self._track_label.setFont(title_font)
        self._track_label.setStyleSheet("color: #f3f6ff; background: transparent;")
        self._track_label.setMaximumWidth(156)

        self._eq_badge = _EqualizerBadge(self)
        self._eq_badge.hide()

        title_row.addWidget(self._track_label)
        title_row.addWidget(self._eq_badge)
        title_row.addStretch(1)

        artist_font = QFont()
        artist_font.setFamilies(["Segoe UI Variable", "Segoe UI", "sans-serif"])
        artist_font.setPointSize(9)
        artist_font.setWeight(QFont.Medium)
        self._artist_label = QLabel("Start a track to see its lyrics")
        self._artist_label.setAccessibleName("Artist")
        self._artist_label.setFont(artist_font)
        self._artist_label.setStyleSheet("color: #b7c1d5; background: transparent;")
        self._artist_label.setMaximumWidth(176)

        details.addLayout(title_row)
        details.addWidget(self._artist_label)
        top_row.addLayout(details, 1)

        divider = QFrame()
        divider.setFrameShape(QFrame.VLine)
        divider.setFixedHeight(32)
        divider.setStyleSheet("color: rgba(255, 255, 255, 28);")
        top_row.addWidget(divider)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)
        self._rewind_btn = _TransportButton("rewind15", "Back 15 seconds", 28)
        self._previous_btn = _TransportButton("previous", "Previous track", 32)
        self._toggle_playback_btn = _TransportButton("play", "Resume playback", 40, True)
        self._next_btn = _TransportButton("next", "Next track", 32)
        self._forward_btn = _TransportButton("forward15", "Forward 15 seconds", 28)

        self._rewind_btn.clicked.connect(
            lambda _checked=False: self.skip_delta_requested.emit(-15000)
        )
        self._previous_btn.clicked.connect(
            lambda _checked=False: on_playback_action("previous")
        )
        self._toggle_playback_btn.clicked.connect(
            lambda _checked=False: on_playback_action(
                "pause" if self._is_playing else "resume"
            )
        )
        self._next_btn.clicked.connect(lambda _checked=False: on_playback_action("next"))
        self._forward_btn.clicked.connect(
            lambda _checked=False: self.skip_delta_requested.emit(15000)
        )
        controls.addWidget(self._rewind_btn)
        controls.addWidget(self._previous_btn)
        controls.addWidget(self._toggle_playback_btn)
        controls.addWidget(self._next_btn)
        controls.addWidget(self._forward_btn)
        top_row.addLayout(controls)

        util_divider = QFrame()
        util_divider.setFrameShape(QFrame.VLine)
        util_divider.setFixedHeight(28)
        util_divider.setStyleSheet("color: rgba(255, 255, 255, 24);")
        top_row.addWidget(util_divider)

        utils = QHBoxLayout()
        utils.setContentsMargins(0, 0, 0, 0)
        utils.setSpacing(6)

        self._lyrics_btn = _TransportButton("lyrics", "Hide lyrics", 28)
        self._lyrics_btn.setCheckable(True)
        self._lyrics_btn.setChecked(self._show_lyrics)
        self._lyrics_btn.set_active_tint(self._show_lyrics)
        self._lyrics_btn.clicked.connect(self._on_lyrics_clicked)

        self._volume_btn = _TransportButton("volume_high", "Playback volume", 28)
        self._volume_btn.clicked.connect(self._on_volume_btn_clicked)

        utils.addWidget(self._lyrics_btn)
        utils.addWidget(self._volume_btn)
        top_row.addLayout(utils)

        root.addLayout(top_row)

        self._progress_bar = AnimatedProgressBar(self)
        self._progress_bar.set_interactive(True)
        self._progress_bar.seek_requested.connect(self.seek_requested.emit)
        self._progress_bar.hide()
        root.addWidget(self._progress_bar)

        self._volume_popover = _VolumePopover(self)
        self._volume_popover.volume_changed.connect(self._on_popover_volume_changed)

        self._sync_lyrics_button()
        self._sync_controls()
        self._reposition()

    def _on_lyrics_clicked(self, checked: bool) -> None:
        self._show_lyrics = bool(checked)
        self._sync_lyrics_button()
        self.lyrics_toggled.emit(self._show_lyrics)

    def _sync_lyrics_button(self) -> None:
        self._lyrics_btn.blockSignals(True)
        self._lyrics_btn.setChecked(self._show_lyrics)
        self._lyrics_btn.blockSignals(False)
        self._lyrics_btn.set_active_tint(self._show_lyrics)
        label = "Hide lyrics" if self._show_lyrics else "Show lyrics"
        self._lyrics_btn.setToolTip(label)
        self._lyrics_btn.setAccessibleName(label)

    def _on_volume_btn_clicked(self) -> None:
        if not self._supports_volume:
            return
        if self._volume_popover.isVisible():
            self._volume_popover.hide()
            return
        btn_global = self._volume_btn.mapToGlobal(QPoint(0, 0))
        pop_x = btn_global.x() + (self._volume_btn.width() - self._volume_popover.width()) // 2
        pop_y = btn_global.y() - self._volume_popover.height() - 8
        self._volume_popover.move(pop_x, max(8, pop_y))
        self._volume_popover.show()

    def _on_popover_volume_changed(self, value: int) -> None:
        self._volume_percent = value
        self._sync_volume_icon()
        self.volume_changed.emit(value)

    def _sync_volume_icon(self) -> None:
        vol = self._volume_percent
        if vol is None:
            self._volume_btn.set_symbol("volume_high")
            self._volume_btn.setToolTip("Playback volume unavailable on this device")
        elif vol == 0:
            self._volume_btn.set_symbol("volume_mute")
            self._volume_btn.setToolTip("Volume: 0% (Muted)")
        elif vol < 50:
            self._volume_btn.set_symbol("volume_low")
            self._volume_btn.setToolTip(f"Volume: {vol}%")
        else:
            self._volume_btn.set_symbol("volume_high")
            self._volume_btn.setToolTip(f"Volume: {vol}%")

    def set_volume_state(
        self,
        volume_percent: Optional[int],
        supports_volume: bool,
        device_type: str = "",
    ) -> None:
        self._supports_volume = bool(supports_volume) and volume_percent is not None
        if volume_percent is not None:
            self._volume_percent = max(0, min(100, int(volume_percent)))
            if not self._volume_popover.isVisible():
                self._volume_popover.set_volume(self._volume_percent)
        else:
            self._volume_percent = None
        self._sync_volume_icon()
        if device_type and self._volume_percent is not None:
            self._volume_btn.setToolTip(f"{device_type} · Volume: {self._volume_percent}%")
        self._sync_controls()

    def set_show_lyrics(self, show_lyrics: bool) -> None:
        self._show_lyrics = bool(show_lyrics)
        self._sync_lyrics_button()

    def set_theme_colors(
        self,
        primary_hex: str,
        secondary_hex: str,
        star_hex: str,
        glow_intensity: int = 85,
        show_progress_bar: bool = True,
    ) -> None:
        self._primary_color = QColor(primary_hex)
        self._secondary_color = QColor(secondary_hex)
        self._accent_color = QColor(star_hex)
        self._glow_intensity = max(0.2, min(1.0, glow_intensity / 100.0))
        self._show_progress_bar = bool(show_progress_bar)
        self._toggle_playback_btn.set_accent_color(self._primary_color)
        self._lyrics_btn.set_accent_color(self._primary_color)
        self._volume_popover.set_accent_color(self._primary_color)
        self._artwork.set_primary_color(self._primary_color)
        self._progress_bar.set_theme_colors(primary_hex, star_hex, glow_intensity)
        self._sync_progress_visibility()
        self.update()

    def set_playback_progress(
        self, progress_ms: int, duration_ms: int, is_playing: bool
    ) -> None:
        self._progress_ms = max(0, int(progress_ms))
        self._duration_ms = max(0, int(duration_ms))
        self._progress_bar.set_playback(self._progress_ms, self._duration_ms, is_playing)
        self._eq_badge.set_state(self._progress_ms, bool(is_playing), self._accent_color)
        self._sync_progress_visibility()

    def _sync_progress_visibility(self) -> None:
        has_track = self._duration_ms > 0 and self._is_playing is not None
        show_bar = self._show_progress_bar and has_track
        if (not self._progress_bar.isHidden()) != show_bar:
            self._progress_bar.setVisible(show_bar)
            target_h = self._EXPANDED_HEIGHT if show_bar else self._COMPACT_HEIGHT
            if self.height() != target_h:
                self.setFixedSize(self._BASE_WIDTH, target_h)
                self._reposition()
        show_eq = has_track
        if (not self._eq_badge.isHidden()) != show_eq:
            self._eq_badge.setVisible(show_eq)

    def set_playback_info(
        self,
        track_name: Optional[str],
        artist_name: Optional[str],
        is_playing: Optional[bool],
    ) -> None:
        self._is_playing = is_playing
        title = track_name or "Waiting for Spotify"
        artist = artist_name or "Start a track to see its lyrics"
        self._track_label.setText(
            QFontMetrics(self._track_label.font()).elidedText(
                title, Qt.ElideRight, self._track_label.maximumWidth()
            )
        )
        self._artist_label.setText(
            QFontMetrics(self._artist_label.font()).elidedText(
                artist, Qt.ElideRight, self._artist_label.maximumWidth()
            )
        )
        if is_playing:
            self._toggle_playback_btn._symbol = "pause"
            self._toggle_playback_btn.setAccessibleName("Pause playback")
            self._toggle_playback_btn.setToolTip("Pause playback")
        else:
            self._toggle_playback_btn._symbol = "play"
            self._toggle_playback_btn.setAccessibleName("Resume playback")
            self._toggle_playback_btn.setToolTip("Resume playback")
        self._toggle_playback_btn.update()
        self._sync_controls()
        self._sync_progress_visibility()

    def set_album_art(self, image: Optional[QImage]) -> None:
        self._artwork.set_image(image)

    def set_current_animation(self, animation_id: str) -> None:
        self._current_animation_id = animation_id
        self._sync_controls()

    def set_playback_controls_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self._sync_controls()

    def set_target_screen(self, screen_index: int) -> None:
        self._target_screen_index = max(0, int(screen_index))
        self._reposition()

    def show_playback_error(self, message: str) -> None:
        if message:
            QToolTip.showText(self.mapToGlobal(self.rect().center()), message, self)

    def _sync_controls(self) -> None:
        visible = self._current_animation_id != "constellation"
        enabled = visible and self._is_playing is not None and not self._busy
        for button in (
            self._rewind_btn,
            self._previous_btn,
            self._toggle_playback_btn,
            self._next_btn,
            self._forward_btn,
        ):
            button.setVisible(visible)
            button.setEnabled(enabled)
        self._volume_btn.setVisible(visible)
        self._volume_btn.setEnabled(enabled and self._supports_volume)
        self._lyrics_btn.setVisible(visible)

    def _target_screen(self):
        screens = QApplication.screens()
        if screens:
            idx = min(self._target_screen_index, len(screens) - 1)
            return screens[idx]
        return QApplication.primaryScreen()

    def _reposition(self) -> None:
        screen = self._target_screen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.center().x() - (self.width() - 1) // 2
        y = geometry.bottom() - self.height() - 23
        self.move(x, y)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 17.0, 17.0)

        shell_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        shell_grad.setColorAt(0.0, QColor(28, 33, 50, 232))
        shell_grad.setColorAt(0.45, QColor(18, 22, 36, 238))
        shell_grad.setColorAt(1.0, QColor(12, 15, 25, 246))
        painter.fillPath(path, shell_grad)

        # Liquid Glass top specular highlight.
        specular = QLinearGradient(0.0, rect.top(), 0.0, rect.top() + rect.height() * 0.42)
        specular.setColorAt(0.0, QColor(255, 255, 255, 34))
        specular.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(path, specular)

        if self._is_playing:
            sheen = QRadialGradient(rect.left() + 62.0, rect.top(), rect.width() * 0.58)
            sheen.setColorAt(
                0.0,
                QColor(
                    self._primary_color.red(),
                    self._primary_color.green(),
                    self._primary_color.blue(),
                    int(46 * self._glow_intensity),
                ),
            )
            sheen.setColorAt(1.0, QColor(14, 17, 28, 0))
            painter.fillPath(path, sheen)

        border_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        border_grad.setColorAt(0.0, QColor(255, 255, 255, 68))
        border_grad.setColorAt(0.4, QColor(255, 255, 255, 34))
        border_grad.setColorAt(1.0, QColor(255, 255, 255, 22))
        painter.setPen(QPen(border_grad, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
