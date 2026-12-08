"""Floating top-right frosted control pill for live overlay controls."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMenu, QPushButton, QWidget

from constellation.ui.themes import ANIMATION_BY_ID, ANIMATION_OPTIONS


class OverlayControlPill(QWidget):
    """Floating top-right frosted control pill: switch animation, open Settings, or exit."""

    def __init__(
        self,
        on_exit: Callable[[], None],
        on_settings: Optional[Callable[[], None]] = None,
        on_animation_selected: Optional[Callable[[str], None]] = None,
        current_animation_id: str = "constellation",
    ):
        super().__init__()
        self.setWindowFlags(
            Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAccessibleName("Verci Overlay Controls")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 5, 7, 5)
        layout.setSpacing(6)

        pill_btn_qss = (
            'QPushButton { color: #e8efff; background: rgba(255, 255, 255, 24); '
            'border: 1px solid rgba(255, 255, 255, 34); border-radius: 9px; '
            'padding: 5px 12px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(74, 144, 255, 110); } '
            'QPushButton:focus { border: 1.5px solid #8fc1ff; } '
            'QPushButton::menu-indicator { width: 0px; }'
        )

        self._mode_btn: Optional[QPushButton] = None
        if on_animation_selected is not None:
            mode_btn = QPushButton()
            mode_btn.setToolTip("Switch Lyric Animation Style")
            mode_btn.setAccessibleName("Switch Lyric Animation Style")
            mode_btn.setCursor(Qt.PointingHandCursor)
            mode_btn.setStyleSheet(pill_btn_qss)
            menu = QMenu(mode_btn)
            menu.setStyleSheet(
                'QMenu { background: rgba(20, 23, 34, 245); color: #eef3ff; '
                'border: 1px solid rgba(255, 255, 255, 36); border-radius: 10px; padding: 5px; '
                'font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
                'QMenu::item { padding: 7px 14px; border-radius: 7px; } '
                'QMenu::item:selected { background: rgba(58, 134, 255, 150); }'
            )
            for opt in ANIMATION_OPTIONS:
                act = menu.addAction(opt.name)
                act.triggered.connect(
                    lambda _checked=False, aid=opt.id: on_animation_selected(aid)
                )
            mode_btn.setMenu(menu)
            layout.addWidget(mode_btn)
            self._mode_btn = mode_btn
            self.set_current_animation(current_animation_id)

        if on_settings is not None:
            settings_btn = QPushButton("Settings")
            settings_btn.setToolTip("Open Verci Setup & Customize")
            settings_btn.setAccessibleName("Open Verci Settings")
            settings_btn.setCursor(Qt.PointingHandCursor)
            settings_btn.setStyleSheet(pill_btn_qss)
            settings_btn.clicked.connect(on_settings)
            layout.addWidget(settings_btn)

        exit_btn = QPushButton("Exit")
        exit_btn.setToolTip("Quit Verci")
        exit_btn.setAccessibleName("Exit Verci")
        exit_btn.setCursor(Qt.PointingHandCursor)
        exit_btn.setStyleSheet(
            'QPushButton { color: #fff; background: rgba(255, 255, 255, 18); '
            'border: 1px solid rgba(255, 255, 255, 34); border-radius: 9px; '
            'padding: 5px 12px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(215, 72, 72, 220); '
            'border-color: rgba(255, 130, 130, 140); } '
            'QPushButton:focus { border: 1.5px solid #ffb2ad; } '
            'QPushButton:pressed { background: rgba(155, 45, 45, 245); }'
        )
        exit_btn.clicked.connect(on_exit)
        layout.addWidget(exit_btn)

        self._reposition()

    def set_current_animation(self, animation_id: str) -> None:
        if self._mode_btn is not None:
            opt = ANIMATION_BY_ID.get(animation_id)
            label = opt.name if opt else "Style"
            self._mode_btn.setText(f"{label} ▾")
            self._mode_btn.setAccessibleName(f"Lyric style: {label}")
            self._reposition()

    def showEvent(self, event) -> None:
        self._reposition()
        super().showEvent(event)

    def _reposition(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.right() - self.width() - 16, geo.top() + 16)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 13.0, 13.0)
        painter.fillPath(path, QColor(18, 22, 34, 218))
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
        painter.drawPath(path)
