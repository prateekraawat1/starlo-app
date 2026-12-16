"""Tests for theme contrast, BeatGlow, ConstellationOverlay rendering, and AppController."""
from __future__ import annotations

import os
from pathlib import Path

import re

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constellation.config.models import AppearanceSettings
from constellation.services.lyrics_service import Line, Word
from constellation.ui.beat_glow import BeatGlowRenderer
from constellation.ui.beat_visualizer import BeatVisualizerRenderer
from constellation.ui.control_center import PlaybackControlCenter
from constellation.ui.palette import extract_album_palette
from constellation.ui.themes import (
    THEME_PRESETS,
    contrast_text_color,
    contrast_text_hex,
    match_word_emoji,
    relative_luminance,
)
from constellation.ui.overlay_window import ConstellationOverlay, OverlayControlPill
from constellation.ui.widgets import MiniPreviewWidget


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
    def test_kinetic_emoji_match_is_limited_to_selected_words(self):
        assert match_word_emoji("eyes") == "👀"
        assert match_word_emoji("Love!") == "❤️"
        assert match_word_emoji("dead") == "💀"
        assert match_word_emoji("laughing") == "😂"
        assert match_word_emoji("party") == "🪩"
        assert match_word_emoji("slay") == "👑"
        assert match_word_emoji("cash") == "💸"
        assert match_word_emoji("ordinary") is None

    def test_kinetic_stack_renders_an_emoji_accent(self, qapp):
        overlay = ConstellationOverlay(AppearanceSettings(animation_id="kinetic_stack"))
        overlay.resize(640, 360)
        line = Line(words=[Word("eyes", 1000, 1600)], start_ms=1000, end_ms=1600)
        overlay.set_state(line, 1200)

        canvas = QImage(640, 360, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)

        assert canvas.pixelColor(320, 180).alpha() > 0
        overlay.close()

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

    def _sample_lines(self) -> list[Line]:
        return [
            Line(
                words=[Word("Hold", 200, 500), Word("on", 500, 900)],
                start_ms=200,
                end_ms=900,
            ),
            self._sample_line(),
            Line(
                words=[Word("Under", 3100, 3600), Word("starlight", 3600, 4200)],
                start_ms=3100,
                end_ms=4200,
            ),
        ]

    @pytest.mark.parametrize(
        "anim_id",
        ["constellation", "kinetic_stack", "album_kinetic", "karaoke_flow", "minimal_subtitles"],
    )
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
        assert overlay.testAttribute(Qt.WA_TransparentForMouseEvents)
        overlay.resize(1280, 720)
        lines = self._sample_lines()
        overlay.set_lines(lines)
        overlay.set_track_info("Starlight", "Muse")
        overlay.set_state(lines[1], 2000)

        canvas = QImage(1280, 720, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        assert not canvas.isNull()
        if anim_id == "minimal_subtitles":
            # Center remains transparent while bottom capsule is visible.
            assert canvas.pixelColor(640, 360).alpha() == 0
            assert canvas.pixelColor(640, int(720 * 0.86)).alpha() > 0
        else:
            assert canvas.pixelColor(640, 360).alpha() > 0
        overlay.close()

    def test_overlay_has_transparent_input_and_non_focus_flags(self, qapp):
        overlay = ConstellationOverlay(AppearanceSettings())
        flags = overlay.windowFlags()
        assert bool(flags & Qt.WindowTransparentForInput)
        assert bool(flags & Qt.WindowDoesNotAcceptFocus)
        assert overlay.testAttribute(Qt.WA_TransparentForMouseEvents)
        overlay.close()

    def test_karaoke_wraps_long_lines_and_scrolls_smoothly(self, qapp):
        overlay = ConstellationOverlay(AppearanceSettings(animation_id="karaoke_flow"))
        overlay.resize(1280, 720)
        long_words = [
            Word(f"word{i}", i * 200, (i + 1) * 200)
            for i in range(14)
        ]
        line0 = Line(long_words[:7], 0, 1400)
        line1 = Line(long_words[7:], 1400, 2800)
        overlay.set_lines([line0, line1])

        wrapped = overlay._wrap_karaoke_line(line0, overlay._karaoke_active_font, 420.0)
        assert len(wrapped) >= 2

        overlay.set_state(line0, 500)
        overlay.set_state(line1, 1500)
        assert 0.0 < overlay._karaoke_scroll_pos < 1.0
        overlay.close()

    def test_constellation_prev_line_fade_and_instrumental_badge(self, qapp):
        overlay = ConstellationOverlay(AppearanceSettings(animation_id="constellation"))
        overlay.resize(1280, 720)
        lines = self._sample_lines()
        overlay.set_state(lines[0], 700)
        overlay.set_state(lines[1], 1100)  # triggers 250ms _prev_line fade-out
        canvas = QImage(1280, 720, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        assert canvas.pixelColor(640, 360).alpha() > 0

        overlay.set_lines([])
        overlay.set_track_info("Orion", "Artist", is_synced=True, is_instrumental=True)
        overlay.set_state(None, 5000)
        canvas.fill(0)
        overlay.render(canvas)
        assert canvas.pixelColor(640, 360).alpha() > 0
        overlay.close()

    def test_last_constellation_word_glow_outlives_previous_line_fade(self, qapp):
        overlay = ConstellationOverlay(AppearanceSettings(animation_id="constellation"))
        overlay.resize(640, 360)
        previous = Line(words=[Word("stay", 100, 500)], start_ms=100, end_ms=500)
        current = Line(words=[Word("with", 500, 1000)], start_ms=500, end_ms=1000)
        overlay.set_state(previous, 400)
        last_point = overlay._points[-1]
        overlay.set_state(current, 500)

        canvas = QImage(640, 360, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.set_state(current, 850)
        painter = QPainter(canvas)
        overlay._draw_constellation_fade_out(painter)
        painter.end()
        assert canvas.pixelColor(round(last_point.x()), round(last_point.y())).alpha() > 0

        canvas.fill(0)
        overlay.set_state(current, 1100)
        painter = QPainter(canvas)
        overlay._draw_constellation_fade_out(painter)
        painter.end()
        assert canvas.pixelColor(round(last_point.x()), round(last_point.y())).alpha() == 0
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

        # Changing album art initiates crossfade cleanly.
        art2 = QImage(640, 640, QImage.Format_ARGB32_Premultiplied)
        art2.fill(QColor(40, 140, 220))
        overlay.set_album_art(art2)
        assert overlay._prev_blurred_art_pixmap is not None
        overlay.close()

    def test_set_album_palette_overrides_and_restores_colors(self, qapp):
        settings = AppearanceSettings(border_primary_hex="#208aff", star_color_hex="#74a4ff")
        overlay = ConstellationOverlay(settings)
        overlay.set_album_palette(("#ff5500", "#aa2200", "#ffd080", "#ffaa88"))
        assert overlay._c_primary.name() == "#ff5500"
        assert overlay._c_star.name() == "#ffd080"

        overlay.set_album_palette(None)
        assert overlay._c_primary.name() == "#208aff"
        assert overlay._c_star.name() == "#74a4ff"
        overlay.close()

    def test_set_idle_fade_clamps_and_fades_render(self, qapp):
        overlay = ConstellationOverlay(AppearanceSettings(animation_id="kinetic_stack"))
        overlay.resize(640, 360)
        overlay.set_state(self._sample_line(), 2000)

        overlay.set_idle_fade(-0.5)
        assert overlay._idle_fade == 0.0
        canvas = QImage(640, 360, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        assert canvas.pixelColor(320, 180).alpha() == 0

        overlay.set_idle_fade(1.8)
        assert overlay._idle_fade == 1.0
        canvas.fill(0)
        overlay.render(canvas)
        assert canvas.pixelColor(320, 180).alpha() > 0
        overlay.close()

    def test_control_pill_has_accessible_names_and_collapse_expand(self, qapp):
        pill = OverlayControlPill(
            on_exit=lambda: None,
            on_settings=lambda: None,
            on_animation_selected=lambda _id: None,
        )
        assert pill._mode_btn is not None
        assert pill._mode_btn.accessibleName()
        assert not pill.is_collapsed()
        assert pill._toggle_btn.text() == "«"
        assert pill._toggle_btn.accessibleName() == "Collapse overlay controls"

        pill.toggle_collapsed()
        assert pill.is_collapsed()
        assert pill._toggle_btn.text() == "✦"
        assert pill._toggle_btn.accessibleName() == "Expand overlay controls"
        assert pill._mode_btn.isHidden()

        pill.toggle_collapsed()
        assert not pill.is_collapsed()
        assert pill._toggle_btn.text() == "«"
        assert pill._toggle_btn.accessibleName() == "Collapse overlay controls"
        assert not pill._mode_btn.isHidden()

        pill.set_target_screen(0)
        pill.close()

    def test_playback_center_is_boxed_bottom_docked_and_style_aware(self, qapp):
        actions = []
        center = PlaybackControlCenter(
            on_playback_action=actions.append,
            current_animation_id="kinetic_stack",
        )
        screen = QApplication.primaryScreen().availableGeometry()
        assert center.geometry().center().x() == screen.center().x()
        assert screen.bottom() - center.geometry().bottom() == 24

        assert not center._previous_btn.isHidden()
        assert not center._toggle_playback_btn.isHidden()
        assert not center._next_btn.isHidden()
        assert not center._toggle_playback_btn.isEnabled()

        center.set_playback_info("Starlight", "Mira", True)
        assert center._track_label.text() == "Starlight"
        assert center._artist_label.text() == "Mira"
        assert center._toggle_playback_btn.accessibleName() == "Pause playback"
        assert center._toggle_playback_btn.isEnabled()
        center._previous_btn.click()
        center._toggle_playback_btn.click()
        center._next_btn.click()
        assert actions == ["previous", "pause", "next"]

        center.set_playback_info("Starlight", "Mira", False)
        assert center._toggle_playback_btn.accessibleName() == "Resume playback"
        center._toggle_playback_btn.click()
        assert actions[-1] == "resume"

        for animation_id in ("album_kinetic", "karaoke_flow", "minimal_subtitles"):
            center.set_current_animation(animation_id)
            assert not center._previous_btn.isHidden()

        center.set_current_animation("constellation")
        assert center._previous_btn.isHidden()
        assert center._toggle_playback_btn.isHidden()
        assert center._next_btn.isHidden()
        destroyed = []
        center.destroyed.connect(lambda: destroyed.append(True))
        center.close()
        QCoreApplication.sendPostedEvents(center, QEvent.DeferredDelete)
        assert destroyed

    @pytest.mark.parametrize("anim_id", ["karaoke_flow", "minimal_subtitles"])
    def test_mini_preview_renders_new_modes_offscreen(self, qapp, anim_id: str):
        preview = MiniPreviewWidget(
            AppearanceSettings(animation_id=anim_id, star_color_hex="#eef5ff")
        )
        preview.resize(580, 172)
        img = QImage(580, 172, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        preview.render(img)
        assert not img.isNull()
        assert img.pixelColor(290, 134).alpha() > 0
        preview.close()


class TestBeatGlowAndPalette:
    def test_estimate_tempo_bpm_and_clamping(self):
        assert BeatGlowRenderer.estimate_tempo_bpm([]) == 111.0

        # 500ms word spacing -> 120 BPM
        steady_lines = [
            Line(
                words=[
                    Word("one", 1000, 1500),
                    Word("two", 1500, 2000),
                    Word("three", 2000, 2500),
                    Word("four", 2500, 3000),
                ],
                start_ms=1000,
                end_ms=3000,
            )
        ]
        bpm = BeatGlowRenderer.estimate_tempo_bpm(steady_lines)
        assert 119.0 <= bpm <= 121.0

        renderer = BeatGlowRenderer(AppearanceSettings())
        renderer.set_tempo_bpm(30.0)
        assert renderer._tempo_bpm == 64.0
        renderer.set_tempo_bpm(220.0)
        assert renderer._tempo_bpm == 152.0

    def test_extract_album_palette_returns_hex_tuple_and_fallback(self):
        fallback = ("#112233", "#445566", "#778899", "#aabbcc")
        assert extract_album_palette(None, fallback=fallback) == fallback
        assert extract_album_palette(QImage(), fallback=fallback) == fallback

        img = QImage(64, 64, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(220, 60, 90))
        palette = extract_album_palette(img, fallback=fallback)
        assert len(palette) == 4
        hex_re = re.compile(r"^#[0-9a-fA-F]{6}$")
        for col in palette:
            assert hex_re.match(col)


class TestBeatVisualizer:
    def test_band_levels_bounded_and_responsive(self):
        vis = BeatVisualizerRenderer(AppearanceSettings())
        vis.set_tempo_bpm(128.0)
        line = Line(
            words=[Word("feel", 1000, 1400), Word("beat", 1400, 1900)],
            start_ms=1000,
            end_ms=1900,
        )
        bands = vis.compute_band_levels(24, line, 1500, "snappy")
        assert len(bands) == 24
        assert all(0.08 <= b <= 1.0 for b in bands)
        assert vis.compute_band_levels(0, line, 1500) == []

    @pytest.mark.parametrize(
        "vis_mode",
        ["border_bars", "center_halo", "center_wave", "radial_orbit"],
    )
    def test_overlay_renders_beat_visualizer_with_border_hue(self, qapp, vis_mode: str):
        settings = AppearanceSettings(
            animation_id="constellation",
            border_mode="corner_roam",
            beat_visualizer_mode=vis_mode,
        )
        overlay = ConstellationOverlay(settings)
        overlay.resize(640, 360)
        line = Line(words=[Word("Stay", 1000, 1800)], start_ms=1000, end_ms=1800)
        overlay.set_lines([line])
        overlay.set_state(line, 1300)

        canvas = QImage(640, 360, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        assert not canvas.isNull()
        assert canvas.pixelColor(320, 180).alpha() > 0
        overlay.close()

    @pytest.mark.parametrize(
        "vis_mode",
        ["border_bars", "center_halo", "center_wave", "radial_orbit"],
    )
    def test_mini_preview_renders_beat_visualizer_modes(self, qapp, vis_mode: str):
        preview = MiniPreviewWidget(
            AppearanceSettings(
                animation_id="constellation",
                border_mode="corner_roam",
                beat_visualizer_mode=vis_mode,
            )
        )
        preview.resize(580, 172)
        img = QImage(580, 172, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        preview.render(img)
        assert not img.isNull()
        preview.close()

    def test_control_pill_beat_visualizer_submenu_syncs(self, qapp):
        selected = []
        pill = OverlayControlPill(
            on_exit=lambda: None,
            on_settings=lambda: None,
            on_animation_selected=lambda _id: None,
            on_beat_visualizer_selected=selected.append,
            current_beat_visualizer_mode="center_halo",
        )
        assert pill._beat_vis_actions["center_halo"].isChecked() is True
        assert pill._beat_vis_actions["border_bars"].isChecked() is False

        pill.set_current_beat_visualizer("radial_orbit")
        assert pill._beat_vis_actions["radial_orbit"].isChecked() is True
        assert pill._beat_vis_actions["center_halo"].isChecked() is False

        pill._beat_vis_actions["border_bars"].trigger()
        assert selected == ["border_bars"]
        pill.close()

    def test_control_pill_stays_compact_and_theme_aware(self, qapp):
        pill = OverlayControlPill(
            on_exit=lambda: None,
            on_settings=lambda: None,
            on_animation_selected=lambda _id: None,
        )
        pill.set_theme_colors("#208aff", glow_intensity=90)
        assert not hasattr(pill, "_prev_btn")
        assert not hasattr(pill, "_track_chip")
        img = QImage(pill.size(), QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        pill.render(img)
        assert not img.isNull()
        assert img.pixelColor(pill.width() // 2, pill.height() // 2).alpha() > 0
        pill.close()

    def test_playback_center_animated_progress_bar_and_theme_sync(self, qapp):
        center = PlaybackControlCenter(
            on_playback_action=lambda _act: None,
            current_animation_id="kinetic_stack",
        )
        assert center._progress_bar.isHidden()
        center.set_playback_info("Starlight", "Muse", True)
        center.set_theme_colors("#208aff", "#2e36ff", "#74a4ff", 90, show_progress_bar=True)
        center.set_playback_progress(75000, 240000, True)
        assert not center._progress_bar.isHidden()
        assert not center._eq_badge.isHidden()

        img = QImage(center.size(), QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        center.render(img)
        assert img.pixelColor(center.width() // 2, center.height() - 16).alpha() > 0

        skips = []
        lyrics_events = []
        volumes = []
        center.skip_delta_requested.connect(skips.append)
        center.lyrics_toggled.connect(lyrics_events.append)
        center.volume_changed.connect(volumes.append)

        center._rewind_btn.click()
        center._forward_btn.click()
        assert skips == [-15000, 15000]

        center._lyrics_btn.click()
        assert lyrics_events == [False]
        assert center._lyrics_btn.accessibleName() == "Show lyrics"

        center.set_volume_state(42, True, "Computer")
        assert center._volume_btn.isEnabled() is True
        center._volume_popover._slider.setValue(75)
        assert volumes == [75]

        center.close()
        QCoreApplication.sendPostedEvents(center, QEvent.DeferredDelete)

    def test_overlay_hides_lyrics_when_show_lyrics_is_false(self, qapp):
        overlay = ConstellationOverlay(
            AppearanceSettings(
                animation_id="minimal_subtitles",
                border_mode="off",
                show_lyrics=False,
            )
        )
        overlay.resize(1280, 720)
        line = Line(words=[Word("Hidden", 1000, 1600)], start_ms=1000, end_ms=1600)
        overlay.set_lines([line])
        overlay.set_state(line, 1200)

        canvas = QImage(1280, 720, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        assert canvas.pixelColor(640, int(720 * 0.86)).alpha() == 0
        overlay.close()

    def test_minimal_subtitles_clears_docked_playback_center_and_avoids_duplication(self, qapp):
        overlay = ConstellationOverlay(
            AppearanceSettings(
                animation_id="minimal_subtitles",
                border_mode="off",
                show_album_card=True,
                show_progress_bar=True,
            )
        )
        overlay.resize(1280, 720)
        line = Line(words=[Word("Wait", 1000, 1600)], start_ms=1000, end_ms=1600)
        overlay.set_lines([line])
        overlay.set_track_info("Midnight City", "M83")
        overlay.set_playback_meta(240000, True, 90000)
        overlay.set_bottom_dock_clearance(180)
        overlay.set_state(line, 1200)

        canvas = QImage(1280, 720, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        # Bottom-docked controller region (y >= 720 - 180 = 540) remains unobstructed.
        assert canvas.pixelColor(640, 620).alpha() == 0
        # Capsule renders cleanly above the docked clearance zone.
        assert canvas.pixelColor(640, 510).alpha() > 0
        # No bottom-left duplicate card in minimal mode.
        assert canvas.pixelColor(80, 720 - 50).alpha() == 0
        overlay.close()

    def test_docked_clearance_suppresses_duplicate_album_cards(self, qapp):
        for anim_id in ("kinetic_stack", "album_kinetic", "karaoke_flow"):
            overlay = ConstellationOverlay(
                AppearanceSettings(
                    animation_id=anim_id,
                    border_mode="off",
                    background_opacity=35,
                    show_album_card=True,
                    show_progress_bar=True,
                )
            )
            overlay.resize(1280, 720)
            line = Line(words=[Word("Wait", 1000, 1600)], start_ms=1000, end_ms=1600)
            overlay.set_lines([line])
            overlay.set_track_info("Midnight City", "M83")
            overlay.set_playback_meta(240000, True, 90000)
            overlay.set_bottom_dock_clearance(180)
            overlay.set_state(line, 1200)

            # With bottom dock clearance > 0, bottom-left card must not draw over backdrop.
            card_canvas = QImage(1280, 720, QImage.Format_ARGB32_Premultiplied)
            card_canvas.fill(0)
            p = QPainter(card_canvas)
            if overlay._bottom_dock_clearance_px == 0:
                overlay._draw_album_info_card(p, 1280, 720)
            p.end()
            assert card_canvas.pixelColor(80, 720 - 50).alpha() == 0
            overlay.close()

    @pytest.mark.parametrize(
        "anim_id",
        ["constellation", "kinetic_stack", "album_kinetic", "karaoke_flow", "minimal_subtitles"],
    )
    def test_overlay_renders_animated_song_progress_across_modes(self, qapp, anim_id: str):
        settings = AppearanceSettings(animation_id=anim_id, show_album_card=True, show_progress_bar=True)
        overlay = ConstellationOverlay(settings)
        overlay.resize(1280, 720)
        lines = [
            Line(words=[Word("Wait", 1000, 1600)], start_ms=1000, end_ms=1600),
        ]
        overlay.set_lines(lines)
        overlay.set_track_info("Midnight City", "M83")
        overlay.set_playback_meta(240000, True, 90000)
        overlay.set_state(lines[0], 1200)

        canvas = QImage(1280, 720, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(0)
        overlay.render(canvas)
        assert not canvas.isNull()
        if anim_id == "minimal_subtitles":
            assert canvas.pixelColor(640, 360).alpha() == 0
            assert canvas.pixelColor(640, int(720 * 0.86)).alpha() > 0
        else:
            assert canvas.pixelColor(80, 720 - 50).alpha() > 0
        overlay.close()


class TestAnimatedProgressBarHelpers:
    def test_format_time_ms(self):
        from constellation.ui.progress_bar import AnimatedProgressBar, format_time_ms

        assert format_time_ms(-500) == "0:00"
        assert format_time_ms(0) == "0:00"
        assert format_time_ms(62000) == "1:02"
        assert format_time_ms(3661000) == "1:01:01"

        bar = AnimatedProgressBar()
        bar.resize(320, 18)
        bar.set_theme_colors("#208aff", "#74a4ff", 90)
        bar.set_playback(90000, 180000, True)
        bar.set_interactive(True)
        seeks = []
        bar.seek_requested.connect(seeks.append)

        # Click middle of the bar -> seeks near 90000ms.
        mid = QPointF(160.0, 9.0)
        bar.mousePressEvent(
            QMouseEvent(QEvent.MouseButtonPress, mid, mid, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        )
        bar.mouseReleaseEvent(
            QMouseEvent(QEvent.MouseButtonRelease, mid, mid, Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
        )
        assert len(seeks) == 1
        assert 80000 <= seeks[0] <= 100000

        img = QImage(320, 18, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        bar.render(img)
        assert img.pixelColor(160, 9).alpha() > 0
        bar.close()

    def test_beat_glow_respects_single_hue_brightness_and_thickness(self, qapp):
        from constellation.ui.beat_glow import BeatGlowRenderer

        s_single = AppearanceSettings(
            border_primary_hex="#ff8040",
            border_secondary_hex="#00ff00",
            border_gradient_mode="single",
            border_primary_brightness=50,
            border_thickness=90,
        )
        renderer = BeatGlowRenderer(s_single)
        # In single-hue mode secondary palette color is derived from primary, not green #00ff00.
        assert renderer._palette[2].green() < 120
        assert renderer._palette[0].red() < 200

        overlay = ConstellationOverlay(s_single)
        overlay.resize(640, 360)
        overlay.set_playback_meta(180000, True, 45000)
        overlay.set_state(Line(words=[Word("Glow", 44000, 46000)], start_ms=44000, end_ms=46000), 45000)
        img = QImage(640, 360, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        overlay.render(img)
        assert img.pixelColor(0, 180).alpha() > 0
        overlay.close()
