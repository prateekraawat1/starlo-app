"""
Real-time Windows WASAPI loopback audio beat & frequency band analyzer.

Captures system playback audio via ``pyaudiowpatch`` on a background QThread,
runs Hann-windowed FFT spectral analysis + onset detection off the GUI thread,
and emits normalized bass/mid/treble/beat/band levels (~35 fps) with automatic
silence detection so overlays fall back seamlessly to lyric cadence when muted.
"""
from __future__ import annotations

import math
import struct
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

from PySide6.QtCore import QThread, Signal

try:
    import numpy as _np
except Exception:  # pragma: no cover - pure-Python fallback
    _np = None

try:
    if sys.platform == "win32":
        import pyaudiowpatch as _pyaudio
    else:  # pragma: no cover - Windows-only WASAPI loopback
        _pyaudio = None
except Exception:  # pragma: no cover - optional dependency fallback
    _pyaudio = None


_NUM_BANDS = 16
_NOISE_FLOOR_RMS = 1e-4


def is_audio_loopback_supported() -> bool:
    """Return True when WASAPI loopback capture is available on this host."""
    return sys.platform == "win32" and _pyaudio is not None


@dataclass(frozen=True)
class AudioBeatFrame:
    bass: float
    mid: float
    treble: float
    beat_pulse: float
    bands: Tuple[float, ...]
    active: bool


class AudioBeatAnalyzer:
    """Stateful spectral analyzer converting PCM audio blocks into smooth beat levels."""

    def __init__(self, sample_rate: int = 48000, band_count: int = _NUM_BANDS):
        self._sample_rate = max(8000, int(sample_rate))
        self._band_count = max(8, int(band_count))
        self._bands: List[float] = [0.08] * self._band_count
        self._bass = 0.0
        self._mid = 0.0
        self._treble = 0.0
        self._beat_pulse = 0.0
        self._prev_flux_spec: Optional[List[float]] = None
        self._flux_ema = 0.01
        self._peak_env = 0.05
        self._silent_frames = 0

    def process_mono_samples(self, samples: Sequence[float]) -> AudioBeatFrame:
        n = len(samples)
        if n < 32:
            return AudioBeatFrame(
                bass=self._bass,
                mid=self._mid,
                treble=self._treble,
                beat_pulse=self._beat_pulse,
                bands=tuple(self._bands),
                active=self._silent_frames < 15,
            )

        if _np is not None:
            arr = _np.asarray(samples, dtype=_np.float32)
            rms = float(_np.sqrt(_np.mean(arr * arr)))
        else:
            rms = math.sqrt(sum(float(x) * float(x) for x in samples) / n)

        if rms < _NOISE_FLOOR_RMS:
            self._silent_frames += 1
            decay = 0.80
            self._bass *= decay
            self._mid *= decay
            self._treble *= decay
            self._beat_pulse *= 0.78
            self._bands = [max(0.08, b * 0.85) for b in self._bands]
            active = self._silent_frames < 15
            return AudioBeatFrame(
                bass=round(self._bass, 4),
                mid=round(self._mid, 4),
                treble=round(self._treble, 4),
                beat_pulse=round(self._beat_pulse, 4),
                bands=tuple(round(b, 4) for b in self._bands),
                active=active,
            )

        self._silent_frames = 0
        raw_bands, bass_raw, mid_raw, treble_raw, onset_raw = self._analyze_spectrum(samples)

        # Slow automatic gain control (AGC) so both soft & loud tracks pulse cleanly.
        frame_energy = max(bass_raw, mid_raw * 0.85, treble_raw * 0.7, 1e-4)
        if frame_energy > self._peak_env:
            self._peak_env = 0.45 * frame_energy + 0.55 * self._peak_env
        else:
            self._peak_env = max(0.012, 0.992 * self._peak_env + 0.008 * frame_energy)

        inv_scale = 1.0 / max(0.015, self._peak_env)
        bass_norm = min(1.0, (bass_raw * inv_scale) ** 0.78)
        mid_norm = min(1.0, (mid_raw * inv_scale) ** 0.82)
        treble_norm = min(1.0, (treble_raw * inv_scale) ** 0.85)

        # Fast attack, smooth exponential release for pleasing motion.
        self._bass = _slew(self._bass, bass_norm, attack=0.62, release=0.22)
        self._mid = _slew(self._mid, mid_norm, attack=0.55, release=0.24)
        self._treble = _slew(self._treble, treble_norm, attack=0.52, release=0.28)

        # Onset detection combines spectral flux spike + kick bass envelope.
        if onset_raw > self._flux_ema * 1.45 and onset_raw > 0.015:
            spike = min(1.0, 0.55 + (onset_raw / max(1e-4, self._flux_ema * 3.0)) * 0.45)
            self._beat_pulse = max(self._beat_pulse, spike)
        else:
            self._beat_pulse = max(self._beat_pulse * 0.82, self._bass * 0.65)
        self._flux_ema = 0.88 * self._flux_ema + 0.12 * onset_raw

        next_bands: List[float] = []
        for idx in range(self._band_count):
            target = max(0.08, min(1.0, (raw_bands[idx] * inv_scale) ** 0.80))
            next_bands.append(_slew(self._bands[idx], target, attack=0.60, release=0.26))
        self._bands = next_bands

        return AudioBeatFrame(
            bass=round(self._bass, 4),
            mid=round(self._mid, 4),
            treble=round(self._treble, 4),
            beat_pulse=round(min(1.0, self._beat_pulse), 4),
            bands=tuple(round(b, 4) for b in self._bands),
            active=True,
        )

    def _analyze_spectrum(
        self, samples: Sequence[float]
    ) -> Tuple[List[float], float, float, float, float]:
        n = len(samples)
        if _np is not None:
            arr = _np.asarray(samples, dtype=_np.float32)
            window = _np.hanning(n).astype(_np.float32)
            spec = _np.abs(_np.fft.rfft(arr * window)) / max(1.0, n * 0.5)
            freqs = _np.fft.rfftfreq(n, d=1.0 / self._sample_rate)

            def _band_rms(lo_hz: float, hi_hz: float) -> float:
                mask = (freqs >= lo_hz) & (freqs < hi_hz)
                if not _np.any(mask):
                    return 0.0
                # Parseval power sum balances narrow low and wide high octave bands.
                return float(_np.sqrt(_np.sum(spec[mask] ** 2)))

            low_bins = spec[(freqs >= 28.0) & (freqs <= 2500.0)]
            flux_vec = [float(v) for v in low_bins[:64]]
        else:
            spec_list, freqs_list = _pure_python_rfft_spectrum(samples, self._sample_rate)

            def _band_rms(lo_hz: float, hi_hz: float) -> float:
                sq_sum = 0.0
                hit = False
                for mag, f in zip(spec_list, freqs_list):
                    if lo_hz <= f < hi_hz:
                        sq_sum += mag * mag
                        hit = True
                return math.sqrt(sq_sum) if hit else 0.0

            flux_vec = [
                mag for mag, f in zip(spec_list, freqs_list) if 28.0 <= f <= 2500.0
            ][:64]

        bass_raw = _band_rms(24.0, 160.0)
        mid_raw = _band_rms(160.0, 2200.0)
        treble_raw = _band_rms(2200.0, min(12000.0, self._sample_rate * 0.48))

        # Logarithmically spaced visualizer bars across 32 Hz .. 11 kHz.
        lo_edge = math.log10(32.0)
        hi_edge = math.log10(min(11000.0, max(2000.0, self._sample_rate * 0.45)))
        raw_bands: List[float] = []
        for idx in range(self._band_count):
            f0 = 10.0 ** (lo_edge + (hi_edge - lo_edge) * (idx / self._band_count))
            f1 = 10.0 ** (lo_edge + (hi_edge - lo_edge) * ((idx + 1) / self._band_count))
            raw_bands.append(_band_rms(f0, max(f0 + 15.0, f1)))

        # Positive spectral flux on lower-mid spectrum gives tight percussion onsets.
        if self._prev_flux_spec is None or len(self._prev_flux_spec) != len(flux_vec):
            flux = 0.0
        else:
            flux = sum(max(0.0, cur - prev) for cur, prev in zip(flux_vec, self._prev_flux_spec))
            flux /= max(1, len(flux_vec))
        self._prev_flux_spec = flux_vec
        return raw_bands, bass_raw, mid_raw, treble_raw, flux


def _pure_python_rfft_spectrum(
    samples: Sequence[float], sample_rate: int
) -> Tuple[List[float], List[float]]:
    """Iterative radix-2 Cooley-Tukey real FFT fallback when NumPy is unavailable."""
    n_avail = min(len(samples), 1024)
    m = 1 << max(5, n_avail.bit_length() - 1)
    if m > n_avail:
        m >>= 1

    # Bit-reversal permutation with Hann window applied.
    denom_w = max(1, m - 1)
    buf = [complex(0.0)] * m
    bits = m.bit_length() - 1
    for i in range(m):
        w = 0.5 * (1.0 - math.cos(2.0 * math.pi * i / denom_w))
        rev = 0
        val = i
        for _ in range(bits):
            rev = (rev << 1) | (val & 1)
            val >>= 1
        buf[rev] = complex(float(samples[i]) * w, 0.0)

    size = 2
    while size <= m:
        half = size >> 1
        angle_step = -2.0 * math.pi / size
        w_step = complex(math.cos(angle_step), math.sin(angle_step))
        for start in range(0, m, size):
            w_cur = complex(1.0, 0.0)
            for k in range(half):
                u = buf[start + k]
                t = w_cur * buf[start + k + half]
                buf[start + k] = u + t
                buf[start + k + half] = u - t
                w_cur *= w_step
        size <<= 1

    scale = max(1.0, m * 0.5)
    df = sample_rate / float(m)
    half_bins = (m >> 1) + 1
    mags = [abs(buf[i]) / scale for i in range(half_bins)]
    freqs = [i * df for i in range(half_bins)]
    return mags, freqs


def _slew(current: float, target: float, attack: float, release: float) -> float:
    alpha = attack if target >= current else release
    return current + (target - current) * alpha


def pcm_bytes_to_mono_floats(
    data: bytes, channels: int, sample_format: str = "float32"
) -> List[float]:
    """Decode interleaved WASAPI PCM bytes ('float32' or 'int16') into mono floats in [-1, 1]."""
    ch = max(1, int(channels))
    if sample_format == "int16":
        total = len(data) // 2
        if total < ch:
            return []
        if _np is not None:
            arr = _np.frombuffer(data[: total * 2], dtype=_np.int16).astype(_np.float32) / 32768.0
            if ch > 1:
                arr = arr[: (len(arr) // ch) * ch].reshape(-1, ch).mean(axis=1)
            return arr.tolist()
        vals = struct.unpack(f"<{total}h", data[: total * 2])
        frames = total // ch
        return [
            sum(vals[f * ch + c] for c in range(ch)) / (32768.0 * ch)
            for f in range(frames)
        ]

    total = len(data) // 4
    if total < ch:
        return []
    if _np is not None:
        arr = _np.frombuffer(data[: total * 4], dtype=_np.float32)
        if ch > 1:
            arr = arr[: (len(arr) // ch) * ch].reshape(-1, ch).mean(axis=1)
        return arr.tolist()
    vals = struct.unpack(f"<{total}f", data[: total * 4])
    frames = total // ch
    return [sum(vals[f * ch + c] for c in range(ch)) / ch for f in range(frames)]


class AudioBeatWorker(QThread):
    """Captures Windows WASAPI loopback audio on a background thread and emits beat levels."""

    levels_updated = Signal(float, float, float, float, object)
    audio_active_changed = Signal(bool)

    def __init__(self, target_fps: int = 35):
        super().__init__()
        self._frame_interval_sec = 1.0 / max(15, min(60, int(target_fps)))
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        if not is_audio_loopback_supported():
            self.audio_active_changed.emit(False)
            return

        pa: Any = None
        stream: Any = None
        was_active: Optional[bool] = None
        try:
            pa = _pyaudio.PyAudio()
            device = self._pick_loopback_device(pa)
            if device is None:
                self.audio_active_changed.emit(False)
                return

            channels = max(1, int(device.get("maxInputChannels") or 2))
            rate = max(8000, int(device.get("defaultSampleRate") or 48000))
            chunk_frames = max(512, min(2048, int(rate / 32)))
            analyzer = AudioBeatAnalyzer(sample_rate=rate, band_count=_NUM_BANDS)

            fmt = _pyaudio.paFloat32
            fmt_name = "float32"
            try:
                stream = pa.open(
                    format=fmt,
                    channels=channels,
                    rate=rate,
                    frames_per_buffer=chunk_frames,
                    input=True,
                    input_device_index=int(device["index"]),
                )
            except Exception:
                fmt = _pyaudio.paInt16
                fmt_name = "int16"
                stream = pa.open(
                    format=fmt,
                    channels=channels,
                    rate=rate,
                    frames_per_buffer=chunk_frames,
                    input=True,
                    input_device_index=int(device["index"]),
                )

            last_emit = 0.0
            idle_polls = 0
            while not self._stop_event.is_set():
                try:
                    avail = int(stream.get_read_available())
                except Exception:
                    if self._stop_event.wait(0.05):
                        break
                    continue

                if avail < chunk_frames:
                    idle_polls += 1
                    if idle_polls >= 16:
                        frame = analyzer.process_mono_samples([0.0] * 64)
                        if was_active is None or frame.active != was_active:
                            was_active = frame.active
                            self.audio_active_changed.emit(frame.active)
                        idle_polls = 0
                    if self._stop_event.wait(0.018):
                        break
                    continue

                idle_polls = 0
                try:
                    raw = stream.read(chunk_frames, exception_on_overflow=False)
                except Exception:
                    if self._stop_event.wait(0.05):
                        break
                    continue

                mono = pcm_bytes_to_mono_floats(raw, channels=channels, sample_format=fmt_name)
                if not mono:
                    continue
                frame = analyzer.process_mono_samples(mono)

                now = time.monotonic()
                if was_active is None or frame.active != was_active:
                    was_active = frame.active
                    self.audio_active_changed.emit(frame.active)

                if now - last_emit >= self._frame_interval_sec:
                    last_emit = now
                    self.levels_updated.emit(
                        frame.bass,
                        frame.mid,
                        frame.treble,
                        frame.beat_pulse,
                        frame.bands,
                    )
        except Exception:
            self.audio_active_changed.emit(False)
        finally:
            if was_active:
                self.audio_active_changed.emit(False)
            if stream is not None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
            if pa is not None:
                try:
                    pa.terminate()
                except Exception:
                    pass

    @staticmethod
    def _pick_loopback_device(pa: Any) -> Optional[dict]:
        try:
            default_lb = pa.get_default_wasapi_loopback()
            if default_lb and int(default_lb.get("maxInputChannels") or 0) > 0:
                return default_lb
        except Exception:
            pass
        try:
            for dev in pa.get_loopback_device_info_generator():
                if int(dev.get("maxInputChannels") or 0) > 0:
                    return dev
        except Exception:
            pass
        return None
