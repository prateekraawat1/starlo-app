"""Tests for configuration validation, redirect URI checks, and ConfigStore."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from constellation.config.models import (
    DEFAULT_REDIRECT_URI,
    AppearanceSettings,
    SpotifyCredentials,
    validate_redirect_uri,
)
from constellation.config.store import ConfigStore


class TestAppearanceSettings:
    def test_from_dict_clamps_and_handles_invalid_types(self):
        settings = AppearanceSettings.from_dict(
            {
                "glow_intensity": "not-a-number",
                "background_opacity": None,
                "border_primary_hex": "invalid-hex",
                "border_secondary_hex": "#123456",
                "star_color_hex": "#GG0000",
                "line_color_hex": "#abcdef",
                "animation_id": "unknown_mode",
                "border_mode": "invalid_border",
                "starlight_speed": "warp",
                "font_scale": "giant",
            }
        )
        defaults = AppearanceSettings()
        assert settings.glow_intensity == defaults.glow_intensity
        assert settings.background_opacity == defaults.background_opacity
        assert settings.border_primary_hex == defaults.border_primary_hex
        assert settings.border_secondary_hex == "#123456"
        assert settings.star_color_hex == defaults.star_color_hex
        assert settings.line_color_hex == "#abcdef"
        assert settings.animation_id == defaults.animation_id
        assert settings.border_mode == defaults.border_mode
        assert settings.starlight_speed == defaults.starlight_speed
        assert settings.font_scale == defaults.font_scale

    def test_from_dict_clamps_numeric_bounds(self):
        low = AppearanceSettings.from_dict({"glow_intensity": -5, "background_opacity": 0})
        high = AppearanceSettings.from_dict({"glow_intensity": 500, "background_opacity": 999})
        assert low.glow_intensity == 20
        assert low.background_opacity == 35
        assert high.glow_intensity == 100
        assert high.background_opacity == 100

    def test_from_dict_accepts_non_dict_gracefully(self):
        settings = AppearanceSettings.from_dict(None)  # type: ignore[arg-type]
        assert settings == AppearanceSettings()


class TestRedirectUriValidation:
    @pytest.mark.parametrize(
        "uri",
        [
            "http://127.0.0.1:8888/callback",
            "http://localhost:8888/callback",
            "http://[::1]:8888/callback",
            "https://example.com/callback",
        ],
    )
    def test_valid_redirect_uris(self, uri: str):
        ok, err = validate_redirect_uri(uri)
        assert ok is True
        assert err == ""

    @pytest.mark.parametrize(
        "uri",
        [
            "ftp://127.0.0.1:8888/callback",
            "javascript:alert(1)",
            "http://evil.com/callback",
            "http://192.168.1.50:8888/callback",
            "https://",
        ],
    )
    def test_invalid_or_insecure_redirect_uris(self, uri: str):
        ok, err = validate_redirect_uri(uri)
        assert ok is False
        assert err != ""


class TestSpotifyCredentials:
    def test_from_dict_normalizes_fields(self):
        creds = SpotifyCredentials.from_dict(
            {
                "client_id": "  abc123456789  ",
                "client_secret": "  secret_val  ",
                "redirect_uri": "",
                "remember_credentials": False,
            }
        )
        assert creds.client_id == "abc123456789"
        assert creds.client_secret == "secret_val"
        assert creds.redirect_uri == DEFAULT_REDIRECT_URI
        assert creds.remember_credentials is False
        assert creds.masked_client_id() == "abc1••••6789"


class TestConfigStore:
    def test_save_and_load_credentials_protects_secret_on_windows(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Verci")
        creds = SpotifyCredentials(
            client_id="client_1234567890",
            client_secret="super_secret_value_xyz",
            redirect_uri=DEFAULT_REDIRECT_URI,
            remember_credentials=True,
        )
        store.save_credentials(creds)

        raw = json.loads(store.credentials_path.read_text(encoding="utf-8"))
        if sys.platform == "win32":
            assert raw["client_secret"] != "super_secret_value_xyz"
            assert raw["client_secret"].startswith("dpapi:")

        loaded = store.load_credentials()
        assert loaded.client_id == "client_1234567890"
        assert loaded.client_secret == "super_secret_value_xyz"
        assert loaded.remember_credentials is True

    def test_disabling_remember_deletes_saved_credentials_and_cache(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Verci")
        store.save_credentials(
            SpotifyCredentials(
                client_id="cid123",
                client_secret="csec456",
                remember_credentials=True,
            )
        )
        store.cache_path.write_text('{"access_token": "tok"}', encoding="utf-8")

        store.save_credentials(
            SpotifyCredentials(
                client_id="cid123",
                client_secret="csec456",
                remember_credentials=False,
            )
        )
        assert not store.credentials_path.exists()
        assert not store.cache_path.exists()

    def test_legacy_migration_runs_once_and_does_not_resurrect_after_opt_out(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        ws = tmp_path / "ws"
        ws.mkdir()
        (ws / "config.json").write_text(
            json.dumps({"client_id": "legacy_id", "client_secret": "legacy_sec"}),
            encoding="utf-8",
        )
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: ws)
        app_dir = tmp_path / "appdata" / "Verci"

        store1 = ConfigStore(data_dir=app_dir)
        assert store1.load_credentials().client_id == "legacy_id"

        # User opts out of saving credentials.
        store1.save_credentials(
            SpotifyCredentials(client_id="legacy_id", client_secret="legacy_sec", remember_credentials=False)
        )
        assert not store1.credentials_path.exists()

        # Re-initializing ConfigStore must not re-import legacy config.json again.
        store2 = ConfigStore(data_dir=app_dir)
        assert not store2.credentials_path.exists()
        assert store2.load_credentials().client_id == ""

    def test_loads_plaintext_legacy_secret_seamlessly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Verci")
        store.credentials_path.parent.mkdir(parents=True, exist_ok=True)
        store.credentials_path.write_text(
            json.dumps({"client_id": "cid", "client_secret": "plain_secret"}),
            encoding="utf-8",
        )
        loaded = store.load_credentials()
        assert loaded.client_secret == "plain_secret"
