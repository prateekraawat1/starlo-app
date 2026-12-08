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

LRCLIB_URL = "https://lrclib.net/api/search"
_MAX_LRC_RESPONSE_BYTES = 1_048_576  # 1 MiB cap against oversized payloads
_MAX_LRC_LINES = 2000
_MAX_TIMESTAMP_MS = 24 * 3600 * 1000

_TIMESTAMP_RE = re.compile(r"\[(\d{1,4}):(\d+(?:\.\d+)?)\]")

_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": "Verse/1.0 (Windows Desktop Lyrics)"})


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


def fetch_lrc(
    track_name: str, artist_name: str, duration_sec: Optional[int] = None
) -> Optional[str]:
    params: dict[str, object] = {"track_name": track_name, "artist_name": artist_name}
    if duration_sec and duration_sec > 0:
        params["duration"] = duration_sec

    resp = _SESSION.get(LRCLIB_URL, params=params, timeout=8, stream=True)
    try:
        resp.raise_for_status()
        results = _read_bounded_json(resp, _MAX_LRC_RESPONSE_BYTES)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    finally:
        resp.close()

    if not isinstance(results, list) or not results:
        return None
    dict_results = [r for r in results if isinstance(r, dict)]
    if not dict_results:
        return None

    best = dict_results[0]
    if duration_sec:
        best = min(
            dict_results,
            key=lambda r: abs(int(r.get("duration") or 0) - duration_sec),
        )
    synced = best.get("syncedLyrics")
    return synced if isinstance(synced, str) else None


def parse_lrc(lrc_text: str) -> List[Line]:
    raw_lines: List[Tuple[int, str]] = []
    for raw_line in lrc_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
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
            raw_lines.append((ts, text))
            if len(raw_lines) >= _MAX_LRC_LINES:
                break
        if len(raw_lines) >= _MAX_LRC_LINES:
            break

    raw_lines.sort(key=lambda t: t[0])

    lines: List[Line] = []
    for i, (start_ms, text) in enumerate(raw_lines):
        end_ms = raw_lines[i + 1][0] if i + 1 < len(raw_lines) else start_ms + 4000
        if end_ms <= start_ms:
            end_ms = start_ms + 200
        words_text = text.split()
        if not words_text:
            continue

        span = max(end_ms - start_ms, 200)
        total_chars = sum(len(w) for w in words_text) or 1
        cursor = start_ms
        words: List[Word] = []
        for idx, word_str in enumerate(words_text):
            if idx == len(words_text) - 1:
                word_end = max(cursor + 1, end_ms)
            else:
                remaining_words = len(words_text) - idx
                remaining_span = max(remaining_words, end_ms - cursor)
                share = len(word_str) / total_chars
                dur = max(1, min(remaining_span - (remaining_words - 1), int(round(span * share))))
                word_end = cursor + dur
            words.append(Word(text=word_str, start_ms=cursor, end_ms=word_end))
            cursor = word_end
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
        self._cache: OrderedDict[Tuple[str, str], List[Line]] = OrderedDict()
        self._max_cached = max(1, max_cached)
        self._lock = threading.Lock()

    def get_lines(
        self,
        track_id: str,
        track_name: str,
        artist_name: str,
        duration_sec: Optional[int] = None,
    ) -> List[Line]:
        key = (track_id or track_name.lower(), artist_name.lower())
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]

        try:
            lrc = fetch_lrc(track_name, artist_name, duration_sec)
            lines = parse_lrc(lrc) if lrc else []
        except requests.RequestException:
            return []

        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            else:
                if len(self._cache) >= self._max_cached:
                    self._cache.popitem(last=False)
                self._cache[key] = lines
            return lines
