"""
Spotify playback client and non-blocking Qt background workers.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlparse

import requests
import spotipy
from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth

from constellation.config.models import DEFAULT_REDIRECT_URI, SpotifyCredentials
from constellation.services.lyrics_service import LyricsService

SCOPES = "user-read-currently-playing user-read-playback-state user-modify-playback-state"
PlaybackAction = Literal["previous", "next", "pause", "resume", "seek", "volume"]
_MAX_ART_BYTES = 5 * 1024 * 1024  # 5 MiB cap for album art downloads
_TRUSTED_ART_SUFFIXES = (".scdn.co", ".spotifycdn.com")
_TRUSTED_ART_EXACT = frozenset({"scdn.co", "spotifycdn.com"})

_ART_SESSION = requests.Session()
_ART_SESSION.headers.update({"User-Agent": "Starlo/1.0 (Windows Desktop Lyrics)"})

_SENSITIVE_PARAM_RE = re.compile(
    r"(?i)(client_secret|refresh_token|access_token|code|authorization|bearer)\s*[=:]\s*([^\s&\"']+)"
)
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*")


def validate_album_art_url(url: str) -> bool:
    """Allow only HTTPS album artwork URLs from trusted Spotify CDN domains."""
    candidate = (url or "").strip()
    if not candidate:
        return False
    parsed = urlparse(candidate)
    if parsed.scheme.lower() != "https":
        return False
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    return host in _TRUSTED_ART_EXACT or host.endswith(_TRUSTED_ART_SUFFIXES)


def sanitize_spotify_error(exc: Exception, secret: str = "") -> str:
    """Convert raw Spotipy/network exceptions into safe, actionable user messages."""
    raw = str(exc or "")
    lower = raw.lower()

    if "invalid_client" in lower or "401" in lower or "invalid_grant" in lower:
        return (
            "Spotify rejected your credentials or sign-in expired. "
            "Check your Client ID/Secret or click Reset Sign-In."
        )
    if "redirect_uri" in lower or "invalid redirect" in lower:
        return (
            "Redirect URI mismatch. Ensure your Spotify Developer Dashboard "
            f"matches {DEFAULT_REDIRECT_URI}."
        )
    if "429" in lower or "rate limit" in lower or "too many requests" in lower:
        return "Spotify rate limit reached. Playback sync will resume automatically."
    if isinstance(exc, (requests.Timeout, requests.ConnectionError)) or any(
        k in lower for k in ("timed out", "timeout", "connectionerror", "name resolution", "dns")
    ):
        return "Network issue reaching Spotify. Check your internet connection and retry."
    if "403" in lower or "forbidden" in lower:
        return "Spotify denied access (403). Verify your app settings in the Spotify Developer Dashboard."

    cleaned = raw
    if secret:
        cleaned = cleaned.replace(secret, "[redacted]")
    cleaned = _SENSITIVE_PARAM_RE.sub(r"\1=[redacted]", cleaned)
    cleaned = _JWT_RE.sub("[redacted-token]", cleaned)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return "Unexpected Spotify service error. Please try again."
    return cleaned[:140] + ("…" if len(cleaned) > 140 else "")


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
    album_name: str = ""
    volume_percent: Optional[int] = None
    supports_volume: bool = False
    device_type: str = ""


class SpotifyClient:
    """Thin wrapper around Spotipy with safe verification and local token checks."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str = DEFAULT_REDIRECT_URI,
        cache_path: str = ".spotify_cache",
    ):
        self._secret = client_secret
        self._cache_handler = CacheFileHandler(cache_path=cache_path)
        self._auth = SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=SCOPES,
            cache_handler=self._cache_handler,
        )
        self._sp = spotipy.Spotify(auth_manager=self._auth, requests_timeout=6)

    @staticmethod
    def has_cached_token_file(cache_path: str) -> bool:
        """Check locally whether a token cache file exists without triggering HTTP refresh."""
        path = Path(cache_path)
        if not path.is_file():
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return False
        return isinstance(data, dict) and bool(data.get("access_token") or data.get("refresh_token"))

    def has_cached_token(self) -> bool:
        try:
            token_info = self._cache_handler.get_cached_token()
            return self._auth.validate_token(token_info) is not None
        except Exception:
            return False

    def verify_connection(self) -> tuple[bool, str]:
        try:
            state = self.get_playback()
            if state is not None:
                return True, f"Connected · Playing {state.track_name} — {state.artist_name}"
            return True, "Connected · Ready for Spotify playback"
        except Exception as exc:
            return False, sanitize_spotify_error(exc, self._secret)

    def get_playback(self) -> Optional[PlaybackState]:
        t_before = time.monotonic()
        if hasattr(self._sp, "current_playback"):
            data = self._sp.current_playback()
        else:
            data = self._sp.current_user_playing_track()
        t_after = time.monotonic()
        # Midpoint approximates when Spotify sampled `progress_ms`, avoiding full-RTT lag.
        sampled_at = t_before + 0.5 * max(0.0, t_after - t_before)
        if not isinstance(data, dict):
            return None
        item = data.get("item")
        if not isinstance(item, dict):
            return None

        track_name = str(item.get("name") or "Unknown Track")
        raw_artists = item.get("artists")
        if isinstance(raw_artists, list) and raw_artists:
            artist_name = ", ".join(
                str(a.get("name") or "") for a in raw_artists if isinstance(a, dict) and a.get("name")
            ) or "Unknown Artist"
        elif isinstance(item.get("show"), dict) and item["show"].get("name"):
            artist_name = str(item["show"]["name"])
        else:
            artist_name = "Unknown Artist"

        track_id = str(item.get("id") or f"local:{track_name}")
        duration_ms = max(0, int(item.get("duration_ms") or 0))
        progress_ms = max(0, int(data.get("progress_ms") or 0))

        album = item.get("album") or {}
        album_name = str(album.get("name") or "") if isinstance(album, dict) else ""
        images = album.get("images") or [] if isinstance(album, dict) else []
        valid_images = [
            img
            for img in images
            if isinstance(img, dict) and validate_album_art_url(str(img.get("url") or ""))
        ]
        art_url = ""
        if valid_images:
            best_img = max(
                valid_images,
                key=lambda img: int(img.get("width") or 0) * int(img.get("height") or 0),
            )
            art_url = str(best_img.get("url") or "")

        device = data.get("device") if isinstance(data.get("device"), dict) else {}
        raw_vol = device.get("volume_percent")
        volume_percent = (
            max(0, min(100, int(raw_vol)))
            if isinstance(raw_vol, (int, float)) and not isinstance(raw_vol, bool)
            else None
        )
        supports_volume = bool(device.get("supports_volume", volume_percent is not None))
        device_type = str(device.get("type") or "")

        return PlaybackState(
            track_id=track_id,
            track_name=track_name,
            artist_name=artist_name,
            duration_ms=duration_ms,
            progress_ms=progress_ms,
            is_playing=bool(data.get("is_playing", False)),
            fetched_at=sampled_at,
            album_art_url=art_url,
            album_name=album_name,
            volume_percent=volume_percent,
            supports_volume=supports_volume,
            device_type=device_type,
        )

    def previous_track(self) -> None:
        self._sp.previous_track()

    def next_track(self) -> None:
        self._sp.next_track()

    def pause_playback(self) -> None:
        self._sp.pause_playback()

    def resume_playback(self) -> None:
        self._sp.start_playback()

    def seek_to_position(self, position_ms: int) -> None:
        self._sp.seek_track(max(0, int(position_ms)))

    def set_volume(self, volume_percent: int) -> None:
        self._sp.volume(max(0, min(100, int(volume_percent))))

    @staticmethod
    def estimated_progress_ms(state: PlaybackState) -> int:
        if not state.is_playing:
            return state.progress_ms
        elapsed = (time.monotonic() - state.fetched_at) * 1000
        if state.duration_ms > 0:
            return min(state.progress_ms + int(elapsed), state.duration_ms)
        return state.progress_ms + int(elapsed)


class ConnectionVerifyWorker(QThread):
    """Runs Spotify OAuth verification off the GUI thread."""

    finished_check = Signal(bool, str)

    def __init__(
        self,
        creds: SpotifyCredentials,
        cache_path: str,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self._creds = creds
        self._cache_path = cache_path

    def run(self):
        try:
            client = SpotifyClient(
                self._creds.client_id,
                self._creds.client_secret,
                redirect_uri=self._creds.redirect_uri,
                cache_path=self._cache_path,
            )
            ok, msg = client.verify_connection()
        except Exception as exc:
            ok = False
            msg = sanitize_spotify_error(exc, self._creds.client_secret)
        self.finished_check.emit(ok, msg)


class PlaybackCommandWorker(QThread):
    """Runs a Spotify playback-control request off the GUI thread."""

    command_finished = Signal(str, bool, str)  # action, succeeded, safe error message

    def __init__(
        self,
        creds: SpotifyCredentials,
        cache_path: str,
        action: PlaybackAction,
        value: Optional[int] = None,
    ):
        super().__init__()
        self._creds = creds
        self._cache_path = cache_path
        self._action = action
        self._value = value

    def run(self) -> None:
        try:
            client = SpotifyClient(
                self._creds.client_id,
                self._creds.client_secret,
                redirect_uri=self._creds.redirect_uri,
                cache_path=self._cache_path,
            )
            if self._action == "previous":
                client.previous_track()
            elif self._action == "next":
                client.next_track()
            elif self._action == "pause":
                client.pause_playback()
            elif self._action == "resume":
                client.resume_playback()
            elif self._action == "seek":
                client.seek_to_position(int(self._value or 0))
            elif self._action == "volume":
                client.set_volume(int(self._value or 0))
            else:
                raise ValueError(f"Unsupported Spotify playback action: {self._action}")
        except Exception as exc:
            message = sanitize_spotify_error(exc, self._creds.client_secret)
            if (
                getattr(exc, "http_status", None) == 403
                or "403" in str(exc).lower()
                or "forbidden" in str(exc).lower()
            ):
                message = (
                    "Spotify denied playback control (403). Click Reset Sign-In to grant "
                    "playback permission, then verify your Spotify app settings."
                )
            self.command_finished.emit(
                self._action,
                False,
                message,
            )
        else:
            self.command_finished.emit(self._action, True, "")


class PlaybackSyncWorker(QThread):
    """Polls Spotify playback and fetches lyrics off the GUI thread."""

    playback_updated = Signal(object)       # PlaybackState | None
    lyrics_updated = Signal(str, object)    # track_id, list[Line]
    lyrics_meta_updated = Signal(str, bool, bool)  # track_id, is_synced, is_instrumental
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
        self._wake_event = threading.Event()
        self._last_track_id: Optional[str] = None
        self._last_status_suffix: str = ""
        self._art_cache: OrderedDict[str, QImage] = OrderedDict()

    @staticmethod
    def _lyrics_status_suffix(
        is_synced: bool, is_instrumental: bool, has_lines: bool
    ) -> str:
        if is_instrumental:
            return " · Instrumental"
        if not is_synced and has_lines:
            return " (Plain Lyrics)"
        return ""

    def request_immediate_poll(self) -> None:
        """Wake the worker early so track/playback changes appear promptly."""
        self._wake_event.set()

    def stop(self):
        self._running = False
        self.requestInterruption()
        self._wake_event.set()

    def _fetch_album_art(self, url: str) -> Optional[QImage]:
        if not validate_album_art_url(url):
            return None
        if url in self._art_cache:
            self._art_cache.move_to_end(url)
            return self._art_cache[url]

        try:
            resp = _ART_SESSION.get(url, timeout=6, stream=True)
            try:
                resp.raise_for_status()
                content_type = (resp.headers.get("Content-Type") or "").lower()
                if content_type and not content_type.startswith("image/"):
                    return None
                content_length = resp.headers.get("Content-Length")
                if content_length:
                    try:
                        if int(content_length) > _MAX_ART_BYTES:
                            return None
                    except ValueError:
                        pass

                chunks = []
                total = 0
                for chunk in resp.iter_content(chunk_size=16384):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > _MAX_ART_BYTES:
                        return None
                    chunks.append(chunk)
            finally:
                resp.close()

            img = QImage.fromData(b"".join(chunks))
            if not img.isNull():
                if len(self._art_cache) >= 24:
                    self._art_cache.popitem(last=False)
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
                    self._last_status_suffix = ""
                    self.status_changed.emit("Waiting for Spotify playback")
                else:
                    if state.track_id != self._last_track_id:
                        self._last_track_id = state.track_id
                        res = self._lyrics.get_lyrics(
                            state.track_id,
                            state.track_name,
                            state.artist_name,
                            state.duration_ms // 1000,
                            album_name=state.album_name,
                        )
                        self._last_status_suffix = self._lyrics_status_suffix(
                            res.is_synced, res.is_instrumental, bool(res.lines)
                        )
                        self.status_changed.emit(
                            f"{state.track_name} — {state.artist_name}{self._last_status_suffix}"
                        )
                        self.lyrics_updated.emit(state.track_id, res.lines)
                        self.lyrics_meta_updated.emit(
                            state.track_id, res.is_synced, res.is_instrumental
                        )
                        art_img = self._fetch_album_art(state.album_art_url)
                        self.album_art_updated.emit(state.track_id, art_img)
                    else:
                        self.status_changed.emit(
                            f"{state.track_name} — {state.artist_name}{self._last_status_suffix}"
                        )
            except Exception as exc:
                self.error_occurred.emit(
                    sanitize_spotify_error(exc, self._creds.client_secret)
                )

            # Wait until next poll interval or early wake (stop / media action).
            self._wake_event.wait(timeout=max(0.05, self._poll_ms / 1000.0))
            self._wake_event.clear()
