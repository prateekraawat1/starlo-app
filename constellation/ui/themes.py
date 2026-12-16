"""
Theme presets, extensible animation registry, contrast helpers, and app icon generator.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

DARK_TEXT_HEX = "#0b0e17"
LIGHT_TEXT_HEX = "#f6f8ff"


@dataclass(frozen=True)
class ThemePreset:
    id: str
    name: str
    border_primary: str
    border_secondary: str
    star_color: str
    line_color: str


THEME_PRESETS: Tuple[ThemePreset, ...] = (
    ThemePreset(
        id="needle_cobalt",
        name="Needle Cobalt",
        border_primary="#208aff",
        border_secondary="#2e36ff",
        star_color="#74a4ff",
        line_color="#769ce8",
    ),
    ThemePreset(
        id="aurora_mint",
        name="Aurora Mint",
        border_primary="#1de9b6",
        border_secondary="#008cff",
        star_color="#6effd8",
        line_color="#5ec8e8",
    ),
    ThemePreset(
        id="solar_ember",
        name="Solar Ember",
        border_primary="#ff9f43",
        border_secondary="#ff4b6e",
        star_color="#ffd084",
        line_color="#ff9982",
    ),
    ThemePreset(
        id="violet_nebula",
        name="Violet Nebula",
        border_primary="#c56bff",
        border_secondary="#4c57ff",
        star_color="#dfa8ff",
        line_color="#a38eff",
    ),
    ThemePreset(
        id="arctic_silver",
        name="Arctic Silver",
        border_primary="#c4dcff",
        border_secondary="#5887e8",
        star_color="#eef5ff",
        line_color="#9cbbe8",
    ),
    ThemePreset(
        id="rose_kinetic",
        name="Rose Kinetic",
        border_primary="#ff7aa8",
        border_secondary="#ff4582",
        star_color="#ff82ae",
        line_color="#ffeef4",
    ),
)

THEME_BY_ID: Dict[str, ThemePreset] = {preset.id: preset for preset in THEME_PRESETS}


@dataclass(frozen=True)
class AnimationOption:
    id: str
    name: str
    description: str


# Extensible registry for lyric visualization styles.
ANIMATION_OPTIONS: Tuple[AnimationOption, ...] = (
    AnimationOption(
        id="constellation",
        name="Constellation Stars",
        description="4-pointed sparkle stars linked by gliding starlight filaments.",
    ),
    AnimationOption(
        id="kinetic_stack",
        name="Kinetic Stack",
        description="Bold stacked typography with tilted highlight pills and word icons.",
    ),
    AnimationOption(
        id="album_kinetic",
        name="Album Art Float",
        description="Blurred album art backdrop with lyrics floating bottom-to-center.",
    ),
    AnimationOption(
        id="karaoke_flow",
        name="Karaoke Flow",
        description="Apple-style multi-line scrolling lyrics with word-by-word glow.",
    ),
    AnimationOption(
        id="minimal_subtitles",
        name="Minimal Subtitles",
        description="Compact bottom capsule bar that keeps your center screen clear.",
    ),
)

ANIMATION_BY_ID: Dict[str, AnimationOption] = {opt.id: opt for opt in ANIMATION_OPTIONS}

BORDER_MODES: Tuple[Tuple[str, str], ...] = (
    ("corner_roam", "Corner Roam"),
    ("perimeter_sweep", "Perimeter Sweep"),
    ("off", "Off"),
)

BEAT_VISUALIZER_MODES: Tuple[Tuple[str, str], ...] = (
    ("off", "Off"),
    ("border_bars", "Border Equalizer"),
    ("center_halo", "Center Pulse Rings"),
    ("center_wave", "Center Horizon Wave"),
    ("radial_orbit", "Radial Beat Orbit"),
)

STARLIGHT_SPEEDS: Tuple[Tuple[str, str], ...] = (
    ("relaxed", "Relaxed"),
    ("balanced", "Balanced"),
    ("snappy", "Snappy"),
)

FONT_SCALES: Tuple[Tuple[str, str], ...] = (
    ("compact", "Compact"),
    ("standard", "Standard"),
    ("large", "Large"),
)

AUTO_FADE_OPTIONS: Tuple[Tuple[int, str], ...] = (
    (0, "Off"),
    (15, "After 15s"),
    (30, "After 30s"),
    (60, "After 60s"),
)

BORDER_GRADIENT_MODES: Tuple[Tuple[str, str], ...] = (
    ("dual", "Dual Hue"),
    ("single", "Single Hue"),
)

LAUNCHER_THEMES: Tuple[Tuple[str, str], ...] = (
    ("dark", "Dark"),
    ("light", "Light"),
)

PLAYBACK_SOURCES: Tuple[Tuple[str, str], ...] = (
    ("auto", "Auto (Zero-Config + Spotify API)"),
    ("smtc", "System Media Session (No Login)"),
    ("spotify_api", "Spotify Web API Only"),
)


def _linearize_channel(channel_8bit: int) -> float:
    c = channel_8bit / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(color: QColor) -> float:
    """Compute WCAG 2.x relative luminance in [0.0, 1.0]."""
    return (
        0.2126 * _linearize_channel(color.red())
        + 0.7152 * _linearize_channel(color.green())
        + 0.0722 * _linearize_channel(color.blue())
    )


def contrast_text_hex(bg_hex: str) -> str:
    """Pick dark or light foreground hex maximizing WCAG contrast against `bg_hex`."""
    bg_lum = relative_luminance(QColor(bg_hex))
    dark_lum = relative_luminance(QColor(DARK_TEXT_HEX))
    light_lum = relative_luminance(QColor(LIGHT_TEXT_HEX))
    dark_ratio = (max(bg_lum, dark_lum) + 0.05) / (min(bg_lum, dark_lum) + 0.05)
    light_ratio = (max(bg_lum, light_lum) + 0.05) / (min(bg_lum, light_lum) + 0.05)
    return DARK_TEXT_HEX if dark_ratio >= light_ratio else LIGHT_TEXT_HEX


def contrast_text_color(bg_color: QColor) -> QColor:
    """Return high-contrast QColor (#0b0e17 or #f6f8ff) for text on `bg_color`."""
    return QColor(contrast_text_hex(bg_color.name()))


def scale_hex_brightness(hex_color: str, brightness_pct: int) -> QColor:
    """Return `hex_color` scaled in HSL lightness/RGB value by `brightness_pct` (30..100)."""
    color = QColor(hex_color)
    if not color.isValid():
        color = QColor("#208aff")
    factor = max(0.30, min(1.0, int(brightness_pct) / 100.0))
    if factor >= 0.999:
        return color
    return QColor(
        max(0, min(255, round(color.red() * factor))),
        max(0, min(255, round(color.green() * factor))),
        max(0, min(255, round(color.blue() * factor))),
    )


def sparkle_star_path(center: QPointF, outer_r: float, pinch: float = 0.08) -> QPainterPath:
    """Build a 4-pointed concave sparkle star centered at `center`."""
    cx, cy = center.x(), center.y()
    k = outer_r * pinch
    path = QPainterPath()
    path.moveTo(cx, cy - outer_r)
    path.cubicTo(cx + k * 0.25, cy - k, cx + k, cy - k * 0.25, cx + outer_r, cy)
    path.cubicTo(cx + k, cy + k * 0.25, cx + k * 0.25, cy + k, cx, cy + outer_r)
    path.cubicTo(cx - k * 0.25, cy + k, cx - k, cy + k * 0.25, cx - outer_r, cy)
    path.cubicTo(cx - k, cy - k * 0.25, cx - k * 0.25, cy - k, cx, cy - outer_r)
    path.closeSubpath()
    return path


def paint_app_badge(painter: QPainter, width: int, height: int) -> None:
    """Paint Verci's Apple-style squircle badge onto `painter`."""
    painter.setRenderHint(QPainter.Antialiasing)
    pad = max(1.0, width * 0.03)
    r = QRectF(pad, pad, width - 2 * pad, height - 2 * pad)
    radius = width * 0.27
    squircle = QPainterPath()
    squircle.addRoundedRect(r, radius, radius)

    bg = QLinearGradient(0, 0, 0, height)
    bg.setColorAt(0.0, QColor(58, 138, 255))
    bg.setColorAt(1.0, QColor(24, 72, 232))
    painter.fillPath(squircle, bg)

    sheen = QRadialGradient(QPointF(width * 0.35, height * 0.12), width * 0.72)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 95))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillPath(squircle, sheen)

    painter.setPen(QPen(QColor(255, 255, 255, 72), max(1.0, width * 0.018)))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(squircle)

    center = QPointF(width * 0.5, height * 0.5)
    painter.setPen(QPen(QColor(215, 234, 255, 145), max(1.0, width * 0.018)))
    painter.drawEllipse(center, width * 0.26, width * 0.26)

    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(245, 250, 255, 245))
    painter.drawPath(sparkle_star_path(center, width * 0.25, pinch=0.08))


def build_app_icon(size: int = 64) -> QIcon:
    """Create a crisp QIcon for the Windows taskbar and system tray."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    paint_app_badge(painter, size, size)
    painter.end()
    return QIcon(pix)


_GLYPH_KEYWORDS: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("wait", "waiting", "soon", "moment", "hold", "pause", "stay"), "hourglass"),
    (("minute", "minutes", "time", "hour", "hours", "second", "seconds", "clock", "late"), "clock"),
    (("love", "heart", "hearts", "miss", "feel", "kiss", "soul"), "heart"),
    (("song", "sing", "music", "beat", "dance", "melody", "rhythm"), "note"),
    (("star", "stars", "sky", "night", "moon", "light", "shine", "glow", "sun"), "sparkle"),
    (("fire", "burn", "burning", "flame", "flames", "hot", "heat", "blaze"), "flame"),
    (("rain", "raining", "cry", "tears", "tear", "storm", "ocean", "water"), "rain"),
    (("dream", "dreams", "dreaming", "cloud", "clouds", "heaven", "sleep"), "dream"),
    (("fly", "flying", "wing", "wings", "angel", "free", "bird", "soar"), "wing"),
    (("king", "queen", "crown", "gold", "golden", "royal", "throne"), "crown"),
)

_EMOJI_KEYWORDS: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("eye", "eyes", "look", "looks", "watch", "watching", "see", "seen"), "👀"),
    (("love", "loves", "loved", "loving", "heart", "hearts"), "❤️"),
    (("fire", "flame", "flames", "burn", "burning", "hot", "heat", "lit", "blaze"), "🔥"),
    (("cry", "crying", "tear", "tears", "sad", "lonely", "miss", "missing"), "😭"),
    (("kiss", "kisses", "kissing"), "💋"),
    (("laugh", "laughs", "laughing", "funny", "haha", "hahaha", "lol"), "😂"),
    (("dead", "death", "die", "dies", "dying", "kill", "killed"), "💀"),
    (("party", "dance", "dancing", "club", "disco"), "🪩"),
    (("king", "queen", "crown", "slay", "royal"), "👑"),
    (("cash", "money", "rich", "paid", "dollar", "dollars"), "💸"),
    (("angel", "angels", "heaven", "halo"), "😇"),
    (("sun", "sunny", "sunshine", "summer"), "☀️"),
    (("song", "music", "sing", "melody", "beat", "rhythm"), "🎶"),
    (("star", "stars", "shine", "sparkle", "magic"), "✨"),
)


def match_word_glyph(word_text: str) -> Optional[str]:
    """Return a matching vector badge name for common evocative lyric words."""
    clean = "".join(ch for ch in word_text.lower() if ch.isalpha())
    if not clean:
        return None
    for keywords, glyph in _GLYPH_KEYWORDS:
        if clean in keywords:
            return glyph
    return None


def match_word_emoji(word_text: str) -> Optional[str]:
    """Return a matching emoji accent for selected lyric words."""
    clean = "".join(ch for ch in word_text.lower() if ch.isalpha())
    if not clean:
        return None
    for keywords, emoji in _EMOJI_KEYWORDS:
        if clean in keywords:
            return emoji
    return None


def draw_lyric_glyph(
    painter: QPainter,
    kind: str,
    center: QPointF,
    size: float,
    accent: QColor,
    tilt_deg: float = 0.0,
) -> None:
    """Draw crisp vector icons inline with kinetic lyrics."""
    painter.save()
    painter.translate(center)
    if tilt_deg:
        painter.rotate(tilt_deg)

    r = size * 0.5
    if kind == "hourglass":
        pen = QPen(accent, max(2.2, size * 0.13), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(-r * 0.62, -r * 0.85)
        path.lineTo(r * 0.62, -r * 0.85)
        path.lineTo(-r * 0.58, r * 0.85)
        path.lineTo(r * 0.62, r * 0.85)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "clock":
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(0, 0), r * 0.92, r * 0.78)
        hand_pen = QPen(
            contrast_text_color(accent),
            max(2.0, size * 0.12),
            Qt.SolidLine,
            Qt.RoundCap,
        )
        painter.setPen(hand_pen)
        painter.drawLine(QPointF(0, 0), QPointF(0, -r * 0.42))
        painter.drawLine(QPointF(0, 0), QPointF(-r * 0.34, r * 0.18))
    elif kind == "heart":
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        hp = QPainterPath()
        hp.moveTo(0, r * 0.72)
        hp.cubicTo(-r * 1.05, r * 0.05, -r * 0.85, -r * 0.95, 0, -r * 0.30)
        hp.cubicTo(r * 0.85, -r * 0.95, r * 1.05, r * 0.05, 0, r * 0.72)
        painter.drawPath(hp)
    elif kind == "note":
        pen = QPen(accent, max(2.2, size * 0.13), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(-r * 0.25, r * 0.48), r * 0.34, r * 0.25)
        painter.drawLine(QPointF(r * 0.05, r * 0.46), QPointF(r * 0.05, -r * 0.75))
        painter.drawLine(QPointF(r * 0.05, -r * 0.75), QPointF(r * 0.56, -r * 0.48))
    elif kind == "flame":
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        fp = QPainterPath()
        fp.moveTo(0, -r * 0.92)
        fp.cubicTo(r * 0.75, -r * 0.20, r * 0.78, r * 0.78, 0, r * 0.85)
        fp.cubicTo(-r * 0.78, r * 0.78, -r * 0.75, -r * 0.20, 0, -r * 0.92)
        painter.drawPath(fp)
    elif kind == "rain":
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        dp = QPainterPath()
        dp.moveTo(0, -r * 0.88)
        dp.cubicTo(r * 0.65, r * 0.05, r * 0.58, r * 0.82, 0, r * 0.82)
        dp.cubicTo(-r * 0.58, r * 0.82, -r * 0.65, r * 0.05, 0, -r * 0.88)
        painter.drawPath(dp)
    elif kind == "dream":
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(-r * 0.36, r * 0.15), r * 0.42, r * 0.36)
        painter.drawEllipse(QPointF(r * 0.08, -r * 0.08), r * 0.48, r * 0.44)
        painter.drawEllipse(QPointF(r * 0.45, r * 0.18), r * 0.34, r * 0.30)
        painter.drawRoundedRect(QRectF(-r * 0.65, r * 0.12, r * 1.32, r * 0.42), r * 0.2, r * 0.2)
    elif kind == "wing":
        pen = QPen(accent, max(2.0, size * 0.12), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        wp = QPainterPath()
        wp.moveTo(-r * 0.85, r * 0.25)
        wp.quadTo(-r * 0.35, -r * 0.75, 0, -r * 0.10)
        wp.quadTo(r * 0.35, -r * 0.75, r * 0.85, r * 0.25)
        painter.drawPath(wp)
    elif kind == "crown":
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        cp = QPainterPath()
        cp.moveTo(-r * 0.78, r * 0.55)
        cp.lineTo(-r * 0.85, -r * 0.42)
        cp.lineTo(-r * 0.32, r * 0.05)
        cp.lineTo(0, -r * 0.65)
        cp.lineTo(r * 0.32, r * 0.05)
        cp.lineTo(r * 0.85, -r * 0.42)
        cp.lineTo(r * 0.78, r * 0.55)
        cp.closeSubpath()
        painter.drawPath(cp)
    else:
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawPath(sparkle_star_path(QPointF(0, 0), r * 0.95, pinch=0.12))

    painter.restore()
