"""
Persistent per-user configuration and Spotify cache storage.

Stores credentials (`credentials.json`), customization (`settings.json`), and
OAuth tokens (`.spotify_cache`) under the platform app-data directory (`Starlo`),
automatically migrating any legacy local `config.json`, `.spotify_cache`, or
prior `Verse` / `ConstellationLyrics` / `Verci` directories once on first run.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from constellation.config.dpapi import (
    forget_secret,
    is_protected_secret,
    protect_secret,
    unprotect_secret,
)
from constellation.config.models import (
    AppearanceSettings,
    CustomThemePreset,
    SpotifyCredentials,
)

_MAX_CUSTOM_PRESETS = 12
_MAX_BUNDLE_BYTES = 1_048_576


def _legacy_workspace_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def user_data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Starlo"
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "Starlo"
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config_home) if config_home else Path.home() / ".config"
    return base / "Starlo"


def _read_json_any(path: Path, max_bytes: int | None = None) -> object:
    try:
        if max_bytes is not None and path.stat().st_size > max_bytes:
            return None
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _read_json(path: Path) -> dict:
    data = _read_json_any(path)
    return data if isinstance(data, dict) else {}


def _parse_presets_list(raw: object) -> list[CustomThemePreset]:
    if not isinstance(raw, list):
        return []
    presets: list[CustomThemePreset] = []
    seen_ids: set[str] = set()
    for item in raw:
        parsed = CustomThemePreset.from_dict(item)
        if parsed is None or parsed.id in seen_ids:
            continue
        seen_ids.add(parsed.id)
        presets.append(parsed)
        if len(presets) >= _MAX_CUSTOM_PRESETS:
            break
    return presets


def _write_json(path: Path, payload: dict) -> None:
    """Atomically write JSON to `path` so crashes cannot corrupt configuration."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class ConfigStore:
    """Manages loading, migrating, and saving credentials and appearance settings."""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = data_dir or user_data_dir()
        self.credentials_path = self.data_dir / "credentials.json"
        self.settings_path = self.data_dir / "settings.json"
        self.custom_presets_path = self.data_dir / "custom_presets.json"
        self.cache_path = self.data_dir / ".spotify_cache"
        self._migration_marker = self.data_dir / ".legacy_migrated"
        self._migrate_legacy_files()

    def _migrate_legacy_files(self) -> None:
        # Only migrate once so explicitly opting out of saved credentials never resurrects old files.
        if self._migration_marker.exists():
            return

        for legacy_name in ("Verse", "Verci", "ConstellationLyrics"):
            legacy_app_dir = self.data_dir.parent / legacy_name
            for src, dst in (
                (legacy_app_dir / "credentials.json", self.credentials_path),
                (legacy_app_dir / "settings.json", self.settings_path),
                (legacy_app_dir / "custom_presets.json", self.custom_presets_path),
                (legacy_app_dir / ".spotify_cache", self.cache_path),
            ):
                if not dst.exists() and src.exists():
                    try:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dst)
                    except OSError:
                        pass

        legacy_dir = _legacy_workspace_dir()
        legacy_cfg = legacy_dir / "config.json"
        legacy_cache = legacy_dir / ".spotify_cache"

        if not self.credentials_path.exists() and legacy_cfg.exists():
            legacy_data = _read_json(legacy_cfg)
            creds = SpotifyCredentials.from_dict(legacy_data)
            if creds.is_complete:
                creds.remember_credentials = True
                try:
                    self.save_credentials(creds)
                except OSError:
                    pass

        if not self.cache_path.exists() and legacy_cache.exists():
            try:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(legacy_cache, self.cache_path)
            except OSError:
                pass

        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self._migration_marker.write_text("1", encoding="utf-8")
        except OSError:
            pass

    def load_credentials(self) -> SpotifyCredentials:
        data = _read_json(self.credentials_path)
        creds = SpotifyCredentials.from_dict(data)
        stored_secret = creds.client_secret
        creds.client_secret = unprotect_secret(stored_secret)
        if (
            sys.platform == "darwin"
            and creds.remember_credentials
            and creds.client_secret
            and not is_protected_secret(stored_secret)
        ):
            self.save_credentials(creds)
        return creds

    def save_credentials(self, creds: SpotifyCredentials) -> None:
        if creds.remember_credentials:
            payload = creds.to_dict()
            # Protect client_secret at rest using Windows DPAPI (security best practice).
            payload["client_secret"] = protect_secret(payload["client_secret"])
            _write_json(self.credentials_path, payload)
        else:
            forget_secret()
            self.credentials_path.unlink(missing_ok=True)
            self.clear_cache()

    def clear_cache(self) -> None:
        try:
            self.cache_path.unlink(missing_ok=True)
        except OSError:
            pass

    def load_settings(self) -> AppearanceSettings:
        data = _read_json(self.settings_path)
        return AppearanceSettings.from_dict(data)

    def save_settings(self, settings: AppearanceSettings) -> None:
        _write_json(self.settings_path, settings.to_dict())

    def load_custom_presets(self) -> list[CustomThemePreset]:
        raw = _read_json_any(self.custom_presets_path)
        if isinstance(raw, dict):
            raw = raw.get("presets")
        return _parse_presets_list(raw)

    def _write_custom_presets(self, presets: list[CustomThemePreset]) -> None:
        _write_json(
            self.custom_presets_path,
            {"presets": [preset.to_dict() for preset in presets[:_MAX_CUSTOM_PRESETS]]},
        )

    def save_custom_preset(self, preset: CustomThemePreset) -> list[CustomThemePreset]:
        presets = self.load_custom_presets()
        normalized = CustomThemePreset.from_dict(preset.to_dict())
        if normalized is None:
            return presets

        for idx, existing in enumerate(presets):
            if existing.id == normalized.id:
                presets[idx] = normalized
                self._write_custom_presets(presets)
                return presets

        presets.append(normalized)
        if len(presets) > _MAX_CUSTOM_PRESETS:
            presets = presets[-_MAX_CUSTOM_PRESETS:]
        self._write_custom_presets(presets)
        return presets

    def delete_custom_preset(self, preset_id: str) -> list[CustomThemePreset]:
        presets = [p for p in self.load_custom_presets() if p.id != preset_id]
        self._write_custom_presets(presets)
        return presets

    def export_theme_bundle(
        self,
        path: Path,
        settings: AppearanceSettings,
        presets: list[CustomThemePreset],
    ) -> None:
        target = Path(path)
        payload = {
            "version": 1,
            "settings": settings.to_dict(),
            "presets": [preset.to_dict() for preset in presets[:_MAX_CUSTOM_PRESETS]],
        }
        _write_json(target, payload)

    def import_theme_bundle(
        self, path: Path
    ) -> tuple[AppearanceSettings | None, list[CustomThemePreset]]:
        source = Path(path)
        raw = _read_json_any(source, max_bytes=_MAX_BUNDLE_BYTES)
        if not isinstance(raw, dict):
            return None, []
        raw_settings = raw.get("settings")
        settings = (
            AppearanceSettings.from_dict(raw_settings)
            if isinstance(raw_settings, dict)
            else None
        )
        presets = _parse_presets_list(raw.get("presets"))
        return settings, presets
