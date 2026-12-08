"""Integration tests for AppController lifecycle, pause optimization, and settings sync."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings, SpotifyCredentials
from constellation.config.store import ConfigStore
from constellation.services.controller import AppController
from constellation.services.lyrics_service import Line, Word
from constellation.services.spotify_service import PlaybackState


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_controller_lifecycle_and_paused_tick_skips_redundant_repaints(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
    monkeypatch.setattr("constellation.services.controller.ConfigStore", lambda: ConfigStore(tmp_path / "appdata"))
    monkeypatch.setattr("constellation.services.controller.QSystemTrayIcon.isSystemTrayAvailable", lambda: False)

    ctrl = AppController(qapp)
    ctrl.start()

    creds = SpotifyCredentials("cid_123456", "sec_123456", remember_credentials=False)
    settings = AppearanceSettings(animation_id="kinetic_stack")

    # Avoid starting real Spotify polling thread in unit test.
    monkeypatch.setattr(ctrl, "_start_polling", lambda: None)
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

    ctrl._on_quick_animation_selected("album_kinetic")
    assert ctrl._settings.animation_id == "album_kinetic"
    assert ctrl._launcher._settings.animation_id == "album_kinetic"

    ctrl.shutdown()
