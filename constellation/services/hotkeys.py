"""Windows global hotkey registration and Qt native event filtering."""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
from typing import Optional

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from PySide6.QtWidgets import QApplication

WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_V = 0x56
VK_M = 0x4D

HOTKEY_TOGGLE_OVERLAY = 1
HOTKEY_CYCLE_ANIMATION = 2

_HOTKEY_BINDINGS: tuple[tuple[int, int, int], ...] = (
    (HOTKEY_TOGGLE_OVERLAY, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_V),
    (HOTKEY_CYCLE_ANIMATION, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_M),
)


class _HotkeyNativeFilter(QAbstractNativeEventFilter):
    """Forwards Windows native MSG events to GlobalHotkeyManager."""

    def __init__(self, manager: "GlobalHotkeyManager"):
        super().__init__()
        self._manager = manager

    def nativeEventFilter(self, eventType, message):  # noqa: N802 (Qt override)
        return self._manager.nativeEventFilter(eventType, message)


class GlobalHotkeyManager(QObject):
    """Registers Ctrl+Shift+V (toggle overlay) and Ctrl+Shift+M (cycle mode) on Windows."""

    toggle_overlay_triggered = Signal()
    cycle_animation_triggered = Signal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._filter: Optional[_HotkeyNativeFilter] = None
        self._installed_app: Optional[QApplication] = None
        self._registered_ids: set[int] = set()

    def install(self, app: QApplication) -> bool:
        """Register Windows hotkeys and attach the native event filter to `app`."""
        if sys.platform != "win32" or app is None:
            return False

        if self._filter is not None and self._installed_app is app and self._registered_ids:
            return True
        if self._filter is not None:
            self.uninstall(self._installed_app)

        try:
            windll = getattr(ctypes, "windll", None)
            if windll is None:
                return False
            user32 = windll.user32
            for hotkey_id, modifiers, vk in _HOTKEY_BINDINGS:
                if user32.RegisterHotKey(None, hotkey_id, modifiers, vk):
                    self._registered_ids.add(hotkey_id)
        except Exception:
            self._unregister_all()
            return False

        if not self._registered_ids:
            return False

        try:
            native_filter = _HotkeyNativeFilter(self)
            app.installNativeEventFilter(native_filter)
            self._filter = native_filter
            self._installed_app = app
            return True
        except Exception:
            self._unregister_all()
            self._filter = None
            self._installed_app = None
            return False

    def uninstall(self, app: Optional[QApplication] = None) -> None:
        """Remove the native event filter and unregister active hotkeys."""
        target_app = app or self._installed_app
        if target_app is not None and self._filter is not None:
            try:
                target_app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
        self._filter = None
        self._installed_app = None
        self._unregister_all()

    def _unregister_all(self) -> None:
        if sys.platform != "win32" or not self._registered_ids:
            self._registered_ids.clear()
            return
        try:
            windll = getattr(ctypes, "windll", None)
            user32 = windll.user32 if windll is not None else None
            if user32 is not None:
                for hotkey_id in list(self._registered_ids):
                    try:
                        user32.UnregisterHotKey(None, hotkey_id)
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            self._registered_ids.clear()

    def nativeEventFilter(self, event_type: object, message: object) -> tuple[bool, int]:
        """Parse Windows `WM_HOTKEY` messages and emit the corresponding signal."""
        try:
            is_win_msg = bytes(event_type) == b"windows_generic_MSG"
        except TypeError:
            is_win_msg = event_type == b"windows_generic_MSG"
        if not is_win_msg:
            return False, 0

        if message is None or isinstance(message, bool):
            return False, 0
        try:
            addr = int(message)
        except (TypeError, ValueError):
            return False, 0
        if addr <= 0:
            return False, 0

        try:
            msg = ctypes.wintypes.MSG.from_address(addr)
        except (AttributeError, ValueError, OSError):
            return False, 0

        if msg.message != WM_HOTKEY:
            return False, 0

        hotkey_id = int(msg.wParam)
        if hotkey_id == HOTKEY_TOGGLE_OVERLAY:
            self.toggle_overlay_triggered.emit()
            return True, 0
        if hotkey_id == HOTKEY_CYCLE_ANIMATION:
            self.cycle_animation_triggered.emit()
            return True, 0
        return False, 0
