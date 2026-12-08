"""
Translucent, click-through, always-on-top overlay that renders live Spotify
lyrics across multiple extensible animation modes:
  - Constellation Stars (4-pointed sparkle stars + Beat Glow)
  - Kinetic Stack (stacked dynamic typography + tilted highlight banners + icons)
  - Album Art Float (blurred album artwork backdrop + bottom-to-middle float)
"""
from __future__ import annotations

import math
import random
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMenu, QPushButton, QWidget

from constellation.config.models import AppearanceSettings
from constellation.services.lyrics_service import Line, Word
from constellation.ui.themes import (
    ANIMATION_BY_ID,
    ANIMATION_OPTIONS,
    draw_lyric_glyph,
    match_word_glyph,
    sparkle_star_path,
)


def _blend_colors(c0: QColor, c1: QColor, frac: float) -> tuple[int, int, int]:
    return (
        int(c0.red() + (c1.red() - c0.red()) * frac),
        int(c0.green() + (c1.green() - c0.green()) * frac),
        int(c0.blue() + (c1.blue() - c0.blue()) * frac),
    )


class OverlayControlPill(QWidget):
    """Floating top-right frosted control pill: switch animation, open Settings, or exit."""

    def __init__(
        self,
        on_exit: Callable[[], None],
        on_settings: Optional[Callable[[], None]] = None,
        on_animation_selected: Optional[Callable[[str], None]] = None,
        current_animation_id: str = "constellation",
    ):
        super().__init__()
        self.setWindowFlags(
            Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 5, 7, 5)
        layout.setSpacing(6)

        pill_btn_qss = (
            'QPushButton { color: #e8efff; background: rgba(255, 255, 255, 24); '
            'border: 1px solid rgba(255, 255, 255, 34); border-radius: 9px; '
            'padding: 5px 12px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(74, 144, 255, 110); } '
            'QPushButton::menu-indicator { width: 0px; }'
        )

        self._mode_btn: Optional[QPushButton] = None
        if on_animation_selected is not None:
            mode_btn = QPushButton()
            mode_btn.setToolTip("Switch Lyric Animation Style")
            mode_btn.setCursor(Qt.PointingHandCursor)
            mode_btn.setStyleSheet(pill_btn_qss)
            menu = QMenu(mode_btn)
            menu.setStyleSheet(
                'QMenu { background: rgba(20, 23, 34, 245); color: #eef3ff; '
                'border: 1px solid rgba(255, 255, 255, 36); border-radius: 10px; padding: 5px; '
                'font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
                'QMenu::item { padding: 7px 14px; border-radius: 7px; } '
                'QMenu::item:selected { background: rgba(58, 134, 255, 150); }'
            )
            for opt in ANIMATION_OPTIONS:
                act = menu.addAction(opt.name)
                act.triggered.connect(
                    lambda _checked=False, aid=opt.id: on_animation_selected(aid)
                )
            mode_btn.setMenu(menu)
            layout.addWidget(mode_btn)
            self._mode_btn = mode_btn
            self.set_current_animation(current_animation_id)

        if on_settings is not None:
            settings_btn = QPushButton("Settings")
            settings_btn.setToolTip("Open Constellation Setup & Customize")
            settings_btn.setCursor(Qt.PointingHandCursor)
            settings_btn.setStyleSheet(pill_btn_qss)
            settings_btn.clicked.connect(on_settings)
            layout.addWidget(settings_btn)

        exit_btn = QPushButton("Exit")
        exit_btn.setToolTip("Quit Constellation Lyrics")
        exit_btn.setAccessibleName("Exit Constellation Lyrics")
        exit_btn.setCursor(Qt.PointingHandCursor)
        exit_btn.setStyleSheet(
            'QPushButton { color: #fff; background: rgba(255, 255, 255, 18); '
            'border: 1px solid rgba(255, 255, 255, 34); border-radius: 9px; '
            'padding: 5px 12px; font: 600 9.5pt "Segoe UI Variable", "Segoe UI"; } '
            'QPushButton:hover { background: rgba(215, 72, 72, 220); '
            'border-color: rgba(255, 130, 130, 140); } '
            'QPushButton:pressed { background: rgba(155, 45, 45, 245); }'
        )
        exit_btn.clicked.connect(on_exit)
        layout.addWidget(exit_btn)

        self._reposition()

    def set_current_animation(self, animation_id: str) -> None:
        if self._mode_btn is not None:
            opt = ANIMATION_BY_ID.get(animation_id)
            label = opt.name if opt else "Style"
            self._mode_btn.setText(f"{label} ▾")
            self._reposition()

    def _reposition(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.right() - self.width() - 16, geo.top() + 16)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 13.0, 13.0)
        painter.fillPath(path, QColor(18, 22, 34, 218))
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
        painter.drawPath(path)


class ConstellationOverlay(QWidget):
    """Click-through fullscreen overlay with extensible lyric animation strategies."""

    def __init__(self, settings: Optional[AppearanceSettings] = None):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

        screen = QApplication.primaryScreen()
        if screen:
            self.setGeometry(screen.geometry())

        self._settings = settings or AppearanceSettings()
        self._line: Optional[Line] = None
        self._prev_line: Optional[Line] = None
        self._prev_line_fade_start_ms: int = 0
        self._progress_ms: int = 0
        self._last_progress_ms: int = 0
        self._points: List[QPointF] = []
        self._border_seed: int = 731
        self._lobe_positions: List[float] = [0.08, 0.42, 0.74]
        self._lobe_hues: List[float] = [0.05, 0.38, 0.72]

        self._raw_album_art: Optional[QImage] = None
        self._blurred_art_pixmap: Optional[QPixmap] = None
        self._blurred_art_size: tuple[int, int] = (0, 0)

        # Strategy registry for lyric animations.
        self._renderers: Dict[str, Callable[[QPainter], None]] = {
            "constellation": self._render_constellation_mode,
            "kinetic_stack": self._render_kinetic_stack_mode,
            "album_kinetic": self._render_album_kinetic_mode,
        }

        bg_rng = random.Random(731)
        self._background_stars = [
            (
                bg_rng.random(),
                bg_rng.random(),
                bg_rng.uniform(0.5, 1.4),
                bg_rng.randint(25, 85),
                bg_rng.choice((
                    QColor(175, 206, 255),
                    QColor(130, 174, 255),
                    QColor(225, 236, 255),
                )),
            )
            for _ in range(150)
        ]

    def set_appearance(self, settings: AppearanceSettings) -> None:
        self._settings = settings
        self.update()

    def set_album_art(self, image: Optional[QImage]) -> None:
        """Update the current song's album artwork and rebuild blurred backdrop cache."""
        self._raw_album_art = image if (image is not None and not image.isNull()) else None
        self._blurred_art_pixmap = None
        self._blurred_art_size = (0, 0)
        self.update()

    def set_state(self, line: Optional[Line], progress_ms: int) -> None:
        if line is not self._line:
            if self._line is not None:
                self._prev_line = self._line
                self._prev_line_fade_start_ms = progress_ms
            if line:
                self._border_seed = sum(
                    sum(ord(char) for char in word.text) + word.start_ms
                    for word in line.words
                )
            self._points = (
                self._word_positions(line.words, self.width(), self.height())
                if line
                else []
            )

        target_pos, target_hues = self._target_lobes_at(line, progress_ms)
        dt_ms = progress_ms - self._last_progress_ms
        if dt_ms <= 0 or dt_ms > 1800:
            self._lobe_positions = target_pos
            self._lobe_hues = target_hues
        else:
            blend = 1.0 - math.exp(-dt_ms / 240.0)
            self._lobe_positions = [
                self._wrap_lerp(self._lobe_positions[k], target_pos[k], blend)
                for k in range(3)
            ]
            self._lobe_hues = [
                self._wrap_lerp(self._lobe_hues[k], target_hues[k], blend)
                for k in range(3)
            ]

        self._line = line
        self._progress_ms = progress_ms
        self._last_progress_ms = progress_ms
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._blurred_art_pixmap = None
        if self._line:
            self._points = self._word_positions(
                self._line.words, self.width(), self.height()
            )

    # ------------------------------------------------------------------
    # Perimeter Beat Glow & Constellation Layout Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _wrap_lerp(current: float, target: float, alpha: float) -> float:
        delta = ((target - current + 0.5) % 1.0) - 0.5
        return (current + delta * alpha) % 1.0

    @staticmethod
    def _word_corner_targets(
        word: Word, word_idx: int, line_seed: int
    ) -> tuple[List[float], List[float]]:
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
        self, line: Optional[Line], progress_ms: int
    ) -> tuple[List[float], List[float]]:
        t = progress_ms / 1000.0
        if self._settings.border_mode == "perimeter_sweep" or not line or not line.words:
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

    @staticmethod
    def _point_to_segment_dist(p: QPointF, a: QPointF, b: QPointF) -> float:
        dx, dy = b.x() - a.x(), b.y() - a.y()
        len_sq = dx * dx + dy * dy
        if len_sq < 1e-6:
            return math.hypot(p.x() - a.x(), p.y() - a.y())
        t = max(0.0, min(1.0, ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / len_sq))
        return math.hypot(p.x() - (a.x() + t * dx), p.y() - (a.y() + t * dy))

    def _word_positions(
        self, words: List[Word], rect_width: int, rect_height: int
    ) -> List[QPointF]:
        n = len(words)
        if n == 0:
            return []

        cx, cy = rect_width * 0.5, rect_height * 0.47
        if n == 1:
            return [QPointF(cx, cy)]

        seed = sum(
            (index + 1) * (sum(ord(char) for char in word.text) + word.start_ms)
            for index, word in enumerate(words)
        )
        rng = random.Random(seed)

        span_w = rect_width * min(0.52, 0.24 + 0.045 * n)
        span_h = rect_height * min(0.42, 0.20 + 0.032 * n)
        left, right = cx - span_w * 0.5, cx + span_w * 0.5
        top, bottom = cy - span_h * 0.5, cy + span_h * 0.5

        min_dist = max(78.0, min(rect_width, rect_height) * 0.105)
        max_hop = max(min_dist * 1.6, rect_width * 0.24)
        label_clear_x = max(84.0, rect_width * 0.065)
        label_clear_y = max(56.0, rect_height * 0.065)

        points: List[QPointF] = [
            QPointF(
                cx + rng.uniform(-span_w * 0.18, span_w * 0.18),
                cy + rng.uniform(-span_h * 0.16, span_h * 0.16),
            )
        ]

        for _index in range(1, n):
            prev = points[-1]
            best_candidate = prev
            best_score = -1e9

            for _attempt in range(220):
                angle = rng.uniform(0.0, math.tau)
                hop = rng.uniform(min_dist * 1.05, max_hop)
                x = prev.x() + math.cos(angle) * hop
                y = prev.y() + math.sin(angle) * hop * 0.72
                if not (left <= x <= right and top <= y <= bottom):
                    x = rng.uniform(left, right)
                    y = rng.uniform(top, bottom)
                test = QPointF(x, y)

                dists = [math.hypot(test.x() - p.x(), test.y() - p.y()) for p in points]
                nearest = min(dists)
                if nearest < min_dist:
                    score = nearest - min_dist * 2.0
                else:
                    hop_penalty = max(0.0, dists[-1] - max_hop) * 0.4
                    label_overlap = sum(
                        1.0
                        for p in points
                        if abs(test.x() - p.x()) < label_clear_x
                        and abs(test.y() - p.y()) < label_clear_y
                    )
                    seg_penalty = 0.0
                    for j in range(len(points) - 2):
                        d_seg = self._point_to_segment_dist(test, points[j], points[j + 1])
                        if d_seg < 36.0:
                            seg_penalty += (36.0 - d_seg) * 1.5
                    score = (
                        min(nearest, min_dist * 1.9)
                        - hop_penalty
                        - label_overlap * 65.0
                        - seg_penalty
                    )

                if score > best_score:
                    best_score = score
                    best_candidate = test

            points.append(best_candidate)

        xs = [p.x() for p in points]
        ys = [p.y() for p in points]
        offset_x = cx - (min(xs) + max(xs)) * 0.5
        offset_y = cy - (min(ys) + max(ys)) * 0.5
        return [QPointF(p.x() + offset_x, p.y() + offset_y) for p in points]

    def _hue_rgb(self, hue_pos: float) -> tuple[int, int, int]:
        c_primary = QColor(self._settings.border_primary_hex)
        c_secondary = QColor(self._settings.border_secondary_hex)
        c_mid = QColor(
            (c_primary.red() + c_secondary.red()) // 2,
            (c_primary.green() + c_secondary.green()) // 2,
            (c_primary.blue() + c_secondary.blue()) // 2,
        )
        c_bright = c_primary.lighter(118)
        palette = (c_primary, c_mid, c_secondary, c_bright)
        scaled = (hue_pos % 1.0) * len(palette)
        idx = int(scaled) % len(palette)
        nxt = (idx + 1) % len(palette)
        return _blend_colors(palette[idx], palette[nxt], scaled - int(scaled))

    def _compute_beat_pulse(self) -> float:
        t_sec = self._progress_ms / 1000.0
        steady = (math.sin(t_sec * math.tau / 0.54) + 1.0) * 0.5
        onset_boost = 0.0
        if self._line:
            for word in self._line.words:
                if word.start_ms <= self._progress_ms:
                    elapsed = self._progress_ms - word.start_ms
                    if elapsed < 360:
                        onset_boost = max(onset_boost, math.exp(-elapsed / 140.0))
        return min(1.0, 0.42 * steady + 0.68 * onset_boost)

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

    def _perimeter_pose(self, s: float, w: int, h: int) -> tuple[QPointF, float]:
        pt = self._rect_perimeter_point(s, w, h)
        eps = 0.032
        p_prev = self._rect_perimeter_point(s - eps, w, h)
        p_next = self._rect_perimeter_point(s + eps, w, h)
        tangent_deg = math.degrees(math.atan2(p_next.y() - p_prev.y(), p_next.x() - p_prev.x()))
        return pt, tangent_deg

    def _draw_beat_glow(self, painter: QPainter, w: int, h: int) -> None:
        if self._progress_ms <= 0 or w <= 0 or h <= 0:
            return
        if self._settings.border_mode == "off":
            return

        t_sec = self._progress_ms / 1000.0
        beat = self._compute_beat_pulse()
        intensity_mult = self._settings.glow_intensity / 100.0
        cx, cy = w * 0.5, h * 0.5

        lobe_specs = (
            (self._lobe_positions[0], self._lobe_hues[0], 0.40, 0.085, 195),
            (self._lobe_positions[1], self._lobe_hues[1], 0.34, 0.072, 165),
            (self._lobe_positions[2], self._lobe_hues[2], 0.29, 0.062, 140),
        )

        painter.save()
        painter.setPen(Qt.NoPen)

        lobe_angles_colors: List[tuple[float, tuple[int, int, int], float]] = []
        long_base = max(w, h)
        short_base = min(w, h)

        for idx, (s_pos, hue_pos, rx_ratio, ry_ratio, alpha_peak) in enumerate(lobe_specs):
            sway_s = (s_pos + 0.015 * math.sin(t_sec * 1.1 + idx * 2.1)) % 1.0
            pt, tangent_deg = self._perimeter_pose(sway_s, w, h)
            r, g, b = self._hue_rgb(hue_pos + t_sec * 0.04)

            rx = long_base * (rx_ratio + 0.05 * beat)
            ry = short_base * (ry_ratio + 0.042 * beat)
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

            lobe_theta = math.atan2(pt.y() - cy, pt.x() - cx)
            lobe_angles_colors.append((lobe_theta, (r, g, b), 0.75 + 0.35 * beat))

        rim_grad = QConicalGradient(QPointF(cx, cy), 0.0)
        stop_count = 64
        for i in range(stop_count + 1):
            qt_pos = i / stop_count
            theta = -qt_pos * math.tau
            total_w = 0.0
            acc_r = acc_g = acc_b = 0.0
            for l_theta, (lr, lg, lb), l_strength in lobe_angles_colors:
                weight = math.pow((math.cos(theta - l_theta) + 1.0) * 0.5, 4.5) * l_strength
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

        rim_path = QPainterPath()
        rim_path.addRect(0.75, 0.75, max(1.0, w - 1.5), max(1.0, h - 1.5))
        rim_pen = QPen(QBrush(rim_grad), 2.2 + 1.0 * beat)
        painter.setPen(rim_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(rim_path)
        painter.restore()

    def _speed_params(self, span: int) -> int:
        mode = self._settings.starlight_speed
        if mode == "relaxed":
            return min(80, int(span * 0.10))
        if mode == "snappy":
            return min(180, int(span * 0.42))
        return min(130, int(span * 0.16))

    def _font_scale_multiplier(self) -> float:
        scale = self._settings.font_scale
        if scale == "compact":
            return 0.84
        if scale == "large":
            return 1.20
        return 1.0

    # ------------------------------------------------------------------
    # Mode 1: Constellation Stars
    # ------------------------------------------------------------------

    def _render_constellation_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        bg_alpha = int(255 * (self._settings.background_opacity / 100.0))
        painter.fillRect(self.rect(), QColor(3, 5, 11, bg_alpha))

        c_primary = QColor(self._settings.border_primary_hex)
        nebula = QRadialGradient(QPointF(w * 0.5, h * 0.48), max(w, h) * 0.42)
        nebula.setColorAt(0.0, QColor(c_primary.red(), c_primary.green(), c_primary.blue(), int(32 * bg_alpha / 255)))
        nebula.setColorAt(1.0, QColor(4, 10, 28, 0))
        painter.fillRect(self.rect(), nebula)

        for x_ratio, y_ratio, radius, alpha, color in self._background_stars:
            star_color = QColor(color)
            star_color.setAlpha(int((alpha // 3) * (bg_alpha / 255)))
            painter.setBrush(star_color)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(x_ratio * w, y_ratio * h), radius, radius)

        self._draw_beat_glow(painter, w, h)

        if not self._line or not self._line.words:
            return

        points = self._points
        c_star = QColor(self._settings.star_color_hex)
        c_line = QColor(self._settings.line_color_hex)

        traveling_index = None
        traveling_end = None
        traveling_ease = 0.0

        for i in range(len(points) - 1):
            word_start = self._line.words[i].start_ms
            destination_start = self._line.words[i + 1].start_ms
            if self._progress_ms >= destination_start:
                pen = QPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 165), 1.1)
                painter.setPen(pen)
                painter.drawLine(points[i], points[i + 1])
            elif self._progress_ms >= word_start:
                span = max(destination_start - word_start, 1)
                dwell_ms = self._speed_params(span)
                travel_start = word_start + dwell_ms
                travel_span = max(destination_start - travel_start, 1)
                if self._progress_ms >= travel_start:
                    traveling_index = i
                    fraction = max(0.0, min(1.0, (self._progress_ms - travel_start) / travel_span))
                    ease = fraction * fraction * fraction * (fraction * (fraction * 6.0 - 15.0) + 10.0)
                    traveling_ease = ease
                    start_point = points[i]
                    end_point = points[i + 1]
                    traveling_end = QPointF(
                        start_point.x() + (end_point.x() - start_point.x()) * ease,
                        start_point.y() + (end_point.y() - start_point.y()) * ease,
                    )

                    beam_grad = QLinearGradient(start_point, traveling_end)
                    beam_grad.setColorAt(0.0, QColor(c_line.red(), c_line.green(), c_line.blue(), 155))
                    beam_grad.setColorAt(0.72, QColor(c_star.red(), c_star.green(), c_star.blue(), 205))
                    beam_grad.setColorAt(1.0, QColor(232, 244, 255, 245))

                    glow_pen = QPen(QColor(c_star.red(), c_star.green(), c_star.blue(), 42), 5.0)
                    glow_pen.setCapStyle(Qt.RoundCap)
                    painter.setPen(glow_pen)
                    painter.drawLine(start_point, traveling_end)

                    core_pen = QPen(QBrush(beam_grad), 1.45)
                    core_pen.setCapStyle(Qt.RoundCap)
                    painter.setPen(core_pen)
                    painter.drawLine(start_point, traveling_end)

                    spark_halo = QRadialGradient(traveling_end, 14.0)
                    spark_halo.setColorAt(0.0, QColor(215, 236, 255, 130))
                    spark_halo.setColorAt(0.45, QColor(c_star.red(), c_star.green(), c_star.blue(), 52))
                    spark_halo.setColorAt(1.0, QColor(c_star.red(), c_star.green(), c_star.blue(), 0))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(spark_halo)
                    painter.drawEllipse(traveling_end, 14.0, 14.0)

                    painter.setBrush(QColor(232, 244, 255, 235))
                    painter.drawPath(sparkle_star_path(traveling_end, 6.8, pinch=0.075))
                break

        if traveling_index is not None and traveling_end is not None and traveling_ease > 0.35:
            destination_point = points[traveling_index + 1]
            approach = (traveling_ease - 0.35) / 0.65
            dest_halo = QRadialGradient(destination_point, 14.0)
            dest_halo.setColorAt(0.0, QColor(c_star.red(), c_star.green(), c_star.blue(), int(68 * approach)))
            dest_halo.setColorAt(1.0, QColor(c_star.red(), c_star.green(), c_star.blue(), 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(dest_halo)
            painter.drawEllipse(destination_point, 14.0, 14.0)

        mult = self._font_scale_multiplier()
        active_pt = int(round(24 * mult))
        past_pt = int(round(11 * mult))
        base_reticle = 22.0 * mult

        active_font = QFont("Segoe UI", active_pt, QFont.Bold)
        past_font = QFont("Segoe UI", past_pt, QFont.DemiBold)

        for word, point in zip(self._line.words, points):
            reached = self._progress_ms >= word.start_ms
            active = word.start_ms <= self._progress_ms < word.end_ms
            if not reached:
                continue

            if active:
                reveal = (self._progress_ms - word.start_ms) / max(
                    word.end_ms - word.start_ms, 1
                )
                reveal = max(0.0, min(1.0, reveal))
                reticle_r = base_reticle + 3.0 * math.sin(reveal * math.pi)
                star_r = reticle_r * 0.96

                halo = QRadialGradient(point, reticle_r * 1.45)
                halo.setColorAt(0.0, QColor(c_star.red(), c_star.green(), c_star.blue(), 95))
                halo.setColorAt(0.55, QColor(c_star.red(), c_star.green(), c_star.blue(), 34))
                halo.setColorAt(1.0, QColor(c_star.red(), c_star.green(), c_star.blue(), 0))
                painter.setPen(Qt.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(point, reticle_r * 1.45, reticle_r * 1.45)

                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor(c_star.red(), c_star.green(), c_star.blue(), 168), 1.1))
                painter.drawEllipse(point, reticle_r, reticle_r)

                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(min(255, c_star.red() + 30), min(255, c_star.green() + 30), min(255, c_star.blue() + 20), 235))
                painter.drawPath(sparkle_star_path(point, star_r, pinch=0.065))
                painter.setBrush(QColor(242, 248, 255, 255))
                painter.drawPath(sparkle_star_path(point, star_r * 0.56, pinch=0.09))

                painter.setFont(active_font)
                fm = painter.fontMetrics()
                text_w = fm.horizontalAdvance(word.text)
                text_origin = QPointF(
                    point.x() - text_w * 0.5,
                    point.y() + reticle_r + 6.0 + fm.ascent(),
                )
                text_path = QPainterPath()
                text_path.addText(text_origin, active_font, word.text)
                stroker = QPainterPathStroker()
                stroker.setWidth(5.5)
                painter.fillPath(
                    stroker.createStroke(text_path),
                    QColor(c_star.red(), c_star.green(), c_star.blue(), int(28 + 26 * reveal)),
                )
                painter.fillPath(text_path, c_star)
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(c_star.red(), c_star.green(), c_star.blue(), 36))
                painter.drawEllipse(point, 9.0, 9.0)
                painter.setBrush(QColor(min(255, c_star.red() + 45), min(255, c_star.green() + 45), min(255, c_star.blue() + 35), 220))
                painter.drawPath(sparkle_star_path(point, 7.2, pinch=0.08))
                painter.setBrush(QColor(238, 246, 255, 235))
                painter.drawPath(sparkle_star_path(point, 3.6, pinch=0.10))

                painter.setFont(past_font)
                painter.setPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 205))
                label_rect = QRectF(point.x() - 150.0, point.y() + 8.0, 300.0, 26.0)
                painter.drawText(label_rect, Qt.AlignHCenter | Qt.AlignTop, word.text)

    # ------------------------------------------------------------------
    # Mode 2 & 3 Shared Kinetic Stacked Typography
    # ------------------------------------------------------------------

    @staticmethod
    def _group_words_into_rows(words: List[Word]) -> List[List[Word]]:
        """Group a lyric line into 1-4 stacked kinetic rows."""
        n = len(words)
        if n <= 4:
            return [[w] for w in words]

        rows: List[List[Word]] = []
        idx = 0
        target_rows = 3 if n <= 6 else 4
        while idx < n:
            remaining_words = n - idx
            remaining_rows = max(1, target_rows - len(rows))
            take = max(1, math.ceil(remaining_words / remaining_rows))
            # Keep especially long hero words solo if possible.
            if take > 1 and len(words[idx].text) >= 7:
                take = 1
            rows.append(words[idx : idx + take])
            idx += take
        return rows

    def _draw_kinetic_line(
        self,
        painter: QPainter,
        line: Line,
        center_pos: QPointF,
        global_scale: float = 1.0,
        global_alpha: float = 1.0,
        progressive: bool = True,
    ) -> None:
        """Draw stacked bold kinetic typography with tilted pills & inline word badges."""
        if not line.words or global_alpha <= 0.01:
            return

        rows = self._group_words_into_rows(line.words)
        num_rows = len(rows)
        accent = QColor(self._settings.star_color_hex)
        line_tint = QColor(self._settings.line_color_hex)
        hero_white = QColor(
            min(255, 238 + accent.red() // 15),
            min(255, 236 + accent.green() // 15),
            min(255, 240 + accent.blue() // 15),
        )

        # Pick which row gets hero scale (center row) vs pill highlight (active or punchline row).
        hero_row_idx = num_rows // 2 if num_rows >= 3 else 0
        active_row_idx = 0
        for r_idx, row in enumerate(rows):
            if any(w.start_ms <= self._progress_ms for w in row):
                active_row_idx = r_idx

        font_mult = self._font_scale_multiplier() * global_scale
        base_unit = min(self.width(), self.height()) * 0.072 * font_mult

        row_specs: List[Tuple[List[Word], str, float, float, int, Optional[str]]] = []
        total_height = 0.0

        for r_idx, row in enumerate(rows):
            row_start = row[0].start_ms
            if progressive and self._progress_ms < row_start:
                continue

            row_text = " ".join(w.text for w in row)
            is_active = r_idx == active_row_idx
            is_hero = r_idx == hero_row_idx
            is_pill = (r_idx == num_rows - 1 and num_rows >= 2 and is_active) or (
                is_active and not is_hero and num_rows >= 2
            )

            if is_hero and not is_pill:
                pt_size = max(20, int(round(base_unit * 1.48)))
            elif is_pill:
                pt_size = max(16, int(round(base_unit * 0.88)))
            else:
                pt_size = max(16, int(round(base_unit * 0.96)))

            # Deterministic subtle tilt matching kinetic typography (-3deg .. +2.5deg).
            word_seed = sum(ord(c) for c in row_text) + r_idx * 17
            tilt = ((word_seed % 11) - 5.5) * 0.45
            if is_pill:
                tilt = -2.4

            glyph: Optional[str] = None
            for w in row:
                g = match_word_glyph(w.text)
                if g:
                    glyph = g
                    break

            elapsed_ms = max(0, self._progress_ms - row_start)
            pop_t = min(1.0, elapsed_ms / 180.0) if progressive else 1.0
            # Subtle overshoot curve on word arrival.
            pop_scale = 0.86 + 0.14 * (1.0 - (1.0 - pop_t) ** 3) if pop_t < 1.0 else 1.0

            font = QFont("Segoe UI", pt_size, QFont.Black if is_hero else QFont.Bold)
            fm = QFontMetricsF(font)
            row_h = fm.height() * (1.04 if is_pill else 0.94)
            total_height += row_h
            row_specs.append((row, row_text, tilt, pop_scale * pop_t, pt_size, glyph))

        if not row_specs:
            return

        y_cursor = center_pos.y() - total_height * 0.5
        painter.save()
        painter.setOpacity(max(0.0, min(1.0, global_alpha)))

        for idx_in_vis, (row, row_text, tilt, anim_factor, pt_size, glyph) in enumerate(row_specs):
            r_idx = rows.index(row)
            is_hero = r_idx == hero_row_idx
            is_active = r_idx == active_row_idx
            is_pill = (r_idx == num_rows - 1 and num_rows >= 2 and is_active) or (
                is_active and not is_hero and num_rows >= 2
            )

            font = QFont("Segoe UI", pt_size, QFont.Black if is_hero else QFont.Bold)
            fm = QFontMetricsF(font)
            text_w = fm.horizontalAdvance(row_text)
            row_h = fm.height() * (1.04 if is_pill else 0.94)
            icon_size = pt_size * 0.88 if glyph else 0.0
            icon_gap = pt_size * 0.28 if glyph else 0.0
            total_row_w = text_w + (icon_gap + icon_size if glyph else 0.0)

            row_center = QPointF(center_pos.x(), y_cursor + row_h * 0.5)
            y_cursor += row_h

            painter.save()
            painter.translate(row_center)
            painter.rotate(tilt)
            local_scale = 0.88 + 0.12 * anim_factor
            painter.scale(local_scale, local_scale)

            text_left = -total_row_w * 0.5
            text_baseline = fm.ascent() - fm.height() * 0.5

            if is_pill:
                pad_x = pt_size * 0.36
                pad_y = pt_size * 0.14
                pill_rect = QRectF(
                    text_left - pad_x,
                    -fm.height() * 0.44 - pad_y * 0.3,
                    text_w + pad_x * 2.0,
                    fm.height() * 0.88 + pad_y * 0.7,
                )
                pill_path = QPainterPath()
                pill_path.addRoundedRect(pill_rect, 7.0, 7.0)
                painter.fillPath(pill_path, accent)

                painter.setFont(font)
                painter.setPen(QColor(255, 255, 255, 252))
                painter.drawText(QPointF(text_left, text_baseline), row_text)
            else:
                text_path = QPainterPath()
                text_path.addText(QPointF(text_left, text_baseline), font, row_text)
                if is_hero or is_active:
                    stroker = QPainterPathStroker()
                    stroker.setWidth(max(4.0, pt_size * 0.14))
                    glow_col = QColor(accent.red(), accent.green(), accent.blue(), 68 if is_hero else 42)
                    painter.fillPath(stroker.createStroke(text_path), glow_col)

                fill_col = hero_white if is_hero else (
                    QColor(250, 246, 252) if is_active else QColor(line_tint.lighter(135))
                )
                painter.fillPath(text_path, fill_col)

            if glyph:
                glyph_x = text_left + text_w + (pt_size * 0.38 if is_pill else icon_gap) + icon_size * 0.5
                glyph_center = QPointF(glyph_x, -fm.height() * 0.04)
                draw_lyric_glyph(
                    painter,
                    glyph,
                    glyph_center,
                    icon_size,
                    accent,
                    tilt_deg=-tilt * 0.5,
                )

            painter.restore()

        painter.restore()

    def _render_kinetic_stack_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        bg_alpha = int(255 * (self._settings.background_opacity / 100.0))
        painter.fillRect(self.rect(), QColor(14, 14, 18, bg_alpha))

        c_primary = QColor(self._settings.border_primary_hex)
        ambient = QRadialGradient(QPointF(w * 0.5, h * 0.5), max(w, h) * 0.52)
        ambient.setColorAt(0.0, QColor(c_primary.red(), c_primary.green(), c_primary.blue(), int(22 * bg_alpha / 255)))
        ambient.setColorAt(1.0, QColor(10, 10, 14, 0))
        painter.fillRect(self.rect(), ambient)

        self._draw_beat_glow(painter, w, h)

        if self._line and self._line.words:
            self._draw_kinetic_line(
                painter,
                self._line,
                QPointF(w * 0.5, h * 0.49),
                global_scale=1.0,
                global_alpha=1.0,
                progressive=True,
            )

    # ------------------------------------------------------------------
    # Mode 3: Album Art Backdrop + Bottom-to-Middle Floating Kinetic Lyrics
    # ------------------------------------------------------------------

    def _ensure_blurred_album_art(self, w: int, h: int) -> Optional[QPixmap]:
        if self._raw_album_art is None or w <= 0 or h <= 0:
            return None
        if self._blurred_art_pixmap is not None and self._blurred_art_size == (w, h):
            return self._blurred_art_pixmap

        # Cover-crop to screen aspect, then two-stage smooth blur for zero pixelation.
        scaled = self._raw_album_art.scaled(
            w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        crop_x = max(0, (scaled.width() - w) // 2)
        crop_y = max(0, (scaled.height() - h) // 2)
        cropped = scaled.copy(crop_x, crop_y, w, h)

        blur_w = max(48, w // 18)
        blur_h = max(27, h // 18)
        soft = cropped.scaled(blur_w, blur_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        mid = soft.scaled(max(128, w // 6), max(72, h // 6), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        final_img = mid.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

        self._blurred_art_pixmap = QPixmap.fromImage(final_img)
        self._blurred_art_size = (w, h)
        return self._blurred_art_pixmap

    def _render_album_kinetic_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        bg_opacity = self._settings.background_opacity / 100.0

        painter.fillRect(self.rect(), QColor(8, 10, 16, int(255 * bg_opacity)))

        art_pix = self._ensure_blurred_album_art(w, h)
        if art_pix is not None:
            t_sec = self._progress_ms / 1000.0
            breathe = 1.04 + 0.035 * math.sin(t_sec * 0.45)
            painter.save()
            painter.setOpacity(bg_opacity)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.translate(w * 0.5, h * 0.5)
            painter.scale(breathe, breathe)
            painter.drawPixmap(QRectF(-w * 0.5, -h * 0.5, float(w), float(h)), art_pix, QRectF(art_pix.rect()))
            painter.restore()
        else:
            c1 = QColor(self._settings.border_primary_hex)
            c2 = QColor(self._settings.border_secondary_hex)
            fallback = QRadialGradient(QPointF(w * 0.42, h * 0.45), max(w, h) * 0.65)
            fallback.setColorAt(0.0, QColor(c1.red(), c1.green(), c1.blue(), int(125 * bg_opacity)))
            fallback.setColorAt(0.55, QColor(c2.red(), c2.green(), c2.blue(), int(70 * bg_opacity)))
            fallback.setColorAt(1.0, QColor(8, 10, 16, int(245 * bg_opacity)))
            painter.fillRect(self.rect(), fallback)

        # Dark moody scrim + vignette so floating typography stays crisp over bright album covers.
        painter.fillRect(self.rect(), QColor(8, 10, 16, int(125 * bg_opacity)))
        vignette = QRadialGradient(QPointF(w * 0.5, h * 0.5), max(w, h) * 0.68)
        vignette.setColorAt(0.35, QColor(0, 0, 0, 0))
        vignette.setColorAt(1.0, QColor(4, 5, 10, int(175 * bg_opacity)))
        painter.fillRect(self.rect(), vignette)

        self._draw_beat_glow(painter, w, h)

        # Render collapsing outgoing sentence if still within 320ms handoff window.
        if self._prev_line is not None and self._prev_line is not self._line:
            handoff_ms = self._progress_ms - self._prev_line_fade_start_ms
            if 0 <= handoff_ms < 320:
                t_out = handoff_ms / 320.0
                ease_out = t_out * t_out
                y_out = h * (0.48 - 0.14 * ease_out)
                scale_out = 1.04 - 0.38 * ease_out
                alpha_out = 1.0 - ease_out
                self._draw_kinetic_line(
                    painter,
                    self._prev_line,
                    QPointF(w * 0.5, y_out),
                    global_scale=scale_out,
                    global_alpha=alpha_out,
                    progressive=False,
                )

        if not self._line or not self._line.words:
            return

        span = max(self._line.end_ms - self._line.start_ms, 400)
        frac = max(0.0, min(1.0, (self._progress_ms - self._line.start_ms) / span))

        # Float bottom -> middle growing larger, then gently collapse as next line nears.
        if frac < 0.78:
            rise_t = min(1.0, frac / 0.56)
            rise_ease = 1.0 - (1.0 - rise_t) ** 3
            y_pos = h * (0.79 - 0.31 * rise_ease)
            scale = 0.62 + 0.44 * rise_ease
            alpha = min(1.0, frac / 0.14) if frac < 0.14 else 1.0
        else:
            exit_t = (frac - 0.78) / 0.22
            exit_ease = exit_t * exit_t
            y_pos = h * (0.48 - 0.11 * exit_ease)
            scale = 1.06 - 0.30 * exit_ease
            alpha = 1.0 - 0.65 * exit_ease

        self._draw_kinetic_line(
            painter,
            self._line,
            QPointF(w * 0.5, y_pos),
            global_scale=scale,
            global_alpha=alpha,
            progressive=True,
        )

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        renderer = self._renderers.get(
            self._settings.animation_id, self._render_constellation_mode
        )
        renderer(painter)
