"""
Zero-config Windows System Media Transport Controls (SMTC) integration.

Reads currently playing track metadata, playback timeline, and embedded album
artwork directly from the active Windows media session (Spotify Desktop, Edge,
Chrome, Apple Music, etc.) without requiring OAuth credentials, and exposes a
worker interface compatible with ``PlaybackSyncWorker``.
"""
from __future__ import annotations

import asyncio
import datetime
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from constellation.services.lyrics_service import LyricsService
from constellation.services.spotify_service import PlaybackAction, PlaybackState

try:
    if sys.platform == "win32":
        import winrt.windows.media.control as _wmc
        import winrt.windows.storage.streams as _wss
    else:  # pragma: no cover - non-Windows runtime
        _wmc = None
        _wss = None
except Exception:  # pragma: no cover - optional dependency fallback
    _wmc = None
    _wss = None


_MAX_THUMB_BYTES = 4 * 1024 * 1024
_PLAYING_STATUS_INT = 4


def is_smtc_supported() -> bool:
    """Return True when Windows SMTC bindings are available on this host."""
    return sys.platform == "win32" and _wmc is not None


def _timedelta_to_ms(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, datetime.timedelta):
        return max(0, int(round(value.total_seconds() * 1000.0)))
    duration_attr = getattr(value, "duration", None)
    if duration_attr is not None:
        # Windows Foundation TimeSpan is in 100-nanosecond ticks.
        return max(0, int(round(float(duration_attr) / 10_000.0)))
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _is_session_playing(session: Any) -> bool:
    try:
        pb = session.get_playback_info()
        status = getattr(pb, "playback_status", None)
        return int(status) == _PLAYING_STATUS_INT
    except Exception:
        return False


def choose_preferred_smtc_session(
    sessions: Sequence[Any], current_session: Optional[Any] = None
) -> Optional[Any]:
    """Select the best SMTC session, preferring Spotify and actively playing sessions."""
    candidates = [s for s in sessions if s is not None]
    if not candidates and current_session is not None:
        return current_session
    if not candidates:
        return None

    def _score(sess: Any) -> Tuple[int, int, int]:
        app_id = str(getattr(sess, "source_app_user_model_id", "") or "").lower()
        is_spotify = 1 if "spotify" in app_id else 0
        playing = 1 if _is_session_playing(sess) else 0
        is_curr = 1 if (current_session is not None and sess is current_session) else 0
        return (is_spotify, playing, is_curr)

    return max(candidates, key=_score)


@dataclass
class SmtcSnapshot:
    state: PlaybackState
    source_app: str = ""
    thumbnail_bytes: Optional[bytes] = None


async def _read_thumbnail_bytes(thumbnail_ref: Any) -> Optional[bytes]:
    if thumbnail_ref is None or _wss is None:
        return None
    try:
        stream = await thumbnail_ref.open_read_async()
        size = int(getattr(stream, "size", 0) or 0)
        if size <= 0 or size > _MAX_THUMB_BYTES:
            return None
        buf = _wss.Buffer(size)
        options = getattr(_wss.InputStreamOptions, "READ_AHEAD", 2)
        filled = await stream.read_async(buf, size, options)
        length = int(getattr(filled, "length", 0) or 0)
        if length <= 0:
            return None
        try:
            reader = _wss.DataReader.from_buffer(filled)
            raw = bytearray(length)
            reader.read_bytes(raw)
            return bytes(raw)
        except Exception:
            return bytes(filled)
    except Exception:
        return None


def _friendly_app_label(app_id: str) -> str:
    clean = (app_id or "").strip()
    if not clean:
        return "System Media"
    lower = clean.lower()
    if "spotify" in lower:
        return "Spotify Desktop"
    if "apple" in lower and "music" in lower:
        return "Apple Music"
    if "msedge" in lower:
        return "Microsoft Edge"
    if "chrome" in lower:
        return "Google Chrome"
    if "firefox" in lower:
        return "Firefox"
    stem = clean.split("!")[0].rsplit(".", 1)[0]
    return stem[:28] or "System Media"


class SmtcSessionReader:
    """Async adapter querying Windows GlobalSystemMediaTransportControls."""

    @staticmethod
    def build_snapshot_from_session_parts(
        *,
        app_id: str,
        title: str,
        artist: str,
        is_playing: bool,
        start_ms: int,
        end_ms: int,
        position_ms: int,
        last_updated_utc: Optional[datetime.datetime] = None,
        thumbnail_bytes: Optional[bytes] = None,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Optional[SmtcSnapshot]:
        clean_title = (title or "").strip()
        if not clean_title:
            return None
        clean_artist = (artist or "").strip() or _friendly_app_label(app_id)
        duration_ms = max(0, int(end_ms) - int(start_ms))
        raw_pos = max(0, int(position_ms) - int(start_ms))
        if is_playing and last_updated_utc is not None:
            ref_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
            updated = last_updated_utc
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=datetime.timezone.utc)
            elapsed_ms = max(0.0, (ref_now - updated).total_seconds() * 1000.0)
            # Clamp extrapolation slightly so stale Windows timestamps don't overshoot.
            raw_pos = int(round(raw_pos + min(elapsed_ms, 5000.0)))
        if duration_ms > 0:
            raw_pos = min(duration_ms, raw_pos)

        track_id = f"smtc:{app_id.lower()}:{clean_title}:{clean_artist}:{duration_ms}"
        state = PlaybackState(
            track_id=track_id,
            track_name=clean_title,
            artist_name=clean_artist,
            duration_ms=duration_ms,
            progress_ms=raw_pos,
            is_playing=bool(is_playing),
            album_art_url=None,
            fetched_at=time.monotonic(),
            volume_percent=None,
            supports_volume=False,
            device_type=_friendly_app_label(app_id),
        )
        return SmtcSnapshot(
            state=state,
            source_app=_friendly_app_label(app_id),
            thumbnail_bytes=thumbnail_bytes,
        )

    @classmethod
    async def read_active_snapshot(cls) -> Optional[SmtcSnapshot]:
        if not is_smtc_supported():
            return None
        mgr = await _wmc.GlobalSystemMediaTransportControlsSessionManager.request_async()
        sessions = list(mgr.get_sessions())
        current = mgr.get_current_session()
        session = choose_preferred_smtc_session(sessions, current)
        if session is None:
            return None

        pb = session.get_playback_info()
        is_playing = int(getattr(pb, "playback_status", 0)) == _PLAYING_STATUS_INT
        tl = session.get_timeline_properties()
        media = await session.try_get_media_properties_async()
        if media is None:
            return None

        app_id = str(getattr(session, "source_app_user_model_id", "") or "")
        title = str(getattr(media, "title", "") or "")
        artist = str(getattr(media, "artist", "") or "")
        if not artist:
            artist = str(getattr(media, "album_artist", "") or "")

        start_ms = _timedelta_to_ms(getattr(tl, "start_time", None))
        end_ms = _timedelta_to_ms(getattr(tl, "end_time", None))
        pos_ms = _timedelta_to_ms(getattr(tl, "position", None))
        last_updated = getattr(tl, "last_updated_time", None)

        thumb_bytes = await _read_thumbnail_bytes(getattr(media, "thumbnail", None))
        return cls.build_snapshot_from_session_parts(
            app_id=app_id,
            title=title,
            artist=artist,
            is_playing=is_playing,
            start_ms=start_ms,
            end_ms=end_ms,
            position_ms=pos_ms,
            last_updated_utc=last_updated,
            thumbnail_bytes=thumb_bytes,
        )

    @classmethod
    async def send_command(
        cls, action: PlaybackAction, value: Optional[int] = None
    ) -> Tuple[bool, str]:
        if not is_smtc_supported():
            return False, "Windows System Media controls are unavailable on this platform."
        try:
            mgr = await _wmc.GlobalSystemMediaTransportControlsSessionManager.request_async()
            sessions = list(mgr.get_sessions())
            session = choose_preferred_smtc_session(sessions, mgr.get_current_session())
            if session is None:
                return False, "No active Windows media session found."

            if action == "previous":
                ok = await session.try_skip_previous_async()
            elif action == "next":
                ok = await session.try_skip_next_async()
            elif action == "pause":
                ok = await session.try_pause_async()
            elif action == "resume":
                ok = await session.try_play_async()
            elif action == "seek":
                target_ms = max(0, int(value or 0))
                # WinRT TimeSpan ticks are 100-ns units (1 ms = 10,000 ticks).
                ok = await session.try_change_playback_position_async(target_ms * 10_000)
            elif action == "volume":
                return False, "Volume adjustment requires Spotify Web API playback mode."
            else:
                return False, f"Unsupported playback action: {action}"

            return (
                (True, "Playback updated.")
                if ok
                else (False, "The active media player rejected that control request.")
            )
        except Exception as exc:
            return False, f"System media control error: {exc}"


class SmtcSyncWorker(QThread):
    """Background poller reading Windows SMTC + resolving synced lyrics."""

    playback_updated = Signal(object)
    lyrics_updated = Signal(str, object)
    lyrics_meta_updated = Signal(str, bool, bool)
    album_art_updated = Signal(str, object)
    status_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(
        self,
        lyrics_service: LyricsService,
        poll_ms: int = 1000,
    ):
        super().__init__()
        self._lyrics = lyrics_service
        self._poll_ms = max(400, int(poll_ms))
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._last_track_id: Optional[str] = None
        self._last_art_track_id: Optional[str] = None
        self._last_thumb_sig: Optional[Tuple[str, int]] = None

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()

    def request_immediate_poll(self) -> None:
        self._wake_event.set()

    def run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            while not self._stop_event.is_set():
                try:
                    snapshot = loop.run_until_complete(SmtcSessionReader.read_active_snapshot())
                    self._process_snapshot(snapshot)
                except Exception as exc:
                    self.playback_updated.emit(None)
                    self.error_occurred.emit(str(exc) or "Unable to read Windows Media Session.")

                wait_ms = self._poll_ms
                self._wake_event.wait(timeout=wait_ms / 1000.0)
                self._wake_event.clear()
        finally:
            try:
                loop.close()
            except Exception:
                pass

    def _process_snapshot(self, snapshot: Optional[SmtcSnapshot]) -> None:
        if snapshot is None:
            if self._last_track_id is not None:
                self._last_track_id = None
                self._last_art_track_id = None
                self._last_thumb_sig = None
                self.lyrics_updated.emit("", [])
                self.lyrics_meta_updated.emit("", True, False)
                self.album_art_updated.emit("", None)
            self.playback_updated.emit(None)
            self.status_changed.emit("Waiting for media playback (Spotify, Apple Music, Browser)")
            return

        state = snapshot.state
        self.playback_updated.emit(state)

        thumb_bytes = snapshot.thumbnail_bytes
        if thumb_bytes:
            sig = (state.track_id, len(thumb_bytes))
            if sig != self._last_thumb_sig:
                self._last_thumb_sig = sig
                self._last_art_track_id = state.track_id
                image = QImage.fromData(thumb_bytes)
                self.album_art_updated.emit(
                    state.track_id, image if not image.isNull() else None
                )
        elif state.track_id != self._last_art_track_id:
            self._last_art_track_id = state.track_id
            self._last_thumb_sig = None
            self.album_art_updated.emit(state.track_id, None)

        if state.track_id != self._last_track_id:
            self._last_track_id = state.track_id
            duration_sec = (state.duration_ms // 1000) if state.duration_ms > 0 else None
            result = self._lyrics.get_lyrics(
                state.track_id,
                state.track_name,
                state.artist_name,
                duration_sec=duration_sec,
            )
            lines = result.lines if not result.is_instrumental else []
            self.lyrics_updated.emit(state.track_id, lines)
            self.lyrics_meta_updated.emit(
                state.track_id, result.is_synced, result.is_instrumental
            )

            suffix = ""
            if result.is_instrumental:
                suffix = " · Instrumental"
            elif lines and not result.is_synced:
                suffix = " (Plain Lyrics)"
            src = f" · {snapshot.source_app}" if snapshot.source_app else ""
            self.status_changed.emit(f"{state.track_name} — {state.artist_name}{suffix}{src}")


class SmtcCommandWorker(QThread):
    """Runs a Windows SMTC playback transport command asynchronously."""

    command_finished = Signal(str, bool, str)

    def __init__(
        self,
        action: PlaybackAction,
        value: Optional[int] = None,
    ):
        super().__init__()
        self._action = action
        self._value = value

    def run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            ok, message = loop.run_until_complete(
                SmtcSessionReader.send_command(self._action, value=self._value)
            )
        except Exception as exc:
            ok, message = False, str(exc)
        finally:
            try:
                loop.close()
            except Exception:
                pass
        self.command_finished.emit(self._action, ok, message)
