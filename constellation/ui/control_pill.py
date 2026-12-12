"""Floating top-right frosted control pill for live overlay controls."""
from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QWidget,
)

from constellation.ui.themes import ANIMATION_BY_ID, ANIMATION_OPTIONS, BEAT_VISUALIZER_MODES


class OverlayControlPill(QWidget):
    """Floating top-right frosted control pill: switch animation, open Settings, or exit."""

    def __init__(
        self,
        on_exit: Callable[[], None],
        on_settings: Optional[Callable[[], None]] = None,
        on_animation_selected: Optional[Callable[[str], None]] = None,
        current_animation_id: str = "constellation",
        on_beat_visualizer_selected: Optional[Callable[[str], None]] = None,
        current_beat_visualizer_mode: str = "off",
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
        self._collapsible_buttons: List[QPushButton] = []
        self._primary_color = QColor("#208aff")
        self._glow_intensity: float = 0.85

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(240)
        self._fade_anim.setEasingCurve(QEasingCurve.InOutCubic)

        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(1600)
        self._leave_timer.timeout.connect(self._on_idle_timeout)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 5, 7, 5)
        layout.setSpacing(6)

        pill_btn_qss = (
            'QPushButton { color: #eef3ff; background: rgba(255, 255, 255, 20); '
            'border: 1px solid rgba(255, 255, 255, 32); border-radius: 9px; '
            'padding: 5px 12px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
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
            self._collapsible_buttons.append(mode_btn)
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
            self._collapsible_buttons.append(settings_btn)

        exit_btn = QPushButton("Exit")
        exit_btn.setToolTip("Quit Starlo")
        exit_btn.setAccessibleName("Exit Starlo")
        exit_btn.setCursor(Qt.PointingHandCursor)
        exit_btn.setStyleSheet(
            'QPushButton { color: #fff; background: rgba(255, 255, 255, 16); '
            'border: 1px solid rgba(255, 255, 255, 32); border-radius: 9px; '
            'padding: 5px 12px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(215, 72, 72, 220); '
            'border-color: rgba(255, 130, 130, 140); } '
            'QPushButton:focus { border: 1.5px solid #ffb2ad; } '
            'QPushButton:pressed { background: rgba(155, 45, 45, 245); }'
        )
        exit_btn.clicked.connect(on_exit)
        layout.addWidget(exit_btn)
        self._collapsible_buttons.append(exit_btn)

        toggle_btn = QPushButton("«")
        toggle_btn.setToolTip("Collapse overlay controls")
        toggle_btn.setAccessibleName("Collapse overlay controls")
        toggle_btn.setCursor(Qt.PointingHandCursor)
        toggle_btn.setStyleSheet(
            'QPushButton { color: #e8efff; background: rgba(255, 255, 255, 20); '
            'border: 1px solid rgba(255, 255, 255, 32); border-radius: 9px; '
            'padding: 5px 9px; min-width: 14px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(74, 144, 255, 110); } '
            'QPushButton:focus { border: 1.5px solid #8fc1ff; }'
        )
        toggle_btn.clicked.connect(self.toggle_collapsed)
        layout.addWidget(toggle_btn)
        self._toggle_btn = toggle_btn

        self._reposition()

    def set_theme_colors(self, primary_hex: str, glow_intensity: int = 85) -> None:
        self._primary_color = QColor(primary_hex)
        self._glow_intensity = max(0.2, min(1.0, glow_intensity / 100.0))
        self.update()

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        for btn in self._collapsible_buttons:
            btn.setVisible(not self._collapsed)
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
            self._animate_opacity(0.65)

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
        path.addRoundedRect(rect, 13.0, 13.0)

        shell_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        shell_grad.setColorAt(0.0, QColor(23, 27, 42, 226))
        shell_grad.setColorAt(1.0, QColor(14, 17, 28, 232))
        painter.fillPath(path, shell_grad)

        sheen = QRadialGradient(rect.left() + 36.0, rect.top(), max(90.0, rect.width() * 0.5))
        sheen.setColorAt(
            0.0,
            QColor(
                self._primary_color.red(),
                self._primary_color.green(),
                self._primary_color.blue(),
                int(32 * self._glow_intensity),
            ),
        )
        sheen.setColorAt(1.0, QColor(14, 17, 28, 0))
        painter.fillPath(path, sheen)

        border_grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        border_grad.setColorAt(0.0, QColor(255, 255, 255, 44))
        border_grad.setColorAt(1.0, QColor(255, 255, 255, 22))
        painter.setPen(QPen(border_grad, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
