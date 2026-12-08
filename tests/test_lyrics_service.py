"""Tests for LRC parsing, binary-search lookup, and lrclib fetch hardening."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import requests

from constellation.services.lyrics_service import (
    LyricsResult,
    LyricsService,
    current_line,
    fetch_lrc,
    fetch_lyrics_bundle,
    parse_lrc,
    parse_plain_lyrics,
)


class TestParseLrc:
    def test_parses_multi_timestamp_lines_and_metadata(self):
        lrc = (
            "[ar:Artist]\n"
            "[ti:Song]\n"
            "[00:05.00][00:25.00]Wait another minute\n"
            "[00:10.00]Stay until the end\n"
        )
        lines = parse_lrc(lrc)
        assert [line.start_ms for line in lines] == [5000, 10000, 25000]
        assert lines[0].text == "Wait another minute"
        assert lines[2].text == "Wait another minute"

    def test_word_timings_never_exceed_line_end(self):
        # 8 words crammed into a 250 ms span should still fit within [start_ms, end_ms].
        lrc = "[00:01.00]one two three four five six seven eight\n[00:01.25]next"
        lines = parse_lrc(lrc)
        first = lines[0]
        assert first.end_ms == 1250
        assert first.words[0].start_ms >= first.start_ms
        assert first.words[-1].end_ms <= first.end_ms
        for w in first.words:
            assert w.start_ms < w.end_ms

    def test_ignores_absurd_timestamps(self):
        lrc = "[999999:00.00]Too far\n[00:02.00]Normal line"
        lines = parse_lrc(lrc)
        assert len(lines) == 1
        assert lines[0].text == "Normal line"

    def test_applies_lrc_offset_tag_and_caps_long_gap_word_pacing(self):
        lrc = "[offset:-500]\n[00:02.00]Wait here\n[00:30.00]Next verse"
        lines = parse_lrc(lrc)
        assert lines[0].start_ms == 1500
        assert lines[0].end_ms == 29500
        # Word highlights should finish in natural vocal cadence, not crawl over 28s.
        assert lines[0].words[-1].end_ms - lines[0].start_ms <= 3000


class TestCurrentLine:
    def test_binary_search_finds_exact_line_and_boundaries(self):
        lines = parse_lrc("[00:05.00]First line\n[00:10.00]Second line\n[00:20.00]Third")
        assert current_line(lines, 4999) is None
        assert current_line(lines, 5000).text == "First line"
        assert current_line(lines, 9999).text == "First line"
        assert current_line(lines, 10000).text == "Second line"
        assert current_line(lines, 23999).text == "Third"
        assert current_line(lines, 24000) is None


class _FakeResponse:
    def __init__(self, payload: object, status_code: int = 200):
        self._raw = json.dumps(payload).encode("utf-8")
        self.status_code = status_code
        self.headers = {"Content-Length": str(len(self._raw))}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size: int = 8192):
        for i in range(0, len(self._raw), chunk_size):
            yield self._raw[i : i + chunk_size]

    def close(self) -> None:
        pass


class TestFetchLrcSecurity:
    def test_handles_non_list_json_error_body_safely(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(
            "constellation.services.lyrics_service._SESSION.get",
            lambda *a, **kw: _FakeResponse({"statusCode": 400, "message": "bad query"}),
        )
        assert fetch_lrc("Track", "Artist", 180) is None

    def test_rejects_oversized_response(self, monkeypatch: pytest.MonkeyPatch):
        big = SimpleNamespace(
            headers={"Content-Length": str(5 * 1024 * 1024)},
            raise_for_status=lambda: None,
            iter_content=lambda chunk_size=8192: [b"[]"],
            close=lambda: None,
        )
        monkeypatch.setattr("constellation.services.lyrics_service._SESSION.get", lambda *a, **kw: big)
        assert LyricsService().get_lines("t1", "Track", "Artist", 180) == []


class TestPlainLyricsAndBundle:
    def test_parse_plain_lyrics_distributes_lines_and_words(self):
        lines = parse_plain_lyrics("First line here\n\nSecond line\nThird", duration_sec=20)
        assert len(lines) == 3
        assert lines[0].start_ms == 500
        assert lines[-1].end_ms == 19500
        for line in lines:
            assert line.start_ms < line.end_ms
            assert line.words[0].start_ms >= line.start_ms
            assert line.words[-1].end_ms <= line.end_ms
            for word in line.words:
                assert word.start_ms < word.end_ms
        assert current_line(lines, 500) is lines[0]
        assert parse_plain_lyrics("   \n\n  ") == []

    def test_parse_plain_lyrics_uses_minimum_line_budget_when_duration_missing(self):
        lines = parse_plain_lyrics("Alpha\nBeta\nGamma", duration_sec=None)
        assert len(lines) == 3
        # total_ms = max(0, 3 * 4000) = 12000 -> [500, 11500]
        assert lines[0].start_ms == 500
        assert lines[-1].end_ms == 11500

    def test_fetch_lyrics_bundle_picks_closest_duration_and_handles_plain_instrumental(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        payload = [
            {
                "duration": 240,
                "syncedLyrics": "[00:01.00]Wrong match",
                "plainLyrics": "Wrong match",
                "instrumental": False,
            },
            {
                "duration": 181,
                "syncedLyrics": None,
                "plainLyrics": "Line one\nLine two",
                "instrumental": False,
            },
        ]
        monkeypatch.setattr(
            "constellation.services.lyrics_service._SESSION.get",
            lambda *a, **kw: _FakeResponse(payload),
        )
        synced, plain, instrumental = fetch_lyrics_bundle("Track", "Artist", 180)
        assert synced is None
        assert plain == "Line one\nLine two"
        assert instrumental is False
        assert fetch_lrc("Track", "Artist", 180) is None

    def test_fetch_lyrics_bundle_prefers_synced_entry_over_unsynced_same_duration(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        payload = [
            {"duration": 180, "syncedLyrics": None, "plainLyrics": "Unsynced only", "instrumental": False},
            {"duration": 181, "syncedLyrics": "[00:02.00]Synced match", "plainLyrics": "Synced match", "instrumental": False},
        ]

        def _fake_get(url, *a, **kw):
            if "/api/get" in url:
                return _FakeResponse({}, status_code=404)
            return _FakeResponse(payload)

        monkeypatch.setattr("constellation.services.lyrics_service._SESSION.get", _fake_get)
        synced, _plain, _inst = fetch_lyrics_bundle("Track", "Artist", 180, album_name="Album")
        assert synced == "[00:02.00]Synced match"

    def test_lyrics_service_fallback_instrumental_and_caching(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        calls = 0

        def fake_get(*_a, **_kw):
            nonlocal calls
            calls += 1
            if calls == 1:
                return _FakeResponse(
                    [{"duration": 100, "syncedLyrics": None, "plainLyrics": "Hello world\nAgain", "instrumental": False}]
                )
            return _FakeResponse(
                [{"duration": 100, "syncedLyrics": None, "plainLyrics": None, "instrumental": True}]
            )

        monkeypatch.setattr("constellation.services.lyrics_service._SESSION.get", fake_get)
        svc = LyricsService()

        plain_res = svc.get_lyrics("id_plain", "Song A", "Artist", 100)
        assert isinstance(plain_res, LyricsResult)
        assert plain_res.is_synced is False
        assert plain_res.is_instrumental is False
        assert len(plain_res.lines) == 2
        # Cached hit should not make a second HTTP request, and get_lines stays compatible.
        assert svc.get_lines("id_plain", "Song A", "Artist", 100) == plain_res.lines
        assert calls == 1

        inst_res = svc.get_lyrics("id_inst", "Song B", "Artist", 100)
        assert inst_res.lines == []
        assert inst_res.is_instrumental is True
