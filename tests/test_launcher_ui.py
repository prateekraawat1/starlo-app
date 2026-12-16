"""Tests for LauncherWindow, SegmentedControl, ColorSwatchButton, and MiniPreviewWidget."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings, CustomThemePreset, SpotifyCredentials
from constellation.ui.launcher_window import LauncherWindow
from constellation.ui.widgets import ColorSwatchButton, MiniPreviewWidget, SegmentedControl


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


class TestWidgets:
    def test_segmented_control_keyboard_arrow_navigation(self, qapp):
        ctrl = SegmentedControl(["Connection", "Customize"])
        seen = []
        ctrl.index_changed.connect(seen.append)

        ev_right = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Right, Qt.NoModifier)
        ctrl.keyPressEvent(ev_right)
        assert seen == [1]

        ev_left = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Left, Qt.NoModifier)
        ctrl.keyPressEvent(ev_left)
        assert seen == [1, 0]
        ctrl.close()

    def test_color_swatch_button_sets_accessible_name_and_contrast(self, qapp):
        btn = ColorSwatchButton("#eef5ff", "Star & Word Glow")
        assert "Star & Word Glow" in btn.accessibleName()
        assert "#EEF5FF" in btn.text()
        assert "#0b0e17" in btn.styleSheet()
        btn.close()

    def test_mini_preview_renders_all_modes(self, qapp):
        for anim_id in ("constellation", "kinetic_stack", "album_kinetic"):
            preview = MiniPreviewWidget(
                AppearanceSettings(animation_id=anim_id, star_color_hex="#eef5ff")
            )
            preview.resize(580, 172)
            img = QImage(580, 172, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            preview.render(img)
            assert preview.accessibleName() == "Live Overlay Preview"
            preview.close()


class TestLauncherWindow:
    def test_macos_copy_explains_keychain_and_global_hotkey_support(
        self, qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(sys, "platform", "darwin")
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )

        assert "Keychain" in win.remember_checkbox.text()
        assert "Keychain" in win.remember_checkbox.toolTip()
        assert "not currently available on macOS" in win.hotkey_hint_label.text()
        win.close()

    def test_rejects_non_loopback_http_redirect_uri(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        win.client_id_input.setText("cid12345")
        win.client_secret_input.setText("sec12345")
        win.redirect_uri_input.setText("http://evil.example.com/callback")

        assert win._collect_validated_creds() is None
        assert not win.feedback_label.isHidden()
        assert "loopback" in win.feedback_label.text().lower()
        win.close()

    def test_footer_contrast_and_accessibility_names_present(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(client_id="cid123456789", client_secret="sec12345"),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        assert win.close_dot.accessibleName()
        assert win.min_dot.accessibleName()
        assert win.glow_slider.accessibleName()
        assert win.opacity_slider.accessibleName()
        assert win.glow_val_lbl.minimumWidth() >= 36
        assert win.opacity_val_lbl.minimumWidth() >= 36
        # Verify focus ring styles exist in stylesheet
        assert ":focus" in win.styleSheet()
        win.close()

    def test_session_only_verify_summary_does_not_claim_saved(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        session_creds = SpotifyCredentials(
            client_id="cid_session_1234",
            client_secret="sec_session",
            remember_credentials=False,
        )
        win._on_verify_finished(True, "Connected", session_creds)
        assert "saved" not in win.conn_summary.text().lower()
        win.close()

    def test_verify_worker_stays_referenced_until_thread_finished(
        self, qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        monkeypatch.setattr(
            "constellation.ui.launcher_window.ConnectionVerifyWorker.start",
            lambda self: None,
        )
        creds = SpotifyCredentials("cid_1234", "sec_1234")
        win._run_verification(creds, launch_after=False)
        worker = win._verify_worker
        assert worker is not None
        assert worker.parent() is win

        # Emitting finished_check must NOT drop self._verify_worker before QThread.finished.
        win._on_verify_worker_done(False, "Connection error")
        assert win._verify_worker is worker

        win._on_verify_thread_finished()
        assert win._verify_worker is None
        win.close()

    def test_customize_new_controls_and_settings_roundtrip(self, qapp, tmp_path: Path):
        initial = AppearanceSettings(
            album_sync_colors=True,
            lyric_offset_ms=-250,
            auto_fade_paused_sec=0,
            show_album_card=False,
            target_screen_index=0,
        )
        win = LauncherWindow(
            SpotifyCredentials(),
            initial,
            str(tmp_path / ".spotify_cache"),
        )
        emitted = []
        win.settings_changed.connect(emitted.append)

        assert win.album_sync_check.isChecked() is True
        assert win.show_album_card_check.isChecked() is False
        assert win.show_progress_bar_check.isChecked() is True
        assert win.show_lyrics_check.isChecked() is True
        assert win.keep_awake_check.isChecked() is False
        assert win.lyric_offset_slider.value() == -250
        assert win.lyric_offset_val_lbl.text() == "-0.25s"
        assert win.lyric_offset_val_lbl.minimumWidth() >= 36
        assert win.auto_fade_combo.currentData() == 0
        assert win.beat_vis_combo.accessibleName() == "Beats Visualizer"
        assert win.beat_vis_combo.currentData() == "off"
        assert win.display_combo.count() >= 1
        assert win.display_combo.currentData() == 0
        assert win.customize_scroll.maximumHeight() <= 540
        assert win.album_sync_check.accessibleName()
        assert win.show_album_card_check.accessibleName()
        assert win.lyric_offset_slider.accessibleName()
        assert win.auto_fade_combo.accessibleName()
        assert win.display_combo.accessibleName()

        # Modifying controls emits updated AppearanceSettings with all new fields
        win.album_sync_check.setChecked(False)
        win.show_album_card_check.setChecked(True)
        win.show_progress_bar_check.setChecked(False)
        win.show_lyrics_check.setChecked(False)
        win.keep_awake_check.setChecked(True)
        win.lyric_offset_slider.setValue(350)
        fade_15_idx = win.auto_fade_combo.findData(15)
        assert fade_15_idx >= 0
        win.auto_fade_combo.setCurrentIndex(fade_15_idx)
        vis_idx = win.beat_vis_combo.findData("center_wave")
        assert vis_idx >= 0
        win.beat_vis_combo.setCurrentIndex(vis_idx)

        latest = emitted[-1]
        assert latest.album_sync_colors is False
        assert latest.show_album_card is True
        assert latest.show_progress_bar is False
        assert latest.show_lyrics is False
        assert latest.keep_screen_awake is True
        assert latest.lyric_offset_ms == 350
        assert win.lyric_offset_val_lbl.text() == "+0.35s"
        assert latest.auto_fade_paused_sec == 15
        assert latest.beat_visualizer_mode == "center_wave"
        assert "Center Horizon Wave" in win.active_style_summary.text()

        # Preset selection preserves new customize controls
        win._apply_preset("aurora_mint")
        after_preset = emitted[-1]
        assert after_preset.theme_id == "aurora_mint"
        assert after_preset.lyric_offset_ms == 350
        assert after_preset.auto_fade_paused_sec == 15
        assert after_preset.show_album_card is True

        # Reset defaults restores defaults cleanly
        win._reset_appearance_defaults()
        after_reset = emitted[-1]
        assert after_reset == AppearanceSettings()
        assert win.lyric_offset_val_lbl.text() == "+0.00s"
        win.close()

    def test_target_screen_index_with_multiple_screens_and_external_sync(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        # Simulate a second display entry and verify external sync updates combo
        win.display_combo.addItem("Display 2 (2560×1440)", 1)
        win.apply_external_settings(AppearanceSettings(target_screen_index=1, auto_fade_paused_sec=60))
        assert win.display_combo.currentData() == 1
        assert win.auto_fade_combo.currentData() == 60
        win.close()

    def test_custom_presets_render_select_and_delete(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        presets = [
            CustomThemePreset(
                id="custom_neon",
                name="Neon Dusk",
                border_primary_hex="#ff33aa",
                border_secondary_hex="#3344ff",
                star_color_hex="#ffe0f5",
                line_color_hex="#b599ff",
            ),
            CustomThemePreset(
                id="custom_forest",
                name="Forest Glow",
                border_primary_hex="#22cc88",
                border_secondary_hex="#116644",
                star_color_hex="#aaffdd",
                line_color_hex="#66ddaa",
            ),
        ]
        win.set_custom_presets(presets)
        assert "custom_neon" in win._preset_buttons
        assert "custom_forest" in win._preset_buttons
        assert win.delete_preset_btn.isEnabled() is False

        deleted = []
        win.delete_custom_preset_requested.connect(deleted.append)

        win._apply_preset("custom_neon")
        assert win._preset_buttons["custom_neon"].isChecked() is True
        assert win.delete_preset_btn.isEnabled() is True
        assert win.border_a_swatch.color_hex().lower() == "#ff33aa"
        assert "Neon Dusk" in win.active_style_summary.text()

        win.delete_preset_btn.click()
        assert deleted == ["custom_neon"]

        # Re-setting with only remaining preset removes deleted chip
        win.set_custom_presets([presets[1]])
        assert "custom_neon" not in win._preset_buttons
        assert "custom_forest" in win._preset_buttons
        win.close()

    def test_now_playing_track_with_artwork_and_hotkey_hint(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        if sys.platform == "win32":
            assert "Ctrl+Shift+V" in win.hotkey_hint_label.text()
            assert "Ctrl+Shift+M" in win.hotkey_hint_label.text()
        elif sys.platform == "darwin":
            assert "not currently available on macOS" in win.hotkey_hint_label.text()
        else:
            assert "only supported on Windows" in win.hotkey_hint_label.text()
        assert win.now_playing_art_label.isHidden()

        art = QImage(64, 64, QImage.Format_ARGB32_Premultiplied)
        art.fill(0xFF3A84FF)
        win.set_now_playing_track("Midnight City", "M83", art)
        assert not win.now_playing_art_label.isHidden()
        pix = win.now_playing_art_label.pixmap()
        assert pix is not None and not pix.isNull()
        assert pix.width() == 28 and pix.height() == 28
        assert "Midnight City" in win.now_playing_label.text()
        assert "M83" in win.now_playing_label.text()

        # Clearing art hides thumbnail
        win.set_now_playing_track("Instrumental", "Artist", None)
        assert win.now_playing_art_label.isHidden()

        # Status text also hides thumbnail
        win.set_now_playing_track("Midnight City", "M83", art)
        assert not win.now_playing_art_label.isHidden()
        win.set_now_playing_status("Spotify paused")
        assert win.now_playing_art_label.isHidden()
        assert win.now_playing_label.text() == "Spotify paused"
        win.close()

    def test_custom_preset_save_export_import_signals(self, qapp, tmp_path: Path, monkeypatch):
        from PySide6.QtWidgets import QFileDialog, QInputDialog

        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        saved = []
        exported = []
        imported = []
        win.save_custom_preset_requested.connect(saved.append)
        win.export_themes_requested.connect(exported.append)
        win.import_themes_requested.connect(imported.append)

        monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("Ocean Vibe", True))
        win.save_preset_btn.click()
        assert len(saved) == 1
        assert saved[0].name == "Ocean Vibe"
        assert saved[0].border_primary_hex == win.border_a_swatch.color_hex()

        out_path = str(tmp_path / "themes.json")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (out_path, "JSON"))
        win.export_presets_btn.click()
        assert exported == [out_path]

        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (out_path, "JSON"))
        win.import_presets_btn.click()
        assert imported == [out_path]
        win.close()

    def test_launcher_music_controller_progress_and_transport_signals(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        events = []
        win.prev_track_requested.connect(lambda: events.append("prev"))
        win.play_pause_requested.connect(lambda: events.append("play_pause"))
        win.next_track_requested.connect(lambda: events.append("next"))

        assert win.now_playing_progress.isHidden()
        assert win.play_pause_btn.isHidden()

        win.set_now_playing_track("Midnight City", "M83", None)
        win.set_playback_progress(45000, 240000, True)
        assert not win.now_playing_progress.isHidden()
        assert not win.play_pause_btn.isHidden()
        assert win.play_pause_btn._kind == "pause"

        win.prev_track_btn.click()
        win.play_pause_btn.click()
        win.next_track_btn.click()
        assert events == ["prev", "play_pause", "next"]

        win.set_now_playing_status("Waiting for Spotify playback")
        assert win.now_playing_progress.isHidden()
        assert win.play_pause_btn.isHidden()
        win.close()

    def test_customize_rim_controls_and_light_theme_toggle(self, qapp, tmp_path: Path):
        win = LauncherWindow(
            SpotifyCredentials(),
            AppearanceSettings(),
            str(tmp_path / ".spotify_cache"),
        )
        emitted: list[AppearanceSettings] = []
        win.settings_changed.connect(emitted.append)

        assert win.theme_toggle_btn.text() == "Light"
        win.theme_toggle_btn.click()
        assert emitted[-1].launcher_theme == "light"
        assert win.theme_toggle_btn.text() == "Dark"
        assert win.shell._theme_mode == "light"

        idx_single = win.border_gradient_combo.findData("single")
        assert idx_single >= 0
        win.border_gradient_combo.setCurrentIndex(idx_single)
        assert emitted[-1].border_gradient_mode == "single"
        assert not win.border_b_swatch.isEnabled()
        assert not win.border_b_brightness_slider.isEnabled()

        win.border_thickness_slider.setValue(82)
        win.border_a_brightness_slider.setValue(64)
        assert emitted[-1].border_thickness == 82
        assert emitted[-1].border_primary_brightness == 64
        assert win.border_thickness_val_lbl.text() == "82%"
        assert win.border_a_brightness_lbl.text() == "64%"

        win.close()
