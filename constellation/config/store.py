"""
Persistent per-user AppData configuration store.

Stores credentials (`credentials.json`), customization (`settings.json`), and
OAuth tokens (`.spotify_cache`) in `%APPDATA%\\Verse` cleanly
outside the source tree, automatically migrating any legacy local `config.json`,
`.spotify_cache`, `%APPDATA%\\ConstellationLyrics`, or `%APPDATA%\\Verci` data once on first run.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from constellation.config.dpapi import protect_secret, unprotect_secret
from constellation.config.models import (
    AppearanceSettings,
    SpotifyCredentials,
)


def _legacy_workspace_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def user_data_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "Verse"


def _read_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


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
        self.cache_path = self.data_dir / ".spotify_cache"
        self._migration_marker = self.data_dir / ".legacy_migrated"
        self._migrate_legacy_files()

    def _migrate_legacy_files(self) -> None:
        # Only migrate once so explicitly opting out of saved credentials never resurrects old files.
        if self._migration_marker.exists():
            return

        for legacy_name in ("Verci", "ConstellationLyrics"):
            legacy_app_dir = self.data_dir.parent / legacy_name
            for src, dst in (
                (legacy_app_dir / "credentials.json", self.credentials_path),
                (legacy_app_dir / "settings.json", self.settings_path),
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
        creds.client_secret = unprotect_secret(creds.client_secret)
        return creds

    def save_credentials(self, creds: SpotifyCredentials) -> None:
        if creds.remember_credentials:
            payload = creds.to_dict()
            # Protect client_secret at rest using Windows DPAPI (security best practice).
            payload["client_secret"] = protect_secret(payload["client_secret"])
            _write_json(self.credentials_path, payload)
        else:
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
