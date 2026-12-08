"""Tests for Windows global hotkey registration and WM_HOTKEY event filtering."""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import os
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QByteArray
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.services.hotkeys import (
    HOTKEY_CYCLE_ANIMATION,
    HOTKEY_TOGGLE_OVERLAY,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    VK_M,
    VK_V,
    WM_HOTKEY,
    GlobalHotkeyManager,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


class TestGlobalHotkeyManager:
    def test_install_registers_windows_hotkeys_and_uninstall_cleans_up(
        self, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
    ):
        registered: list[tuple[object, int, int, int]] = []
        unregistered: list[tuple[object, int]] = []

        fake_user32 = SimpleNamespace(
            RegisterHotKey=lambda hwnd, hid, mod, vk: registered.append((hwnd, hid, mod, vk)) or 1,
            UnregisterHotKey=lambda hwnd, hid: unregistered.append((hwnd, hid)) or 1,
        )
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=fake_user32), raising=False)

        manager = GlobalHotkeyManager()
        assert manager.install(qapp) is True
        expected_mod = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
        assert registered == [
            (None, HOTKEY_TOGGLE_OVERLAY, expected_mod, VK_V),
            (None, HOTKEY_CYCLE_ANIMATION, expected_mod, VK_M),
        ]

        # Idempotent re-install should not duplicate registrations.
        assert manager.install(qapp) is True
        assert len(registered) == 2

        manager.uninstall(qapp)
        assert sorted(unregistered) == [
            (None, HOTKEY_TOGGLE_OVERLAY),
            (None, HOTKEY_CYCLE_ANIMATION),
        ]

    def test_install_returns_false_on_non_windows_or_registration_failure(
        self, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
    ):
        manager = GlobalHotkeyManager()
        monkeypatch.setattr(sys, "platform", "linux")
        assert manager.install(qapp) is False
        manager.uninstall(qapp)

        fake_user32 = SimpleNamespace(
            RegisterHotKey=lambda *_a: 0,
            UnregisterHotKey=lambda *_a: 0,
        )
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=fake_user32), raising=False)
        assert manager.install(qapp) is False

        def _boom(*_a):
            raise OSError("user32 unavailable")

        monkeypatch.setattr(
            ctypes,
            "windll",
            SimpleNamespace(user32=SimpleNamespace(RegisterHotKey=_boom, UnregisterHotKey=_boom)),
            raising=False,
        )
        assert manager.install(qapp) is False

    def test_native_event_filter_dispatches_wm_hotkey_and_ignores_invalid_inputs(self):
        manager = GlobalHotkeyManager()
        toggles = 0
        cycles = 0

        def on_toggle():
            nonlocal toggles
            toggles += 1

        def on_cycle():
            nonlocal cycles
            cycles += 1

        manager.toggle_overlay_triggered.connect(on_toggle)
        manager.cycle_animation_triggered.connect(on_cycle)

        msg = ctypes.wintypes.MSG()
        msg.message = WM_HOTKEY
        msg.wParam = HOTKEY_TOGGLE_OVERLAY
        assert manager.nativeEventFilter(QByteArray(b"windows_generic_MSG"), ctypes.addressof(msg)) == (True, 0)
        assert toggles == 1
        assert cycles == 0

        msg.wParam = HOTKEY_CYCLE_ANIMATION
        assert manager.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg)) == (True, 0)
        assert toggles == 1
        assert cycles == 1

        # Unrelated hotkey id or message type is ignored.
        msg.wParam = 99
        assert manager.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg)) == (False, 0)
        msg.message = 0x0100  # WM_KEYDOWN
        msg.wParam = HOTKEY_TOGGLE_OVERLAY
        assert manager.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg)) == (False, 0)

        # Invalid event types or message pointers are safely ignored.
        assert manager.nativeEventFilter(b"xcb_generic_event_t", ctypes.addressof(msg)) == (False, 0)
        assert manager.nativeEventFilter(b"windows_generic_MSG", None) == (False, 0)
        assert manager.nativeEventFilter(b"windows_generic_MSG", "not-an-address") == (False, 0)
        assert manager.nativeEventFilter(b"windows_generic_MSG", 0) == (False, 0)
        assert toggles == 1
        assert cycles == 1
