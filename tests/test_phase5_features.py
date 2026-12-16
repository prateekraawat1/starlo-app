"""Tests for Phase 5 multi-display overlay sync, tray quick controls, and update checker."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings, SpotifyCredentials
from constellation.config.store import ConfigStore
from constellation.services.controller import AppController
from constellation.services.lyrics_service import Line, Word
from constellation.services.spotify_service import PlaybackState
from constellation.services.update_service import (
    UpdateCheckWorker,
    is_newer_version,
    parse_version_tuple,
)
from constellation.ui.launcher_window import LauncherWindow


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_version_parsing_and_update_comparison():
    assert parse_version_tuple("v1.2.3") == (1, 2, 3)
    assert parse_version_tuple("2.0.0-beta.1") == (2, 0, 0)
    assert is_newer_version("v1.0.1", "1.0.0") is True
    assert is_newer_version("v1.0.0", "1.0.0") is False
    assert is_newer_version("v0.9.9", "1.0.0") is False


def test_update_check_worker_handles_newer_and_offline_responses(
    qapp, monkeypatch: pytest.MonkeyPatch
):
    class _FakeResp:
        def __init__(self, payload: bytes):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def iter_content(self, chunk_size: int = 8192):
            yield self._payload

    monkeypatch.setattr(
        "constellation.services.update_service.requests.get",
        lambda *_args, **_kwargs: _FakeResp(
            b'{"tag_name":"v1.4.0","html_url":"https://github.com/prateekraawat1/starlo-app/releases/tag/v1.4.0"}'
        ),
    )
    results = []
    worker = UpdateCheckWorker(current_version="1.0.0")
    worker.check_finished.connect(lambda *args: results.append(args))
    worker.run()
    assert len(results) == 1
    has_update, tag, url, msg = results[0]
    assert has_update is True
    assert tag == "v1.4.0"
    assert "v1.4.0" in msg
    assert url.endswith("/v1.4.0")

    def _boom(*_args, **_kwargs):
        raise OSError("network offline")

    monkeypatch.setattr("constellation.services.update_service.requests.get", _boom)
    err_results = []
    worker2 = UpdateCheckWorker(current_version="1.0.0")
    worker2.check_finished.connect(lambda *args: err_results.append(args))
    worker2.run()
    assert err_results[0][0] is False
    assert "Unable to check for updates" in err_results[0][3]


def test_multi_display_all_screens_mode_creates_and_syncs_overlays(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
    monkeypatch.setattr("constellation.services.controller.ConfigStore", lambda: ConfigStore(tmp_path / "appdata"))
    monkeypatch.setattr("constellation.services.controller.QSystemTrayIcon.isSystemTrayAvailable", lambda: False)
    monkeypatch.setattr("constellation.services.controller.is_audio_loopback_supported", lambda: False)

    fake_screens = [
        SimpleNamespace(
            geometry=lambda: QRect(0, 0, 1920, 1080),
            availableGeometry=lambda: QRect(0, 0, 1920, 1040),
        ),
        SimpleNamespace(
            geometry=lambda: QRect(1920, 0, 2560, 1440),
            availableGeometry=lambda: QRect(1920, 0, 2560, 1400),
        ),
    ]
    monkeypatch.setattr("constellation.services.controller.QApplication.screens", lambda: fake_screens)
    monkeypatch.setattr("constellation.ui.overlay_window.QApplication.screens", lambda: fake_screens)
    monkeypatch.setattr("constellation.ui.launcher_window.QApplication.screens", lambda: fake_screens)

    ctrl = AppController(qapp)
    monkeypatch.setattr(ctrl, "_start_polling", lambda: None)
    assert ctrl._launcher.display_combo.findData(-1) >= 0

    all_settings = AppearanceSettings(
        target_screen_index=-1,
        animation_id="kinetic_stack",
        auto_fade_paused_sec=0,
    )
    ctrl.launch_overlay(
        SpotifyCredentials("cid_1234", "sec_1234", remember_credentials=False),
        all_settings,
    )
    assert len(ctrl._overlays) == 2
    assert ctrl._overlays[0].geometry() == QRect(0, 0, 1920, 1080)
    assert ctrl._overlays[1].geometry() == QRect(1920, 0, 2560, 1440)

    line = Line([Word("Dual", 500, 1500)], 500, 1500)
    ctrl._on_lyrics_updated("t_dual", [line])
    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t_dual",
            track_name="Dual Display",
            artist_name="Starlo",
            duration_ms=100000,
            progress_ms=900,
            is_playing=False,
            fetched_at=0.0,
        )
    )
    ctrl._tick()
    assert ctrl._overlays[0]._line is line
    assert ctrl._overlays[1]._line is line
    assert ctrl._overlays[0]._bottom_dock_clearance_px > 0
    assert ctrl._overlays[1]._bottom_dock_clearance_px == 0

    # Switching back to single display closes the extra overlay cleanly.
    ctrl.apply_settings(
        AppearanceSettings(target_screen_index=0, animation_id="kinetic_stack")
    )
    assert len(ctrl._overlays) == 1
    ctrl.shutdown()


def test_tray_quick_controls_toggle_playback_lyrics_and_style(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
    monkeypatch.setattr("constellation.services.controller.ConfigStore", lambda: ConfigStore(tmp_path / "appdata"))
    monkeypatch.setattr("constellation.services.controller.QSystemTrayIcon.isSystemTrayAvailable", lambda: False)
    monkeypatch.setattr("constellation.services.controller.is_audio_loopback_supported", lambda: False)

    ctrl = AppController(qapp)
    monkeypatch.setattr(ctrl, "_start_polling", lambda: None)
    menu = ctrl._build_tray_menu()
    ctrl._sync_tray_label()

    assert not ctrl._tray_play_pause_action.isEnabled()
    assert not ctrl._tray_prev_action.isEnabled()

    ctrl.launch_overlay(
        SpotifyCredentials("cid_1234", "sec_1234", remember_credentials=False),
        AppearanceSettings(animation_id="constellation", show_lyrics=True),
    )
    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t_tray",
            track_name="Tray Track",
            artist_name="Starlo",
            duration_ms=120000,
            progress_ms=20000,
            is_playing=True,
            fetched_at=0.0,
        )
    )
    assert ctrl._tray_play_pause_action.isEnabled()
    assert "Pause" in ctrl._tray_play_pause_action.text()

    # Toggling Show Lyrics from tray syncs controller and launcher state.
    ctrl._tray_lyrics_action.trigger()
    assert ctrl._settings.show_lyrics is False
    assert ctrl._launcher._settings.show_lyrics is False

    # Selecting Kinetic Stack from Animation Style submenu updates active style.
    ctrl._tray_style_actions["kinetic_stack"].trigger()
    assert ctrl._settings.animation_id == "kinetic_stack"
    menu.close()
    ctrl.shutdown()


def test_launcher_update_check_updates_banner_and_button(qapp, tmp_path: Path):
    win = LauncherWindow(
        SpotifyCredentials(),
        AppearanceSettings(),
        str(tmp_path / ".spotify_cache"),
    )
    win._on_update_check_done(
        True,
        "v1.2.0",
        "https://github.com/prateekraawat1/starlo-app/releases/tag/v1.2.0",
        "Update available: v1.2.0 (current v1.0.0).",
    )
    assert "Download v1.2.0" in win.check_updates_btn.text()
    assert not win.feedback_label.isHidden()
    assert "v1.2.0" in win.feedback_label.text()
    win.close()
