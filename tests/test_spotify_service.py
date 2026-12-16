"""Tests for Spotify service security, error sanitization, and playback parsing."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from constellation.config.models import SpotifyCredentials
from constellation.services.lyrics_service import Line, LyricsResult, LyricsService, Word
from constellation.services.spotify_service import (
    SCOPES,
    PlaybackCommandWorker,
    PlaybackState,
    PlaybackSyncWorker,
    SpotifyClient,
    sanitize_spotify_error,
    validate_album_art_url,
)


class TestAlbumArtUrlValidation:
    @pytest.mark.parametrize(
        "url",
        [
            "https://i.scdn.co/image/ab67616d0000b273abcdef",
            "https://mosaic.scdn.co/640/abc",
            "https://image-cdn-ak.spotifycdn.com/image/xyz",
        ],
    )
    def test_allows_spotify_cdn_https_urls(self, url: str):
        assert validate_album_art_url(url) is True

    @pytest.mark.parametrize(
        "url",
        [
            "http://i.scdn.co/image/abc",
            "https://127.0.0.1/secret",
            "https://169.254.169.254/latest/meta-data/",
            "https://evil.example.com/payload.png",
            "file:///C:/Windows/win.ini",
            "",
        ],
    )
    def test_blocks_untrusted_or_non_https_urls(self, url: str):
        assert validate_album_art_url(url) is False


class TestErrorSanitization:
    def test_strips_client_secret_and_tokens_from_errors(self):
        exc = RuntimeError(
            "OAuth failed for client_secret=my_top_secret_123 Bearer eyJhbGciOiJIUzI1NiJ9.abc.def"
        )
        msg = sanitize_spotify_error(exc, secret="my_top_secret_123")
        assert "my_top_secret_123" not in msg
        assert "eyJhbGciOi" not in msg

    def test_maps_common_http_errors_to_actionable_copy(self):
        err_401 = requests.HTTPError("401 Unauthorized: invalid_client")
        msg = sanitize_spotify_error(err_401)
        assert "Reset Sign-In" in msg or "credentials" in msg.lower()

    def test_preserves_dashboard_guidance_for_general_forbidden_errors(self):
        msg = sanitize_spotify_error(requests.HTTPError("403 Forbidden"))
        assert "Developer Dashboard" in msg


class TestPlaybackCommandWorker:
    @pytest.mark.parametrize(
        ("action", "method"),
        [
            ("previous", "previous_track"),
            ("next", "next_track"),
            ("pause", "pause_playback"),
            ("resume", "resume_playback"),
        ],
    )
    def test_dispatches_spotify_playback_commands(
        self, monkeypatch: pytest.MonkeyPatch, action: str, method: str
    ):
        called = []

        class FakeSpotifyClient:
            def __init__(self, *_args, **_kwargs):
                pass

            def __getattr__(self, name):
                return lambda: called.append(name)

        monkeypatch.setattr(
            "constellation.services.spotify_service.SpotifyClient", FakeSpotifyClient
        )
        worker = PlaybackCommandWorker(
            SpotifyCredentials("cid", "secret"), ".spotify_cache", action
        )
        results = []
        worker.command_finished.connect(
            lambda command, ok, message: results.append((command, ok, message))
        )

        worker.run()

        assert called == [method]
        assert results == [(action, True, "")]

    def test_requests_playback_control_scope(self):
        assert "user-modify-playback-state" in SCOPES

    def test_reports_reauthorization_guidance_for_forbidden_control(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        class FakeSpotifyClient:
            def __init__(self, *_args, **_kwargs):
                pass

            def next_track(self):
                raise requests.HTTPError("403 Forbidden: insufficient client scope")

        monkeypatch.setattr(
            "constellation.services.spotify_service.SpotifyClient", FakeSpotifyClient
        )
        worker = PlaybackCommandWorker(
            SpotifyCredentials("cid", "secret"), ".spotify_cache", "next"
        )
        results = []
        worker.command_finished.connect(
            lambda command, ok, message: results.append((command, ok, message))
        )

        worker.run()

        assert results[0][0:2] == ("next", False)
        assert "Reset Sign-In" in results[0][2]


class TestPlaybackParsing:
    def test_handles_local_track_and_null_progress(self, monkeypatch: pytest.MonkeyPatch):
        client = object.__new__(SpotifyClient)
        client._sp = SimpleNamespace(
            current_user_playing_track=lambda: {
                "progress_ms": None,
                "is_playing": True,
                "item": {
                    "id": None,
                    "name": "Local Demo",
                    "artists": [],
                    "duration_ms": 180000,
                    "album": {"images": []},
                },
            }
        )
        state = client.get_playback()
        assert state is not None
        assert state.track_id == "local:Local Demo"
        assert state.progress_ms == 0
        assert state.artist_name == "Unknown Artist"
        assert state.album_art_url == ""

    def test_picks_highest_resolution_album_art_regardless_of_order(self):
        client = object.__new__(SpotifyClient)
        client._sp = SimpleNamespace(
            current_user_playing_track=lambda: {
                "progress_ms": 1000,
                "is_playing": True,
                "item": {
                    "id": "track_1",
                    "name": "Track",
                    "artists": [{"name": "Artist"}],
                    "duration_ms": 120000,
                    "album": {
                        "images": [
                            {"url": "https://i.scdn.co/image/small64", "width": 64, "height": 64},
                            {"url": "https://i.scdn.co/image/large640", "width": 640, "height": 640},
                            {"url": "https://i.scdn.co/image/med300", "width": 300, "height": 300},
                        ]
                    },
                },
            }
        )
        state = client.get_playback()
        assert state is not None
        assert state.album_art_url == "https://i.scdn.co/image/large640"

    def test_verify_worker_handles_constructor_errors_without_crashing(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        from constellation.services.spotify_service import ConnectionVerifyWorker

        def _boom(*_a, **_kw):
            raise RuntimeError("invalid_client")

        monkeypatch.setattr("constellation.services.spotify_service.SpotifyClient", _boom)
        worker = ConnectionVerifyWorker(SpotifyCredentials("cid", "sec"), ".spotify_cache")
        seen = []
        worker.finished_check.connect(lambda ok, msg: seen.append((ok, msg)))
        worker.run()
        assert len(seen) == 1
        assert seen[0][0] is False
        assert "credentials" in seen[0][1].lower()

    def test_has_cached_token_local_reads_file_without_network(self, tmp_path: Path):
        cache_file = tmp_path / ".spotify_cache"
        assert SpotifyClient.has_cached_token_file(str(cache_file)) is False

        cache_file.write_text(json.dumps({"access_token": "tok"}), encoding="utf-8")
        assert SpotifyClient.has_cached_token_file(str(cache_file)) is True

        cache_file.write_text("corrupted{", encoding="utf-8")
        assert SpotifyClient.has_cached_token_file(str(cache_file)) is False


class TestFetchAlbumArtGuard:
    def test_rejects_untrusted_url_before_network_call(self, monkeypatch: pytest.MonkeyPatch):
        called = False

        def _fail_get(*_a, **_kw):
            nonlocal called
            called = True
            raise AssertionError("Should not make HTTP request for untrusted URL")

        monkeypatch.setattr("constellation.services.spotify_service._ART_SESSION.get", _fail_get)
        worker = PlaybackSyncWorker(
            SpotifyCredentials("cid", "csec"),
            ".spotify_cache",
            LyricsService(),
        )
        assert worker._fetch_album_art("http://169.254.169.254/latest/meta-data/") is None
        assert called is False


class TestPlaybackSyncWorkerMetadata:
    @pytest.mark.parametrize(
        ("lyrics_result", "expected_status_suffix"),
        [
            (
                LyricsResult(lines=[], is_synced=False, is_instrumental=True),
                " · Instrumental",
            ),
            (
                LyricsResult(
                    lines=[Line(words=[Word("Hello", 500, 1500)], start_ms=500, end_ms=1500)],
                    is_synced=False,
                    is_instrumental=False,
                ),
                " (Plain Lyrics)",
            ),
            (
                LyricsResult(
                    lines=[Line(words=[Word("Synced", 500, 1500)], start_ms=500, end_ms=1500)],
                    is_synced=True,
                    is_instrumental=False,
                ),
                "",
            ),
        ],
    )
    def test_emits_lyrics_meta_and_status_suffix(
        self,
        monkeypatch: pytest.MonkeyPatch,
        lyrics_result: LyricsResult,
        expected_status_suffix: str,
    ):
        state = PlaybackState(
            track_id="trk_1",
            track_name="Nebula",
            artist_name="Luna",
            duration_ms=180000,
            progress_ms=1000,
            is_playing=True,
            fetched_at=0.0,
            album_art_url="",
        )
        fake_lyrics = SimpleNamespace(get_lyrics=lambda *a, **kw: lyrics_result)
        worker = PlaybackSyncWorker(
            SpotifyCredentials("cid", "csec"),
            ".spotify_cache",
            fake_lyrics,  # type: ignore[arg-type]
            poll_ms=50,
        )

        polls = 0

        class FakeSpotifyClient:
            def __init__(self, *_a, **_kw):
                pass

            def get_playback(self):
                nonlocal polls
                polls += 1
                if polls >= 2:
                    worker.stop()
                return state

        monkeypatch.setattr("constellation.services.spotify_service.SpotifyClient", FakeSpotifyClient)

        statuses: list[str] = []
        meta_events: list[tuple[str, bool, bool]] = []
        lines_events: list[tuple[str, object]] = []
        worker.status_changed.connect(statuses.append)
        worker.lyrics_meta_updated.connect(lambda tid, s, i: meta_events.append((tid, s, i)))
        worker.lyrics_updated.connect(lambda tid, lines: lines_events.append((tid, lines)))

        worker.run()

        expected_status = f"Nebula — Luna{expected_status_suffix}"
        assert statuses == [expected_status, expected_status]
        assert meta_events == [("trk_1", lyrics_result.is_synced, lyrics_result.is_instrumental)]
        assert lines_events == [("trk_1", lyrics_result.lines)]


class TestPlaybackDeviceVolumeAndSeek:
    def test_parses_device_volume_from_current_playback_and_dispatches_seek_volume(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        calls = []

        class FakeSp:
            def current_playback(self):
                return {
                    "progress_ms": 12000,
                    "is_playing": True,
                    "device": {
                        "volume_percent": 68,
                        "supports_volume": True,
                        "type": "Computer",
                    },
                    "item": {
                        "id": "trk_vol",
                        "name": "Horizon",
                        "artists": [{"name": "Starlo"}],
                        "duration_ms": 180000,
                        "album": {"images": []},
                    },
                }

            def seek_track(self, pos_ms: int):
                calls.append(("seek", pos_ms))

            def volume(self, pct: int):
                calls.append(("volume", pct))

        client = object.__new__(SpotifyClient)
        client._sp = FakeSp()
        state = client.get_playback()
        assert state is not None
        assert state.volume_percent == 68
        assert state.supports_volume is True
        assert state.device_type == "Computer"

        from constellation.services.spotify_service import PlaybackCommandWorker

        monkeypatch.setattr("constellation.services.spotify_service.SpotifyClient", lambda *_a, **_kw: client)
        seek_worker = PlaybackCommandWorker(SpotifyCredentials("cid", "sec"), ".cache", "seek", value=45000)
        seek_worker.run()
        vol_worker = PlaybackCommandWorker(SpotifyCredentials("cid", "sec"), ".cache", "volume", value=120)
        vol_worker.run()
        assert calls == [("seek", 45000), ("volume", 100)]
