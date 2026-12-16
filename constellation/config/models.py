"""Typed configuration models for credentials and visual customization."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlparse

DEFAULT_REDIRECT_URI = "http://127.0.0.1:8888/callback"

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

VALID_ANIMATION_IDS = frozenset({
    "constellation",
    "kinetic_stack",
    "album_kinetic",
    "karaoke_flow",
    "minimal_subtitles",
})
VALID_BORDER_MODES = frozenset({"corner_roam", "perimeter_sweep", "off"})
VALID_BEAT_VISUALIZER_MODES = frozenset({
    "off",
    "border_bars",
    "center_halo",
    "center_wave",
    "radial_orbit",
})
VALID_STARLIGHT_SPEEDS = frozenset({"relaxed", "balanced", "snappy"})
VALID_FONT_SCALES = frozenset({"compact", "standard", "large"})
VALID_AUTO_FADE_SECONDS = frozenset({0, 15, 30, 60})
VALID_BORDER_GRADIENT_MODES = frozenset({"dual", "single"})
VALID_LAUNCHER_THEMES = frozenset({"dark", "light"})
VALID_PLAYBACK_SOURCES = frozenset({"auto", "smtc", "spotify_api"})


def validate_redirect_uri(uri: str) -> tuple[bool, str]:
    """Validate Spotify OAuth redirect URI to block unsafe schemes and non-loopback HTTP."""
    candidate = uri.strip()
    if not candidate:
        return False, "Redirect URI cannot be empty."

    parsed = urlparse(candidate)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        return False, "Redirect URI must start with http:// or https://."

    host = (parsed.hostname or "").lower()
    if not host:
        return False, "Redirect URI must include a valid host (for example http://127.0.0.1:8888/callback)."

    if scheme == "http" and host not in _LOOPBACK_HOSTS:
        return (
            False,
            "Plaintext http:// Redirect URIs are restricted to loopback hosts (127.0.0.1, localhost, or [::1]).",
        )
    return True, ""


def _valid_hex(value: Any, fallback: str) -> str:
    text = str(value).strip() if value is not None else ""
    return text if _HEX_COLOR_RE.match(text) else fallback


def _valid_choice(value: Any, allowed: frozenset[str], fallback: str) -> str:
    text = str(value).strip() if value is not None else ""
    return text if text in allowed else fallback


def _clamped_int(value: Any, low: int, high: int, fallback: int) -> int:
    if value is None or isinstance(value, bool):
        return fallback
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, parsed))


@dataclass
class SpotifyCredentials:
    client_id: str = ""
    client_secret: str = ""
    redirect_uri: str = DEFAULT_REDIRECT_URI
    remember_credentials: bool = True

    @property
    def is_complete(self) -> bool:
        return bool(self.client_id.strip() and self.client_secret.strip())

    def masked_client_id(self) -> str:
        cid = self.client_id.strip()
        if len(cid) <= 8:
            return "•" * len(cid)
        return f"{cid[:4]}••••{cid[-4:]}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "client_id": self.client_id.strip(),
            "client_secret": self.client_secret.strip(),
            "redirect_uri": self.redirect_uri.strip() or DEFAULT_REDIRECT_URI,
            "remember_credentials": bool(self.remember_credentials),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "SpotifyCredentials":
        if not isinstance(data, dict):
            return cls()
        raw_uri = str(data.get("redirect_uri") or DEFAULT_REDIRECT_URI).strip() or DEFAULT_REDIRECT_URI
        ok, _ = validate_redirect_uri(raw_uri)
        return cls(
            client_id=str(data.get("client_id") or "").strip(),
            client_secret=str(data.get("client_secret") or "").strip(),
            redirect_uri=raw_uri if ok else DEFAULT_REDIRECT_URI,
            remember_credentials=bool(data.get("remember_credentials", True)),
        )


@dataclass(frozen=True)
class CustomThemePreset:
    """User-saved color preset persisted in AppData."""

    id: str
    name: str
    border_primary_hex: str
    border_secondary_hex: str
    star_color_hex: str
    line_color_hex: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "CustomThemePreset | None":
        if not isinstance(data, dict):
            return None
        pid = str(data.get("id") or "").strip()[:48]
        name = str(data.get("name") or "").strip()[:32]
        if not pid or not name:
            return None
        defaults = AppearanceSettings()
        return cls(
            id=pid,
            name=name,
            border_primary_hex=_valid_hex(data.get("border_primary_hex"), defaults.border_primary_hex),
            border_secondary_hex=_valid_hex(data.get("border_secondary_hex"), defaults.border_secondary_hex),
            star_color_hex=_valid_hex(data.get("star_color_hex"), defaults.star_color_hex),
            line_color_hex=_valid_hex(data.get("line_color_hex"), defaults.line_color_hex),
        )


@dataclass
class AppearanceSettings:
    """User-customizable colors, animations, and overlay presentation settings."""

    theme_id: str = "needle_cobalt"
    border_primary_hex: str = "#208aff"
    border_secondary_hex: str = "#2e36ff"
    star_color_hex: str = "#74a4ff"
    line_color_hex: str = "#769ce8"
    animation_id: str = "constellation"
    border_mode: str = "corner_roam"   # "corner_roam" | "perimeter_sweep" | "off"
    beat_visualizer_mode: str = "off"  # "off" | "border_bars" | "center_halo" | "center_wave" | "radial_orbit"
    starlight_speed: str = "balanced"   # "relaxed" | "balanced" | "snappy"
    glow_intensity: int = 85            # 20..100
    background_opacity: int = 94        # 35..100
    font_scale: str = "standard"        # "compact" | "standard" | "large"
    target_screen_index: int = 0        # -1 (All Displays) | 0..15
    album_sync_colors: bool = False
    auto_fade_paused_sec: int = 30      # 0 (off) | 15 | 30 | 60 (clamped 0..120)
    lyric_offset_ms: int = 0            # -2000..+2000
    show_album_card: bool = True
    show_progress_bar: bool = True
    show_lyrics: bool = True
    keep_screen_awake: bool = False
    border_thickness: int = 50             # 20..100
    border_gradient_mode: str = "dual"     # "dual" | "single"
    border_primary_brightness: int = 100   # 30..100
    border_secondary_brightness: int = 100 # 30..100
    launcher_theme: str = "dark"           # "dark" | "light"
    playback_source: str = "auto"          # "auto" | "smtc" | "spotify_api"
    audio_reactive_beat: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "AppearanceSettings":
        defaults = cls()
        if not isinstance(data, dict):
            return defaults
        return cls(
            theme_id=str(data.get("theme_id") or defaults.theme_id).strip() or defaults.theme_id,
            border_primary_hex=_valid_hex(data.get("border_primary_hex"), defaults.border_primary_hex),
            border_secondary_hex=_valid_hex(data.get("border_secondary_hex"), defaults.border_secondary_hex),
            star_color_hex=_valid_hex(data.get("star_color_hex"), defaults.star_color_hex),
            line_color_hex=_valid_hex(data.get("line_color_hex"), defaults.line_color_hex),
            animation_id=_valid_choice(data.get("animation_id"), VALID_ANIMATION_IDS, defaults.animation_id),
            border_mode=_valid_choice(data.get("border_mode"), VALID_BORDER_MODES, defaults.border_mode),
            beat_visualizer_mode=_valid_choice(
                data.get("beat_visualizer_mode"),
                VALID_BEAT_VISUALIZER_MODES,
                defaults.beat_visualizer_mode,
            ),
            starlight_speed=_valid_choice(data.get("starlight_speed"), VALID_STARLIGHT_SPEEDS, defaults.starlight_speed),
            glow_intensity=_clamped_int(data.get("glow_intensity"), 20, 100, defaults.glow_intensity),
            background_opacity=_clamped_int(data.get("background_opacity"), 35, 100, defaults.background_opacity),
            font_scale=_valid_choice(data.get("font_scale"), VALID_FONT_SCALES, defaults.font_scale),
            target_screen_index=_clamped_int(data.get("target_screen_index"), -1, 15, defaults.target_screen_index),
            album_sync_colors=bool(data.get("album_sync_colors", defaults.album_sync_colors)),
            auto_fade_paused_sec=_clamped_int(
                data.get("auto_fade_paused_sec"), 0, 120, defaults.auto_fade_paused_sec
            ),
            lyric_offset_ms=_clamped_int(data.get("lyric_offset_ms"), -2000, 2000, defaults.lyric_offset_ms),
            show_album_card=bool(data.get("show_album_card", defaults.show_album_card)),
            show_progress_bar=bool(data.get("show_progress_bar", defaults.show_progress_bar)),
            show_lyrics=bool(data.get("show_lyrics", defaults.show_lyrics)),
            keep_screen_awake=bool(data.get("keep_screen_awake", defaults.keep_screen_awake)),
            border_thickness=_clamped_int(
                data.get("border_thickness"), 20, 100, defaults.border_thickness
            ),
            border_gradient_mode=_valid_choice(
                data.get("border_gradient_mode"),
                VALID_BORDER_GRADIENT_MODES,
                defaults.border_gradient_mode,
            ),
            border_primary_brightness=_clamped_int(
                data.get("border_primary_brightness"),
                30,
                100,
                defaults.border_primary_brightness,
            ),
            border_secondary_brightness=_clamped_int(
                data.get("border_secondary_brightness"),
                30,
                100,
                defaults.border_secondary_brightness,
            ),
            launcher_theme=_valid_choice(
                data.get("launcher_theme"),
                VALID_LAUNCHER_THEMES,
                defaults.launcher_theme,
            ),
            playback_source=_valid_choice(
                data.get("playback_source"),
                VALID_PLAYBACK_SOURCES,
                defaults.playback_source,
            ),
            audio_reactive_beat=bool(
                data.get("audio_reactive_beat", defaults.audio_reactive_beat)
            ),
        )
