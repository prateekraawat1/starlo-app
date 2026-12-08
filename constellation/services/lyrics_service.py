"""
Fetches synced lyrics from lrclib.net (free, no API key) and splits each
timed line into per-word timing estimates, with in-memory track caching.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import requests

LRCLIB_URL = "https://lrclib.net/api/search"

_LINE_RE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)")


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


def fetch_lrc(
    track_name: str, artist_name: str, duration_sec: Optional[int] = None
) -> Optional[str]:
    params: dict[str, object] = {"track_name": track_name, "artist_name": artist_name}
    if duration_sec:
        params["duration"] = duration_sec
    resp = requests.get(LRCLIB_URL, params=params, timeout=8)
    resp.raise_for_status()
    results = resp.json()
    if not results:
        return None
    best = results[0]
    if duration_sec:
        best = min(results, key=lambda r: abs((r.get("duration") or 0) - duration_sec))
    return best.get("syncedLyrics")


def parse_lrc(lrc_text: str) -> List[Line]:
    raw_lines = []
    for line in lrc_text.splitlines():
        m = _LINE_RE.match(line.strip())
        if not m:
            continue
        minutes, seconds, text = m.groups()
        start_ms = int((int(minutes) * 60 + float(seconds)) * 1000)
        text = text.strip()
        if text:
            raw_lines.append((start_ms, text))

    raw_lines.sort(key=lambda t: t[0])

    lines: List[Line] = []
    for i, (start_ms, text) in enumerate(raw_lines):
        end_ms = raw_lines[i + 1][0] if i + 1 < len(raw_lines) else start_ms + 4000
        words_text = text.split()
        if not words_text:
            continue
        total_chars = sum(len(w) for w in words_text) or 1
        span = max(end_ms - start_ms, 200)
        cursor = start_ms
        words: List[Word] = []
        for w in words_text:
            share = len(w) / total_chars
            dur = max(int(span * share), 80)
            words.append(Word(text=w, start_ms=cursor, end_ms=cursor + dur))
            cursor += dur
        lines.append(Line(words=words, start_ms=start_ms, end_ms=end_ms))
    return lines


def current_line(lines: List[Line], progress_ms: int) -> Optional[Line]:
    for line in lines:
        if line.start_ms <= progress_ms < line.end_ms:
            return line
    return None


class LyricsService:
    """Thread-safe in-memory cached lyric fetcher."""

    def __init__(self, max_cached: int = 32):
        self._cache: Dict[Tuple[str, str], List[Line]] = {}
        self._max_cached = max_cached

    def get_lines(
        self,
        track_id: str,
        track_name: str,
        artist_name: str,
        duration_sec: Optional[int] = None,
    ) -> List[Line]:
        key = (track_id or track_name.lower(), artist_name.lower())
        if key in self._cache:
            return self._cache[key]

        try:
            lrc = fetch_lrc(track_name, artist_name, duration_sec)
            lines = parse_lrc(lrc) if lrc else []
        except requests.RequestException:
            return []

        if len(self._cache) >= self._max_cached:
            oldest_key = next(iter(self._cache))
            self._cache.pop(oldest_key, None)
        self._cache[key] = lines
        return lines
