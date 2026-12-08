"""
Spotify playback client and non-blocking Qt background workers.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict, Optional

import requests
import spotipy
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage
from spotipy.oauth2 import SpotifyOAuth

from constellation.config.models import DEFAULT_REDIRECT_URI, SpotifyCredentials
from constellation.services.lyrics_service import LyricsService

SCOPES = "user-read-currently-playing user-read-playback-state"


@dataclass
class PlaybackState:
    track_id: str
    track_name: str
    artist_name: str
    duration_ms: int
    progress_ms: int
    is_playing: bool
    fetched_at: float
    album_art_url: str = ""


class SpotifyClient:
    """Thin wrapper around Spotipy with safe verification and token checks."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str = DEFAULT_REDIRECT_URI,
        cache_path: str = ".spotify_cache",
    ):
        self._auth = SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=SCOPES,
            cache_path=cache_path,
        )
        self._sp = spotipy.Spotify(auth_manager=self._auth, requests_timeout=6)

    def has_cached_token(self) -> bool:
        try:
            return self._auth.get_cached_token() is not None
        except Exception:
            return False

    def verify_connection(self) -> tuple[bool, str]:
        try:
            data = self._sp.current_user_playing_track()
            if data and data.get("item"):
                item = data["item"]
                artist = ", ".join(a["name"] for a in item["artists"])
                return True, f"Connected · Playing {item['name']} — {artist}"
            return True, "Connected · Ready for Spotify playback"
        except Exception as exc:
            return False, f"Spotify connection failed: {exc}"

    def get_playback(self) -> Optional[PlaybackState]:
        data = self._sp.current_user_playing_track()
        if not data or not data.get("item"):
            return None
        item = data["item"]
        images = (item.get("album") or {}).get("images") or []
        art_url = images[0].get("url", "") if images else ""
        return PlaybackState(
            track_id=item["id"],
            track_name=item["name"],
            artist_name=", ".join(a["name"] for a in item["artists"]),
            duration_ms=item["duration_ms"],
            progress_ms=data.get("progress_ms", 0),
            is_playing=data.get("is_playing", False),
            fetched_at=time.monotonic(),
            album_art_url=art_url,
        )

    @staticmethod
    def estimated_progress_ms(state: PlaybackState) -> int:
        if not state.is_playing:
            return state.progress_ms
        elapsed = (time.monotonic() - state.fetched_at) * 1000
        return min(state.progress_ms + int(elapsed), state.duration_ms)


class ConnectionVerifyWorker(QThread):
    """Runs Spotify OAuth verification off the GUI thread."""

    finished_check = Signal(bool, str)

    def __init__(self, creds: SpotifyCredentials, cache_path: str):
        super().__init__()
        self._creds = creds
        self._cache_path = cache_path

    def run(self):
        client = SpotifyClient(
            self._creds.client_id,
            self._creds.client_secret,
            redirect_uri=self._creds.redirect_uri,
            cache_path=self._cache_path,
        )
        ok, msg = client.verify_connection()
        self.finished_check.emit(ok, msg)


class PlaybackSyncWorker(QThread):
    """Polls Spotify playback and fetches lyrics off the GUI thread."""

    playback_updated = Signal(object)       # PlaybackState | None
    lyrics_updated = Signal(str, object)    # track_id, list[Line]
    album_art_updated = Signal(str, object) # track_id, QImage | None
    status_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(
        self,
        creds: SpotifyCredentials,
        cache_path: str,
        lyrics_service: LyricsService,
        poll_ms: int = 2000,
    ):
        super().__init__()
        self._creds = creds
        self._cache_path = cache_path
        self._lyrics = lyrics_service
        self._poll_ms = poll_ms
        self._running = True
        self._last_track_id: Optional[str] = None
        self._art_cache: Dict[str, QImage] = {}

    def stop(self):
        self._running = False
        self.requestInterruption()

    def _fetch_album_art(self, url: str) -> Optional[QImage]:
        if not url:
            return None
        if url in self._art_cache:
            return self._art_cache[url]
        try:
            resp = requests.get(url, timeout=6)
            resp.raise_for_status()
            img = QImage.fromData(resp.content)
            if not img.isNull():
                if len(self._art_cache) >= 24:
                    self._art_cache.pop(next(iter(self._art_cache)), None)
                self._art_cache[url] = img
                return img
        except requests.RequestException:
            pass
        return None

    def run(self):
        client = SpotifyClient(
            self._creds.client_id,
            self._creds.client_secret,
            redirect_uri=self._creds.redirect_uri,
            cache_path=self._cache_path,
        )
        while self._running and not self.isInterruptionRequested():
            try:
                state = client.get_playback()
                self.playback_updated.emit(state)
                if state is None:
                    self.status_changed.emit("Waiting for Spotify playback")
                else:
                    self.status_changed.emit(f"{state.track_name} — {state.artist_name}")
                    if state.track_id != self._last_track_id:
                        self._last_track_id = state.track_id
                        lines = self._lyrics.get_lines(
                            state.track_id,
                            state.track_name,
                            state.artist_name,
                            state.duration_ms // 1000,
                        )
                        self.lyrics_updated.emit(state.track_id, lines)
                        art_img = self._fetch_album_art(state.album_art_url)
                        self.album_art_updated.emit(state.track_id, art_img)
            except Exception as exc:
                self.error_occurred.emit(str(exc))

            # Sleep in small chunks so stop() responds promptly.
            remaining = self._poll_ms
            while remaining > 0 and self._running and not self.isInterruptionRequested():
                step = min(150, remaining)
                self.msleep(step)
                remaining -= step
