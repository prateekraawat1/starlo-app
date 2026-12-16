"""Beat Glow perimeter lighting controller and renderer for Starlo overlay."""
from __future__ import annotations

import math
import random
import statistics
from typing import List, Optional, Tuple

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QPainter, QPen, QRadialGradient

from constellation.config.models import AppearanceSettings
from constellation.services.lyrics_service import Line, Word
from constellation.ui.themes import scale_hex_brightness

_RIM_STOP_COUNT = 36
_RIM_TRIG: Tuple[Tuple[float, float, float], ...] = tuple(
    (
        i / _RIM_STOP_COUNT,
        math.cos(-(i / _RIM_STOP_COUNT) * math.tau),
        math.sin(-(i / _RIM_STOP_COUNT) * math.tau),
    )
    for i in range(_RIM_STOP_COUNT + 1)
)


def _blend_colors(c0: QColor, c1: QColor, frac: float) -> Tuple[int, int, int]:
    return (
        int(c0.red() + (c1.red() - c0.red()) * frac),
        int(c0.green() + (c1.green() - c0.green()) * frac),
        int(c0.blue() + (c1.blue() - c0.blue()) * frac),
    )


def compute_beat_pulse(
    line: Optional[Line], progress_ms: int, tempo_bpm: float
) -> float:
    """Compute a normalized [0.0, 1.0] beat pulse from adaptive BPM and word onsets."""
    t_sec = progress_ms / 1000.0
    period = 60.0 / max(64.0, min(152.0, tempo_bpm))
    steady = (math.sin(t_sec * math.tau / period) + 1.0) * 0.5
    onset_boost = 0.0
    if line:
        for word in line.words:
            if word.start_ms <= progress_ms:
                elapsed = progress_ms - word.start_ms
                if elapsed < 360:
                    onset_boost = max(onset_boost, math.exp(-elapsed / 140.0))
    return min(1.0, 0.42 * steady + 0.68 * onset_boost)


class BeatGlowRenderer:
    """Maintains smooth perimeter lobe motion and renders the Beat Glow border."""

    def __init__(self, settings: AppearanceSettings):
        self._border_seed: int = 731
        self._tempo_bpm: float = 111.0
        self._lobe_positions: List[float] = [0.08, 0.42, 0.74]
        self._lobe_hues: List[float] = [0.05, 0.38, 0.72]
        self._palette: Tuple[QColor, QColor, QColor, QColor] = ()  # type: ignore[assignment]
        self._audio_active: bool = False
        self._audio_bass: float = 0.0
        self._audio_beat_pulse: float = 0.0
        self.set_appearance(settings)

    @staticmethod
    def estimate_tempo_bpm(lines: List[Line]) -> float:
        """Estimate lyric cadence BPM from word onset intervals, clamped to [64.0, 152.0]."""
        if not lines:
            return 111.0

        deltas: List[int] = []
        prev_start: Optional[int] = None
        for line in lines:
            for word in line.words:
                if prev_start is not None:
                    dt = word.start_ms - prev_start
                    if 140 <= dt <= 2200:
                        deltas.append(dt)
                prev_start = word.start_ms

        if len(deltas) < 2:
            deltas = [
                lines[i + 1].start_ms - lines[i].start_ms
                for i in range(len(lines) - 1)
                if 300 <= (lines[i + 1].start_ms - lines[i].start_ms) <= 4000
            ]

        if not deltas:
            return 111.0

        median_dt = float(statistics.median(deltas))
        if median_dt <= 0.0:
            return 111.0

        bpm = 60_000.0 / median_dt
        while bpm < 64.0:
            bpm *= 2.0
        while bpm > 152.0:
            bpm *= 0.5
        return round(max(64.0, min(152.0, bpm)), 2)

    def set_tempo_bpm(self, bpm: float) -> None:
        """Update the adaptive Beat Glow pulse tempo in BPM, clamped to [64.0, 152.0]."""
        if not math.isfinite(bpm):
            self._tempo_bpm = 111.0
            return
        self._tempo_bpm = max(64.0, min(152.0, float(bpm)))

    def set_appearance(self, settings: AppearanceSettings) -> None:
        c_primary = scale_hex_brightness(
            settings.border_primary_hex, settings.border_primary_brightness
        )
        if settings.border_gradient_mode == "single":
            c_secondary = QColor(c_primary).darker(115)
        else:
            c_secondary = scale_hex_brightness(
                settings.border_secondary_hex, settings.border_secondary_brightness
            )
        c_mid = QColor(
            (c_primary.red() + c_secondary.red()) // 2,
            (c_primary.green() + c_secondary.green()) // 2,
            (c_primary.blue() + c_secondary.blue()) // 2,
        )
        c_bright = c_primary.lighter(118)
        self._palette = (c_primary, c_mid, c_secondary, c_bright)
        if not settings.audio_reactive_beat:
            self._audio_active = False
            self._audio_bass = 0.0
            self._audio_beat_pulse = 0.0

    def reset_line_seed(self, line: Optional[Line]) -> None:
        if line:
            self._border_seed = sum(
                sum(ord(ch) for ch in word.text) + word.start_ms for word in line.words
            )

    def update_lobes(
        self,
        line: Optional[Line],
        progress_ms: int,
        last_progress_ms: int,
        border_mode: str,
    ) -> None:
        target_pos, target_hues = self._target_lobes_at(line, progress_ms, border_mode)
        dt_ms = progress_ms - last_progress_ms
        if dt_ms <= 0 or dt_ms > 1800:
            self._lobe_positions = target_pos
            self._lobe_hues = target_hues
            return

        blend = 1.0 - math.exp(-dt_ms / 240.0)
        self._lobe_positions = [
            self._wrap_lerp(self._lobe_positions[k], target_pos[k], blend) for k in range(3)
        ]
        self._lobe_hues = [
            self._wrap_lerp(self._lobe_hues[k], target_hues[k], blend) for k in range(3)
        ]

    @staticmethod
    def _wrap_lerp(current: float, target: float, alpha: float) -> float:
        delta = ((target - current + 0.5) % 1.0) - 0.5
        return (current + delta * alpha) % 1.0

    @staticmethod
    def _word_corner_targets(
        word: Word, word_idx: int, line_seed: int
    ) -> Tuple[List[float], List[float]]:
        seed = (
            line_seed * 131
            + (word_idx + 1) * 977
            + sum(ord(ch) for ch in word.text) * 37
            + word.start_ms
        )
        rng = random.Random(seed)
        corners = [0.0, 0.32, 0.50, 0.82]
        rng.shuffle(corners)
        positions = [(corners[i] + rng.uniform(-0.08, 0.08)) % 1.0 for i in range(3)]
        hues = [(rng.random() + i * 0.28) % 1.0 for i in range(3)]
        return positions, hues

    def _target_lobes_at(
        self, line: Optional[Line], progress_ms: int, border_mode: str
    ) -> Tuple[List[float], List[float]]:
        t = progress_ms / 1000.0
        if border_mode == "perimeter_sweep" or not line or not line.words:
            return (
                [(0.06 + t * 0.08) % 1.0, (0.40 + t * 0.08) % 1.0, (0.74 + t * 0.08) % 1.0],
                [(t * 0.05) % 1.0, (0.35 + t * 0.05) % 1.0, (0.68 + t * 0.05) % 1.0],
            )

        words = line.words
        active_idx = 0
        for i, w in enumerate(words):
            if progress_ms >= w.start_ms:
                active_idx = i
            else:
                break

        pos_a, hue_a = self._word_corner_targets(words[active_idx], active_idx, self._border_seed)
        if active_idx + 1 < len(words):
            pos_b, hue_b = self._word_corner_targets(
                words[active_idx + 1], active_idx + 1, self._border_seed
            )
            span = max(words[active_idx + 1].start_ms - words[active_idx].start_ms, 1)
            raw_t = max(0.0, min(1.0, (progress_ms - words[active_idx].start_ms) / span))
            ease = raw_t * raw_t * raw_t * (raw_t * (raw_t * 6.0 - 15.0) + 10.0)
            return (
                [self._wrap_lerp(pos_a[k], pos_b[k], ease) for k in range(3)],
                [self._wrap_lerp(hue_a[k], hue_b[k], ease) for k in range(3)],
            )
        return pos_a, hue_a

    def _hue_rgb(self, hue_pos: float) -> Tuple[int, int, int]:
        palette = self._palette
        scaled = (hue_pos % 1.0) * len(palette)
        idx = int(scaled) % len(palette)
        nxt = (idx + 1) % len(palette)
        return _blend_colors(palette[idx], palette[nxt], scaled - int(scaled))

    def set_audio_levels(
        self,
        bass: float,
        beat_pulse: float,
        active: bool,
    ) -> None:
        """Supply live WASAPI loopback bass/beat pulse values; falls back smoothly if inactive."""
        self._audio_active = bool(active)
        if active:
            self._audio_bass = max(0.0, min(1.0, float(bass)))
            self._audio_beat_pulse = max(0.0, min(1.0, float(beat_pulse)))
        else:
            self._audio_bass = 0.0
            self._audio_beat_pulse = 0.0

    def _compute_beat_pulse(self, line: Optional[Line], progress_ms: int) -> float:
        lyric_pulse = compute_beat_pulse(line, progress_ms, self._tempo_bpm)
        if not self._audio_active:
            return lyric_pulse
        live_drive = min(1.0, self._audio_beat_pulse * 0.85 + self._audio_bass * 0.28)
        return max(live_drive, lyric_pulse * 0.25)

    @staticmethod
    def _rect_perimeter_point(s: float, w: int, h: int) -> QPointF:
        perim = 2.0 * (w + h)
        d = (s % 1.0) * perim
        if d < w:
            return QPointF(d, 0.0)
        d -= w
        if d < h:
            return QPointF(float(w), d)
        d -= h
        if d < w:
            return QPointF(w - d, float(h))
        d -= w
        return QPointF(0.0, h - d)

    def _perimeter_pose(self, s: float, w: int, h: int) -> Tuple[QPointF, float]:
        pt = self._rect_perimeter_point(s, w, h)
        eps = 0.032
        p_prev = self._rect_perimeter_point(s - eps, w, h)
        p_next = self._rect_perimeter_point(s + eps, w, h)
        tangent_deg = math.degrees(math.atan2(p_next.y() - p_prev.y(), p_next.x() - p_prev.x()))
        return pt, tangent_deg

    def draw(
        self,
        painter: QPainter,
        w: int,
        h: int,
        line: Optional[Line],
        progress_ms: int,
        settings: AppearanceSettings,
    ) -> None:
        if progress_ms <= 0 or w <= 0 or h <= 0 or settings.border_mode == "off":
            return

        t_sec = progress_ms / 1000.0
        beat = self._compute_beat_pulse(line, progress_ms)
        intensity_mult = settings.glow_intensity / 100.0
        thickness_norm = max(0.20, min(1.0, settings.border_thickness / 100.0))
        lobe_reach_mult = 0.78 + 0.44 * thickness_norm
        rim_width_mult = 0.55 + 0.90 * thickness_norm
        cx, cy = w * 0.5, h * 0.5

        lobe_specs = (
            (self._lobe_positions[0], self._lobe_hues[0], 0.40, 0.085, 195),
            (self._lobe_positions[1], self._lobe_hues[1], 0.34, 0.072, 165),
            (self._lobe_positions[2], self._lobe_hues[2], 0.29, 0.062, 140),
        )

        painter.save()
        painter.setPen(Qt.NoPen)

        # (cos(l_theta), sin(l_theta), (r, g, b), strength)
        lobe_vectors: List[Tuple[float, float, Tuple[int, int, int], float]] = []
        long_base = max(w, h)
        short_base = min(w, h)

        for idx, (s_pos, hue_pos, rx_ratio, ry_ratio, alpha_peak) in enumerate(lobe_specs):
            sway_s = (s_pos + 0.015 * math.sin(t_sec * 1.1 + idx * 2.1)) % 1.0
            pt, tangent_deg = self._perimeter_pose(sway_s, w, h)
            r, g, b = self._hue_rgb(hue_pos + t_sec * 0.04)

            rx = long_base * (rx_ratio + 0.05 * beat) * lobe_reach_mult
            ry = short_base * (ry_ratio + 0.042 * beat) * lobe_reach_mult
            peak_a = int(min(255, alpha_peak * (0.72 + 0.34 * beat) * intensity_mult))

            grad = QRadialGradient(QPointF(0.0, 0.0), 1.0)
            grad.setColorAt(0.0, QColor(min(255, r + 40), min(255, g + 45), min(255, b + 45), peak_a))
            grad.setColorAt(0.22, QColor(r, g, b, int(peak_a * 0.72)))
            grad.setColorAt(0.48, QColor(r, g, b, int(peak_a * 0.34)))
            grad.setColorAt(0.74, QColor(r, g, b, int(peak_a * 0.10)))
            grad.setColorAt(1.0, QColor(r, g, b, 0))

            painter.save()
            painter.translate(pt)
            painter.rotate(tangent_deg)
            painter.scale(rx, ry)
            painter.setBrush(grad)
            painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
            painter.restore()

            dx = pt.x() - cx
            dy = pt.y() - cy
            dist = math.hypot(dx, dy) or 1.0
            lobe_vectors.append((dx / dist, dy / dist, (r, g, b), 0.75 + 0.35 * beat))

        rim_grad = QConicalGradient(QPointF(cx, cy), 0.0)
        for qt_pos, cos_t, sin_t in _RIM_TRIG:
            total_w = 0.0
            acc_r = acc_g = acc_b = 0.0
            for lx, ly, (lr, lg, lb), l_strength in lobe_vectors:
                dot = cos_t * lx + sin_t * ly
                weight = (((dot + 1.0) * 0.5) ** 4.5) * l_strength
                total_w += weight
                acc_r += lr * weight
                acc_g += lg * weight
                acc_b += lb * weight

            if total_w > 1e-4:
                rr = int(min(255, acc_r / total_w + 55 * min(1.0, total_w)))
                gg = int(min(255, acc_g / total_w + 55 * min(1.0, total_w)))
                bb = int(min(255, acc_b / total_w + 35 * min(1.0, total_w)))
                aa = int(min(250, 235 * min(1.0, total_w * 0.95) * intensity_mult))
            else:
                rr, gg, bb, aa = 20, 90, 255, 0
            rim_grad.setColorAt(qt_pos, QColor(rr, gg, bb, aa))

        painter.setPen(QPen(QBrush(rim_grad), (2.2 + 1.0 * beat) * rim_width_mult))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(0.75, 0.75, max(1.0, w - 1.5), max(1.0, h - 1.5)))
        painter.restore()


estimate_tempo_bpm = BeatGlowRenderer.estimate_tempo_bpm
