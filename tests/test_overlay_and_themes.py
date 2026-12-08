"""Tests for theme contrast, BeatGlow, ConstellationOverlay rendering, and AppController."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings
from constellation.services.lyrics_service import Line, Word
from constellation.ui.themes import (
    THEME_PRESETS,
    contrast_text_color,
    contrast_text_hex,
    relative_luminance,
)
from constellation.ui.overlay_window import ConstellationOverlay, OverlayControlPill


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _contrast_ratio(c1: QColor, c2: QColor) -> float:
    l1 = relative_luminance(c1)
    l2 = relative_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


class TestThemeContrast:
    def test_pill_text_contrast_meets_wcag_aa_for_all_presets(self):
        for preset in THEME_PRESETS:
            bg = QColor(preset.star_color)
            fg = contrast_text_color(bg)
            ratio = _contrast_ratio(bg, fg)
            assert ratio >= 4.5, f"{preset.id} star pill contrast too low: {ratio:.2f}"

    def test_contrast_text_hex_dark_vs_light(self):
        assert contrast_text_hex("#eef5ff") == "#0b0e17"
        assert contrast_text_hex("#141824") == "#f6f8ff"


class TestConstellationOverlayRendering:
    def _sample_line(self) -> Line:
        return Line(
            words=[
                Word("Wait", 1000, 1400),
                Word("another", 1400, 1900),
                Word("minute", 1900, 2400),
                Word("tonight", 2400, 3000),
            ],
            start_ms=1000,
            end_ms=3000,
        )

    @pytest.mark.parametrize("anim_id", ["constellation", "kinetic_stack", "album_kinetic"])
    def test_renders_all_animation_modes_offscreen(self, qapp, anim_id: str):
        settings = AppearanceSettings(
            theme_id="arctic_silver",
            border_primary_hex="#c4dcff",
            border_secondary_hex="#5887e8",
            star_color_hex="#eef5ff",
            line_color_hex="#9cbbe8",
            animation_id=anim_id,
        )
        overlay = ConstellationOverlay(settings)
        overlay.resize(1280, 720)
        overlay.set_state(self._sample_line(), 2000)

        canvas = QImage(1280, 720, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        assert not canvas.isNull()
        assert canvas.pixelColor(640, 360).alpha() > 0
        overlay.close()

    def test_blurred_album_art_cache_is_high_resolution_with_opaque_edges(self, qapp):
        art = QImage(640, 640, QImage.Format_ARGB32_Premultiplied)
        art.fill(QColor(210, 90, 140))
        overlay = ConstellationOverlay(AppearanceSettings(animation_id="album_kinetic"))
        overlay.resize(1280, 720)
        overlay.set_album_art(art)

        pix = overlay._ensure_blurred_album_art(1280, 720)
        assert pix is not None
        # Must stay high-resolution (not downsampled to ~70px thumbnails).
        assert pix.width() >= 960
        assert pix.height() >= 540
        # Blurred corners must remain opaque without dark edge bleed.
        img = pix.toImage()
        corner = img.pixelColor(0, 0)
        assert corner.alpha() == 255
        assert corner.red() >= 195
        overlay.close()

    def test_control_pill_has_accessible_names(self, qapp):
        pill = OverlayControlPill(
            on_exit=lambda: None,
            on_settings=lambda: None,
            on_animation_selected=lambda _id: None,
        )
        assert pill._mode_btn is not None
        assert pill._mode_btn.accessibleName()
        pill.close()
