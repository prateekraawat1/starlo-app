"""Tests for Phase 4 real-time WASAPI audio beat analysis and renderer reactivity."""
from __future__ import annotations

import math
import os
import struct
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings, SpotifyCredentials
from constellation.config.store import ConfigStore
from constellation.services.audio_beat_service import (
    AudioBeatAnalyzer,
    pcm_bytes_to_mono_floats,
)
from constellation.services.controller import AppController
from constellation.ui.beat_glow import BeatGlowRenderer
from constellation.ui.beat_visualizer import BeatVisualizerRenderer


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _sine_wave(freq_hz: float, sample_rate: int = 48000, count: int = 1024, amp: float = 0.6):
    return [
        amp * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)
        for i in range(count)
    ]


def test_analyzer_separates_bass_from_treble_and_detects_silence():
    analyzer = AudioBeatAnalyzer(sample_rate=48000, band_count=16)

    bass_tone = _sine_wave(70.0, amp=0.7)
    for _ in range(4):
        frame_bass = analyzer.process_mono_samples(bass_tone)
    assert frame_bass.active is True
    assert frame_bass.bass > frame_bass.treble
    assert frame_bass.bands[1] > frame_bass.bands[-2]
    assert 0.0 <= frame_bass.beat_pulse <= 1.0

    # High frequency tone raises treble and upper bands.
    analyzer_hi = AudioBeatAnalyzer(sample_rate=48000, band_count=16)
    treble_tone = _sine_wave(6000.0, amp=0.7)
    for _ in range(4):
        frame_hi = analyzer_hi.process_mono_samples(treble_tone)
    assert frame_hi.active is True
    assert frame_hi.treble > frame_hi.bass
    assert max(frame_hi.bands[-3:]) > frame_hi.bands[0]

    # Repeated silence marks active=False gracefully.
    silence = [0.0] * 512
    frame_silent = frame_hi
    for _ in range(18):
        frame_silent = analyzer_hi.process_mono_samples(silence)
    assert frame_silent.active is False


def test_analyzer_pure_python_fallback_separates_bass_and_treble(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("constellation.services.audio_beat_service._np", None)

    analyzer_bass = AudioBeatAnalyzer(sample_rate=48000, band_count=16)
    bass_tone = _sine_wave(70.0, amp=0.7)
    for _ in range(4):
        frame_bass = analyzer_bass.process_mono_samples(bass_tone)
    assert frame_bass.bass > frame_bass.treble
    assert frame_bass.bands[1] > frame_bass.bands[-2]

    analyzer_hi = AudioBeatAnalyzer(sample_rate=48000, band_count=16)
    treble_tone = _sine_wave(6000.0, amp=0.7)
    for _ in range(4):
        frame_hi = analyzer_hi.process_mono_samples(treble_tone)
    assert frame_hi.treble > frame_hi.bass
    assert max(frame_hi.bands[-3:]) > frame_hi.bands[0]

    stereo_f32 = struct.pack("<ffff", 0.5, -0.5, 0.25, 0.75)
    assert pcm_bytes_to_mono_floats(stereo_f32, 2, "float32") == pytest.approx([0.0, 0.5], abs=1e-5)


def test_pcm_bytes_to_mono_floats_handles_float32_and_int16():
    stereo_f32 = struct.pack("<ffff", 0.5, -0.5, 0.25, 0.75)
    mono_f32 = pcm_bytes_to_mono_floats(stereo_f32, channels=2, sample_format="float32")
    assert len(mono_f32) == 2
    assert mono_f32[0] == pytest.approx(0.0, abs=1e-5)
    assert mono_f32[1] == pytest.approx(0.5, abs=1e-5)

    stereo_i16 = struct.pack("<hhhh", 16384, 16384, -16384, 0)
    mono_i16 = pcm_bytes_to_mono_floats(stereo_i16, channels=2, sample_format="int16")
    assert len(mono_i16) == 2
    assert mono_i16[0] == pytest.approx(0.5, abs=1e-3)
    assert mono_i16[1] == pytest.approx(-0.25, abs=1e-3)


def test_renderers_apply_live_audio_and_revert_when_disabled(qapp):
    settings = AppearanceSettings(
        beat_visualizer_mode="border_bars", audio_reactive_beat=True
    )
    glow = BeatGlowRenderer(settings)
    vis = BeatVisualizerRenderer(settings)

    glow.set_audio_levels(bass=0.95, beat_pulse=0.92, active=True)
    assert glow._compute_beat_pulse(None, 500) >= 0.85

    live_bands = [0.95, 0.80, 0.60, 0.40, 0.25, 0.15, 0.12, 0.10]
    vis.set_audio_levels(beat_pulse=0.90, bands=live_bands, active=True)
    sampled = vis.compute_band_levels(16, None, 500)
    assert len(sampled) == 16
    assert sampled[0] > sampled[-1] + 0.5

    # Disabling audio_reactive_beat clears the override cleanly.
    off_settings = AppearanceSettings(
        beat_visualizer_mode="border_bars", audio_reactive_beat=False
    )
    glow.set_appearance(off_settings)
    vis.set_audio_levels(0.0, (), False)
    assert glow._audio_active is False
    assert vis._audio_active is False


def test_controller_routes_audio_levels_and_stops_cleanly_when_disabled(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
    monkeypatch.setattr(
        "constellation.services.controller.ConfigStore",
        lambda: ConfigStore(tmp_path / "appdata"),
    )
    monkeypatch.setattr(
        "constellation.services.controller.QSystemTrayIcon.isSystemTrayAvailable",
        lambda: False,
    )
    monkeypatch.setattr(
        "constellation.services.controller.is_audio_loopback_supported",
        lambda: False,
    )

    ctrl = AppController(qapp)
    monkeypatch.setattr(ctrl, "_start_polling", lambda: None)
    ctrl.launch_overlay(
        SpotifyCredentials("cid_1234", "sec_1234", remember_credentials=False),
        AppearanceSettings(audio_reactive_beat=True, beat_visualizer_mode="border_bars"),
    )

    ctrl._on_audio_active_changed(True)
    ctrl._on_audio_levels_updated(0.85, 0.5, 0.3, 0.90, (0.9, 0.7, 0.4, 0.2, 0.1))
    assert ctrl._overlay._beat_glow._audio_active is True
    assert ctrl._overlay._beat_visualizer._audio_active is True

    # Turning off audio_reactive_beat immediately clears renderer audio state.
    ctrl.apply_settings(
        AppearanceSettings(audio_reactive_beat=False, beat_visualizer_mode="border_bars")
    )
    assert ctrl._overlay._beat_glow._audio_active is False
    assert ctrl._overlay._beat_visualizer._audio_active is False
    ctrl.shutdown()
