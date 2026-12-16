"""Tests for zero-config Windows SMTC media detection and launcher/controller integration."""
from __future__ import annotations

import datetime
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings, SpotifyCredentials
from constellation.config.store import ConfigStore
from constellation.services.controller import AppController
from constellation.services.lyrics_service import Line, LyricsResult, Word
from constellation.services.smtc_service import (
    _PLAYING_STATUS_INT,
    SmtcSessionReader,
    SmtcSyncWorker,
    choose_preferred_smtc_session,
)
from constellation.ui.launcher_window import LauncherWindow


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_playback_source_validation_in_settings():
    assert AppearanceSettings.from_dict({"playback_source": "smtc"}).playback_source == "smtc"
    assert (
        AppearanceSettings.from_dict({"playback_source": "spotify_api"}).playback_source
        == "spotify_api"
    )
    assert AppearanceSettings.from_dict({"playback_source": "invalid"}).playback_source == "auto"


def test_choose_preferred_smtc_session_prioritizes_playing_spotify():
    chrome_paused = SimpleNamespace(
        source_app_user_model_id="Chrome",
        get_playback_info=lambda: SimpleNamespace(playback_status=5),
    )
    edge_playing = SimpleNamespace(
        source_app_user_model_id="msedge.exe",
        get_playback_info=lambda: SimpleNamespace(playback_status=_PLAYING_STATUS_INT),
    )
    spotify_playing = SimpleNamespace(
        source_app_user_model_id="Spotify.exe",
        get_playback_info=lambda: SimpleNamespace(playback_status=_PLAYING_STATUS_INT),
    )

    chosen = choose_preferred_smtc_session(
        [chrome_paused, edge_playing, spotify_playing], current_session=chrome_paused
    )
    assert chosen is spotify_playing

    chosen_fallback = choose_preferred_smtc_session([chrome_paused, edge_playing])
    assert chosen_fallback is edge_playing


def test_build_snapshot_extrapolates_playing_timeline_and_clamps_duration():
    updated_at = datetime.datetime(2026, 6, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
    now = updated_at + datetime.timedelta(seconds=2)

    snap = SmtcSessionReader.build_snapshot_from_session_parts(
        app_id="Spotify.exe",
        title="Midnight City",
        artist="M83",
        is_playing=True,
        start_ms=0,
        end_ms=240_000,
        position_ms=10_000,
        last_updated_utc=updated_at,
        thumbnail_bytes=b"fake",
        now_utc=now,
    )
    assert snap is not None
    assert snap.source_app == "Spotify Desktop"
    assert snap.state.track_name == "Midnight City"
    assert snap.state.artist_name == "M83"
    assert snap.state.duration_ms == 240_000
    assert snap.state.progress_ms == 12_000
    assert snap.state.supports_volume is False
    assert snap.thumbnail_bytes == b"fake"

    # Reject empty titles.
    assert (
        SmtcSessionReader.build_snapshot_from_session_parts(
            app_id="Spotify.exe",
            title="   ",
            artist="M83",
            is_playing=True,
            start_ms=0,
            end_ms=100_000,
            position_ms=0,
        )
        is None
    )


def test_smtc_sync_worker_processes_snapshot_and_clears_on_idle(qapp, tmp_path: Path):
    img = QImage(32, 32, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#3366ff"))
    png_path = tmp_path / "thumb.png"
    img.save(str(png_path), "PNG")
    thumb_bytes = png_path.read_bytes()

    class FakeLyricsService:
        def get_lyrics(self, track_id, track, artist, duration_sec=None, album_name=""):
            return LyricsResult(
                lines=[Line(words=[Word("Waiting", 1000, 1500)], start_ms=1000, end_ms=1500)],
                is_synced=True,
                is_instrumental=False,
            )

    worker = SmtcSyncWorker(FakeLyricsService())  # type: ignore[arg-type]
    playback_events = []
    lyrics_events = []
    art_events = []
    status_events = []

    worker.playback_updated.connect(playback_events.append)
    worker.lyrics_updated.connect(lambda tid, lines: lyrics_events.append((tid, lines)))
    worker.album_art_updated.connect(lambda tid, qimg: art_events.append((tid, qimg)))
    worker.status_changed.connect(status_events.append)

    snap = SmtcSessionReader.build_snapshot_from_session_parts(
        app_id="Spotify.exe",
        title="Starlight",
        artist="Muse",
        is_playing=True,
        start_ms=0,
        end_ms=200_000,
        position_ms=1_500,
        thumbnail_bytes=thumb_bytes,
    )
    worker._process_snapshot(snap)

    assert len(playback_events) == 1
    assert playback_events[0].track_name == "Starlight"
    assert len(lyrics_events) == 1 and len(lyrics_events[0][1]) == 1
    assert art_events[0][1] is not None and not art_events[0][1].isNull()
    assert "Spotify Desktop" in status_events[-1]

    # Switching back to idle resets track state cleanly.
    worker._process_snapshot(None)
    assert playback_events[-1] is None
    assert lyrics_events[-1][1] == []
    assert art_events[-1][1] is None


def test_launcher_allows_zero_config_launch_when_smtc_available(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("constellation.ui.launcher_window.is_smtc_supported", lambda: True)
    win = LauncherWindow(
        SpotifyCredentials(),
        AppearanceSettings(playback_source="auto"),
        str(tmp_path / ".spotify_cache"),
    )
    launched = []
    win.launch_requested.connect(lambda c, s: launched.append((c, s)))

    assert "Media Session" in win.status_pill.text()
    assert win.form_container.isHidden()

    win.launch_btn.click()
    assert len(launched) == 1
    assert launched[0][1].playback_source == "auto"

    # Switching to explicit Spotify Web API reveals the credential form and validates.
    idx = win.playback_source_combo.findData("spotify_api")
    win.playback_source_combo.setCurrentIndex(idx)
    assert not win.form_container.isHidden()
    assert "Setup Required" in win.status_pill.text()
    win.close()


def test_controller_switches_effective_source_between_smtc_and_spotify(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
    monkeypatch.setattr("constellation.services.controller.ConfigStore", lambda: ConfigStore(tmp_path / "appdata"))
    monkeypatch.setattr("constellation.services.controller.QSystemTrayIcon.isSystemTrayAvailable", lambda: False)
    monkeypatch.setattr("constellation.services.controller.is_smtc_supported", lambda: True)

    ctrl = AppController(qapp)
    assert ctrl._effective_playback_source() == "smtc"

    ctrl.apply_settings(AppearanceSettings(playback_source="spotify_api"))
    assert ctrl._effective_playback_source() == "spotify_api"

    ctrl.apply_settings(AppearanceSettings(playback_source="smtc"))
    assert ctrl._effective_playback_source() == "smtc"
    ctrl.shutdown()
