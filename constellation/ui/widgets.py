"""
Reusable Apple / macOS-inspired UI primitives and live customization preview.
"""
from __future__ import annotations

import math
from typing import List, Optional

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QWidget,
)

from constellation.config.models import AppearanceSettings
from constellation.ui.beat_visualizer import BeatVisualizerRenderer
from constellation.ui.progress_bar import paint_animated_progress_bar
from constellation.ui.themes import (
    contrast_text_color,
    contrast_text_hex,
    draw_lyric_glyph,
    paint_app_badge,
    scale_hex_brightness,
    sparkle_star_path,
)


class GlassShell(QWidget):
    """Translucent rounded macOS-style material surface with ambient top sheen."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._theme_mode = "dark"

    def set_theme_mode(self, mode: str) -> None:
        normalized = "light" if mode == "light" else "dark"
        if self._theme_mode != normalized:
            self._theme_mode = normalized
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 22.0, 22.0)

        if self._theme_mode == "light":
            base = QLinearGradient(0, 0, 0, self.height())
            base.setColorAt(0.0, QColor(248, 250, 255, 246))
            base.setColorAt(1.0, QColor(232, 238, 250, 249))
            painter.fillPath(path, base)

            top_glow = QRadialGradient(QPointF(self.width() * 0.5, -28.0), self.width() * 0.72)
            top_glow.setColorAt(0.0, QColor(64, 134, 255, 42))
            top_glow.setColorAt(0.55, QColor(92, 152, 255, 16))
            top_glow.setColorAt(1.0, QColor(232, 238, 250, 0))
            painter.fillPath(path, top_glow)

            border_grad = QLinearGradient(0, 0, 0, self.height())
            border_grad.setColorAt(0.0, QColor(255, 255, 255, 210))
            border_grad.setColorAt(0.4, QColor(32, 56, 110, 38))
            border_grad.setColorAt(1.0, QColor(32, 56, 110, 28))
            painter.setPen(QPen(border_grad, 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)
            return

        base = QLinearGradient(0, 0, 0, self.height())
        base.setColorAt(0.0, QColor(24, 27, 40, 246))
        base.setColorAt(1.0, QColor(14, 16, 25, 249))
        painter.fillPath(path, base)

        top_glow = QRadialGradient(QPointF(self.width() * 0.5, -28.0), self.width() * 0.72)
        top_glow.setColorAt(0.0, QColor(58, 128, 255, 52))
        top_glow.setColorAt(0.55, QColor(32, 74, 210, 18))
        top_glow.setColorAt(1.0, QColor(14, 16, 25, 0))
        painter.fillPath(path, top_glow)

        border_grad = QLinearGradient(0, 0, 0, self.height())
        border_grad.setColorAt(0.0, QColor(255, 255, 255, 42))
        border_grad.setColorAt(0.35, QColor(255, 255, 255, 20))
        border_grad.setColorAt(1.0, QColor(255, 255, 255, 14))
        painter.setPen(QPen(border_grad, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)


class SparkleIcon(QWidget):
    """Rounded Apple-style app icon badge featuring Starlo's 4-point star."""

    def __init__(self, size: int = 56, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAccessibleName("Starlo App Badge")

    def paintEvent(self, _event):
        painter = QPainter(self)
        paint_app_badge(painter, self.width(), self.height())


class SegmentedControl(QFrame):
    """macOS-style pill segmented switcher with Left/Right keyboard support."""

    index_changed = Signal(int)

    def __init__(self, items: List[str], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("SegmentedShell")
        self._buttons: List[QPushButton] = []
        self._current_index = 0

        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)

        for idx, label in enumerate(items):
            btn = QPushButton(label)
            btn.setObjectName("SegmentTab")
            btn.setCheckable(True)
            btn.setAccessibleName(f"{label} tab")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, i=idx: self.set_current_index(i))
            layout.addWidget(btn)
            self._buttons.append(btn)

        self.set_current_index(0, emit=False)

    def current_index(self) -> int:
        return self._current_index

    def set_current_index(self, index: int, emit: bool = True) -> None:
        if not self._buttons:
            return
        clamped = max(0, min(len(self._buttons) - 1, index))
        self._current_index = clamped
        for i, btn in enumerate(self._buttons):
            btn.setChecked(i == clamped)
        if emit:
            self.index_changed.emit(clamped)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Right and self._buttons:
            self.set_current_index((self._current_index + 1) % len(self._buttons))
            self._buttons[self._current_index].setFocus()
            event.accept()
            return
        if event.key() == Qt.Key_Left and self._buttons:
            self.set_current_index((self._current_index - 1) % len(self._buttons))
            self._buttons[self._current_index].setFocus()
            event.accept()
            return
        super().keyPressEvent(event)


class ColorSwatchButton(QPushButton):
    """Rounded material swatch button that opens a QColorDialog."""

    color_changed = Signal(str)

    def __init__(self, hex_color: str, title: str = "Pick Color", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._hex = hex_color
        self._title = title
        self._brightness = 100
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(32)
        self.setMinimumWidth(78)
        self._sync_style()
        self.clicked.connect(self._open_picker)

    def color_hex(self) -> str:
        return self._hex

    def set_color_hex(self, hex_color: str) -> None:
        self._hex = hex_color
        self._sync_style()

    def set_brightness(self, brightness_pct: int) -> None:
        self._brightness = max(30, min(100, int(brightness_pct)))
        self._sync_style()

    def _sync_style(self) -> None:
        display_hex = scale_hex_brightness(self._hex, self._brightness).name()
        text_color = contrast_text_hex(display_hex)
        upper_hex = self._hex.upper()
        self.setText(upper_hex)
        self.setAccessibleName(f"{self._title}: {upper_hex}")
        self.setToolTip(f"Choose {self._title} color ({upper_hex} · {self._brightness}% brightness)")
        self.setStyleSheet(
            f"QPushButton {{ background: {display_hex}; color: {text_color}; "
            f"border: 1px solid rgba(255, 255, 255, 95); border-radius: 12px; "
            f'font: 600 11px "Segoe UI Variable", "Segoe UI"; padding: 4px 10px; }}'
            f"QPushButton:hover {{ border: 1.5px solid #ffffff; }}"
            f"QPushButton:focus {{ border: 2px solid #74aeff; }}"
            f"QPushButton:disabled {{ opacity: 0.45; }}"
        )

    def _open_picker(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._hex), self, self._title)
        if chosen.isValid():
            self._hex = chosen.name()
            self._sync_style()
            self.color_changed.emit(self._hex)


class MiniPreviewWidget(QWidget):
    """Animated miniature preview of Starlo's lyric & Beat Glow appearance."""

    def __init__(self, settings: AppearanceSettings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._settings = settings
        self._beat_visualizer = BeatVisualizerRenderer(settings)
        self._phase_ms = 0
        self.setFixedHeight(172)
        self.setAccessibleName("Live Overlay Preview")

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def set_settings(self, settings: AppearanceSettings) -> None:
        self._settings = settings
        self._beat_visualizer.set_appearance(settings)
        self.update()

    def set_active(self, active: bool) -> None:
        if active and not self._timer.isActive():
            self._timer.start(33)
        elif not active and self._timer.isActive():
            self._timer.stop()

    def _speed_factor(self) -> float:
        speed = self._settings.starlight_speed
        if speed == "relaxed":
            return 0.78
        if speed == "snappy":
            return 1.32
        return 1.0

    def _font_scale_factor(self) -> float:
        scale = self._settings.font_scale
        if scale == "compact":
            return 0.86
        if scale == "large":
            return 1.15
        return 1.0

    def _tick(self) -> None:
        step = int(round(33 * self._speed_factor()))
        self._phase_ms = (self._phase_ms + max(16, step)) % 4800
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 14.0, 14.0)
        painter.setClipPath(clip)

        bg_alpha = int(255 * (self._settings.background_opacity / 100.0))
        if self._settings.animation_id == "minimal_subtitles":
            # Keep center visibly clear/airy in preview to reflect transparent desktop subtitles.
            painter.fillRect(self.rect(), QColor(14, 18, 30, max(45, bg_alpha // 4)))
        else:
            painter.fillRect(self.rect(), QColor(4, 7, 15, bg_alpha))

        c_primary = scale_hex_brightness(
            self._settings.border_primary_hex, self._settings.border_primary_brightness
        )
        c_secondary = (
            QColor(c_primary).darker(115)
            if self._settings.border_gradient_mode == "single"
            else scale_hex_brightness(
                self._settings.border_secondary_hex, self._settings.border_secondary_brightness
            )
        )
        c_star = QColor(self._settings.star_color_hex)
        c_line = QColor(self._settings.line_color_hex)

        t_sec = self._phase_ms / 1000.0
        glow_scale = self._settings.glow_intensity / 100.0
        thickness_norm = max(0.20, min(1.0, self._settings.border_thickness / 100.0))
        reach_scale = 0.78 + 0.44 * thickness_norm
        rim_stroke = 2.0 * (0.55 + 0.90 * thickness_norm)

        if self._settings.animation_id == "album_kinetic":
            art_grad = QRadialGradient(QPointF(w * 0.35, h * 0.42), max(w, h) * 0.65)
            art_alpha = int((160 if not self._settings.show_lyrics else 120) * bg_alpha / 255)
            art_grad.setColorAt(0.0, QColor(c_primary.red(), c_primary.green(), c_primary.blue(), art_alpha))
            art_grad.setColorAt(0.55, QColor(c_secondary.red(), c_secondary.green(), c_secondary.blue(), int(75 * bg_alpha / 255)))
            art_grad.setColorAt(1.0, QColor(10, 11, 18, bg_alpha))
            painter.fillRect(self.rect(), art_grad)

        if self._settings.border_mode != "off" and glow_scale > 0:
            sweep_mult = 1.4 if self._settings.border_mode == "perimeter_sweep" else 1.0
            for col, speed, offset in (
                (c_primary, 0.42 * sweep_mult, 0.0),
                (c_secondary, -0.31 * sweep_mult, 2.2),
            ):
                ang = t_sec * speed + offset
                px = w * 0.5 + math.cos(ang) * (w * 0.48)
                py = h * 0.5 + math.sin(ang) * (h * 0.48)
                grad = QRadialGradient(QPointF(px, py), max(w, h) * 0.42 * reach_scale)
                g_col = QColor(col)
                g_col.setAlpha(int(175 * glow_scale))
                grad.setColorAt(0.0, g_col)
                g_col2 = QColor(col)
                g_col2.setAlpha(int(65 * glow_scale))
                grad.setColorAt(0.45, g_col2)
                g_zero = QColor(col)
                g_zero.setAlpha(0)
                grad.setColorAt(1.0, g_zero)
                painter.fillRect(self.rect(), grad)

            rim = QConicalGradient(QPointF(w * 0.5, h * 0.5), t_sec * 42.0 * sweep_mult)
            r1 = QColor(c_primary)
            r1.setAlpha(int(230 * glow_scale))
            r2 = QColor(c_secondary)
            r2.setAlpha(int(180 * glow_scale))
            r0 = QColor(c_primary)
            r0.setAlpha(0)
            rim.setColorAt(0.0, r1)
            rim.setColorAt(0.28, r2)
            rim.setColorAt(0.65, r0)
            rim.setColorAt(1.0, r1)
            painter.setPen(QPen(QBrush(rim), rim_stroke))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), 13.5, 13.5)

        self._beat_visualizer.draw(painter, w, h, None, self._phase_ms + 1200, self._settings)

        if not self._settings.show_lyrics:
            if self._settings.show_progress_bar:
                bar_rect = QRectF(18, h - 10, w - 36, 3.0)
                paint_animated_progress_bar(
                    painter, bar_rect, 0.48, c_primary, c_star, glow_scale, self._phase_ms, True
                )
            painter.setPen(QColor(225, 234, 255, 175))
            painter.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
            painter.drawText(QRectF(0, 0, w, h - 10), Qt.AlignCenter, "Pure Beat Glow · Lyrics Hidden")
            return

        font_scale = self._font_scale_factor()

        if self._settings.animation_id in ("kinetic_stack", "album_kinetic"):
            frac = (self._phase_ms % 2400) / 2400.0
            if self._settings.animation_id == "album_kinetic":
                rise = min(1.0, frac / 0.58)
                ease = 1.0 - (1.0 - rise) ** 3
                cy = h * (0.76 - 0.28 * ease)
                sc = (0.70 + 0.34 * ease) * font_scale
            else:
                cy = h * 0.50
                sc = font_scale

            painter.save()
            painter.translate(w * 0.5, cy)
            painter.scale(sc, sc)

            f_small = QFont("Segoe UI", 13, QFont.Bold)
            f_hero = QFont("Segoe UI", 22, QFont.Black)
            f_pill = QFont("Segoe UI", 12, QFont.Bold)

            painter.save()
            painter.translate(0, -34)
            painter.rotate(-2.2)
            painter.setFont(f_small)
            painter.setPen(QColor(250, 245, 250))
            painter.drawText(QRectF(-70, -14, 115, 28), Qt.AlignCenter, "wait")
            draw_lyric_glyph(painter, "hourglass", QPointF(24, 0), 14.0, c_star)
            painter.restore()

            painter.setFont(f_hero)
            painter.setPen(QColor(255, 246, 250))
            painter.drawText(QRectF(-140, -18, 280, 36), Qt.AlignCenter, "another")

            painter.save()
            painter.translate(-8, 32)
            painter.rotate(-2.5)
            pill = QPainterPath()
            pill.addRoundedRect(QRectF(-44, -12, 88, 24), 5.0, 5.0)
            painter.fillPath(pill, c_star)
            painter.setFont(f_pill)
            painter.setPen(contrast_text_color(c_star))
            painter.drawText(QRectF(-44, -12, 88, 24), Qt.AlignCenter, "minute")
            draw_lyric_glyph(painter, "clock", QPointF(58, 0), 15.0, c_star)
            painter.restore()

            painter.restore()
        elif self._settings.animation_id == "karaoke_flow":
            wash = QRadialGradient(QPointF(w * 0.28, h * 0.38), max(w, h) * 0.68)
            wash.setColorAt(0.0, QColor(c_primary.red(), c_primary.green(), c_primary.blue(), int(95 * bg_alpha / 255)))
            wash.setColorAt(0.6, QColor(c_secondary.red(), c_secondary.green(), c_secondary.blue(), int(42 * bg_alpha / 255)))
            wash.setColorAt(1.0, QColor(10, 12, 20, bg_alpha))
            painter.fillRect(self.rect(), wash)

            col_left = w * 0.14
            # Mini Spotify/Instagram header badge
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(c_primary.red(), c_primary.green(), c_primary.blue(), 190))
            painter.drawRoundedRect(QRectF(col_left, 16, 22, 22), 5.0, 5.0)
            hdr_font = QFont("Segoe UI Variable", 8, QFont.Bold)
            sub_font = QFont("Segoe UI Variable", 7, QFont.Medium)
            painter.setFont(hdr_font)
            painter.setPen(QColor(255, 255, 255, 235))
            painter.drawText(QRectF(col_left + 28, 15, 180, 12), Qt.AlignLeft | Qt.AlignVCenter, "Midnight City")
            painter.setFont(sub_font)
            painter.setPen(QColor(255, 255, 255, 145))
            painter.drawText(QRectF(col_left + 28, 27, 180, 11), Qt.AlignLeft | Qt.AlignVCenter, "M83")

            past_font = QFont("Segoe UI Variable", max(9, int(round(10.0 * font_scale))), QFont.DemiBold)
            active_font = QFont("Segoe UI Variable", max(11, int(round(13.5 * font_scale))), QFont.Bold)
            next_font = QFont("Segoe UI Variable", max(9, int(round(10.5 * font_scale))), QFont.DemiBold)

            painter.setFont(past_font)
            painter.setPen(QColor(255, 255, 255, 78))
            painter.drawText(QRectF(col_left, h * 0.30, w - col_left - 20, 22), Qt.AlignLeft | Qt.AlignVCenter, "Hold on just a moment")

            words = ("Wait", "another", "minute")
            active_word = min(2, int(self._phase_ms / 1600.0))
            painter.setFont(active_font)
            fm = painter.fontMetrics()
            space_w = fm.horizontalAdvance(" ")
            cx = col_left
            cy = h * 0.56
            for idx, wd in enumerate(words):
                ww = fm.horizontalAdvance(wd)
                if idx < active_word:
                    painter.setPen(QColor(255, 255, 255, 250))
                elif idx == active_word:
                    painter.setPen(c_star)
                else:
                    painter.setPen(QColor(255, 255, 255, 96))
                painter.drawText(QPointF(cx, cy), wd)
                cx += ww + space_w

            painter.setFont(next_font)
            painter.setPen(QColor(255, 255, 255, 138))
            painter.drawText(QRectF(col_left, h * 0.69, w - col_left - 20, 22), Qt.AlignLeft | Qt.AlignVCenter, "Underneath the neon sky")
        elif self._settings.animation_id == "minimal_subtitles":
            cap_w = min(w - 48.0, max(220.0, w * 0.72))
            cap_h = 52.0 if self._settings.show_progress_bar else 46.0
            cap_rect = QRectF((w - cap_w) * 0.5, h * 0.78 - cap_h * 0.5, cap_w, cap_h)
            cap_path = QPainterPath()
            cap_path.addRoundedRect(cap_rect, 13.0, 13.0)
            painter.fillPath(cap_path, QColor(12, 15, 25, int(222 * (self._settings.background_opacity / 100.0))))
            painter.setPen(QPen(QColor(c_star.red(), c_star.green(), c_star.blue(), 92), 1.0))
            painter.drawPath(cap_path)

            main_font = QFont("Segoe UI", max(10, int(round(11.5 * font_scale))), QFont.Bold)
            sub_font = QFont("Segoe UI", max(7, int(round(8.2 * font_scale))), QFont.DemiBold)
            painter.setFont(main_font)
            painter.setPen(QColor(246, 249, 255))
            painter.drawText(
                QRectF(cap_rect.left() + 14, cap_rect.top() + 5, cap_w - 28, 20),
                Qt.AlignCenter,
                "Wait another minute tonight",
            )
            painter.setFont(sub_font)
            painter.setPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 175))
            painter.drawText(
                QRectF(cap_rect.left() + 14, cap_rect.top() + 24, cap_w - 28, 14),
                Qt.AlignCenter,
                "Underneath the neon sky",
            )
            if self._settings.show_progress_bar:
                paint_animated_progress_bar(
                    painter,
                    QRectF(cap_rect.left() + 22, cap_rect.bottom() - 8.5, cap_w - 44, 2.8),
                    self._phase_ms,
                    4800,
                    True,
                    c_primary,
                    c_star,
                    glow_intensity=glow_scale,
                    draw_playhead=True,
                )
        else:
            pts = [
                QPointF(w * 0.28, h * 0.45),
                QPointF(w * 0.53, h * 0.28),
                QPointF(w * 0.72, h * 0.52),
            ]
            words = ("Stay", "until", "the")
            step_frac = self._phase_ms / 1600.0
            active_idx = min(2, int(step_frac))
            local_t = step_frac - active_idx

            line_pen = QPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 170), 1.1)
            painter.setPen(line_pen)
            for i in range(active_idx):
                painter.drawLine(pts[i], pts[i + 1])

            if active_idx < 2 and local_t > 0.16:
                frac = min(1.0, (local_t - 0.16) / 0.84)
                ease = frac * frac * frac * (frac * (frac * 6.0 - 15.0) + 10.0)
                p_end = QPointF(
                    pts[active_idx].x() + (pts[active_idx + 1].x() - pts[active_idx].x()) * ease,
                    pts[active_idx].y() + (pts[active_idx + 1].y() - pts[active_idx].y()) * ease,
                )
                painter.setPen(QPen(QColor(c_star.red(), c_star.green(), c_star.blue(), 220), 1.4))
                painter.drawLine(pts[active_idx], p_end)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(235, 245, 255, 235))
                painter.drawPath(sparkle_star_path(p_end, 4.5, pinch=0.08))

            small_font = QFont("Segoe UI", max(7, int(round(8 * font_scale))))
            bold_font = QFont("Segoe UI", max(10, int(round(12 * font_scale))), QFont.Bold)

            for i in range(active_idx + 1):
                p = pts[i]
                if i == active_idx:
                    painter.setBrush(Qt.NoBrush)
                    painter.setPen(QPen(QColor(c_star.red(), c_star.green(), c_star.blue(), 175), 1.0))
                    painter.drawEllipse(p, 13.0, 13.0)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor(c_star.red(), c_star.green(), c_star.blue(), 235))
                    painter.drawPath(sparkle_star_path(p, 12.5, pinch=0.07))
                    painter.setBrush(QColor(245, 250, 255, 255))
                    painter.drawPath(sparkle_star_path(p, 6.8, pinch=0.09))

                    painter.setFont(bold_font)
                    painter.setPen(c_star)
                    painter.drawText(QRectF(p.x() - 60, p.y() + 15, 120, 22), Qt.AlignHCenter, words[i])
                else:
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor(c_star.red(), c_star.green(), c_star.blue(), 210))
                    painter.drawPath(sparkle_star_path(p, 5.2, pinch=0.08))
                    painter.setFont(small_font)
                    painter.setPen(QColor(c_line.red(), c_line.green(), c_line.blue(), 195))
                    painter.drawText(QRectF(p.x() - 50, p.y() + 7, 100, 18), Qt.AlignHCenter, words[i])

        if self._settings.show_progress_bar and self._settings.animation_id != "minimal_subtitles":
            bar_w = min(220.0, w * 0.44)
            paint_animated_progress_bar(
                painter,
                QRectF((w - bar_w) * 0.5, h - 13.0, bar_w, 3.2),
                self._phase_ms,
                4800,
                True,
                c_primary,
                c_star,
                glow_intensity=glow_scale,
                draw_playhead=True,
            )

        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 14.0, 14.0)
