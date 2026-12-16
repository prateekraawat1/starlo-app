"""Tests for configuration validation, redirect URI checks, and ConfigStore."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from constellation.config.dpapi import CredentialStoreError
from constellation.config.models import (
    DEFAULT_REDIRECT_URI,
    AppearanceSettings,
    CustomThemePreset,
    SpotifyCredentials,
    validate_redirect_uri,
)
from constellation.config.store import ConfigStore, user_data_dir


@pytest.fixture(autouse=True)
def fake_keyring(monkeypatch: pytest.MonkeyPatch) -> dict[tuple[str, str], str]:
    keychain: dict[tuple[str, str], str] = {}
    monkeypatch.setitem(
        sys.modules,
        "keyring",
        SimpleNamespace(
            get_password=lambda service, account: keychain.get((service, account)),
            set_password=lambda service, account, secret: keychain.__setitem__(
                (service, account), secret
            ),
            delete_password=lambda service, account: keychain.pop((service, account), None),
        ),
    )
    return keychain


def test_user_data_dir_uses_macos_application_support(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("APPDATA", raising=False)

    assert user_data_dir() == tmp_path / "Library" / "Application Support" / "Starlo"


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
                "beat_visualizer_mode": "invalid_vis",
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
        assert settings.beat_visualizer_mode == defaults.beat_visualizer_mode
        assert settings.starlight_speed == defaults.starlight_speed
        assert settings.font_scale == defaults.font_scale
        assert settings.show_progress_bar is True
        assert settings.show_lyrics is True
        assert settings.keep_screen_awake is False

    def test_from_dict_preserves_phase1_toggles(self):
        settings = AppearanceSettings.from_dict(
            {"show_progress_bar": False, "show_lyrics": False, "keep_screen_awake": True}
        )
        assert settings.show_progress_bar is False
        assert settings.show_lyrics is False
        assert settings.keep_screen_awake is True

    def test_from_dict_clamps_phase2_rim_and_theme_fields(self):
        settings = AppearanceSettings.from_dict(
            {
                "border_thickness": 999,
                "border_gradient_mode": "single",
                "border_primary_brightness": 10,
                "border_secondary_brightness": 150,
                "launcher_theme": "light",
            }
        )
        assert settings.border_thickness == 100
        assert settings.border_gradient_mode == "single"
        assert settings.border_primary_brightness == 30
        assert settings.border_secondary_brightness == 100
        assert settings.launcher_theme == "light"

        invalid = AppearanceSettings.from_dict(
            {
                "border_thickness": 5,
                "border_gradient_mode": "rainbow",
                "launcher_theme": "neon",
            }
        )
        assert invalid.border_thickness == 20
        assert invalid.border_gradient_mode == "dual"
        assert invalid.launcher_theme == "dark"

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
    def test_macos_saves_client_secret_in_keychain(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_keyring
    ):
        monkeypatch.setattr(sys, "platform", "darwin")
        store = ConfigStore(data_dir=tmp_path / "Starlo")

        store.save_credentials(
            SpotifyCredentials(
                client_id="client_1234567890",
                client_secret="private-client-secret",
                remember_credentials=True,
            )
        )

        raw = json.loads(store.credentials_path.read_text(encoding="utf-8"))
        assert raw["client_secret"] != "private-client-secret"
        assert raw["client_secret"].startswith("keyring:")
        assert store.load_credentials().client_secret == "private-client-secret"
        assert fake_keyring[("Starlo", "spotify-client-secret")] == "private-client-secret"

        store.save_credentials(
            SpotifyCredentials(
                client_id="client_1234567890",
                client_secret="private-client-secret",
                remember_credentials=False,
            )
        )
        assert fake_keyring == {}

    def test_macos_migrates_plaintext_client_secret_to_keychain(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(sys, "platform", "darwin")
        store = ConfigStore(data_dir=tmp_path / "Starlo")
        store.credentials_path.parent.mkdir(parents=True, exist_ok=True)
        store.credentials_path.write_text(
            json.dumps(
                {
                    "client_id": "client_1234567890",
                    "client_secret": "legacy-client-secret",
                    "remember_credentials": True,
                }
            ),
            encoding="utf-8",
        )

        creds = store.load_credentials()

        assert creds.client_secret == "legacy-client-secret"
        raw = json.loads(store.credentials_path.read_text(encoding="utf-8"))
        assert raw["client_secret"].startswith("keyring:")
        assert "legacy-client-secret" not in store.credentials_path.read_text(encoding="utf-8")

    def test_macos_keychain_failure_does_not_fall_back_to_plaintext(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(sys, "platform", "darwin")

        class BackendError(Exception):
            pass

        def fail_to_save(*_args):
            raise BackendError("keychain unavailable")

        monkeypatch.setitem(
            sys.modules,
            "keyring",
            SimpleNamespace(
                set_password=fail_to_save,
                errors=SimpleNamespace(KeyringError=BackendError),
            ),
        )
        monkeypatch.setattr(
            "constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "workspace"
        )
        store = ConfigStore(data_dir=tmp_path / "Starlo")

        with pytest.raises(CredentialStoreError, match="Could not save the Spotify Client Secret"):
            store.save_credentials(
                SpotifyCredentials(client_id="cid123", client_secret="private-secret")
            )

        assert not store.credentials_path.exists()

    def test_save_and_load_credentials_protects_secret_on_windows(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Starlo")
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
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Starlo")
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
        app_dir = tmp_path / "appdata" / "Starlo"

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

    def test_migrates_legacy_verse_appdata_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        verse_dir = tmp_path / "appdata" / "Verse"
        verse_dir.mkdir(parents=True)
        (verse_dir / "credentials.json").write_text(
            json.dumps({"client_id": "verse_id", "client_secret": "verse_sec"}),
            encoding="utf-8",
        )
        (verse_dir / "settings.json").write_text(
            json.dumps({"animation_id": "kinetic_stack"}),
            encoding="utf-8",
        )
        (verse_dir / "custom_presets.json").write_text(
            json.dumps({"presets": []}),
            encoding="utf-8",
        )

        starlo_store = ConfigStore(data_dir=tmp_path / "appdata" / "Starlo")
        assert starlo_store.load_credentials().client_id == "verse_id"
        assert starlo_store.load_settings().animation_id == "kinetic_stack"
        assert starlo_store.custom_presets_path.exists()

    def test_loads_plaintext_legacy_secret_seamlessly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Starlo")
        store.credentials_path.parent.mkdir(parents=True, exist_ok=True)
        store.credentials_path.write_text(
            json.dumps({"client_id": "cid", "client_secret": "plain_secret"}),
            encoding="utf-8",
        )
        loaded = store.load_credentials()
        assert loaded.client_secret == "plain_secret"

    def test_custom_presets_crud_upsert_and_cap_at_12(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Starlo")
        assert store.custom_presets_path == store.data_dir / "custom_presets.json"
        assert store.load_custom_presets() == []

        for idx in range(14):
            result = store.save_custom_preset(
                CustomThemePreset(
                    id=f"preset_{idx}",
                    name=f"Preset {idx}",
                    border_primary_hex="#112233",
                    border_secondary_hex="#445566",
                    star_color_hex="#778899",
                    line_color_hex="#aabbcc",
                )
            )
        assert len(result) == 12
        assert result[-1].id == "preset_13"
        assert result[0].id == "preset_2"

        # Upsert existing preset updates it in-place without growing list.
        updated = store.save_custom_preset(
            CustomThemePreset(
                id="preset_5",
                name="Renamed Five",
                border_primary_hex="#ffffff",
                border_secondary_hex="#000000",
                star_color_hex="#123456",
                line_color_hex="#654321",
            )
        )
        assert len(updated) == 12
        matched = [p for p in updated if p.id == "preset_5"]
        assert len(matched) == 1
        assert matched[0].name == "Renamed Five"
        assert matched[0].border_primary_hex == "#ffffff"

        after_delete = store.delete_custom_preset("preset_5")
        assert len(after_delete) == 11
        assert all(p.id != "preset_5" for p in after_delete)
        assert store.load_custom_presets() == after_delete

    def test_export_and_import_theme_bundle_roundtrip_and_safety(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("constellation.config.store._legacy_workspace_dir", lambda: tmp_path / "ws")
        store = ConfigStore(data_dir=tmp_path / "appdata" / "Starlo")

        settings = AppearanceSettings(
            theme_id="custom",
            border_primary_hex="#102030",
            animation_id="kinetic_stack",
            glow_intensity=72,
            background_opacity=80,
        )
        presets = [
            CustomThemePreset(
                id=f"p_{i}",
                name=f"Theme {i}",
                border_primary_hex="#102030",
                border_secondary_hex="#405060",
                star_color_hex="#708090",
                line_color_hex="#a0b0c0",
            )
            for i in range(15)
        ]
        bundle_path = tmp_path / "bundle.json"
        store.export_theme_bundle(bundle_path, settings, presets)

        loaded_settings, loaded_presets = store.import_theme_bundle(bundle_path)
        assert loaded_settings == settings
        assert len(loaded_presets) == 12
        assert loaded_presets[0].id == "p_0"
        assert loaded_presets[-1].id == "p_11"

        # Corrupt / invalid JSON bundle safely returns (None, [])
        bad_json = tmp_path / "bad.json"
        bad_json.write_text("{corrupt", encoding="utf-8")
        assert store.import_theme_bundle(bad_json) == (None, [])
        assert store.import_theme_bundle(tmp_path / "missing.json") == (None, [])

        # Partial bundle ignores invalid preset entries and missing settings
        partial_path = tmp_path / "partial.json"
        partial_path.write_text(
            json.dumps(
                {
                    "settings": "not-a-dict",
                    "presets": [
                        {"id": "", "name": "Missing ID"},
                        "not-a-dict",
                        {
                            "id": "valid_1",
                            "name": "Valid",
                            "border_primary_hex": "#abcdef",
                            "border_secondary_hex": "badhex",
                            "star_color_hex": "#111111",
                            "line_color_hex": "#222222",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        p_settings, p_presets = store.import_theme_bundle(partial_path)
        assert p_settings is None
        assert len(p_presets) == 1
        assert p_presets[0].id == "valid_1"
        assert p_presets[0].border_secondary_hex == AppearanceSettings().border_secondary_hex
