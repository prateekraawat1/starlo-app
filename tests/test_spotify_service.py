"""Tests for Spotify service security, error sanitization, and playback parsing."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from constellation.config.models import SpotifyCredentials
from constellation.services.lyrics_service import LyricsService
from constellation.services.spotify_service import (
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
