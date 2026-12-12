"""Bottom-docked frosted music controller with animated progress bar for the lyric overlay."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QRectF, Qt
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
    """Frosted vector transport button matching Frosted Nocturne Glass."""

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
                border = QColor(255, 255, 255, 110 if self._hovered else 72)
        else:
            if not self.isEnabled():
                bg = QColor(255, 255, 255, 8)
                border = QColor(255, 255, 255, 14)
            elif self._pressed:
                bg = QColor(255, 255, 255, 52)
                border = QColor(255, 255, 255, 72)
            elif self._hovered:
                bg = QColor(255, 255, 255, 34)
                border = QColor(255, 255, 255, 54)
            else:
                bg = QColor(255, 255, 255, 16)
                border = QColor(255, 255, 255, 26)

        if self.hasFocus():
            border = QColor("#8fc1ff")

        painter.setPen(QPen(border, 1.3 if self.hasFocus() else 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)

        icon_col = QColor(255, 255, 255, 245 if self.isEnabled() else 100)
        glyph_kind = "prev" if self._symbol == "previous" else self._symbol
        glyph_size = rect.height() * (0.48 if self._primary else 0.44)
        draw_media_glyph(painter, glyph_kind, rect.center(), glyph_size, icon_col)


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
    """Compact frosted playback center with animated song progress positioned at screen bottom."""

    _BASE_WIDTH = 448
    _COMPACT_HEIGHT = 78
    _EXPANDED_HEIGHT = 96

    def __init__(
        self,
        on_playback_action: Callable[[PlaybackAction], None],
        current_animation_id: str = "constellation",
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
        self._progress_ms = 0
        self._duration_ms = 0
        self._primary_color = QColor("#208aff")
        self._secondary_color = QColor("#2e36ff")
        self._accent_color = QColor("#74a4ff")
        self._glow_intensity = 0.85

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
        self._track_label.setMaximumWidth(182)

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
        self._artist_label.setMaximumWidth(202)

        details.addLayout(title_row)
        details.addWidget(self._artist_label)
        top_row.addLayout(details, 1)

        divider = QFrame()
        divider.setFrameShape(QFrame.VLine)
        divider.setFixedHeight(34)
        divider.setStyleSheet("color: rgba(255, 255, 255, 28);")
        top_row.addWidget(divider)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        self._previous_btn = _TransportButton("previous", "Previous track", 34)
        self._toggle_playback_btn = _TransportButton("play", "Resume playback", 42, True)
        self._next_btn = _TransportButton("next", "Next track", 34)

        self._previous_btn.clicked.connect(
            lambda _checked=False: on_playback_action("previous")
        )
        self._toggle_playback_btn.clicked.connect(
            lambda _checked=False: on_playback_action(
                "pause" if self._is_playing else "resume"
            )
        )
        self._next_btn.clicked.connect(lambda _checked=False: on_playback_action("next"))
        controls.addWidget(self._previous_btn)
        controls.addWidget(self._toggle_playback_btn)
        controls.addWidget(self._next_btn)
        top_row.addLayout(controls)

        root.addLayout(top_row)

        self._progress_bar = AnimatedProgressBar(self)
        self._progress_bar.hide()
        root.addWidget(self._progress_bar)

        self._sync_controls()
        self._reposition()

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
        for button in (self._previous_btn, self._toggle_playback_btn, self._next_btn):
            button.setVisible(visible)
            button.setEnabled(enabled)

    def _target_screen(self):
        screens = QApplication.screens()
        if screens:
            index = min(self._target_screen_index, len(screens) - 1)
            return screens[index]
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
        path.addRoundedRect(rect, 16.0, 16.0)

        shell_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        shell_grad.setColorAt(0.0, QColor(23, 27, 42, 240))
        shell_grad.setColorAt(1.0, QColor(14, 17, 28, 246))
        painter.fillPath(path, shell_grad)

        if self._is_playing:
            sheen = QRadialGradient(rect.left() + 56.0, rect.top(), rect.width() * 0.6)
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

        border_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        border_grad.setColorAt(0.0, QColor(255, 255, 255, 52))
        border_grad.setColorAt(1.0, QColor(255, 255, 255, 24))
        painter.setPen(QPen(border_grad, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
