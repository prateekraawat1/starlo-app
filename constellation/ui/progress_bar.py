"""Shared animated Spotify / Apple Music style song progress bar and vector media icons."""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import Qt, QPointF, QRectF, QSize, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QPushButton, QSizePolicy, QToolTip, QWidget


def format_time_ms(ms: int) -> str:
    """Format milliseconds into M:SS or H:MM:SS display string."""
    total_sec = max(0, int(ms) // 1000)
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def paint_animated_progress_bar(
    painter: QPainter,
    rect: QRectF,
    progress_ms: int,
    duration_ms: int,
    is_playing: bool,
    primary_color: QColor,
    accent_color: QColor,
    glow_intensity: float = 0.85,
    draw_playhead: bool = True,
    hovered: bool = False,
) -> None:
    """Paint an animated, glowing Spotify / Apple Music style progress track inside `rect`."""
    if rect.width() <= 2.0 or rect.height() <= 0.5:
        return

    frac = max(0.0, min(1.0, progress_ms / duration_ms)) if duration_ms > 0 else 0.0
    bar_h = rect.height() * (1.28 if hovered else 1.0)
    top_y = rect.center().y() - bar_h * 0.5
    track_rect = QRectF(rect.left(), top_y, rect.width(), bar_h)
    radius = bar_h * 0.5
    cy = track_rect.center().y()
    intensity = max(0.2, min(1.0, float(glow_intensity)))

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)

    track_path = QPainterPath()
    track_path.addRoundedRect(track_rect, radius, radius)
    painter.fillPath(track_path, QColor(255, 255, 255, 48 if hovered else 34))
    painter.setPen(QPen(QColor(255, 255, 255, 28 if hovered else 18), 0.75))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(track_path)

    if frac > 0.001:
        fill_w = max(bar_h, track_rect.width() * frac)
        fill_rect = QRectF(track_rect.left(), track_rect.top(), min(track_rect.width(), fill_w), bar_h)
        fill_path = QPainterPath()
        fill_path.addRoundedRect(fill_rect, radius, radius)

        tip_x = track_rect.left() + track_rect.width() * frac
        tip_x = max(track_rect.left() + radius, min(track_rect.right() - radius, tip_x))

        # Subtle ambient glow under the active portion and playhead.
        if is_playing or intensity > 0.35:
            halo_r = max(10.0, bar_h * 3.8)
            halo = QRadialGradient(QPointF(tip_x, cy), halo_r)
            halo.setColorAt(
                0.0,
                QColor(
                    accent_color.red(),
                    accent_color.green(),
                    accent_color.blue(),
                    int((95 if is_playing else 48) * intensity),
                ),
            )
            halo.setColorAt(
                0.55,
                QColor(
                    primary_color.red(),
                    primary_color.green(),
                    primary_color.blue(),
                    int((34 if is_playing else 16) * intensity),
                ),
            )
            halo.setColorAt(1.0, QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(tip_x, cy), halo_r, halo_r * 0.68)

        # Base theme gradient fill.
        tip_bright = QColor(
            min(255, accent_color.red() + 42),
            min(255, accent_color.green() + 42),
            min(255, accent_color.blue() + 42),
            245 if is_playing else 195,
        )
        grad = QLinearGradient(fill_rect.left(), cy, fill_rect.right(), cy)
        grad.setColorAt(
            0.0,
            QColor(primary_color.red(), primary_color.green(), primary_color.blue(), 228 if is_playing else 175),
        )
        grad.setColorAt(
            0.65,
            QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 238 if is_playing else 185),
        )
        grad.setColorAt(1.0, tip_bright)

        painter.save()
        painter.setClipPath(fill_path)
        painter.fillRect(fill_rect, grad)

        # Traveling luminous shimmer wave while playing.
        if is_playing and fill_rect.width() > bar_h * 2.2:
            shimmer_cycle = (progress_ms % 1900) / 1900.0
            shimmer_u = -0.25 + 1.5 * shimmer_cycle
            shimmer_cx = fill_rect.left() + fill_rect.width() * shimmer_u
            band_half = max(18.0, min(64.0, fill_rect.width() * 0.28))
            shimmer = QLinearGradient(shimmer_cx - band_half, cy, shimmer_cx + band_half, cy)
            shimmer.setColorAt(0.0, QColor(255, 255, 255, 0))
            shimmer.setColorAt(0.5, QColor(255, 255, 255, int(125 * intensity)))
            shimmer.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(fill_rect, shimmer)

        painter.restore()

        if draw_playhead:
            pulse = 1.0 + 0.14 * math.sin(progress_ms / 240.0) if is_playing else 0.88
            hover_boost = 1.24 if hovered else 1.0
            orb_r = max(3.0, bar_h * 0.92) * pulse * hover_boost
            painter.setPen(Qt.NoPen)
            painter.setBrush(
                QColor(
                    accent_color.red(),
                    accent_color.green(),
                    accent_color.blue(),
                    int((120 if is_playing else 65) * intensity),
                )
            )
            painter.drawEllipse(QPointF(tip_x, cy), orb_r * 1.45, orb_r * 1.45)
            painter.setBrush(QColor(248, 251, 255, 248 if is_playing else 195))
            painter.drawEllipse(QPointF(tip_x, cy), orb_r, orb_r)

    painter.restore()


def paint_progress_with_timestamps(
    painter: QPainter,
    rect: QRectF,
    progress_ms: int,
    duration_ms: int,
    is_playing: bool,
    primary_color: QColor,
    accent_color: QColor,
    glow_intensity: float = 0.85,
    layout: str = "stacked",
    timestamp_font: Optional[QFont] = None,
    timestamp_color: Optional[QColor] = None,
    bar_height: float = 4.2,
    hovered: bool = False,
) -> None:
    """Paint the animated progress bar paired with elapsed and total timestamps."""
    if rect.width() <= 20.0 or duration_ms <= 0:
        return

    clamped_ms = max(0, min(duration_ms, int(progress_ms)))
    elapsed_txt = format_time_ms(clamped_ms)
    total_txt = format_time_ms(duration_ms)

    font = timestamp_font or QFont("Segoe UI Variable", 8, QFont.DemiBold)
    text_col = timestamp_color or QColor(220, 232, 255, 185)

    painter.save()
    painter.setFont(font)
    fm = QFontMetricsF(font)
    painter.setPen(text_col)

    if layout == "inline":
        elapsed_w = max(fm.horizontalAdvance(elapsed_txt), fm.horizontalAdvance("0:00"))
        total_w = max(fm.horizontalAdvance(total_txt), fm.horizontalAdvance("0:00"))
        gap = 9.0
        bar_left = rect.left() + elapsed_w + gap
        bar_right = rect.right() - total_w - gap
        if bar_right - bar_left > 24.0:
            painter.drawText(
                QRectF(rect.left(), rect.top(), elapsed_w, rect.height()),
                Qt.AlignRight | Qt.AlignVCenter,
                elapsed_txt,
            )
            painter.drawText(
                QRectF(rect.right() - total_w, rect.top(), total_w, rect.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                total_txt,
            )
            bar_rect = QRectF(
                bar_left,
                rect.center().y() - bar_height * 0.5,
                bar_right - bar_left,
                bar_height,
            )
            paint_animated_progress_bar(
                painter,
                bar_rect,
                clamped_ms,
                duration_ms,
                is_playing,
                primary_color,
                accent_color,
                glow_intensity=glow_intensity,
                draw_playhead=True,
                hovered=hovered,
            )
    else:
        bar_rect = QRectF(rect.left(), rect.top() + 2.0, rect.width(), bar_height)
        paint_animated_progress_bar(
            painter,
            bar_rect,
            clamped_ms,
            duration_ms,
            is_playing,
            primary_color,
            accent_color,
            glow_intensity=glow_intensity,
            draw_playhead=True,
            hovered=hovered,
        )
        lbl_top = bar_rect.bottom() + 3.0
        lbl_h = max(12.0, rect.bottom() - lbl_top)
        painter.drawText(
            QRectF(rect.left(), lbl_top, rect.width() * 0.5, lbl_h),
            Qt.AlignLeft | Qt.AlignVCenter,
            elapsed_txt,
        )
        painter.drawText(
            QRectF(rect.left() + rect.width() * 0.5, lbl_top, rect.width() * 0.5, lbl_h),
            Qt.AlignRight | Qt.AlignVCenter,
            total_txt,
        )

    painter.restore()


def draw_mini_equalizer(
    painter: QPainter,
    rect: QRectF,
    progress_ms: int,
    is_playing: bool,
    color: QColor,
) -> None:
    """Draw 3 compact animated equalizer bars indicating active playback."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)

    bar_count = 3
    gap = max(1.5, rect.width() * 0.14)
    bar_w = max(2.0, (rect.width() - gap * (bar_count - 1)) / bar_count)
    t = progress_ms / 1000.0
    phases = (0.0, 2.1, 4.3)
    speeds = (6.4, 8.2, 5.6)

    for idx in range(bar_count):
        if is_playing:
            level = 0.28 + 0.72 * (0.5 + 0.5 * math.sin(t * speeds[idx] + phases[idx]))
        else:
            level = 0.24 + 0.08 * (idx % 2)
        bh = max(bar_w, rect.height() * level)
        bx = rect.left() + idx * (bar_w + gap)
        by = rect.bottom() - bh
        painter.drawRoundedRect(QRectF(bx, by, bar_w, bh), bar_w * 0.45, bar_w * 0.45)

    painter.restore()


def draw_media_glyph(
    painter: QPainter,
    kind: str,
    center: QPointF,
    size: float,
    color: QColor,
) -> None:
    """Paint crisp SF-style vector icons for media transport and pill actions."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    cx, cy = center.x(), center.y()
    r = size * 0.5

    if kind == "play":
        path = QPainterPath()
        # Slightly shifted right for optical centering inside a circle.
        x0 = cx - r * 0.34
        x1 = cx + r * 0.56
        y_top = cy - r * 0.52
        y_bot = cy + r * 0.52
        path.moveTo(x0, y_top)
        path.lineTo(x1, cy)
        path.lineTo(x0, y_bot)
        path.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)
    elif kind == "pause":
        bar_w = max(2.2, r * 0.32)
        bar_h = r * 1.02
        gap = max(2.0, r * 0.26)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(
            QRectF(cx - gap * 0.5 - bar_w, cy - bar_h * 0.5, bar_w, bar_h), 1.1, 1.1
        )
        painter.drawRoundedRect(
            QRectF(cx + gap * 0.5, cy - bar_h * 0.5, bar_w, bar_h), 1.1, 1.1
        )
    elif kind in ("prev", "next"):
        direction = -1.0 if kind == "prev" else 1.0
        bar_w = max(1.8, r * 0.20)
        bar_h = r * 0.94
        bar_x = cx + direction * (r * 0.44) - (bar_w * 0.5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(
            QRectF(bar_x, cy - bar_h * 0.5, bar_w, bar_h), 1.0, 1.0
        )

        tri = QPainterPath()
        tip_x = cx + direction * (r * 0.30)
        base_x = cx - direction * (r * 0.44)
        tri.moveTo(base_x, cy - r * 0.46)
        tri.lineTo(tip_x, cy)
        tri.lineTo(base_x, cy + r * 0.46)
        tri.closeSubpath()
        painter.drawPath(tri)
    elif kind == "sliders":
        pen = QPen(color, max(1.3, size * 0.10), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(color)
        for row_idx, knob_u in enumerate((-0.26, 0.26)):
            y = cy + (-0.25 if row_idx == 0 else 0.25) * size
            painter.drawLine(QPointF(cx - r * 0.72, y), QPointF(cx + r * 0.72, y))
            painter.drawEllipse(QPointF(cx + knob_u * size, y), r * 0.18, r * 0.18)
    elif kind in ("rewind15", "forward15"):
        direction = -1.0 if kind == "rewind15" else 1.0
        pen = QPen(color, max(1.4, size * 0.11), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        arc_r = r * 0.72
        arc_rect = QRectF(cx - arc_r, cy - arc_r, arc_r * 2.0, arc_r * 2.0)
        if direction < 0:
            painter.drawArc(arc_rect, 110 * 16, 235 * 16)
            tip_x = cx - arc_r * 0.34
            tip_y = cy - arc_r * 0.94
            arrow = QPainterPath()
            arrow.moveTo(tip_x + 3.2, tip_y - 2.6)
            arrow.lineTo(tip_x - 1.5, tip_y + 0.5)
            arrow.lineTo(tip_x + 2.6, tip_y + 3.4)
            painter.drawPath(arrow)
        else:
            painter.drawArc(arc_rect, 70 * 16, -235 * 16)
            tip_x = cx + arc_r * 0.34
            tip_y = cy - arc_r * 0.94
            arrow = QPainterPath()
            arrow.moveTo(tip_x - 3.2, tip_y - 2.6)
            arrow.lineTo(tip_x + 1.5, tip_y + 0.5)
            arrow.lineTo(tip_x - 2.6, tip_y + 3.4)
            painter.drawPath(arrow)
        num_font = QFont("Segoe UI Variable", max(6, int(round(size * 0.42))), QFont.Bold)
        painter.setFont(num_font)
        painter.setPen(color)
        painter.drawText(QRectF(cx - r, cy - r * 0.45, size, r * 1.05), Qt.AlignCenter, "15")
    elif kind in ("volume_high", "volume_low", "volume_mute"):
        speaker = QPainterPath()
        speaker.moveTo(cx - r * 0.65, cy - r * 0.28)
        speaker.lineTo(cx - r * 0.25, cy - r * 0.28)
        speaker.lineTo(cx + r * 0.14, cy - r * 0.62)
        speaker.lineTo(cx + r * 0.14, cy + r * 0.62)
        speaker.lineTo(cx - r * 0.25, cy + r * 0.28)
        speaker.lineTo(cx - r * 0.65, cy + r * 0.28)
        speaker.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawPath(speaker)
        pen = QPen(color, max(1.3, size * 0.10), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        if kind == "volume_mute":
            x0, x1 = cx + r * 0.32, cx + r * 0.72
            y0, y1 = cy - r * 0.24, cy + r * 0.24
            painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))
            painter.drawLine(QPointF(x1, y0), QPointF(x0, y1))
        else:
            r1 = r * 0.34
            painter.drawArc(QRectF(cx + r * 0.02, cy - r1, r1 * 2.0, r1 * 2.0), -48 * 16, 96 * 16)
            if kind == "volume_high":
                r2 = r * 0.62
                painter.drawArc(QRectF(cx - r * 0.12, cy - r2, r2 * 2.0, r2 * 2.0), -52 * 16, 104 * 16)
    elif kind == "lyrics":
        pen = QPen(color, max(1.4, size * 0.11), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - r * 0.60, cy - r * 0.42), QPointF(cx + r * 0.60, cy - r * 0.42))
        painter.drawLine(QPointF(cx - r * 0.60, cy), QPointF(cx + r * 0.60, cy))
        painter.drawLine(QPointF(cx - r * 0.60, cy + r * 0.42), QPointF(cx + r * 0.22, cy + r * 0.42))
    elif kind == "close":
        pen = QPen(color, max(1.5, size * 0.13), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        d = r * 0.46
        painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))

    painter.restore()


class MediaIconButton(QPushButton):
    """Frosted vector icon button for media transport (Previous, Play/Pause, Next)."""

    def __init__(
        self,
        kind: str,
        diameter: int = 26,
        emphasized: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._kind = kind
        self._diameter = diameter
        self._emphasized = emphasized
        self._is_playing = False
        self._accent_color = QColor("#3d8dff")
        self._hovered = False
        self._pressed = False

        self.setFixedSize(diameter, diameter)
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0; }")

    def set_kind(self, kind: str) -> None:
        if self._kind != kind:
            self._kind = kind
            self.update()

    def set_playing(self, is_playing: bool) -> None:
        self._is_playing = bool(is_playing)
        if self._kind in ("play", "pause"):
            self._kind = "pause" if self._is_playing else "play"
        self.update()

    def set_accent_color(self, color: QColor) -> None:
        self._accent_color = QColor(color)
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._pressed = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def sizeHint(self) -> QSize:
        return QSize(self._diameter, self._diameter)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = rect.height() * 0.5

        if self._emphasized:
            base_alpha = 205 if self.isEnabled() else 85
            if self._pressed:
                bg = self._accent_color.darker(118)
            elif self._hovered:
                bg = self._accent_color.lighter(115)
            else:
                bg = QColor(self._accent_color)
            bg.setAlpha(base_alpha)
            border = QColor(255, 255, 255, 95 if self._hovered else 55)
        else:
            if self._pressed:
                bg = QColor(255, 255, 255, 58)
            elif self._hovered:
                bg = QColor(255, 255, 255, 38)
            else:
                bg = QColor(255, 255, 255, 18)
            border = QColor(255, 255, 255, 52 if self._hovered else 24)

        if self.hasFocus():
            border = QColor("#8fc1ff")

        painter.setPen(QPen(border, 1.2 if self.hasFocus() else 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)

        icon_col = QColor(255, 255, 255, 248 if self.isEnabled() else 110)
        glyph_size = rect.height() * (0.50 if self._emphasized else 0.46)
        draw_media_glyph(painter, self._kind, rect.center(), glyph_size, icon_col)


class AnimatedProgressBar(QWidget):
    """Animated Spotify / Apple Music style song progress bar widget with optional seek scrubbing."""

    seek_requested = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._progress_ms: int = 0
        self._duration_ms: int = 0
        self._is_playing: bool = False
        self._primary_color = QColor("#208aff")
        self._accent_color = QColor("#74a4ff")
        self._glow_intensity: float = 0.85
        self._timestamp_font = QFont("Segoe UI Variable", 8, QFont.DemiBold)
        self._timestamp_color = QColor(210, 224, 248, 195)
        self._interactive: bool = False
        self._hovered: bool = False
        self._dragging: bool = False
        self._drag_ms: int = 0
        self.setFixedHeight(18)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName("Song progress bar")

    def set_interactive(self, interactive: bool) -> None:
        self._interactive = bool(interactive)
        self.setMouseTracking(self._interactive)
        self.setCursor(Qt.PointingHandCursor if self._interactive else Qt.ArrowCursor)
        self.update()

    def is_interactive(self) -> bool:
        return self._interactive

    def set_playback(self, progress_ms: int, duration_ms: int, is_playing: bool) -> None:
        self._progress_ms = max(0, int(progress_ms))
        self._duration_ms = max(0, int(duration_ms))
        self._is_playing = bool(is_playing)
        if self._duration_ms > 0 and not self._dragging:
            self.setToolTip(
                f"{format_time_ms(self._progress_ms)} / {format_time_ms(self._duration_ms)}"
            )
        self.update()

    def set_theme_colors(
        self, primary_hex: str, accent_hex: str, glow_intensity: int = 85
    ) -> None:
        self._primary_color = QColor(primary_hex)
        self._accent_color = QColor(accent_hex)
        self._glow_intensity = max(0.2, min(1.0, glow_intensity / 100.0))
        self.update()

    def _bar_bounds_x(self) -> tuple[float, float]:
        fm = QFontMetricsF(self._timestamp_font)
        elapsed_txt = format_time_ms(self._drag_ms if self._dragging else self._progress_ms)
        total_txt = format_time_ms(self._duration_ms)
        elapsed_w = max(fm.horizontalAdvance(elapsed_txt), fm.horizontalAdvance("0:00"))
        total_w = max(fm.horizontalAdvance(total_txt), fm.horizontalAdvance("0:00"))
        gap = 9.0
        bar_left = elapsed_w + gap
        bar_right = float(self.width()) - total_w - gap
        return bar_left, bar_right

    def _ms_from_pos_x(self, x: float) -> Optional[int]:
        if self._duration_ms <= 0:
            return None
        bar_left, bar_right = self._bar_bounds_x()
        span = bar_right - bar_left
        if span <= 8.0:
            return None
        frac = max(0.0, min(1.0, (x - bar_left) / span))
        return int(round(frac * self._duration_ms))

    def enterEvent(self, event) -> None:
        if self._interactive:
            self._hovered = True
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered:
            self._hovered = False
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if (
            self._interactive
            and event.button() == Qt.LeftButton
            and self._duration_ms > 0
        ):
            target_ms = self._ms_from_pos_x(event.position().x())
            if target_ms is not None:
                self._dragging = True
                self._drag_ms = target_ms
                self.update()
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    format_time_ms(target_ms),
                    self,
                )
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._interactive and self._duration_ms > 0:
            target_ms = self._ms_from_pos_x(event.position().x())
            if target_ms is not None:
                if self._dragging:
                    self._drag_ms = target_ms
                    self.update()
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    format_time_ms(target_ms),
                    self,
                )
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging and event.button() == Qt.LeftButton:
            target_ms = self._ms_from_pos_x(event.position().x())
            if target_ms is None:
                target_ms = self._drag_ms
            self._dragging = False
            self._progress_ms = target_ms
            self.update()
            self.seek_requested.emit(target_ms)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        if self._duration_ms <= 0:
            return
        display_ms = self._drag_ms if self._dragging else self._progress_ms
        painter = QPainter(self)
        paint_progress_with_timestamps(
            painter,
            QRectF(self.rect()),
            display_ms,
            self._duration_ms,
            self._is_playing,
            self._primary_color,
            self._accent_color,
            glow_intensity=self._glow_intensity,
            layout="inline",
            timestamp_font=self._timestamp_font,
            timestamp_color=self._timestamp_color,
            bar_height=4.5,
            hovered=self._interactive and (self._hovered or self._dragging),
        )
