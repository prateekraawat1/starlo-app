"""Adaptive color palette extraction from album artwork."""
from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage


def _quantize_color(c: QColor) -> Tuple[int, int, int]:
    return (c.red() // 24 * 24 + 12, c.green() // 24 * 24 + 12, c.blue() // 24 * 24 + 12)


def _hue_distance(c1: QColor, c2: QColor) -> float:
    h1, s1, v1, _ = c1.getHsvF()
    h2, s2, v2, _ = c2.getHsvF()
    if h1 < 0 or h2 < 0:
        return abs(v1 - v2)
    dh = abs(h1 - h2)
    dh = min(dh, 1.0 - dh) * 2.0
    return dh + 0.35 * abs(s1 - s2) + 0.35 * abs(v1 - v2)


def extract_album_palette(
    image: Optional[QImage],
    fallback: Tuple[str, str, str, str] = ("#208aff", "#2e36ff", "#74a4ff", "#769ce8"),
) -> Tuple[str, str, str, str]:
    """
    Extract `(border_primary, border_secondary, star_color, line_color)` hex colors
    from `image`, keeping bright readable accents for overlay text and glow.
    """
    if image is None or image.isNull():
        return fallback

    sample = image.scaled(36, 36, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    buckets: dict[Tuple[int, int, int], float] = {}

    for y in range(sample.height()):
        for x in range(sample.width()):
            col = sample.pixelColor(x, y)
            _, sat, val, _ = col.getHsvF()
            if val < 0.14 or val > 0.96:
                continue
            weight = 0.35 + sat * 1.8 + (1.0 - abs(val - 0.62)) * 0.5
            key = _quantize_color(col)
            buckets[key] = buckets.get(key, 0.0) + weight

    if not buckets:
        return fallback

    ranked: List[QColor] = [
        QColor(*rgb)
        for rgb, _ in sorted(buckets.items(), key=lambda kv: kv[1], reverse=True)
    ]

    primary = QColor(ranked[0])
    # Ensure primary border hue has punchy luminance & saturation.
    h, s, v, _ = primary.getHsvF()
    primary.setHsvF(max(0.0, h), max(0.55, s), max(0.68, min(0.95, v)))

    secondary = primary.lighter(115)
    for cand in ranked[1:]:
        if _hue_distance(primary, cand) >= 0.24:
            secondary = QColor(cand)
            sh, ss, sv, _ = secondary.getHsvF()
            secondary.setHsvF(max(0.0, sh), max(0.50, ss), max(0.62, min(0.92, sv)))
            break

    star = QColor(primary)
    st_h, st_s, st_v, _ = star.getHsvF()
    star.setHsvF(max(0.0, st_h), min(0.75, max(0.38, st_s)), max(0.88, st_v))

    line = QColor(secondary)
    ln_h, ln_s, ln_v, _ = line.getHsvF()
    line.setHsvF(max(0.0, ln_h), min(0.68, max(0.32, ln_s)), max(0.82, ln_v))

    return (primary.name(), secondary.name(), star.name(), line.name())
