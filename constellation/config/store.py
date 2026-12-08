"""
Persistent per-user AppData configuration store.

Stores credentials (`credentials.json`), customization (`settings.json`), and
OAuth tokens (`.spotify_cache`) in `%APPDATA%\\Verci` cleanly
outside the source tree, automatically migrating any legacy local `config.json`,
`.spotify_cache`, or `%APPDATA%\\ConstellationLyrics` data on first run.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from constellation.config.models import (
    DEFAULT_REDIRECT_URI,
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
    return base / "Verci"


def _read_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


class ConfigStore:
    """Manages loading, migrating, and saving credentials and appearance settings."""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = data_dir or user_data_dir()
        self.credentials_path = self.data_dir / "credentials.json"
        self.settings_path = self.data_dir / "settings.json"
        self.cache_path = self.data_dir / ".spotify_cache"
        self._migrate_legacy_files()

    def _migrate_legacy_files(self) -> None:
        legacy_app_dir = self.data_dir.parent / "ConstellationLyrics"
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
            if legacy_data.get("client_id") and legacy_data.get("client_secret"):
                creds = SpotifyCredentials(
                    client_id=str(legacy_data.get("client_id", "")).strip(),
                    client_secret=str(legacy_data.get("client_secret", "")).strip(),
                    redirect_uri=str(
                        legacy_data.get("redirect_uri", DEFAULT_REDIRECT_URI)
                    ).strip()
                    or DEFAULT_REDIRECT_URI,
                    remember_credentials=True,
                )
                try:
                    _write_json(self.credentials_path, creds.to_dict())
                except OSError:
                    pass

        if not self.cache_path.exists() and legacy_cache.exists():
            try:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(legacy_cache, self.cache_path)
            except OSError:
                pass

    def load_credentials(self) -> SpotifyCredentials:
        data = _read_json(self.credentials_path)
        return SpotifyCredentials(
            client_id=str(data.get("client_id", "")).strip(),
            client_secret=str(data.get("client_secret", "")).strip(),
            redirect_uri=str(data.get("redirect_uri", DEFAULT_REDIRECT_URI)).strip()
            or DEFAULT_REDIRECT_URI,
            remember_credentials=bool(data.get("remember_credentials", True)),
        )

    def save_credentials(self, creds: SpotifyCredentials) -> None:
        if creds.remember_credentials:
            _write_json(self.credentials_path, creds.to_dict())
        elif self.credentials_path.exists():
            try:
                self.credentials_path.unlink()
            except OSError:
                pass

    def clear_cache(self) -> None:
        if self.cache_path.exists():
            try:
                self.cache_path.unlink()
            except OSError:
                pass

    def load_settings(self) -> AppearanceSettings:
        data = _read_json(self.settings_path)
        return AppearanceSettings.from_dict(data)

    def save_settings(self, settings: AppearanceSettings) -> None:
        _write_json(self.settings_path, settings.to_dict())
