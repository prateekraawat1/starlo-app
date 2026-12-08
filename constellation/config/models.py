"""Typed configuration models for credentials and visual customization."""
from __future__ import annotations

from dataclasses import asdict, dataclass

DEFAULT_REDIRECT_URI = "http://127.0.0.1:8888/callback"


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

    def to_dict(self) -> dict:
        return {
            "client_id": self.client_id.strip(),
            "client_secret": self.client_secret.strip(),
            "redirect_uri": self.redirect_uri.strip() or DEFAULT_REDIRECT_URI,
            "remember_credentials": bool(self.remember_credentials),
        }


@dataclass
class AppearanceSettings:
    """User-customizable colors, animations, and overlay presentation settings."""

    theme_id: str = "needle_cobalt"
    border_primary_hex: str = "#208aff"
    border_secondary_hex: str = "#2e36ff"
    star_color_hex: str = "#74a4ff"
    line_color_hex: str = "#769ce8"
    animation_id: str = "constellation"
    border_mode: str = "corner_roam"  # "corner_roam" | "perimeter_sweep" | "off"
    starlight_speed: str = "balanced"  # "relaxed" | "balanced" | "snappy"
    glow_intensity: int = 85           # 20..100
    background_opacity: int = 94       # 35..100
    font_scale: str = "standard"       # "compact" | "standard" | "large"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AppearanceSettings":
        defaults = cls()
        return cls(
            theme_id=str(data.get("theme_id", defaults.theme_id)),
            border_primary_hex=str(data.get("border_primary_hex", defaults.border_primary_hex)),
            border_secondary_hex=str(data.get("border_secondary_hex", defaults.border_secondary_hex)),
            star_color_hex=str(data.get("star_color_hex", defaults.star_color_hex)),
            line_color_hex=str(data.get("line_color_hex", defaults.line_color_hex)),
            animation_id=str(data.get("animation_id", defaults.animation_id)),
            border_mode=str(data.get("border_mode", defaults.border_mode)),
            starlight_speed=str(data.get("starlight_speed", defaults.starlight_speed)),
            glow_intensity=max(20, min(100, int(data.get("glow_intensity", defaults.glow_intensity)))),
            background_opacity=max(35, min(100, int(data.get("background_opacity", defaults.background_opacity)))),
            font_scale=str(data.get("font_scale", defaults.font_scale)),
        )
