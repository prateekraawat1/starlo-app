"""Floating top-right frosted control pill for live overlay controls."""
from __future__ import annotations

from typing import Callable, List, Optional

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QToolTip,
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
        on_playback_action: Optional[Callable[[str], None]] = None,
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
        self._playback_buttons: List[QPushButton] = []
        self._playback_available: bool = False
        self._playback_is_playing: Optional[bool] = None
        self._playback_busy: bool = False
        self._current_animation_id = current_animation_id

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
            'QPushButton { color: #e8efff; background: rgba(255, 255, 255, 24); '
            'border: 1px solid rgba(255, 255, 255, 34); border-radius: 9px; '
            'padding: 5px 12px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(74, 144, 255, 110); } '
            'QPushButton:focus { border: 1.5px solid #8fc1ff; } '
            'QPushButton::menu-indicator { width: 0px; }'
        )

        self._mode_btn: Optional[QPushButton] = None
        self._beat_vis_actions: dict[str, QAction] = {}
        self._previous_btn: Optional[QPushButton] = None
        self._toggle_playback_btn: Optional[QPushButton] = None
        self._next_btn: Optional[QPushButton] = None
        if on_playback_action is not None:
            self._previous_btn = self._create_playback_button(
                "Prev", "Previous track", "previous", on_playback_action, pill_btn_qss
            )
            self._toggle_playback_btn = self._create_playback_button(
                "Play",
                "Play or pause",
                "toggle",
                lambda _action: on_playback_action(
                    "pause" if self._playback_is_playing else "resume"
                ),
                pill_btn_qss,
            )
            self._next_btn = self._create_playback_button(
                "Next", "Next track", "next", on_playback_action, pill_btn_qss
            )
            for button in (
                self._previous_btn,
                self._toggle_playback_btn,
                self._next_btn,
            ):
                layout.addWidget(button)
                self._playback_buttons.append(button)
                self._collapsible_buttons.append(button)

        if on_animation_selected is not None:
            mode_btn = QPushButton()
            mode_btn.setToolTip("Switch Lyric Animation Style")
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
        self._collapsible_buttons.append(exit_btn)

        toggle_btn = QPushButton("«")
        toggle_btn.setToolTip("Collapse overlay controls")
        toggle_btn.setAccessibleName("Collapse overlay controls")
        toggle_btn.setCursor(Qt.PointingHandCursor)
        toggle_btn.setStyleSheet(
            'QPushButton { color: #e8efff; background: rgba(255, 255, 255, 20); '
            'border: 1px solid rgba(255, 255, 255, 34); border-radius: 9px; '
            'padding: 5px 9px; min-width: 14px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(74, 144, 255, 110); } '
            'QPushButton:focus { border: 1.5px solid #8fc1ff; }'
        )
        toggle_btn.clicked.connect(self.toggle_collapsed)
        layout.addWidget(toggle_btn)
        self._toggle_btn = toggle_btn

        self.set_current_animation(current_animation_id)
        self._reposition()

    @staticmethod
    def _create_playback_button(
        text: str,
        accessible_name: str,
        action: str,
        callback: Callable[[str], None],
        style: str,
    ) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(accessible_name)
        button.setAccessibleName(accessible_name)
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(style)
        button.clicked.connect(
            lambda _checked=False, command=action: callback(command)
        )
        return button

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        for btn in self._collapsible_buttons:
            btn.setVisible(not self._collapsed)
        self._sync_playback_controls()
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
        self._current_animation_id = animation_id
        if self._mode_btn is not None:
            opt = ANIMATION_BY_ID.get(animation_id)
            label = opt.name if opt else "Style"
            self._mode_btn.setText(f"{label} ▾")
            self._mode_btn.setAccessibleName(f"Lyric style: {label}")
        self._sync_playback_controls()
        self._reposition()

    def set_playback_state(self, is_playing: Optional[bool]) -> None:
        self._playback_is_playing = is_playing
        self._playback_available = is_playing is not None
        if self._toggle_playback_btn is not None:
            is_playing_now = bool(is_playing)
            label = "Pause" if is_playing_now else "Play"
            action = "Pause playback" if is_playing_now else "Resume playback"
            self._toggle_playback_btn.setText(label)
            self._toggle_playback_btn.setToolTip(action)
            self._toggle_playback_btn.setAccessibleName(action)
        self._sync_playback_controls()

    def set_playback_controls_busy(self, busy: bool) -> None:
        self._playback_busy = bool(busy)
        self._sync_playback_controls()

    def show_playback_error(self, message: str) -> None:
        if message:
            QToolTip.showText(self.mapToGlobal(self.rect().center()), message, self)

    def _sync_playback_controls(self) -> None:
        visible = self._current_animation_id != "constellation" and not self._collapsed
        enabled = visible and self._playback_available and not self._playback_busy
        for button in self._playback_buttons:
            button.setVisible(visible)
            button.setEnabled(enabled)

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
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 13.0, 13.0)
        painter.fillPath(path, QColor(18, 22, 34, 218))
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
        painter.drawPath(path)
