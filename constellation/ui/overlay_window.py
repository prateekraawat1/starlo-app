"""
Translucent, click-through, always-on-top overlay that renders live Spotify
lyrics across multiple extensible animation modes:
  - Constellation Stars (4-pointed sparkle stars + Beat Glow)
  - Kinetic Stack (stacked dynamic typography + tilted highlight banners + icons)
  - Album Art Float (blurred album artwork backdrop + bottom-to-middle float)
  - Karaoke Flow (Apple-Music-style multi-line scrolling lyrics)
  - Minimal Subtitles (bottom-anchored frosted glass capsule)
"""
from __future__ import annotations

from bisect import bisect_right
from collections import OrderedDict
from dataclasses import replace
import math
import random
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QElapsedTimer, Qt, QPointF, QRectF
from PySide6.QtGui import (
    QBrush,
    QColor,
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
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsBlurEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QWidget,
)

from constellation.config.models import AppearanceSettings
from constellation.services.lyrics_service import Line, Word
from constellation.ui.beat_glow import BeatGlowRenderer
from constellation.ui.beat_visualizer import BeatVisualizerRenderer
from constellation.ui.control_pill import OverlayControlPill
from constellation.ui.progress_bar import draw_mini_equalizer, paint_progress_with_timestamps
from constellation.ui.themes import (
    contrast_text_color,
    draw_lyric_glyph,
    match_word_emoji,
    match_word_glyph,
    sparkle_star_path,
)

__all__ = ["ConstellationOverlay", "OverlayControlPill"]


class ConstellationOverlay(QWidget):
    """Click-through fullscreen overlay with extensible lyric animation strategies."""

    def __init__(self, settings: Optional[AppearanceSettings] = None):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

        self._settings = settings or AppearanceSettings()
        self._target_screen_index: int = self._settings.target_screen_index
        self._sync_screen_geometry()

        self._beat_glow = BeatGlowRenderer(self._settings)
        self._beat_visualizer = BeatVisualizerRenderer(self._settings)
        self._line: Optional[Line] = None
        self._all_lines: List[Line] = []
        self._prev_line: Optional[Line] = None
        self._prev_points: List[QPointF] = []
        self._prev_line_fade_start_ms: int = 0
        self._progress_ms: int = 0
        self._last_progress_ms: int = 0
        self._points: List[QPointF] = []

        self._raw_album_art: Optional[QImage] = None
        self._blurred_art_pixmap: Optional[QPixmap] = None
        self._prev_blurred_art_pixmap: Optional[QPixmap] = None
        self._art_fade_timer = QElapsedTimer()
        self._card_art_pixmap: Optional[QPixmap] = None
        self._blurred_art_size: Tuple[int, int, float] = (0, 0, 1.0)
        self._vignette_pixmap: Optional[QPixmap] = None
        self._vignette_key: Tuple[int, int, int] = (0, 0, -1)
        self._ambient_timer = QElapsedTimer()
        self._ambient_timer.start()
        self._prev_line_fade_timer = QElapsedTimer()
        self._prev_line_exit_pose: Tuple[float, float, float] = (0.48, 1.04, 1.0)

        self._track_name: str = ""
        self._artist_name: str = ""
        self._is_synced: bool = True
        self._is_instrumental: bool = False
        self._duration_ms: int = 0
        self._is_playing: bool = False
        self._track_progress_ms: Optional[int] = None
        self._track_card_timer = QElapsedTimer()

        self._album_palette_override: Optional[Tuple[str, str, str, str]] = None
        self._idle_fade: float = 1.0
        self._bottom_dock_clearance_px: int = 0
        self._karaoke_scroll_pos: float = 0.0
        self._karaoke_wrap_cache: Dict[Tuple[int, int, int], List[List[Word]]] = {}
        self._text_path_cache: OrderedDict[
            Tuple[str, int, int, float], Tuple[QPainterPath, QPainterPath]
        ] = OrderedDict()
        self._bg_stars_pixmap: Optional[QPixmap] = None
        self._bg_stars_key: Tuple[int, int, int] = (0, 0, -1)

        # Cached theme colors & fonts rebuilt only when appearance changes.
        self._c_primary = QColor()
        self._c_secondary = QColor()
        self._c_star = QColor()
        self._c_line = QColor()
        self._pill_text_color = QColor()
        self._hero_white = QColor()
        self._active_font = QFont()
        self._past_font = QFont()
        self._karaoke_active_font = QFont()
        self._karaoke_near_font = QFont()
        self._karaoke_far_font = QFont()
        self._minimal_main_font = QFont()
        self._minimal_sub_font = QFont()
        self._card_title_font = QFont("Segoe UI Variable", 10, QFont.Bold)
        self._card_artist_font = QFont("Segoe UI Variable", 9, QFont.Medium)
        self._card_time_font = QFont("Segoe UI Variable", 8, QFont.DemiBold)
        self._badge_font = QFont()
        self._sync_cached_theme()

        # Strategy registry for lyric animations.
        self._renderers: Dict[str, Callable[[QPainter], None]] = {
            "constellation": self._render_constellation_mode,
            "kinetic_stack": self._render_kinetic_stack_mode,
            "album_kinetic": self._render_album_kinetic_mode,
            "karaoke_flow": self._render_karaoke_flow_mode,
            "minimal_subtitles": self._render_minimal_subtitles_mode,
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

    def _target_screen(self):
        screens = QApplication.screens()
        if screens:
            idx = max(0, min(len(screens) - 1, self._target_screen_index))
            return screens[idx]
        return QApplication.primaryScreen()

    def _sync_screen_geometry(self) -> None:
        screen = self._target_screen()
        if screen:
            geo = screen.geometry()
            if self.geometry() != geo:
                self.setGeometry(geo)

    def _effective_settings(self) -> AppearanceSettings:
        if self._album_palette_override is None:
            return self._settings
        p_hex, s_hex, st_hex, ln_hex = self._album_palette_override
        return replace(
            self._settings,
            border_primary_hex=p_hex,
            border_secondary_hex=s_hex,
            star_color_hex=st_hex,
            line_color_hex=ln_hex,
        )

    def _sync_cached_theme(self) -> None:
        eff = self._effective_settings()
        self._c_primary = QColor(eff.border_primary_hex)
        self._c_secondary = QColor(eff.border_secondary_hex)
        self._c_star = QColor(eff.star_color_hex)
        self._c_line = QColor(eff.line_color_hex)
        self._pill_text_color = contrast_text_color(self._c_star)
        self._hero_white = QColor(
            min(255, 238 + self._c_star.red() // 15),
            min(255, 236 + self._c_star.green() // 15),
            min(255, 240 + self._c_star.blue() // 15),
        )
        mult = self._font_scale_multiplier()
        self._active_font = QFont("Segoe UI", int(round(24 * mult)), QFont.Bold)
        self._past_font = QFont("Segoe UI", int(round(11 * mult)), QFont.DemiBold)
        self._karaoke_active_font = QFont("Segoe UI Variable", max(20, int(round(28 * mult))), QFont.Bold)
        self._karaoke_near_font = QFont("Segoe UI Variable", max(15, int(round(20 * mult))), QFont.DemiBold)
        self._karaoke_far_font = QFont("Segoe UI Variable", max(13, int(round(16 * mult))), QFont.Medium)
        self._minimal_main_font = QFont("Segoe UI", max(14, int(round(20 * mult))), QFont.Bold)
        self._minimal_sub_font = QFont("Segoe UI", max(10, int(round(12 * mult))), QFont.DemiBold)
        self._badge_font = QFont("Segoe UI Variable", max(11, int(round(13 * mult))), QFont.DemiBold)
        self._karaoke_wrap_cache.clear()
        self._text_path_cache.clear()

    def set_appearance(self, settings: AppearanceSettings) -> None:
        self._settings = settings
        if not settings.album_sync_colors:
            self._album_palette_override = None
        if self._target_screen_index != settings.target_screen_index:
            self._target_screen_index = settings.target_screen_index
            self._sync_screen_geometry()
        eff = self._effective_settings()
        self._beat_glow.set_appearance(eff)
        self._beat_visualizer.set_appearance(eff)
        if not settings.audio_reactive_beat:
            self._beat_glow.set_audio_levels(0.0, 0.0, False)
            self._beat_visualizer.set_audio_levels(0.0, (), False)
        self._sync_cached_theme()
        self.update()

    def set_audio_levels(
        self,
        bass: float,
        beat_pulse: float,
        bands: tuple[float, ...],
        active: bool,
    ) -> None:
        """Supply live WASAPI audio beat energy & FFT bands to overlay visualizers."""
        use_audio = bool(active) and self._settings.audio_reactive_beat
        self._beat_glow.set_audio_levels(bass, beat_pulse, use_audio)
        self._beat_visualizer.set_audio_levels(beat_pulse, bands, use_audio)

    def set_lines(self, lines: List[Line]) -> None:
        """Provide the full synced track lines for multi-line modes and tempo estimation."""
        self._all_lines = list(lines)
        self._karaoke_wrap_cache.clear()
        self._karaoke_scroll_pos = 0.0
        bpm = BeatGlowRenderer.estimate_tempo_bpm(self._all_lines)
        self._beat_glow.set_tempo_bpm(bpm)
        self._beat_visualizer.set_tempo_bpm(bpm)
        self.update()

    def set_track_info(
        self,
        track_name: str,
        artist_name: str,
        is_synced: bool = True,
        is_instrumental: bool = False,
    ) -> None:
        """Update track metadata and instrumental/sync flags for overlay badges and cover card."""
        clean_track = track_name.strip()
        clean_artist = artist_name.strip()
        if clean_track and (clean_track, clean_artist) != (self._track_name, self._artist_name):
            self._track_card_timer.restart()
        self._track_name = clean_track
        self._artist_name = clean_artist
        self._is_synced = bool(is_synced)
        self._is_instrumental = bool(is_instrumental)
        self.update()

    def set_playback_meta(
        self,
        duration_ms: int,
        is_playing: bool,
        track_progress_ms: Optional[int] = None,
    ) -> None:
        """Update track duration, playing state, and unshifted playback position."""
        self._duration_ms = max(0, int(duration_ms))
        self._is_playing = bool(is_playing)
        self._track_progress_ms = (
            max(0, int(track_progress_ms)) if track_progress_ms is not None else None
        )

    def set_album_palette(self, palette: Optional[Tuple[str, str, str, str]]) -> None:
        """Temporarily override overlay colors with album palette, or pass None to restore."""
        self._album_palette_override = palette
        eff = self._effective_settings()
        self._beat_glow.set_appearance(eff)
        self._beat_visualizer.set_appearance(eff)
        if not eff.audio_reactive_beat:
            self._beat_glow.set_audio_levels(0.0, 0.0, False)
            self._beat_visualizer.set_audio_levels(0.0, (), False)
        self._sync_cached_theme()
        self.update()

    def set_audio_levels(
        self,
        bass: float,
        beat_pulse: float,
        bands: tuple[float, ...],
        active: bool,
    ) -> None:
        """Supply live WASAPI audio beat energy & FFT bands to overlay visualizers."""
        use_audio = bool(active) and self._settings.audio_reactive_beat
        self._beat_glow.set_audio_levels(bass, beat_pulse, use_audio)
        self._beat_visualizer.set_audio_levels(beat_pulse, bands, use_audio)

    def set_idle_fade(self, factor: float) -> None:
        """Set overall overlay opacity multiplier clamped to [0.0, 1.0]."""
        self._idle_fade = max(0.0, min(1.0, float(factor)))
        self.update()

    def set_bottom_dock_clearance(self, clearance_px: int) -> None:
        """Reserve bottom-center space for PlaybackControlCenter so lyrics & cards never collide."""
        new_val = max(0, int(clearance_px))
        if new_val != self._bottom_dock_clearance_px:
            self._bottom_dock_clearance_px = new_val
            self.update()

    def set_target_screen(self, screen_index: int) -> None:
        """Move and resize the overlay onto the target display screen."""
        self._target_screen_index = max(0, int(screen_index))
        self._sync_screen_geometry()
        self.update()

    def set_album_art(self, image: Optional[QImage]) -> None:
        """Update the current song's album artwork and rebuild blurred backdrop cache."""
        if self._blurred_art_pixmap is not None:
            self._prev_blurred_art_pixmap = self._blurred_art_pixmap
            self._art_fade_timer.restart()
        else:
            self._prev_blurred_art_pixmap = None

        self._raw_album_art = image if (image is not None and not image.isNull()) else None
        self._blurred_art_pixmap = None
        self._blurred_art_size = (0, 0, 1.0)
        if self._raw_album_art is not None:
            thumb = self._raw_album_art.scaled(192, 192, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._card_art_pixmap = QPixmap.fromImage(thumb)
        else:
            self._card_art_pixmap = None
        self.update()

    def set_state(self, line: Optional[Line], progress_ms: int) -> None:
        if line is not self._line:
            if self._line is not None:
                self._prev_line = self._line
                self._prev_points = list(self._points)
                self._prev_line_fade_start_ms = progress_ms
                self._prev_line_exit_pose = self._album_line_pose(self._line, self._progress_ms)
                self._prev_line_fade_timer.restart()
            self._beat_glow.reset_line_seed(line)
            self._points = (
                self._word_positions(line.words, self.width(), self.height())
                if line
                else []
            )

        self._beat_glow.update_lobes(
            line, progress_ms, self._last_progress_ms, self._settings.border_mode
        )
        self._line = line
        self._progress_ms = progress_ms

        # Smoothly advance karaoke scroll position toward active line index.
        if self._all_lines and self._settings.animation_id == "karaoke_flow":
            target_idx = float(max(0, self._active_line_index(self._all_lines)))
            dt_ms = progress_ms - self._last_progress_ms
            if dt_ms <= 0 or dt_ms > 1500:
                self._karaoke_scroll_pos = target_idx
            else:
                blend = 1.0 - math.exp(-dt_ms / 145.0)
                self._karaoke_scroll_pos += (target_idx - self._karaoke_scroll_pos) * blend

        self._last_progress_ms = progress_ms
        self.update()

    def showEvent(self, event) -> None:
        self._sync_screen_geometry()
        super().showEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._blurred_art_pixmap = None
        self._vignette_pixmap = None
        self._bg_stars_pixmap = None
        self._karaoke_wrap_cache.clear()
        if self._line:
            self._points = self._word_positions(
                self._line.words, self.width(), self.height()
            )

    # ------------------------------------------------------------------
    # Constellation Layout Helpers
    # ------------------------------------------------------------------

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

        cx, cy = rect_width * 0.5, rect_height * 0.48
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

        safe_x_margin = min(140.0, rect_width * 0.14)
        safe_top = max(76.0, rect_height * 0.10)  # Keep clear of top-right OverlayControlPill
        safe_bottom = min(rect_height - 90.0, rect_height * 0.88)
        return [
            QPointF(
                max(safe_x_margin, min(rect_width - safe_x_margin, p.x() + offset_x)),
                max(safe_top, min(safe_bottom, p.y() + offset_y)),
            )
            for p in points
        ]

    def _draw_beat_layers(self, painter: QPainter, w: int, h: int) -> None:
        eff = self._effective_settings()
        self._beat_glow.draw(painter, w, h, self._line, self._progress_ms, eff)
        self._beat_visualizer.draw(painter, w, h, self._line, self._progress_ms, eff)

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

    def _ensure_bg_stars_pixmap(self, w: int, h: int, bg_alpha: int) -> QPixmap:
        key = (w, h, bg_alpha)
        if self._bg_stars_pixmap is not None and self._bg_stars_key == key:
            return self._bg_stars_pixmap
        pix = QPixmap(w, h)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for x_ratio, y_ratio, radius, alpha, color in self._background_stars:
            star_color = QColor(color)
            star_color.setAlpha(int((alpha // 3) * (bg_alpha / 255)))
            p.setBrush(star_color)
            p.drawEllipse(QPointF(x_ratio * w, y_ratio * h), radius, radius)
        p.end()
        self._bg_stars_pixmap = pix
        self._bg_stars_key = key
        return pix

    def _cached_text_paths(
        self, text: str, font: QFont, stroke_width: float
    ) -> Tuple[QPainterPath, QPainterPath]:
        key = (text, font.pointSize(), int(font.weight()), round(stroke_width, 1))
        if key in self._text_path_cache:
            self._text_path_cache.move_to_end(key)
            return self._text_path_cache[key]
        text_path = QPainterPath()
        text_path.addText(QPointF(0.0, 0.0), font, text)
        stroker = QPainterPathStroker()
        stroker.setWidth(stroke_width)
        stroke_path = stroker.createStroke(text_path)
        if len(self._text_path_cache) >= 64:
            self._text_path_cache.popitem(last=False)
        self._text_path_cache[key] = (text_path, stroke_path)
        return text_path, stroke_path

    def _render_constellation_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        bg_alpha = int(255 * (self._settings.background_opacity / 100.0))
        painter.fillRect(self.rect(), QColor(3, 5, 11, bg_alpha))

        c_primary = self._c_primary
        nebula = QRadialGradient(QPointF(w * 0.5, h * 0.48), max(w, h) * 0.42)
        nebula.setColorAt(0.0, QColor(c_primary.red(), c_primary.green(), c_primary.blue(), int(32 * bg_alpha / 255)))
        nebula.setColorAt(1.0, QColor(4, 10, 28, 0))
        painter.fillRect(self.rect(), nebula)

        painter.drawPixmap(0, 0, self._ensure_bg_stars_pixmap(w, h, bg_alpha))

        self._draw_beat_layers(painter, w, h)

        if not self._settings.show_lyrics:
            if self._bottom_dock_clearance_px == 0:
                self._draw_album_info_card(painter, w, h)
            return

        self._draw_constellation_fade_out(painter)

        if not self._line or not self._line.words:
            if self._is_instrumental and not self._all_lines:
                self._draw_instrumental_badge(painter, w, h, center_y=h * 0.5)
            if self._bottom_dock_clearance_px == 0:
                self._draw_album_info_card(painter, w, h)
            return

        points = self._points
        c_star = self._c_star
        c_line = self._c_line

        traveling_index = None
        traveling_end = None
        traveling_ease = 0.0

        upcoming_line_pen = QPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 38), 1.0, Qt.DotLine)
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
            else:
                painter.setPen(upcoming_line_pen)
                painter.drawLine(points[i], points[i + 1])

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
        base_reticle = 22.0 * mult
        upcoming_reticle_pen = QPen(QColor(c_star.red(), c_star.green(), c_star.blue(), 38), 1.0, Qt.DotLine)
        upcoming_star_brush = QColor(c_star.red(), c_star.green(), c_star.blue(), 38)

        for word, point in zip(self._line.words, points):
            reached = self._progress_ms >= word.start_ms
            active = word.start_ms <= self._progress_ms < word.end_ms
            if not reached:
                painter.setBrush(Qt.NoBrush)
                painter.setPen(upcoming_reticle_pen)
                painter.drawEllipse(point, 8.5 * mult, 8.5 * mult)
                painter.setPen(Qt.NoPen)
                painter.setBrush(upcoming_star_brush)
                painter.drawPath(sparkle_star_path(point, 4.8 * mult, pinch=0.09))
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

                painter.setFont(self._active_font)
                fm = painter.fontMetrics()
                text_w = fm.horizontalAdvance(word.text)
                text_origin = QPointF(
                    point.x() - text_w * 0.5,
                    point.y() + reticle_r + 6.0 + fm.ascent(),
                )
                text_path, stroke_path = self._cached_text_paths(word.text, self._active_font, 5.5)
                painter.save()
                painter.translate(text_origin)
                painter.fillPath(
                    stroke_path,
                    QColor(c_star.red(), c_star.green(), c_star.blue(), int(28 + 26 * reveal)),
                )
                painter.fillPath(text_path, c_star)
                painter.restore()
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(c_star.red(), c_star.green(), c_star.blue(), 36))
                painter.drawEllipse(point, 9.0, 9.0)
                painter.setBrush(QColor(min(255, c_star.red() + 45), min(255, c_star.green() + 45), min(255, c_star.blue() + 35), 220))
                painter.drawPath(sparkle_star_path(point, 7.2, pinch=0.08))
                painter.setBrush(QColor(238, 246, 255, 235))
                painter.drawPath(sparkle_star_path(point, 3.6, pinch=0.10))

                painter.setFont(self._past_font)
                painter.setPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 205))
                label_rect = QRectF(point.x() - 150.0, point.y() + 8.0, 300.0, 26.0)
                painter.drawText(label_rect, Qt.AlignHCenter | Qt.AlignTop, word.text)

        if self._bottom_dock_clearance_px == 0:
            self._draw_album_info_card(painter, w, h)

    def _draw_constellation_fade_out(self, painter: QPainter) -> None:
        if (
            self._prev_line is None
            or self._prev_line is self._line
            or not self._prev_points
        ):
            return
        handoff_ms = self._progress_ms - self._prev_line_fade_start_ms
        glow_alpha = self._last_word_glow_alpha(handoff_ms)
        if not (0 <= handoff_ms < 250) and glow_alpha <= 0.0:
            return

        c_star = self._c_star
        c_line = self._c_line
        if 0 <= handoff_ms < 250:
            fade_alpha = max(0.0, 1.0 - (handoff_ms / 250.0))
            painter.save()
            painter.setOpacity(painter.opacity() * fade_alpha)
            painter.setPen(QPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 150), 1.0))
            for i in range(len(self._prev_points) - 1):
                painter.drawLine(self._prev_points[i], self._prev_points[i + 1])

            painter.setFont(self._past_font)
            for word, point in zip(self._prev_line.words, self._prev_points):
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(c_star.red(), c_star.green(), c_star.blue(), 190))
                painter.drawPath(sparkle_star_path(point, 6.2, pinch=0.08))
                painter.setPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 180))
                label_rect = QRectF(point.x() - 140.0, point.y() + 8.0, 280.0, 24.0)
                painter.drawText(label_rect, Qt.AlignHCenter | Qt.AlignTop, word.text)
            painter.restore()

        if glow_alpha > 0.0:
            point = self._prev_points[-1]
            glow_radius = 30.0 * self._font_scale_multiplier()
            halo = QRadialGradient(point, glow_radius)
            halo.setColorAt(
                0.0,
                QColor(c_star.red(), c_star.green(), c_star.blue(), int(90 * glow_alpha)),
            )
            halo.setColorAt(
                0.48,
                QColor(c_star.red(), c_star.green(), c_star.blue(), int(38 * glow_alpha)),
            )
            halo.setColorAt(1.0, QColor(c_star.red(), c_star.green(), c_star.blue(), 0))
            painter.save()
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(point, glow_radius, glow_radius)
            painter.restore()

    @staticmethod
    def _last_word_glow_alpha(handoff_ms: int) -> float:
        if handoff_ms < 0 or handoff_ms >= 520:
            return 0.0
        remaining = 1.0 - handoff_ms / 520.0
        return remaining * remaining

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
        if not line.words or global_alpha <= 0.01 or global_scale <= 0.01:
            return

        rows = self._group_words_into_rows(line.words)
        num_rows = len(rows)
        accent = self._c_star
        line_tint = self._c_line
        hero_white = self._hero_white

        hero_row_idx = num_rows // 2 if num_rows >= 3 else 0
        active_row_idx = 0
        for r_idx, row in enumerate(rows):
            if any(w.start_ms <= self._progress_ms for w in row):
                active_row_idx = r_idx

        # Keep base font point sizes invariant across global_scale so animations scale
        # sub-pixel smoothly via painter transforms and hit _text_path_cache every frame.
        font_mult = self._font_scale_multiplier()
        base_unit = min(self.width(), self.height()) * 0.072 * font_mult

        row_specs: List[
            Tuple[
                str,
                float,
                float,
                int,
                Optional[str],
                Optional[str],
                QFont,
                QFontMetricsF,
                float,
                bool,
                bool,
                bool,
                int,
            ]
        ] = []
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

            word_seed = sum(ord(c) for c in row_text) + r_idx * 17
            tilt = -2.4 if is_pill else ((word_seed % 11) - 5.5) * 0.45

            emoji: Optional[str] = None
            glyph: Optional[str] = None
            for w in row:
                emoji = match_word_emoji(w.text)
                if emoji:
                    break
            if not emoji:
                for w in row:
                    glyph = match_word_glyph(w.text)
                    if glyph:
                        break

            elapsed_ms = max(0, self._progress_ms - row_start)
            pop_t = min(1.0, elapsed_ms / 180.0) if progressive else 1.0
            local_scale = 0.86 + 0.14 * (1.0 - (1.0 - pop_t) ** 3) if pop_t < 1.0 else 1.0

            font = QFont("Segoe UI", pt_size, QFont.Black if is_hero else QFont.Bold)
            fm = QFontMetricsF(font)
            row_h = fm.height() * (1.04 if is_pill else 0.94)
            total_height += row_h
            row_specs.append(
                (
                    row_text,
                    tilt,
                    local_scale,
                    pt_size,
                    glyph,
                    emoji,
                    font,
                    fm,
                    row_h,
                    is_hero,
                    is_active,
                    is_pill,
                    elapsed_ms,
                )
            )

        if not row_specs:
            return

        y_cursor = -total_height * 0.5
        painter.save()
        painter.setOpacity(painter.opacity() * max(0.0, min(1.0, global_alpha)))
        painter.translate(center_pos)
        if abs(global_scale - 1.0) > 1e-4:
            painter.scale(global_scale, global_scale)

        for (
            row_text,
            tilt,
            local_scale,
            pt_size,
            glyph,
            emoji,
            font,
            fm,
            row_h,
            is_hero,
            is_active,
            is_pill,
            elapsed_ms,
        ) in row_specs:
            text_w = fm.horizontalAdvance(row_text)
            has_badge = bool(glyph or emoji)
            icon_size = pt_size * 0.88 if has_badge else 0.0
            icon_gap = pt_size * 0.28 if has_badge else 0.0
            total_row_w = text_w + (icon_gap + icon_size if has_badge else 0.0)

            row_center = QPointF(0.0, y_cursor + row_h * 0.5)
            y_cursor += row_h

            painter.save()
            painter.translate(row_center)
            painter.rotate(tilt)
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
                painter.setPen(self._pill_text_color)
                painter.drawText(QPointF(text_left, text_baseline), row_text)
            else:
                text_path, stroke_path = self._cached_text_paths(
                    row_text, font, max(4.0, pt_size * 0.14)
                )
                painter.save()
                painter.translate(text_left, text_baseline)
                if is_hero or is_active:
                    glow_col = QColor(accent.red(), accent.green(), accent.blue(), 68 if is_hero else 42)
                    painter.fillPath(stroke_path, glow_col)

                fill_col = hero_white if is_hero else (
                    QColor(250, 246, 252) if is_active else QColor(line_tint.lighter(135))
                )
                painter.fillPath(text_path, fill_col)
                painter.restore()

            if has_badge:
                glyph_x = text_left + text_w + (pt_size * 0.38 if is_pill else icon_gap) + icon_size * 0.5
                glyph_center = QPointF(glyph_x, -fm.height() * 0.04)
                glyph_t = min(1.0, elapsed_ms / 240.0) if progressive else 1.0
                glyph_ease = 1.0 - (1.0 - glyph_t) ** 3
                glyph_scale = 0.65 + 0.35 * glyph_ease
                glyph_alpha = 0.25 + 0.75 * glyph_ease
                painter.save()
                painter.translate(glyph_center)
                painter.scale(glyph_scale, glyph_scale)
                painter.setOpacity(painter.opacity() * glyph_alpha)
                if emoji:
                    emoji_font = QFont("Segoe UI Emoji", max(10, int(round(icon_size * 0.72))))
                    painter.setFont(emoji_font)
                    painter.setPen(Qt.white)
                    painter.drawText(
                        QRectF(-icon_size, -icon_size, icon_size * 2.0, icon_size * 2.0),
                        Qt.AlignCenter,
                        emoji,
                    )
                elif glyph:
                    draw_lyric_glyph(
                        painter,
                        glyph,
                        QPointF(0.0, 0.0),
                        icon_size,
                        accent,
                        tilt_deg=-tilt * 0.5,
                    )
                painter.restore()

            painter.restore()

        painter.restore()

    def _render_kinetic_stack_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        bg_alpha = int(255 * (self._settings.background_opacity / 100.0))
        painter.fillRect(self.rect(), QColor(14, 14, 18, bg_alpha))

        c_primary = self._c_primary
        ambient = QRadialGradient(QPointF(w * 0.5, h * 0.5), max(w, h) * 0.52)
        ambient.setColorAt(0.0, QColor(c_primary.red(), c_primary.green(), c_primary.blue(), int(22 * bg_alpha / 255)))
        ambient.setColorAt(1.0, QColor(10, 10, 14, 0))
        painter.fillRect(self.rect(), ambient)

        self._draw_beat_layers(painter, w, h)

        if not self._settings.show_lyrics:
            if self._bottom_dock_clearance_px == 0:
                self._draw_album_info_card(painter, w, h)
            return

        if self._line and self._line.words:
            self._draw_kinetic_line(
                painter,
                self._line,
                QPointF(w * 0.5, h * 0.49),
                global_scale=1.0,
                global_alpha=1.0,
                progressive=True,
            )
        elif self._is_instrumental and not self._all_lines:
            self._draw_instrumental_badge(painter, w, h, center_y=h * 0.5)

        if self._bottom_dock_clearance_px == 0:
            self._draw_album_info_card(painter, w, h)

    # ------------------------------------------------------------------
    # Mode 3: Album Art Backdrop + Bottom-to-Middle Floating Kinetic Lyrics
    # ------------------------------------------------------------------

    def _ensure_blurred_album_art(self, w: int, h: int) -> Optional[QPixmap]:
        if self._raw_album_art is None or w <= 0 or h <= 0:
            return None
        dpr = round(max(1.0, self.devicePixelRatioF()), 2)
        cache_key = (w, h, dpr)
        if self._blurred_art_pixmap is not None and self._blurred_art_size == cache_key:
            return self._blurred_art_pixmap

        phys_w = max(1, min(int(round(w * dpr)), 2560))
        phys_h = max(1, int(round(phys_w * h / w)))

        work_w = min(phys_w, 1920)
        work_h = max(1, int(round(work_w * h / w)))
        blur_radius = max(14.0, work_w * 0.0135)
        pad = int(math.ceil(blur_radius * 1.5))

        # Cover-crop into a padded canvas so Gaussian blur never bleeds dark transparent borders.
        src_w = work_w + 2 * pad
        src_h = work_h + 2 * pad
        scaled = self._raw_album_art.scaled(
            src_w, src_h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        crop_x = max(0, (scaled.width() - src_w) // 2)
        crop_y = max(0, (scaled.height() - src_h) // 2)
        padded_crop = scaled.copy(crop_x, crop_y, src_w, src_h)

        scene = QGraphicsScene()
        item = QGraphicsPixmapItem(QPixmap.fromImage(padded_crop))
        blur = QGraphicsBlurEffect()
        blur.setBlurRadius(blur_radius)
        blur.setBlurHints(QGraphicsBlurEffect.QualityHint)
        item.setGraphicsEffect(blur)
        scene.addItem(item)

        final_img = QImage(phys_w, phys_h, QImage.Format_RGB32)
        final_img.fill(Qt.black)
        blur_painter = QPainter(final_img)
        blur_painter.setRenderHint(QPainter.Antialiasing, True)
        blur_painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        scene.render(
            blur_painter,
            QRectF(0.0, 0.0, float(phys_w), float(phys_h)),
            QRectF(float(pad), float(pad), float(work_w), float(work_h)),
        )
        blur_painter.end()

        self._blurred_art_pixmap = QPixmap.fromImage(final_img)
        self._blurred_art_size = cache_key
        return self._blurred_art_pixmap

    def _ensure_vignette_pixmap(self, w: int, h: int, bg_opacity: float) -> QPixmap:
        alpha_key = int(round(bg_opacity * 100))
        key = (w, h, alpha_key)
        if self._vignette_pixmap is not None and self._vignette_key == key:
            return self._vignette_pixmap
        pix = QPixmap(w, h)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.fillRect(pix.rect(), QColor(8, 10, 16, int(68 * bg_opacity)))
        vignette = QRadialGradient(QPointF(w * 0.5, h * 0.5), max(w, h) * 0.68)
        vignette.setColorAt(0.35, QColor(0, 0, 0, 0))
        vignette.setColorAt(1.0, QColor(4, 5, 10, int(145 * bg_opacity)))
        p.fillRect(pix.rect(), vignette)
        p.end()
        self._vignette_pixmap = pix
        self._vignette_key = key
        return pix

    def _ambient_zoom(self, base: float, amplitude: float, speed: float) -> float:
        t_sec = self._ambient_timer.elapsed() / 1000.0
        return base - amplitude * math.cos(t_sec * speed)

    @staticmethod
    def _album_line_pose(line: Line, progress_ms: int) -> Tuple[float, float, float]:
        """Return `(y_ratio, scale, alpha)` for an active line in Album Art Float mode."""
        span = max(line.end_ms - line.start_ms, 400)
        frac = max(0.0, min(1.0, (progress_ms - line.start_ms) / span))
        if frac < 0.78:
            rise_t = min(1.0, frac / 0.52)
            rise_ease = 1.0 - (1.0 - rise_t) ** 3
            y_ratio = 0.78 - 0.30 * rise_ease
            scale = 0.66 + 0.38 * rise_ease
            if frac < 0.14:
                in_t = frac / 0.14
                alpha = in_t * in_t * (3.0 - 2.0 * in_t)
            else:
                alpha = 1.0
        else:
            exit_t = (frac - 0.78) / 0.22
            exit_ease = exit_t * exit_t * (3.0 - 2.0 * exit_t)
            y_ratio = 0.48 - 0.06 * exit_ease
            scale = 1.04 - 0.12 * exit_ease
            alpha = 1.0 - 0.32 * exit_ease
        return y_ratio, scale, alpha

    def _draw_blurred_backdrop_pixmap(
        self, painter: QPainter, w: int, h: int, pix: QPixmap, breathe: float, opacity: float
    ) -> None:
        if opacity <= 0.005:
            return
        painter.save()
        painter.setOpacity(painter.opacity() * max(0.0, min(1.0, opacity)))
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.translate(w * 0.5, h * 0.5)
        painter.scale(breathe, breathe)
        painter.drawPixmap(
            QRectF(-w * 0.5, -h * 0.5, float(w), float(h)), pix, QRectF(pix.rect())
        )
        painter.restore()

    def _playback_bar_progress_ms(self) -> int:
        if self._track_progress_ms is not None:
            return self._track_progress_ms
        return max(0, self._progress_ms)

    def _draw_album_info_card(self, painter: QPainter, w: int, h: int) -> None:
        if not self._settings.show_album_card or not self._track_name:
            return

        show_bar = self._settings.show_progress_bar and self._duration_ms > 0
        card_w = min(352.0, max(230.0, w * 0.26))
        card_h = 88.0 if show_bar else 66.0
        inset_x = max(24.0, w * 0.028)
        inset_y = max(24.0, h * 0.035)
        card_rect = QRectF(inset_x, h - card_h - inset_y, card_w, card_h)

        is_new_track = self._track_card_timer.isValid() and self._track_card_timer.elapsed() < 4500
        glow_frac = max(0.0, 1.0 - self._track_card_timer.elapsed() / 4500.0) if is_new_track else 0.0
        card_alpha = 0.96 if is_new_track else 0.84

        painter.save()
        painter.setOpacity(painter.opacity() * card_alpha)

        if glow_frac > 0.02:
            glow_rect = card_rect.adjusted(-4.0, -4.0, 4.0, 4.0)
            glow_path = QPainterPath()
            glow_path.addRoundedRect(glow_rect, 17.0, 17.0)
            painter.fillPath(
                glow_path,
                QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), int(46 * glow_frac)),
            )

        card_path = QPainterPath()
        card_path.addRoundedRect(card_rect, 14.0, 14.0)
        painter.fillPath(card_path, QColor(14, 17, 28, 218))

        card_sheen = QRadialGradient(
            QPointF(card_rect.left() + 42.0, card_rect.top() + 18.0), card_w * 0.65
        )
        card_sheen.setColorAt(
            0.0,
            QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), 34),
        )
        card_sheen.setColorAt(1.0, QColor(14, 17, 28, 0))
        painter.fillPath(card_path, card_sheen)

        border_col = (
            QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), int(130 * glow_frac + 48))
            if glow_frac > 0.02
            else QColor(255, 255, 255, 44)
        )
        painter.setPen(QPen(border_col, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(card_path)

        thumb_size = 44.0
        thumb_rect = QRectF(card_rect.left() + 11.0, card_rect.top() + 10.0, thumb_size, thumb_size)
        thumb_clip = QPainterPath()
        thumb_clip.addRoundedRect(thumb_rect, 8.0, 8.0)
        painter.save()
        painter.setClipPath(thumb_clip)
        if self._card_art_pixmap is not None:
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawPixmap(thumb_rect, self._card_art_pixmap, QRectF(self._card_art_pixmap.rect()))
        else:
            painter.fillRect(thumb_rect, QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), 120))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(245, 250, 255, 220))
            painter.drawPath(sparkle_star_path(thumb_rect.center(), 12.0, pinch=0.10))
        painter.restore()

        eq_rect = QRectF(card_rect.right() - 25.0, card_rect.top() + 16.0, 13.0, 12.0)
        draw_mini_equalizer(
            painter,
            eq_rect,
            self._playback_bar_progress_ms(),
            self._is_playing,
            QColor(
                self._c_star.red(),
                self._c_star.green(),
                self._c_star.blue(),
                225 if self._is_playing else 110,
            ),
        )

        text_left = thumb_rect.right() + 12.0
        text_w = max(40.0, eq_rect.left() - text_left - 8.0)

        painter.setFont(self._card_title_font)
        fm_title = painter.fontMetrics()
        elided_title = fm_title.elidedText(self._track_name, Qt.ElideRight, int(text_w))
        painter.setPen(QColor(246, 249, 255, 245))
        painter.drawText(
            QRectF(text_left, card_rect.top() + 12.0, text_w, 20.0),
            Qt.AlignLeft | Qt.AlignVCenter,
            elided_title,
        )

        if self._artist_name:
            painter.setFont(self._card_artist_font)
            fm_art = painter.fontMetrics()
            elided_artist = fm_art.elidedText(self._artist_name, Qt.ElideRight, int(text_w))
            painter.setPen(QColor(self._c_line.red(), self._c_line.green(), self._c_line.blue(), 210))
            painter.drawText(
                QRectF(text_left, card_rect.top() + 32.0, text_w, 18.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                elided_artist,
            )

        if show_bar:
            prog_rect = QRectF(
                card_rect.left() + 11.0,
                thumb_rect.bottom() + 8.0,
                card_w - 22.0,
                21.0,
            )
            paint_progress_with_timestamps(
                painter,
                prog_rect,
                self._playback_bar_progress_ms(),
                self._duration_ms,
                self._is_playing,
                self._c_primary,
                self._c_star,
                glow_intensity=self._settings.glow_intensity / 100.0,
                layout="stacked",
                timestamp_font=self._card_time_font,
                timestamp_color=QColor(210, 224, 248, 195),
                bar_height=3.8,
            )

        painter.restore()

    def _draw_instrumental_badge(self, painter: QPainter, w: int, h: int, center_y: float) -> None:
        label = "Instrumental · Enjoy the music"
        painter.save()
        painter.setFont(self._badge_font)
        fm = QFontMetricsF(self._badge_font)
        text_w = fm.horizontalAdvance(label)
        pill_w = min(w * 0.80, text_w + 58.0)
        pill_h = max(42.0, fm.height() + 20.0)
        pill_rect = QRectF((w - pill_w) * 0.5, center_y - pill_h * 0.5, pill_w, pill_h)

        pill_path = QPainterPath()
        pill_path.addRoundedRect(pill_rect, pill_h * 0.5, pill_h * 0.5)
        bg_alpha = int(205 * (self._settings.background_opacity / 100.0))
        painter.fillPath(pill_path, QColor(14, 18, 30, bg_alpha))
        painter.setPen(QPen(QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), 110), 1.0))
        painter.drawPath(pill_path)

        star_center = QPointF(pill_rect.left() + 22.0, pill_rect.center().y())
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._c_star)
        painter.drawPath(sparkle_star_path(star_center, 7.5, pinch=0.10))

        painter.setPen(self._hero_white)
        painter.drawText(
            QRectF(pill_rect.left() + 36.0, pill_rect.top(), pill_w - 48.0, pill_h),
            Qt.AlignVCenter | Qt.AlignLeft,
            label,
        )
        painter.restore()

    def _render_album_kinetic_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        bg_opacity = self._settings.background_opacity / 100.0

        painter.fillRect(self.rect(), QColor(8, 10, 16, int(255 * bg_opacity)))

        breathe = self._ambient_zoom(
            1.06 if not self._settings.show_lyrics else 1.095,
            0.11 if not self._settings.show_lyrics else 0.08,
            0.48 if not self._settings.show_lyrics else 0.42,
        )
        art_pix = self._ensure_blurred_album_art(w, h)
        fading = (
            self._prev_blurred_art_pixmap is not None
            and self._art_fade_timer.isValid()
            and self._art_fade_timer.elapsed() < 650
        )

        if fading and self._prev_blurred_art_pixmap is not None:
            raw_t = max(0.0, min(1.0, self._art_fade_timer.elapsed() / 650.0))
            fade_t = raw_t * raw_t * (3.0 - 2.0 * raw_t)
            if art_pix is not None:
                prev_opacity = min(
                    1.0, bg_opacity * (1.0 - fade_t) / max(1e-3, 1.0 - bg_opacity * fade_t)
                )
                self._draw_blurred_backdrop_pixmap(
                    painter, w, h, self._prev_blurred_art_pixmap, breathe, prev_opacity
                )
                self._draw_blurred_backdrop_pixmap(
                    painter, w, h, art_pix, breathe, bg_opacity * fade_t
                )
            else:
                self._draw_blurred_backdrop_pixmap(
                    painter, w, h, self._prev_blurred_art_pixmap, breathe, bg_opacity * (1.0 - fade_t)
                )
        elif art_pix is not None:
            self._prev_blurred_art_pixmap = None
            self._draw_blurred_backdrop_pixmap(painter, w, h, art_pix, breathe, bg_opacity)
        else:
            self._prev_blurred_art_pixmap = None
            c1 = self._c_primary
            c2 = self._c_secondary
            fallback = QRadialGradient(QPointF(w * 0.42, h * 0.45), max(w, h) * 0.65)
            fallback.setColorAt(0.0, QColor(c1.red(), c1.green(), c1.blue(), int(125 * bg_opacity)))
            fallback.setColorAt(0.55, QColor(c2.red(), c2.green(), c2.blue(), int(70 * bg_opacity)))
            fallback.setColorAt(1.0, QColor(8, 10, 16, int(245 * bg_opacity)))
            painter.fillRect(self.rect(), fallback)

        # Cached dark moody scrim + vignette so floating typography stays crisp over bright album covers.
        # In pure Motion Artwork mode (`show_lyrics=False`), lighten the center scrim so the breathing art shines.
        if self._settings.show_lyrics:
            painter.drawPixmap(0, 0, self._ensure_vignette_pixmap(w, h, bg_opacity))
        else:
            painter.save()
            painter.setOpacity(painter.opacity() * 0.38)
            painter.drawPixmap(0, 0, self._ensure_vignette_pixmap(w, h, bg_opacity))
            painter.restore()

        self._draw_beat_layers(painter, w, h)

        if not self._settings.show_lyrics:
            if self._bottom_dock_clearance_px == 0:
                self._draw_album_info_card(painter, w, h)
            return

        if self._prev_line is not None and self._prev_line is not self._line:
            handoff_ms = (
                self._prev_line_fade_timer.elapsed()
                if self._prev_line_fade_timer.isValid()
                else (self._progress_ms - self._prev_line_fade_start_ms)
            )
            if 0 <= handoff_ms < 360:
                t_out = handoff_ms / 360.0
                ease_out = 1.0 - (1.0 - t_out) ** 3
                start_y_ratio, start_scale, start_alpha = self._prev_line_exit_pose
                y_out = h * (start_y_ratio - 0.10 * ease_out)
                scale_out = start_scale * (1.0 - 0.24 * ease_out)
                alpha_out = start_alpha * (1.0 - ease_out)
                self._draw_kinetic_line(
                    painter,
                    self._prev_line,
                    QPointF(w * 0.5, y_out),
                    global_scale=scale_out,
                    global_alpha=alpha_out,
                    progressive=False,
                )

        if self._line and self._line.words:
            y_ratio, scale, alpha = self._album_line_pose(self._line, self._progress_ms)
            y_px = h * y_ratio
            if self._bottom_dock_clearance_px > 0:
                y_px = min(y_px, h - self._bottom_dock_clearance_px - 44.0)
            self._draw_kinetic_line(
                painter,
                self._line,
                QPointF(w * 0.5, y_px),
                global_scale=scale,
                global_alpha=alpha,
                progressive=True,
            )
        elif self._is_instrumental and not self._all_lines:
            self._draw_instrumental_badge(painter, w, h, center_y=h * 0.5)

        if self._bottom_dock_clearance_px == 0:
            self._draw_album_info_card(painter, w, h)

    # ------------------------------------------------------------------
    # Mode 4: Karaoke Flow (Spotify / Apple Music inspired editorial lyrics)
    # ------------------------------------------------------------------

    def _active_line_index(self, lines_source: List[Line]) -> int:
        if not lines_source:
            return -1
        if self._line is not None:
            for idx, ln in enumerate(lines_source):
                if ln is self._line or (ln.start_ms == self._line.start_ms and ln.text == self._line.text):
                    return idx
        idx = bisect_right(lines_source, self._progress_ms, key=lambda ln: ln.start_ms) - 1
        return max(0, min(len(lines_source) - 1, idx))

    def _wrap_karaoke_line(self, line: Line, font: QFont, max_w: float) -> List[List[Word]]:
        if not line.words:
            return []
        key = (id(line), int(max_w), font.pointSize())
        cached = self._karaoke_wrap_cache.get(key)
        if cached is not None:
            return cached

        fm = QFontMetricsF(font)
        space_w = fm.horizontalAdvance(" ")
        full_w = sum(fm.horizontalAdvance(w.text) for w in line.words) + space_w * max(0, len(line.words) - 1)
        if full_w <= max_w or len(line.words) <= 1:
            rows = [line.words]
        else:
            target_w = full_w * 0.54
            rows = []
            current: List[Word] = []
            cur_w = 0.0
            for idx, w in enumerate(line.words):
                ww = fm.horizontalAdvance(w.text)
                added = ww + (space_w if current else 0.0)
                if current and (
                    cur_w + added > max_w
                    or (len(rows) == 0 and cur_w >= target_w and len(line.words) - idx >= 2)
                ):
                    rows.append(current)
                    current = [w]
                    cur_w = ww
                else:
                    current.append(w)
                    cur_w += added
            if current:
                rows.append(current)

        if len(self._karaoke_wrap_cache) >= 96:
            self._karaoke_wrap_cache.clear()
        self._karaoke_wrap_cache[key] = rows
        return rows

    def _draw_karaoke_header(self, painter: QPainter, col_left: float, top_y: float, col_w: float) -> float:
        """Draw editorial header when PlaybackControlCenter is not docked below."""
        if (
            self._bottom_dock_clearance_px > 0
            or not self._settings.show_album_card
            or not self._track_name
        ):
            return top_y

        thumb_size = 50.0
        thumb_rect = QRectF(col_left, top_y, thumb_size, thumb_size)
        painter.save()
        thumb_clip = QPainterPath()
        thumb_clip.addRoundedRect(thumb_rect, 10.0, 10.0)
        painter.save()
        painter.setClipPath(thumb_clip)
        if self._card_art_pixmap is not None:
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawPixmap(thumb_rect, self._card_art_pixmap, QRectF(self._card_art_pixmap.rect()))
        else:
            painter.fillRect(
                thumb_rect,
                QColor(self._c_primary.red(), self._c_primary.green(), self._c_primary.blue(), 135),
            )
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(245, 250, 255, 225))
            painter.drawPath(sparkle_star_path(thumb_rect.center(), 13.0, pinch=0.10))
        painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255, 52), 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(thumb_rect, 10.0, 10.0)

        text_x = thumb_rect.right() + 14.0
        eq_rect = QRectF(col_left + min(col_w, 440.0) - 14.0, top_y + 10.0, 14.0, 13.0)
        draw_mini_equalizer(
            painter,
            eq_rect,
            self._playback_bar_progress_ms(),
            self._is_playing,
            QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), 220 if self._is_playing else 105),
        )
        text_w = max(80.0, eq_rect.left() - text_x - 10.0)
        painter.setFont(self._card_title_font)
        fm_t = painter.fontMetrics()
        painter.setPen(QColor(255, 255, 255, 245))
        painter.drawText(
            QRectF(text_x, top_y + 4.0, text_w, 22.0),
            Qt.AlignLeft | Qt.AlignVCenter,
            fm_t.elidedText(self._track_name, Qt.ElideRight, int(text_w)),
        )
        if self._artist_name:
            painter.setFont(self._card_artist_font)
            fm_a = painter.fontMetrics()
            painter.setPen(QColor(255, 255, 255, 168))
            painter.drawText(
                QRectF(text_x, top_y + 26.0, text_w, 20.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                fm_a.elidedText(self._artist_name, Qt.ElideRight, int(text_w)),
            )

        show_bar = self._settings.show_progress_bar and self._duration_ms > 0
        if show_bar:
            bar_w = min(col_w, 440.0)
            prog_rect = QRectF(col_left, top_y + thumb_size + 10.0, bar_w, 21.0)
            paint_progress_with_timestamps(
                painter,
                prog_rect,
                self._playback_bar_progress_ms(),
                self._duration_ms,
                self._is_playing,
                self._c_primary,
                self._c_star,
                glow_intensity=self._settings.glow_intensity / 100.0,
                layout="stacked",
                timestamp_font=self._card_time_font,
                timestamp_color=QColor(224, 234, 255, 188),
                bar_height=4.0,
            )
        painter.restore()
        return top_y + thumb_size + (48.0 if show_bar else 26.0)

    def _draw_karaoke_row(
        self,
        painter: QPainter,
        row_words: List[Word],
        font: QFont,
        fm: QFontMetricsF,
        left_x: float,
        center_y: float,
        is_active: bool,
        dim_color: QColor,
        sung_color: QColor,
        accent_color: QColor,
    ) -> None:
        baseline_y = center_y + fm.ascent() - fm.height() * 0.5
        painter.setFont(font)

        if not is_active:
            painter.setPen(dim_color)
            painter.drawText(QPointF(left_x, baseline_y), " ".join(w.text for w in row_words))
            return

        space_w = fm.horizontalAdvance(" ")
        cursor_x = left_x
        for word in row_words:
            ww = fm.horizontalAdvance(word.text)
            if self._progress_ms >= word.end_ms:
                col = sung_color
            elif self._progress_ms >= word.start_ms:
                span = max(1, word.end_ms - word.start_ms)
                raw_t = max(0.0, min(1.0, (self._progress_ms - word.start_ms) / span))
                ease = 1.0 - (1.0 - raw_t) ** 2
                # Smoothly illuminate from muted white through soft star tint to pure bright white.
                tint_mix = math.sin(raw_t * math.pi) * 0.35
                r = int(dim_color.red() + (sung_color.red() - dim_color.red()) * ease)
                g = int(dim_color.green() + (sung_color.green() - dim_color.green()) * ease)
                b = int(dim_color.blue() + (sung_color.blue() - dim_color.blue()) * ease)
                r = int(r * (1.0 - tint_mix) + accent_color.red() * tint_mix)
                g = int(g * (1.0 - tint_mix) + accent_color.green() * tint_mix)
                b = int(b * (1.0 - tint_mix) + accent_color.blue() * tint_mix)
                a = int(dim_color.alpha() + (255 - dim_color.alpha()) * ease)
                col = QColor(r, g, b, a)
            else:
                col = dim_color

            painter.setPen(col)
            painter.drawText(QPointF(cursor_x, baseline_y), word.text)
            cursor_x += ww + space_w

    def _render_karaoke_flow_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        bg_opacity = self._settings.background_opacity / 100.0
        painter.fillRect(self.rect(), QColor(10, 12, 20, int(255 * bg_opacity)))

        # Spotify / Apple Music style blurred artwork wash when available, else dual-hue gradient.
        art_pix = self._ensure_blurred_album_art(w, h)
        if art_pix is not None:
            breathe = self._ambient_zoom(1.045, 0.035, 0.36)
            self._draw_blurred_backdrop_pixmap(painter, w, h, art_pix, breathe, bg_opacity * 0.92)
            painter.fillRect(self.rect(), QColor(8, 10, 18, int(152 * bg_opacity)))
        else:
            c1 = self._c_primary
            c2 = self._c_secondary
            ambient = QRadialGradient(QPointF(w * 0.32, h * 0.42), max(w, h) * 0.68)
            ambient.setColorAt(0.0, QColor(c1.red(), c1.green(), c1.blue(), int(72 * bg_opacity)))
            ambient.setColorAt(0.55, QColor(c2.red(), c2.green(), c2.blue(), int(34 * bg_opacity)))
            ambient.setColorAt(1.0, QColor(8, 10, 18, 0))
            painter.fillRect(self.rect(), ambient)

        vignette = QRadialGradient(QPointF(w * 0.45, h * 0.48), max(w, h) * 0.72)
        vignette.setColorAt(0.35, QColor(0, 0, 0, 0))
        vignette.setColorAt(1.0, QColor(4, 6, 12, int(135 * bg_opacity)))
        painter.fillRect(self.rect(), vignette)

        self._draw_beat_layers(painter, w, h)

        col_w = min(840.0, max(320.0, w * 0.66))
        col_left = max(56.0, (w - col_w) * 0.44)
        header_top = max(36.0, h * 0.065)
        lyrics_min_y = self._draw_karaoke_header(painter, col_left, header_top, col_w)

        if not self._settings.show_lyrics:
            return

        lines_source = self._all_lines if self._all_lines else ([self._line] if self._line else [])
        if not lines_source:
            if self._is_instrumental:
                self._draw_instrumental_badge(painter, w, h, center_y=h * 0.5)
            return

        active_idx = self._active_line_index(lines_source)
        scroll_pos = self._karaoke_scroll_pos
        if abs(scroll_pos - active_idx) > 4.0:
            scroll_pos = float(active_idx)
            self._karaoke_scroll_pos = scroll_pos

        font = self._karaoke_active_font
        fm = QFontMetricsF(font)
        line_h = fm.height() * 1.15
        block_gap = max(22.0, line_h * 0.68)

        start_idx = max(0, int(math.floor(scroll_pos)) - 3)
        end_idx = min(len(lines_source) - 1, int(math.ceil(scroll_pos)) + 4)

        wrapped_rows: Dict[int, List[List[Word]]] = {}
        block_heights: Dict[int, float] = {}
        for idx in range(start_idx, end_idx + 1):
            rows = self._wrap_karaoke_line(lines_source[idx], font, col_w)
            wrapped_rows[idx] = rows
            block_heights[idx] = max(1, len(rows)) * line_h + block_gap

        anchor_floor = max(start_idx, min(end_idx, int(math.floor(scroll_pos))))
        anchor_frac = scroll_pos - anchor_floor
        y_offsets: Dict[int, float] = {anchor_floor: 0.0}
        for idx in range(anchor_floor + 1, end_idx + 1):
            y_offsets[idx] = y_offsets[idx - 1] + 0.5 * (block_heights[idx - 1] + block_heights[idx])
        for idx in range(anchor_floor - 1, start_idx - 1, -1):
            y_offsets[idx] = y_offsets[idx + 1] - 0.5 * (block_heights[idx] + block_heights[idx + 1])

        if anchor_floor + 1 in y_offsets:
            scroll_shift = anchor_frac * (y_offsets[anchor_floor + 1] - y_offsets[anchor_floor])
        else:
            scroll_shift = anchor_frac * block_heights.get(anchor_floor, line_h + block_gap)

        focus_y = max(lyrics_min_y + line_h * 1.1, h * 0.43)
        bottom_limit = h * 0.90
        if self._bottom_dock_clearance_px > 0:
            bottom_limit = min(bottom_limit, h - self._bottom_dock_clearance_px)

        for idx in range(start_idx, end_idx + 1):
            rel = idx - scroll_pos
            dist = abs(rel)
            if dist > 3.2:
                continue

            y_center = focus_y + y_offsets[idx] - scroll_shift
            # Smooth edge fade near the top header and bottom margin.
            top_fade = max(0.0, min(1.0, (y_center - lyrics_min_y + 18.0) / 56.0))
            bottom_fade = max(0.0, min(1.0, (bottom_limit - y_center + 24.0) / 80.0))
            edge_fade = top_fade * bottom_fade
            if edge_fade <= 0.01:
                continue

            is_active = idx == active_idx
            scale = 1.03 if is_active else max(0.84, 0.94 - 0.04 * min(dist, 2.5))

            rows = wrapped_rows[idx]
            total_rows_h = len(rows) * line_h
            row_start_y = -total_rows_h * 0.5 + line_h * 0.5

            if is_active:
                base_alpha = 1.0
                dim_col = QColor(255, 255, 255, 96)
                sung_col = QColor(255, 255, 255, 252)
            elif rel < 0:
                base_alpha = max(0.0, 0.34 - 0.11 * min(dist, 2.8))
                dim_col = QColor(255, 255, 255, 220)
                sung_col = dim_col
            else:
                base_alpha = max(0.0, 0.54 - 0.14 * min(dist, 3.0))
                dim_col = QColor(255, 255, 255, 225)
                sung_col = dim_col

            final_alpha = base_alpha * edge_fade
            if final_alpha <= 0.01:
                continue

            painter.save()
            painter.setOpacity(painter.opacity() * final_alpha)
            painter.translate(col_left, y_center)
            painter.scale(scale, scale)

            if is_active:
                # Subtle Spotify-style ambient wash behind the active editorial line.
                glow = QRadialGradient(QPointF(col_w * 0.25, 0.0), col_w * 0.45)
                glow.setColorAt(0.0, QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), 26))
                glow.setColorAt(1.0, QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), 0))
                painter.setPen(Qt.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(col_w * 0.25, 0.0), col_w * 0.45, total_rows_h * 0.85)

            for r_i, row_words in enumerate(rows):
                self._draw_karaoke_row(
                    painter,
                    row_words,
                    font,
                    fm,
                    0.0,
                    row_start_y + r_i * line_h,
                    is_active,
                    dim_col,
                    sung_col,
                    self._c_star,
                )
            painter.restore()

    # ------------------------------------------------------------------
    # Mode 5: Minimal Subtitles (bottom-anchored frosted glass capsule)
    # ------------------------------------------------------------------

    def _render_minimal_subtitles_mode(self, painter: QPainter) -> None:
        w, h = self.width(), self.height()
        # Keep the center of the screen completely clear; only draw perimeter Beat Glow.
        self._draw_beat_layers(painter, w, h)

        if not self._settings.show_lyrics:
            return

        if not self._line or not self._line.words:
            if self._is_instrumental and not self._all_lines:
                self._draw_instrumental_badge(painter, w, h, center_y=h * 0.86)
            return

        next_text = ""
        if self._all_lines:
            active_idx = self._active_line_index(self._all_lines)
            if 0 <= active_idx + 1 < len(self._all_lines):
                next_text = self._all_lines[active_idx + 1].text

        main_font = self._minimal_main_font
        sub_font = self._minimal_sub_font
        fm_main = QFontMetricsF(main_font)
        fm_sub = QFontMetricsF(sub_font)

        max_capsule_w = max(240.0, w * 0.78)
        pad_x = 28.0
        pad_y = 14.0
        max_text_w = max_capsule_w - pad_x * 2.0

        main_text = fm_main.elidedText(self._line.text, Qt.ElideRight, int(max_text_w))
        main_w = fm_main.horizontalAdvance(main_text)

        sub_text = fm_sub.elidedText(next_text, Qt.ElideRight, int(max_text_w)) if next_text else ""
        sub_w = fm_sub.horizontalAdvance(sub_text) if sub_text else 0.0

        show_bar = (
            self._settings.show_progress_bar
            and self._duration_ms > 0
            and self._bottom_dock_clearance_px == 0
        )
        min_bar_w = 240.0 if show_bar else 0.0
        capsule_w = min(max_capsule_w, max(main_w, sub_w, min_bar_w) + pad_x * 2.0)
        main_h = fm_main.height()
        sub_h = (fm_sub.height() + 4.0) if sub_text else 0.0
        bar_h = 22.0 if show_bar else 0.0
        capsule_h = pad_y * 2.0 + main_h + sub_h + bar_h

        center_y = h * 0.86
        max_bottom = (
            max(h * 0.55 + capsule_h, h - self._bottom_dock_clearance_px)
            if self._bottom_dock_clearance_px > 0
            else h - 16.0
        )
        top_y = max(16.0, min(max_bottom - capsule_h, center_y - capsule_h * 0.5))
        capsule_rect = QRectF(
            (w - capsule_w) * 0.5,
            top_y,
            capsule_w,
            capsule_h,
        )

        bg_alpha = int(222 * (self._settings.background_opacity / 100.0))
        capsule_path = QPainterPath()
        capsule_path.addRoundedRect(capsule_rect, 18.0, 18.0)

        painter.save()
        painter.fillPath(capsule_path, QColor(12, 15, 25, bg_alpha))
        painter.setPen(QPen(QColor(self._c_star.red(), self._c_star.green(), self._c_star.blue(), 88), 1.0))
        painter.drawPath(capsule_path)

        painter.setFont(main_font)
        painter.setPen(self._hero_white)
        painter.drawText(
            QRectF(capsule_rect.left() + pad_x, capsule_rect.top() + pad_y, capsule_w - pad_x * 2.0, main_h),
            Qt.AlignCenter,
            main_text,
        )

        if sub_text:
            painter.setFont(sub_font)
            painter.setPen(QColor(self._c_line.red(), self._c_line.green(), self._c_line.blue(), 175))
            painter.drawText(
                QRectF(
                    capsule_rect.left() + pad_x,
                    capsule_rect.top() + pad_y + main_h + 2.0,
                    capsule_w - pad_x * 2.0,
                    fm_sub.height(),
                ),
                Qt.AlignCenter,
                sub_text,
            )

        if show_bar:
            prog_rect = QRectF(
                capsule_rect.left() + pad_x,
                capsule_rect.top() + pad_y + main_h + sub_h + 4.0,
                capsule_w - pad_x * 2.0,
                16.0,
            )
            paint_progress_with_timestamps(
                painter,
                prog_rect,
                self._playback_bar_progress_ms(),
                self._duration_ms,
                self._is_playing,
                self._c_primary,
                self._c_star,
                glow_intensity=self._settings.glow_intensity / 100.0,
                layout="inline",
                timestamp_font=self._card_time_font,
                timestamp_color=QColor(210, 224, 248, 175),
                bar_height=3.4,
            )
        painter.restore()

    def paintEvent(self, _event) -> None:
        if self._idle_fade <= 0.005:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._idle_fade < 0.999:
            painter.setOpacity(self._idle_fade)
        renderer = self._renderers.get(
            self._settings.animation_id, self._render_constellation_mode
        )
        renderer(painter)
