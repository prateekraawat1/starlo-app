"""Integration tests for AppController lifecycle, hotkeys, album sync, and pause fade."""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings, CustomThemePreset, SpotifyCredentials
from constellation.config.store import ConfigStore
from constellation.services.controller import AppController
from constellation.services.lyrics_service import Line, Word
from constellation.services.spotify_service import PlaybackState


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _make_controller(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AppController:
    monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
    monkeypatch.setattr("constellation.services.controller.ConfigStore", lambda: ConfigStore(tmp_path / "appdata"))
    monkeypatch.setattr("constellation.services.controller.QSystemTrayIcon.isSystemTrayAvailable", lambda: False)
    ctrl = AppController(qapp)
    monkeypatch.setattr(ctrl, "_start_polling", lambda: None)
    return ctrl


def test_controller_lifecycle_and_paused_tick_skips_redundant_repaints(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctrl = _make_controller(qapp, tmp_path, monkeypatch)
    ctrl.start()

    creds = SpotifyCredentials("cid_123456", "sec_123456", remember_credentials=False)
    settings = AppearanceSettings(animation_id="kinetic_stack", auto_fade_paused_sec=0)
    ctrl.launch_overlay(creds, settings)

    assert ctrl._overlay is not None
    assert ctrl._control_pill is not None

    line = Line([Word("Hello", 1000, 1500)], 1000, 1500)
    ctrl._on_lyrics_updated("t1", [line])
    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t1",
            track_name="Song",
            artist_name="Artist",
            duration_ms=10000,
            progress_ms=1200,
            is_playing=False,
            fetched_at=0.0,
        )
    )

    calls = []
    orig_set_state = ctrl._overlay.set_state

    def spy_set_state(ln, p):
        calls.append((ln, p))
        orig_set_state(ln, p)

    monkeypatch.setattr(ctrl._overlay, "set_state", spy_set_state)
    ctrl._tick()
    ctrl._tick()
    ctrl._tick()
    assert len(calls) == 1

    assert ctrl._playback_center._toggle_playback_btn.isEnabled()
    assert ctrl._playback_center._toggle_playback_btn.accessibleName() == "Resume playback"
    ctrl._on_quick_animation_selected("constellation")
    assert ctrl._playback_center._previous_btn.isHidden()
    ctrl._on_quick_animation_selected("album_kinetic")
    assert not ctrl._playback_center._previous_btn.isHidden()
    assert ctrl._settings.animation_id == "album_kinetic"
    assert ctrl._launcher._settings.animation_id == "album_kinetic"

    ctrl.shutdown()


def test_controller_lyric_offset_album_sync_and_pause_fade(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctrl = _make_controller(qapp, tmp_path, monkeypatch)
    creds = SpotifyCredentials("cid_123456", "sec_123456", remember_credentials=False)
    settings = AppearanceSettings(
        album_sync_colors=True,
        lyric_offset_ms=500,
        auto_fade_paused_sec=15,
    )
    ctrl.launch_overlay(creds, settings)

    art = QImage(64, 64, QImage.Format_ARGB32_Premultiplied)
    art.fill(QColor(220, 60, 110))
    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t2",
            track_name="Neon",
            artist_name="Artist",
            duration_ms=20000,
            progress_ms=1000,
            is_playing=False,
            fetched_at=0.0,
        )
    )
    ctrl._on_album_art_updated("t2", art)
    assert ctrl._overlay._album_palette_override is not None

    line1 = Line([Word("Early", 500, 1200)], 500, 1200)
    line2 = Line([Word("Shifted", 1200, 2000)], 1200, 2000)
    ctrl._on_lyrics_updated("t2", [line1, line2])

    # Simulate paused beyond 15s + 1.5s ramp.
    ctrl._paused_since = time.monotonic() - 20.0
    ctrl._tick()
    assert ctrl._overlay._progress_ms == 1500
    assert ctrl._overlay._line is line2
    assert ctrl._overlay._idle_fade == pytest.approx(0.15, abs=0.01)

    # Hotkey cycle advances animation mode.
    ctrl._on_hotkey_cycle_animation()
    assert ctrl._settings.animation_id == "kinetic_stack"

    ctrl.shutdown()


def test_controller_custom_preset_save_delete_export_import(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctrl = _make_controller(qapp, tmp_path, monkeypatch)
    preset = CustomThemePreset(
        id="custom_demo",
        name="My Sunset",
        border_primary_hex="#ff6b6b",
        border_secondary_hex="#ffa36b",
        star_color_hex="#ffe082",
        line_color_hex="#ffccd5",
    )
    ctrl._on_save_custom_preset(preset)
    assert len(ctrl._custom_presets) == 1
    assert ctrl._settings.theme_id == "custom_demo"

    bundle = tmp_path / "themes.json"
    ctrl._on_export_themes(str(bundle))
    assert bundle.is_file()

    ctrl._on_delete_custom_preset("custom_demo")
    assert ctrl._custom_presets == []
    assert ctrl._settings.theme_id == "custom"

    ctrl._on_import_themes(str(bundle))
    assert len(ctrl._custom_presets) == 1
    assert ctrl._custom_presets[0].name == "My Sunset"
    ctrl.shutdown()


def test_controller_smooth_progress_slews_minor_poll_drift(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctrl = _make_controller(qapp, tmp_path, monkeypatch)
    ctrl.launch_overlay(
        SpotifyCredentials("cid_123456", "sec_123456", remember_credentials=False),
        AppearanceSettings(auto_fade_paused_sec=0),
    )

    now = time.monotonic()
    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t3",
            track_name="Smooth",
            artist_name="Artist",
            duration_ms=60000,
            progress_ms=5000,
            is_playing=True,
            fetched_at=now,
        )
    )
    baseline = ctrl._smooth_progress_ms
    assert baseline is not None

    # A 100ms network poll jitter should slew gently rather than snapping the full 100ms.
    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t3",
            track_name="Smooth",
            artist_name="Artist",
            duration_ms=60000,
            progress_ms=5100,
            is_playing=True,
            fetched_at=now,
        )
    )
    assert baseline < ctrl._smooth_progress_ms < baseline + 60.0
    ctrl.shutdown()


def test_controller_unshifted_progress_and_playback_action_wiring(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctrl = _make_controller(qapp, tmp_path, monkeypatch)
    actions = []
    monkeypatch.setattr(ctrl, "_on_playback_action", lambda act: actions.append(act))

    ctrl.launch_overlay(
        SpotifyCredentials("cid_123456", "sec_123456", remember_credentials=False),
        AppearanceSettings(animation_id="kinetic_stack", lyric_offset_ms=500, auto_fade_paused_sec=0),
    )

    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t4",
            track_name="Starlight",
            artist_name="Muse",
            duration_ms=200000,
            progress_ms=50000,
            is_playing=False,
            fetched_at=0.0,
        )
    )
    ctrl._tick()
    assert ctrl._overlay._progress_ms == 50500
    assert ctrl._overlay._track_progress_ms == 50000
    assert ctrl._overlay._duration_ms == 200000
    assert ctrl._playback_center._progress_ms == 50000
    assert ctrl._playback_center._duration_ms == 200000
    assert ctrl._overlay._bottom_dock_clearance_px > 0

    ctrl._playback_center._previous_btn.click()
    ctrl._playback_center._toggle_playback_btn.click()
    ctrl._playback_center._next_btn.click()
    assert actions == ["previous", "resume", "next"]

    ctrl._on_playback_command_finished("resume", True, "")
    assert ctrl._playback_state.is_playing is True
    assert ctrl._playback_center._toggle_playback_btn._symbol == "pause"

    ctrl._on_quick_animation_selected("minimal_subtitles")
    assert ctrl._overlay._bottom_dock_clearance_px > 0
    ctrl._on_quick_animation_selected("constellation")
    assert ctrl._overlay._bottom_dock_clearance_px == 0
    ctrl.shutdown()


def test_controller_seek_skip_lyrics_toggle_and_keep_awake(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ctrl = _make_controller(qapp, tmp_path, monkeypatch)
    dispatched = []
    monkeypatch.setattr(
        ctrl,
        "_dispatch_playback_worker",
        lambda action, value=None, lock_controls=True: dispatched.append((action, value)),
    )
    exec_calls = []
    if hasattr(ctypes := __import__("ctypes"), "windll"):
        monkeypatch.setattr(
            ctypes.windll.kernel32,
            "SetThreadExecutionState",
            lambda flags: exec_calls.append(flags) or 1,
        )

    ctrl.launch_overlay(
        SpotifyCredentials("cid_123456", "sec_123456", remember_credentials=False),
        AppearanceSettings(animation_id="kinetic_stack", keep_screen_awake=True, auto_fade_paused_sec=0),
    )
    ctrl._on_playback_updated(
        PlaybackState(
            track_id="t5",
            track_name="Awake",
            artist_name="Artist",
            duration_ms=100000,
            progress_ms=92000,
            is_playing=True,
            fetched_at=time.monotonic(),
            volume_percent=55,
            supports_volume=True,
            device_type="Computer",
        )
    )
    assert ctrl._screen_awake_active is True
    assert ctrl._playback_center._volume_percent == 55

    # +15s clamps cleanly at track duration.
    ctrl._on_skip_delta_requested(15000)
    assert dispatched[-1] == ("seek", 100000)
    assert ctrl._overlay._track_progress_ms == 100000

    # -15s rewinds cleanly.
    ctrl._on_skip_delta_requested(-15000)
    assert dispatched[-1] == ("seek", 85000)

    # Toggle lyrics syncs settings & overlay.
    ctrl._on_toggle_lyrics(False)
    assert ctrl._settings.show_lyrics is False
    assert ctrl._launcher._settings.show_lyrics is False

    # Volume change flushes through debounced worker.
    ctrl._on_volume_changed(80)
    ctrl._flush_pending_volume()
    assert dispatched[-1] == ("volume", 80)

    ctrl.shutdown()
    assert ctrl._screen_awake_active is False
    if exec_calls:
        assert exec_calls[-1] == 0x80000000
