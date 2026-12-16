"""Beat-reactive audio-style visualizer modes for the Starlo overlay and live preview."""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from constellation.config.models import AppearanceSettings
from constellation.services.lyrics_service import Line
from constellation.ui.beat_glow import compute_beat_pulse

_ORBIT_COUNT = 48
_ORBIT_TRIG: Tuple[Tuple[float, float], ...] = tuple(
    (math.cos(i * math.tau / _ORBIT_COUNT), math.sin(i * math.tau / _ORBIT_COUNT))
    for i in range(_ORBIT_COUNT)
)


def _blend(c0: QColor, c1: QColor, frac: float, alpha: int) -> QColor:
    t = max(0.0, min(1.0, frac))
    return QColor(
        int(c0.red() + (c1.red() - c0.red()) * t),
        int(c0.green() + (c1.green() - c0.green()) * t),
        int(c0.blue() + (c1.blue() - c0.blue()) * t),
        max(0, min(255, alpha)),
    )


class BeatVisualizerRenderer:
    """Renders multi-band beat-reactive visualizers alongside Beat Glow."""

    def __init__(self, settings: AppearanceSettings):
        self._tempo_bpm: float = 111.0
        self._c_primary = QColor()
        self._c_secondary = QColor()
        self._c_star = QColor()
        self._c_line = QColor()
        self._audio_active: bool = False
        self._audio_beat_pulse: float = 0.0
        self._audio_bands: Tuple[float, ...] = ()
        self._renderers: Dict[
            str, Callable[[QPainter, int, int, List[float], float, float, float], None]
        ] = {
            "border_bars": self._draw_border_bars,
            "center_halo": self._draw_center_halo,
            "center_wave": self._draw_center_wave,
            "radial_orbit": self._draw_radial_orbit,
        }
        self.set_appearance(settings)

    def set_tempo_bpm(self, bpm: float) -> None:
        """Update adaptive tempo in BPM clamped to [64.0, 152.0]."""
        if not math.isfinite(bpm):
            self._tempo_bpm = 111.0
            return
        self._tempo_bpm = max(64.0, min(152.0, float(bpm)))

    def set_appearance(self, settings: AppearanceSettings) -> None:
        self._c_primary = QColor(settings.border_primary_hex)
        self._c_secondary = QColor(settings.border_secondary_hex)
        self._c_star = QColor(settings.star_color_hex)
        self._c_line = QColor(settings.line_color_hex)

    def set_audio_levels(
        self,
        beat_pulse: float,
        bands: Sequence[float],
        active: bool,
    ) -> None:
        """Supply live WASAPI loopback frequency bands; disables override when `active` is False."""
        self._audio_active = bool(active) and len(bands) >= 4
        if self._audio_active:
            self._audio_beat_pulse = max(0.0, min(1.0, float(beat_pulse)))
            self._audio_bands = tuple(max(0.08, min(1.0, float(b))) for b in bands)
        else:
            self._audio_beat_pulse = 0.0
            self._audio_bands = ()

    @staticmethod
    def _speed_multiplier(starlight_speed: str) -> float:
        if starlight_speed == "relaxed":
            return 0.78
        if starlight_speed == "snappy":
            return 1.28
        return 1.0

    def compute_band_levels(
        self,
        count: int,
        line: Optional[Line],
        progress_ms: int,
        starlight_speed: str = "balanced",
    ) -> List[float]:
        """Compute `count` normalized [0.08, 1.0] beat-reactive band amplitudes."""
        if count <= 0:
            return []

        if self._audio_active and len(self._audio_bands) >= 4:
            src = self._audio_bands
            src_len = len(src)
            denom = max(1, count - 1)
            out: List[float] = []
            for i in range(count):
                pos = (i / denom) * (src_len - 1)
                lo = int(pos)
                hi = min(src_len - 1, lo + 1)
                frac = pos - lo
                val = src[lo] + (src[hi] - src[lo]) * frac
                out.append(max(0.08, min(1.0, val)))
            return out

        beat = compute_beat_pulse(line, progress_ms, self._tempo_bpm)
        t_sec = (progress_ms / 1000.0) * self._speed_multiplier(starlight_speed)
        period = 60.0 / max(64.0, min(152.0, self._tempo_bpm))
        beat_phase = (t_sec / period) % 1.0
        # Punchy kick curve peaking early in each beat cycle.
        kick = math.exp(-beat_phase * 4.2)

        # Syllable cadence boost from the active word's character richness.
        word_energy = 0.0
        if line:
            for idx, w in enumerate(line.words):
                if w.start_ms <= progress_ms < w.end_ms:
                    word_span = max(1, w.end_ms - w.start_ms)
                    local_t = (progress_ms - w.start_ms) / word_span
                    word_energy = (0.45 + 0.55 * math.sin(local_t * math.pi)) * min(
                        1.0, 0.55 + len(w.text) * 0.07
                    )
                    word_energy = max(word_energy, 0.25 * ((idx % 2) + 1))
                    break

        bands: List[float] = []
        denom = max(1, count - 1)
        for i in range(count):
            u = i / denom
            # Symmetric center-weighted spectral envelope with travelling harmonic ripples.
            arch = 0.55 + 0.45 * math.sin(u * math.pi)
            low_wave = 0.5 + 0.5 * math.sin(t_sec * 3.8 + u * 6.5)
            mid_wave = 0.5 + 0.5 * math.cos(t_sec * 6.2 - u * 11.0 + word_energy * 2.4)
            high_ripple = 0.5 + 0.5 * math.sin(t_sec * 9.4 + u * 18.0)

            amp = (
                0.14
                + 0.34 * beat * arch
                + 0.22 * kick * (0.45 + 0.55 * low_wave)
                + 0.18 * (0.35 + 0.65 * word_energy) * mid_wave
                + 0.12 * high_ripple
            )
            bands.append(max(0.08, min(1.0, amp)))
        return bands

    def draw(
        self,
        painter: QPainter,
        w: int,
        h: int,
        line: Optional[Line],
        progress_ms: int,
        settings: AppearanceSettings,
    ) -> None:
        """Render the configured Beats Visualizer mode onto `painter`."""
        mode = settings.beat_visualizer_mode
        if mode == "off" or progress_ms <= 0 or w <= 0 or h <= 0:
            return
        renderer = self._renderers.get(mode)
        if renderer is None:
            return

        t_sec = (progress_ms / 1000.0) * self._speed_multiplier(settings.starlight_speed)
        beat = (
            self._audio_beat_pulse
            if self._audio_active and settings.audio_reactive_beat
            else compute_beat_pulse(line, progress_ms, self._tempo_bpm)
        )
        intensity = max(0.2, min(1.0, settings.glow_intensity / 100.0))
        band_count = 64 if mode == "border_bars" else (_ORBIT_COUNT if mode == "radial_orbit" else 40)
        if settings.audio_reactive_beat:
            bands = self.compute_band_levels(band_count, line, progress_ms, settings.starlight_speed)
        else:
            prev_active = self._audio_active
            self._audio_active = False
            bands = self.compute_band_levels(band_count, line, progress_ms, settings.starlight_speed)
            self._audio_active = prev_active

        painter.save()
        renderer(painter, w, h, bands, beat, intensity, t_sec)
        painter.restore()

    def _draw_border_bars(
        self,
        painter: QPainter,
        w: int,
        h: int,
        bands: List[float],
        beat: float,
        intensity: float,
        t_sec: float,
    ) -> None:
        """Draw crisp beat equalizer bars pulsing inward along all four screen borders."""
        n = len(bands)
        if n == 0:
            return

        min_dim = min(w, h)
        max_h_bar = max(12.0, min_dim * (0.068 + 0.024 * beat))
        max_v_bar = max(10.0, min_dim * (0.056 + 0.020 * beat))

        # Horizontal top & bottom bars (keep corner margins clean).
        h_margin = max(18.0, w * 0.045)
        usable_w = max(40.0, w - 2.0 * h_margin)
        step_x = usable_w / n
        bar_w = max(2.0, min(6.0, step_x * 0.44))

        painter.setPen(Qt.NoPen)
        for i, amp in enumerate(bands):
            u = i / max(1, n - 1)
            taper = math.sin(u * math.pi) ** 0.50
            len_bar = max(4.0, max_h_bar * amp * (0.30 + 0.70 * taper))
            x = h_margin + i * step_x + (step_x - bar_w) * 0.5
            hue_shift = (u + t_sec * 0.08) % 1.0
            col = _blend(
                self._c_primary,
                self._c_star if i % 2 == 0 else self._c_secondary,
                hue_shift,
                int((115 + 120 * amp) * intensity),
            )
            painter.setBrush(col)

            # Bottom edge bar rising upward.
            painter.drawRoundedRect(
                QRectF(x, h - len_bar - 1.5, bar_w, len_bar), bar_w * 0.45, bar_w * 0.45
            )
            # Top edge mirrored bar descending downward (tapered right corner to clear pill).
            top_scale = 0.48 if u > 0.72 else 0.85
            top_len = max(3.5, len_bar * top_scale)
            col_top = QColor(col)
            col_top.setAlpha(int(col.alpha() * 0.82))
            painter.setBrush(col_top)
            painter.drawRoundedRect(QRectF(x, 1.5, bar_w, top_len), bar_w * 0.45, bar_w * 0.45)

        # Left & right vertical bars (compact sleek edge ticks).
        v_count = max(16, min(32, int(n * 0.45)))
        v_margin = max(18.0, h * 0.12)
        usable_h = max(30.0, h - 2.0 * v_margin)
        step_y = usable_h / v_count
        bar_h = max(2.0, min(5.5, step_y * 0.44))

        for j in range(v_count):
            v_u = j / max(1, v_count - 1)
            amp = bands[(j * n) // v_count]
            taper = math.sin(v_u * math.pi) ** 0.55
            len_bar = max(4.0, max_v_bar * amp * (0.30 + 0.70 * taper))
            y = v_margin + j * step_y + (step_y - bar_h) * 0.5
            col = _blend(
                self._c_secondary,
                self._c_star,
                (v_u + t_sec * 0.06) % 1.0,
                int((95 + 105 * amp) * intensity),
            )
            painter.setBrush(col)
            painter.drawRoundedRect(QRectF(1.5, y, len_bar, bar_h), bar_h * 0.45, bar_h * 0.45)
            painter.drawRoundedRect(
                QRectF(w - len_bar - 1.5, y, len_bar, bar_h), bar_h * 0.45, bar_h * 0.45
            )

    def _draw_center_halo(
        self,
        painter: QPainter,
        w: int,
        h: int,
        bands: List[float],
        beat: float,
        intensity: float,
        t_sec: float,
    ) -> None:
        """Draw concentric beat-reactive shockwave rings and soft center bloom."""
        cx, cy = w * 0.5, h * 0.5
        base_r = min(w, h) * 0.19

        # Soft beat bloom behind lyrics.
        bloom_r = base_r * (1.75 + 0.55 * beat)
        bloom = QRadialGradient(QPointF(cx, cy), bloom_r)
        bloom.setColorAt(
            0.0,
            QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), int(62 * intensity)),
        )
        bloom.setColorAt(
            0.48,
            QColor(self._c_secondary.red(), self._c_secondary.green(), self._c_secondary.blue(), int(32 * intensity)),
        )
        bloom.setColorAt(1.0, QColor(self._c_secondary.red(), self._c_secondary.green(), self._c_secondary.blue(), 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(bloom)
        painter.drawEllipse(QPointF(cx, cy), bloom_r, bloom_r)

        # Three staggered harmonic pulse rings.
        period = 60.0 / max(64.0, min(152.0, self._tempo_bpm))
        phase_base = (t_sec / (period * 2.0)) % 1.0
        painter.setBrush(Qt.NoBrush)
        for ring_idx in range(3):
            p = (phase_base + ring_idx / 3.0) % 1.0
            radius = base_r * (0.62 + 1.45 * p) + 12.0 * beat
            fade = math.sin(p * math.pi)
            ring_col = _blend(
                self._c_star,
                self._c_primary if ring_idx % 2 == 0 else self._c_secondary,
                p,
                int((135 * fade * (0.7 + 0.3 * beat)) * intensity),
            )
            painter.setPen(QPen(ring_col, max(1.2, 2.6 * (1.0 - 0.45 * p))))
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Subtle radial beat spokes inside the halo.
        spoke_count = 32
        inner_r = base_r * 0.72
        for k in range(spoke_count):
            ang = k * (math.tau / spoke_count) + t_sec * 0.18
            amp = bands[(k * len(bands)) // spoke_count]
            outer_r = inner_r + base_r * (0.22 + 0.48 * amp)
            cos_a = math.cos(ang)
            sin_a = math.sin(ang)
            spoke_col = _blend(
                self._c_star,
                self._c_line,
                k / spoke_count,
                int((55 + 80 * amp) * intensity),
            )
            pen = QPen(spoke_col, max(1.4, min(w, h) * 0.0028), Qt.SolidLine, Qt.RoundCap)
            painter.setPen(pen)
            painter.drawLine(
                QPointF(cx + cos_a * inner_r, cy + sin_a * inner_r),
                QPointF(cx + cos_a * outer_r, cy + sin_a * outer_r),
            )

    def _draw_center_wave(
        self,
        painter: QPainter,
        w: int,
        h: int,
        bands: List[float],
        beat: float,
        intensity: float,
        t_sec: float,
    ) -> None:
        """Draw a symmetric dual-ribbon beat horizon wave across center screen."""
        n = len(bands)
        if n < 3:
            return

        cy = h * 0.5
        wave_w = w * 0.80
        left_x = (w - wave_w) * 0.5
        max_amp = min(w, h) * (0.11 + 0.045 * beat)

        top_pts: List[QPointF] = []
        bot_pts: List[QPointF] = []
        for i, amp in enumerate(bands):
            u = i / (n - 1)
            envelope = math.sin(u * math.pi) ** 1.25
            ripple = 0.75 + 0.25 * math.sin(u * 10.0 + t_sec * 5.2)
            dy = max_amp * amp * envelope * ripple
            x = left_x + u * wave_w
            top_pts.append(QPointF(x, cy - dy))
            bot_pts.append(QPointF(x, cy + dy))

        ribbon = QPainterPath()
        ribbon.moveTo(top_pts[0])
        for i in range(1, n):
            mid = QPointF(
                (top_pts[i - 1].x() + top_pts[i].x()) * 0.5,
                (top_pts[i - 1].y() + top_pts[i].y()) * 0.5,
            )
            ribbon.quadTo(top_pts[i - 1], mid)
        ribbon.lineTo(top_pts[-1])
        for i in range(n - 1, 0, -1):
            mid = QPointF(
                (bot_pts[i].x() + bot_pts[i - 1].x()) * 0.5,
                (bot_pts[i].y() + bot_pts[i - 1].y()) * 0.5,
            )
            ribbon.quadTo(bot_pts[i], mid)
        ribbon.closeSubpath()

        fill_grad = QLinearGradient(left_x, cy, left_x + wave_w, cy)
        fill_grad.setColorAt(0.0, QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), 0))
        fill_grad.setColorAt(
            0.28,
            QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), int(78 * intensity)),
        )
        fill_grad.setColorAt(
            0.50,
            QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), int(96 * intensity)),
        )
        fill_grad.setColorAt(
            0.72,
            QColor(self._c_secondary.red(), self._c_secondary.green(), self._c_secondary.blue(), int(78 * intensity)),
        )
        fill_grad.setColorAt(1.0, QColor(self._c_secondary.red(), self._c_secondary.green(), self._c_secondary.blue(), 0))

        painter.setPen(Qt.NoPen)
        painter.setBrush(fill_grad)
        painter.drawPath(ribbon)

        stroke_grad = QLinearGradient(left_x, cy, left_x + wave_w, cy)
        stroke_grad.setColorAt(0.0, QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), 0))
        stroke_grad.setColorAt(0.25, QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), int(175 * intensity)))
        stroke_grad.setColorAt(0.5, QColor(245, 250, 255, int(205 * intensity)))
        stroke_grad.setColorAt(0.75, QColor(self._c_secondary.red(), self._c_secondary.green(), self._c_secondary.blue(), int(175 * intensity)))
        stroke_grad.setColorAt(1.0, QColor(self._c_secondary.red(), self._c_secondary.green(), self._c_secondary.blue(), 0))

        painter.setPen(QPen(QBrush(stroke_grad), max(1.4, min(w, h) * 0.0024)))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(ribbon)

        # Center horizon filament.
        painter.setPen(
            QPen(
                QColor(self._c_line.red(), self._c_line.green(), self._c_line.blue(), int(95 * intensity)),
                1.0,
            )
        )
        painter.drawLine(QPointF(left_x, cy), QPointF(left_x + wave_w, cy))

    def _draw_radial_orbit(
        self,
        painter: QPainter,
        w: int,
        h: int,
        bands: List[float],
        beat: float,
        intensity: float,
        t_sec: float,
    ) -> None:
        """Draw a circular orbital equalizer ring framing center lyrics."""
        cx, cy = w * 0.5, h * 0.5
        min_dim = min(w, h)
        base_r = min_dim * (0.24 + 0.018 * beat)
        max_bar = min_dim * (0.075 + 0.025 * beat)

        ring_grad = QConicalGradient(QPointF(cx, cy), -t_sec * 36.0)
        c1 = QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), int(130 * intensity))
        c2 = QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), int(175 * intensity))
        c3 = QColor(self._c_secondary.red(), self._c_secondary.green(), self._c_secondary.blue(), int(130 * intensity))
        ring_grad.setColorAt(0.0, c1)
        ring_grad.setColorAt(0.35, c2)
        ring_grad.setColorAt(0.7, c3)
        ring_grad.setColorAt(1.0, c1)

        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QBrush(ring_grad), max(1.2, min_dim * 0.0022)))
        painter.drawEllipse(QPointF(cx, cy), base_r, base_r)

        bar_w = max(2.0, min_dim * 0.0046)
        n = len(bands)
        rot = t_sec * 0.14
        cos_r = math.cos(rot)
        sin_r = math.sin(rot)

        for idx, (cx0, cy0) in enumerate(_ORBIT_TRIG):
            rx = cx0 * cos_r - cy0 * sin_r
            ry = cx0 * sin_r + cy0 * cos_r
            amp = bands[idx % n]
            bar_len = max(3.0, max_bar * amp)
            col = _blend(
                self._c_primary,
                self._c_star if idx % 2 == 0 else self._c_secondary,
                (idx / _ORBIT_COUNT + t_sec * 0.06) % 1.0,
                int((95 + 125 * amp) * intensity),
            )
            painter.setPen(QPen(col, bar_w, Qt.SolidLine, Qt.RoundCap))
            p0 = QPointF(cx + rx * (base_r + 3.0), cy + ry * (base_r + 3.0))
            p1 = QPointF(cx + rx * (base_r + 3.0 + bar_len), cy + ry * (base_r + 3.0 + bar_len))
            painter.drawLine(p0, p1)
