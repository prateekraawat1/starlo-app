"""Bottom-docked frosted music controls for the lyric overlay."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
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


class _TransportButton(QPushButton):
    def __init__(
        self,
        symbol: str,
        accessible_name: str,
        size: int,
        primary: bool = False,
    ):
        super().__init__()
        self._symbol = symbol
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(accessible_name)
        self.setToolTip(accessible_name)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setObjectName("primaryTransportButton" if primary else "transportButton")
        self.setStyleSheet(
            """
            QPushButton#transportButton {
                color: #eef4ff;
                background: rgba(255, 255, 255, 14);
                border: 1px solid rgba(255, 255, 255, 24);
                border-radius: 17px;
            }
            QPushButton#transportButton:hover {
                background: rgba(255, 255, 255, 28);
                border-color: rgba(255, 255, 255, 48);
            }
            QPushButton#transportButton:focus {
                border: 1.5px solid #8fc1ff;
            }
            QPushButton#transportButton:disabled {
                color: rgba(232, 239, 255, 80);
                background: rgba(255, 255, 255, 8);
                border-color: rgba(255, 255, 255, 14);
            }
            QPushButton#primaryTransportButton {
                color: #ffffff;
                background: #347fe8;
                border: 1px solid rgba(178, 211, 255, 95);
                border-radius: 21px;
            }
            QPushButton#primaryTransportButton:hover {
                background: #438df4;
            }
            QPushButton#primaryTransportButton:focus {
                border: 1.5px solid #d5e7ff;
            }
            QPushButton#primaryTransportButton:disabled {
                color: rgba(255, 255, 255, 100);
                background: rgba(52, 127, 232, 90);
                border-color: rgba(178, 211, 255, 35);
            }
            """
        )

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor("#ffffff")
        if not self.isEnabled():
            color.setAlpha(100)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)

        cx = self.width() / 2
        cy = self.height() / 2
        if self._symbol in ("previous", "next", "play"):
            direction = -1 if self._symbol == "previous" else 1
            tip_x = cx + direction * 6
            back_x = cx - direction * 4
            path = QPainterPath()
            path.moveTo(tip_x, cy)
            path.lineTo(back_x, cy - 7)
            path.lineTo(back_x, cy + 7)
            path.closeSubpath()
            painter.drawPath(path)
            if self._symbol in ("previous", "next"):
                bar_x = cx + (7 if direction < 0 else -7)
                painter.drawRoundedRect(QRectF(bar_x - 1.5, cy - 7, 3, 14), 1.5, 1.5)
        elif self._symbol == "pause":
            painter.drawRoundedRect(QRectF(cx - 5, cy - 7, 3.5, 14), 1.5, 1.5)
            painter.drawRoundedRect(QRectF(cx + 1.5, cy - 7, 3.5, 14), 1.5, 1.5)


class _AlbumArtwork(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(46, 46)
        self.setAccessibleName("Album artwork")
        self._image: Optional[QImage] = None

    def set_image(self, image: Optional[QImage]) -> None:
        self._image = image if image is not None and not image.isNull() else None
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, 9, 9)
        painter.setClipPath(clip)
        if self._image is not None:
            pixmap = QPixmap.fromImage(self._image).scaled(
                self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            source_x = (pixmap.width() - self.width()) // 2
            source_y = (pixmap.height() - self.height()) // 2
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
            return

        painter.fillPath(clip, QColor(35, 44, 64))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#9ec5ff"))
        cx, cy = self.width() / 2, self.height() / 2
        sparkle = QPainterPath()
        sparkle.moveTo(cx, cy - 11)
        sparkle.lineTo(cx + 3, cy - 3)
        sparkle.lineTo(cx + 11, cy)
        sparkle.lineTo(cx + 3, cy + 3)
        sparkle.lineTo(cx, cy + 11)
        sparkle.lineTo(cx - 3, cy + 3)
        sparkle.lineTo(cx - 11, cy)
        sparkle.lineTo(cx - 3, cy - 3)
        sparkle.closeSubpath()
        painter.drawPath(sparkle)


class PlaybackControlCenter(QWidget):
    """Compact boxed playback center positioned at the bottom of the target display."""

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
        self.setFixedSize(416, 78)

        self._target_screen_index = 0
        self._current_animation_id = current_animation_id
        self._is_playing: Optional[bool] = None
        self._busy = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)

        self._artwork = _AlbumArtwork()
        layout.addWidget(self._artwork)

        details = QVBoxLayout()
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(3)

        title_font = QFont()
        title_font.setFamilies(["Segoe UI Variable", "Segoe UI", "sans-serif"])
        title_font.setPointSize(11)
        title_font.setWeight(QFont.DemiBold)
        self._track_label = QLabel("Waiting for Spotify")
        self._track_label.setAccessibleName("Track title")
        self._track_label.setFont(title_font)
        self._track_label.setStyleSheet("color: #f3f6ff; background: transparent;")
        self._track_label.setFixedWidth(164)

        artist_font = QFont()
        artist_font.setFamilies(["Segoe UI Variable", "Segoe UI", "sans-serif"])
        artist_font.setPointSize(9)
        artist_font.setWeight(QFont.Medium)
        self._artist_label = QLabel("Start a track to see its lyrics")
        self._artist_label.setAccessibleName("Artist")
        self._artist_label.setFont(artist_font)
        self._artist_label.setStyleSheet("color: #b7c1d5; background: transparent;")
        self._artist_label.setFixedWidth(164)

        details.addWidget(self._track_label)
        details.addWidget(self._artist_label)
        layout.addLayout(details)

        divider = QFrame()
        divider.setFrameShape(QFrame.VLine)
        divider.setFixedHeight(34)
        divider.setStyleSheet("color: rgba(255, 255, 255, 28);")
        layout.addWidget(divider)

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
        layout.addLayout(controls)

        self._sync_controls()
        self._reposition()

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
                title, Qt.ElideRight, self._track_label.width()
            )
        )
        self._artist_label.setText(
            QFontMetrics(self._artist_label.font()).elidedText(
                artist, Qt.ElideRight, self._artist_label.width()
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
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        painter.fillPath(path, QColor(17, 21, 33, 242))
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1))
        painter.drawPath(path)
