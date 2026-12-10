"""
Fetches synced lyrics from lrclib.net (free, no API key) and splits each
timed line into per-word timing estimates, with thread-safe LRU caching.
"""
from __future__ import annotations

import json
import re
import threading
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass
from typing import List, Optional, Tuple

import requests

LRCLIB_GET_URL = "https://lrclib.net/api/get"
LRCLIB_URL = "https://lrclib.net/api/search"
_MAX_LRC_RESPONSE_BYTES = 1_048_576  # 1 MiB cap against oversized payloads
_MAX_LRC_LINES = 2000
_MAX_TIMESTAMP_MS = 24 * 3600 * 1000

_TIMESTAMP_RE = re.compile(r"\[(\d{1,4}):(\d+(?:\.\d+)?)\]")
_OFFSET_RE = re.compile(r"^\[offset:\s*([+-]?\d+)\]$", re.IGNORECASE)

_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": "Starlo/1.0 (Windows Desktop Lyrics)"})


@dataclass
class Word:
    text: str
    start_ms: int
    end_ms: int


@dataclass
class Line:
    words: List[Word]
    start_ms: int
    end_ms: int

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class LyricsResult:
    lines: List[Line]
    is_synced: bool = True
    is_instrumental: bool = False


def _read_bounded_json(resp: requests.Response, max_bytes: int) -> object:
    content_length = resp.headers.get("Content-Length")
    if content_length:
        try:
            if int(content_length) > max_bytes:
                raise ValueError("Response exceeds maximum allowed size")
        except ValueError as exc:
            if "exceeds" in str(exc):
                raise

    chunks: List[bytes] = []
    total = 0
    for chunk in resp.iter_content(chunk_size=8192):
        if not chunk:
            continue
        total += len(chunk)
        if total > max_bytes:
            raise ValueError("Response exceeds maximum allowed size")
        chunks.append(chunk)
    return json.loads(b"".join(chunks).decode("utf-8"))


def _extract_entry_fields(entry: dict) -> tuple[Optional[str], Optional[str], bool]:
    raw_synced = entry.get("syncedLyrics")
    raw_plain = entry.get("plainLyrics")
    synced = raw_synced if isinstance(raw_synced, str) and raw_synced.strip() else None
    plain = raw_plain if isinstance(raw_plain, str) and raw_plain.strip() else None
    is_instrumental = bool(entry.get("instrumental", False))
    return synced, plain, is_instrumental


def _try_exact_get(
    track_name: str,
    artist_name: str,
    duration_sec: Optional[int],
    album_name: str,
) -> Optional[tuple[Optional[str], Optional[str], bool]]:
    params: dict[str, object] = {"track_name": track_name, "artist_name": artist_name}
    if album_name:
        params["album_name"] = album_name
    if duration_sec and duration_sec > 0:
        params["duration"] = duration_sec

    try:
        resp = _SESSION.get(LRCLIB_GET_URL, params=params, timeout=6, stream=True)
        try:
            if getattr(resp, "status_code", 200) == 404:
                return None
            resp.raise_for_status()
            payload = _read_bounded_json(resp, _MAX_LRC_RESPONSE_BYTES)
        finally:
            resp.close()
    except (requests.RequestException, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None

    if not isinstance(payload, dict):
        return None
    synced, plain, is_instrumental = _extract_entry_fields(payload)
    if synced or is_instrumental:
        return synced, plain, is_instrumental
    return None


def fetch_lyrics_bundle(
    track_name: str,
    artist_name: str,
    duration_sec: Optional[int] = None,
    album_name: str = "",
) -> tuple[Optional[str], Optional[str], bool]:
    """Fetch `(synced_lyrics, plain_lyrics, is_instrumental)` from lrclib.net."""
    if album_name and duration_sec:
        exact = _try_exact_get(track_name, artist_name, duration_sec, album_name)
        if exact is not None:
            return exact

    params: dict[str, object] = {"track_name": track_name, "artist_name": artist_name}
    if album_name:
        params["album_name"] = album_name
    if duration_sec and duration_sec > 0:
        params["duration"] = duration_sec

    resp = _SESSION.get(LRCLIB_URL, params=params, timeout=8, stream=True)
    try:
        resp.raise_for_status()
        results = _read_bounded_json(resp, _MAX_LRC_RESPONSE_BYTES)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None, None, False
    finally:
        resp.close()

    if not isinstance(results, list) or not results:
        return None, None, False
    dict_results = [r for r in results if isinstance(r, dict)]
    if not dict_results:
        return None, None, False

    def _rank_key(entry: dict) -> tuple[int, int, int]:
        synced_text = entry.get("syncedLyrics")
        has_synced = isinstance(synced_text, str) and bool(synced_text.strip())
        if duration_sec:
            dur_diff = abs(int(entry.get("duration") or 0) - duration_sec)
            dur_miss = 0 if dur_diff <= 6 else 1
        else:
            dur_diff = 0
            dur_miss = 0
        # Prefer matching duration first, then synced over unsynced, then closest duration.
        return (dur_miss, 0 if has_synced else 1, dur_diff)

    best = min(dict_results, key=_rank_key)
    return _extract_entry_fields(best)


def fetch_lrc(
    track_name: str, artist_name: str, duration_sec: Optional[int] = None
) -> Optional[str]:
    return fetch_lyrics_bundle(track_name, artist_name, duration_sec)[0]


def _build_word_timings(
    words_text: List[str],
    start_ms: int,
    end_ms: int,
    cap_word_span: bool = True,
) -> List[Word]:
    raw_span = max(end_ms - start_ms, 200)
    if cap_word_span:
        natural_cap = max(1800, len(words_text) * 480)
        word_span = min(raw_span, natural_cap)
    else:
        word_span = raw_span
    word_end_limit = start_ms + word_span

    total_chars = sum(len(w) for w in words_text) or 1
    cursor = start_ms
    words: List[Word] = []
    for idx, word_str in enumerate(words_text):
        if idx == len(words_text) - 1:
            word_end = max(cursor + 1, word_end_limit)
        else:
            remaining_words = len(words_text) - idx
            remaining_span = max(remaining_words, word_end_limit - cursor)
            share = len(word_str) / total_chars
            dur = max(1, min(remaining_span - (remaining_words - 1), int(round(word_span * share))))
            word_end = cursor + dur
        words.append(Word(text=word_str, start_ms=cursor, end_ms=word_end))
        cursor = word_end
    return words


def parse_lrc(lrc_text: str) -> List[Line]:
    offset_ms = 0
    raw_entries: List[Tuple[int, str]] = []
    for raw_line in lrc_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue

        offset_match = _OFFSET_RE.match(stripped)
        if offset_match:
            try:
                offset_ms = max(-30_000, min(30_000, int(offset_match.group(1))))
            except ValueError:
                pass
            continue

        pos = 0
        timestamps: List[int] = []
        while pos < len(stripped):
            match = _TIMESTAMP_RE.match(stripped, pos)
            if not match:
                break
            minutes_str, seconds_str = match.groups()
            try:
                start_ms = int((int(minutes_str) * 60 + float(seconds_str)) * 1000)
            except (ValueError, OverflowError):
                start_ms = -1
            if 0 <= start_ms <= _MAX_TIMESTAMP_MS:
                timestamps.append(start_ms)
            pos = match.end()

        if not timestamps:
            continue
        text = stripped[pos:].strip()
        if not text:
            continue
        for ts in timestamps:
            raw_entries.append((ts, text))
            if len(raw_entries) >= _MAX_LRC_LINES:
                break
        if len(raw_entries) >= _MAX_LRC_LINES:
            break

    raw_lines = [
        (max(0, ts + offset_ms), text) for ts, text in raw_entries
    ]
    raw_lines.sort(key=lambda t: t[0])

    lines: List[Line] = []
    for i, (start_ms, text) in enumerate(raw_lines):
        end_ms = raw_lines[i + 1][0] if i + 1 < len(raw_lines) else start_ms + 4000
        if end_ms <= start_ms:
            end_ms = start_ms + 200
        words_text = text.split()
        if not words_text:
            continue

        words = _build_word_timings(words_text, start_ms, end_ms, cap_word_span=True)
        lines.append(Line(words=words, start_ms=start_ms, end_ms=end_ms))
    return lines


def parse_plain_lyrics(plain_text: str, duration_sec: Optional[int] = None) -> List[Line]:
    """Distribute unsynced plain-text lyric lines evenly across the track duration."""
    non_empty = [ln.strip() for ln in plain_text.splitlines() if ln.strip()][:_MAX_LRC_LINES]
    if not non_empty:
        return []

    total_ms = max((duration_sec or 0) * 1000, len(non_empty) * 4000)
    window_start = 500
    window_end = total_ms - 500
    window_span = max(window_end - window_start, len(non_empty) * 200)
    count = len(non_empty)

    lines: List[Line] = []
    for idx, text in enumerate(non_empty):
        start_ms = window_start + int(round(idx * window_span / count))
        end_ms = window_start + int(round((idx + 1) * window_span / count))
        if end_ms <= start_ms:
            end_ms = start_ms + 200
        words_text = text.split()
        if not words_text:
            continue
        words = _build_word_timings(words_text, start_ms, end_ms, cap_word_span=False)
        lines.append(Line(words=words, start_ms=start_ms, end_ms=end_ms))
    return lines


def current_line(lines: List[Line], progress_ms: int) -> Optional[Line]:
    """Return the active lyric line at `progress_ms` using O(log N) binary search."""
    if not lines:
        return None
    idx = bisect_right(lines, progress_ms, key=lambda line: line.start_ms) - 1
    if idx < 0:
        return None
    candidate = lines[idx]
    if candidate.start_ms <= progress_ms < candidate.end_ms:
        return candidate
    return None


class LyricsService:
    """Thread-safe LRU cached lyric fetcher."""

    def __init__(self, max_cached: int = 32):
        self._cache: OrderedDict[Tuple[str, str], LyricsResult] = OrderedDict()
        self._max_cached = max(1, max_cached)
        self._lock = threading.Lock()

    def get_lyrics(
        self,
        track_id: str,
        track_name: str,
        artist_name: str,
        duration_sec: Optional[int] = None,
        album_name: str = "",
    ) -> LyricsResult:
        key = (track_id or track_name.lower(), artist_name.lower())
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]

        try:
            synced, plain, is_instrumental = fetch_lyrics_bundle(
                track_name, artist_name, duration_sec, album_name=album_name
            )
        except requests.RequestException:
            return LyricsResult(lines=[], is_synced=True, is_instrumental=False)

        result = self._build_result(synced, plain, is_instrumental, duration_sec)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            else:
                if len(self._cache) >= self._max_cached:
                    self._cache.popitem(last=False)
                self._cache[key] = result
            return result

    @staticmethod
    def _build_result(
        synced: Optional[str],
        plain: Optional[str],
        is_instrumental: bool,
        duration_sec: Optional[int],
    ) -> LyricsResult:
        if synced:
            synced_lines = parse_lrc(synced)
            if synced_lines:
                return LyricsResult(
                    lines=synced_lines,
                    is_synced=True,
                    is_instrumental=is_instrumental,
                )
        if plain and not is_instrumental:
            plain_lines = parse_plain_lyrics(plain, duration_sec)
            if plain_lines:
                return LyricsResult(
                    lines=plain_lines,
                    is_synced=False,
                    is_instrumental=False,
                )
        return LyricsResult(
            lines=[],
            is_synced=not is_instrumental,
            is_instrumental=is_instrumental,
        )

    def get_lines(
        self,
        track_id: str,
        track_name: str,
        artist_name: str,
        duration_sec: Optional[int] = None,
    ) -> List[Line]:
        return self.get_lyrics(track_id, track_name, artist_name, duration_sec).lines
