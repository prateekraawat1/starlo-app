"""Tests for LauncherWindow, SegmentedControl, ColorSwatchButton, and MiniPreviewWidget."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings, SpotifyCredentials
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
