"""
Application controller coordinating persistent config, background Spotify sync,
global hotkeys, adaptive album palette, system tray, launcher, and fullscreen overlay.
"""
from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QImage
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from constellation.config.dpapi import CredentialStoreError
from constellation.config.models import (
    AppearanceSettings,
    CustomThemePreset,
    SpotifyCredentials,
)
from constellation.config.store import ConfigStore
from constellation.services.audio_beat_service import (
    AudioBeatWorker,
    is_audio_loopback_supported,
)
from constellation.services.hotkeys import GlobalHotkeyManager
from constellation.services.lyrics_service import Line, LyricsService, current_line
from constellation.services.smtc_service import (
    SmtcCommandWorker,
    SmtcSyncWorker,
    is_smtc_supported,
)
from constellation.services.spotify_service import (
    PlaybackAction,
    PlaybackCommandWorker,
    PlaybackState,
    PlaybackSyncWorker,
    SpotifyClient,
)
from constellation.ui.control_center import PlaybackControlCenter
from constellation.ui.control_pill import OverlayControlPill
from constellation.ui.launcher_window import LauncherWindow
from constellation.ui.overlay_window import ConstellationOverlay
from constellation.ui.palette import extract_album_palette
from constellation.ui.themes import ANIMATION_OPTIONS, build_app_icon

_PAUSE_FADE_RAMP_SEC = 1.5
_PAUSE_MIN_FADE = 0.15
_ES_CONTINUOUS = 0x80000000
_ES_DISPLAY_REQUIRED = 0x00000002


class AppController(QObject):
    """Central coordinator following the MVC/Controller lifecycle pattern."""

    def __init__(self, app: QApplication):
        super().__init__()
        self._app = app
        self._store = ConfigStore()
        self._creds = self._store.load_credentials()
        self._settings = self._store.load_settings()
        self._custom_presets: List[CustomThemePreset] = self._store.load_custom_presets()
        self._lyrics_service = LyricsService()

        self._playback_state: Optional[PlaybackState] = None
        self._lines: List[Line] = []
        self._album_art: Optional[QImage] = None
        self._cached_album_palette: Optional[Tuple[str, str, str, str]] = None
        self._is_synced: bool = True
        self._is_instrumental: bool = False
        self._last_track_id: Optional[str] = None
        self._paused_since: Optional[float] = None
        self._idle_fade: float = 1.0
        self._smooth_progress_ms: Optional[float] = None
        self._last_tick_mono: Optional[float] = None

        self._poll_worker: Optional[PlaybackSyncWorker | SmtcSyncWorker] = None
        self._retiring_workers: List[PlaybackSyncWorker | SmtcSyncWorker] = []
        self._playback_command_workers: List[PlaybackCommandWorker | SmtcCommandWorker] = []
        self._audio_worker: Optional[AudioBeatWorker] = None
        self._retiring_audio_workers: List[AudioBeatWorker] = []
        self._audio_beat_active: bool = False
        self._audio_render_dirty: bool = False
        self._last_render_key: Optional[Tuple[Optional[int], int, float]] = None

        self._launcher = LauncherWindow(
            self._creds, self._settings, str(self._store.cache_path)
        )
        self._launcher.set_custom_presets(self._custom_presets)
        self._launcher.launch_requested.connect(self.launch_overlay)
        self._launcher.stop_overlay_requested.connect(self._on_stop_from_launcher)
        self._launcher.hide_to_overlay_requested.connect(self._launcher.hide)
        self._launcher.settings_changed.connect(self.apply_settings)
        self._launcher.clear_cache_requested.connect(self._store.clear_cache)
        self._launcher.quit_requested.connect(self.shutdown)
        self._launcher.save_custom_preset_requested.connect(self._on_save_custom_preset)
        self._launcher.delete_custom_preset_requested.connect(self._on_delete_custom_preset)
        self._launcher.export_themes_requested.connect(self._on_export_themes)
        self._launcher.import_themes_requested.connect(self._on_import_themes)
        self._launcher.prev_track_requested.connect(
            lambda: self._on_playback_action("previous")
        )
        self._launcher.play_pause_requested.connect(self._on_toggle_playback_requested)
        self._launcher.next_track_requested.connect(
            lambda: self._on_playback_action("next")
        )
        self._launcher.seek_requested.connect(self._on_seek_requested)

        self._overlay: Optional[ConstellationOverlay] = None
        self._overlays: List[ConstellationOverlay] = []
        self._control_pill: Optional[OverlayControlPill] = None
        self._playback_center: Optional[PlaybackControlCenter] = None
        self._screen_awake_active: bool = False
        self._pending_volume_value: Optional[int] = None
        self._volume_debounce_timer = QTimer(self)
        self._volume_debounce_timer.setSingleShot(True)
        self._volume_debounce_timer.setInterval(130)
        self._volume_debounce_timer.timeout.connect(self._flush_pending_volume)

        self._tick_timer = QTimer(self)
        self._tick_timer.setTimerType(Qt.PreciseTimer)
        self._tick_timer.timeout.connect(self._tick)

        self._hotkeys = GlobalHotkeyManager(self)
        self._hotkeys.toggle_overlay_triggered.connect(self._on_hotkey_toggle_overlay)
        self._hotkeys.cycle_animation_triggered.connect(self._on_hotkey_cycle_animation)

        self._app.screenAdded.connect(self._on_screens_changed)
        self._app.screenRemoved.connect(self._on_screens_changed)

        self._tray: Optional[QSystemTrayIcon] = None
        self._setup_tray()

    def _build_tray_menu(self) -> QMenu:
        menu = QMenu()
        open_action = menu.addAction("Open Setup && Customize")
        open_action.triggered.connect(self.show_launcher)

        overlay_action = menu.addAction("Launch Overlay")
        overlay_action.triggered.connect(self._on_tray_overlay_triggered)
        self._tray_overlay_action = overlay_action

        menu.addSeparator()

        self._tray_prev_action = menu.addAction("Previous Track")
        self._tray_prev_action.triggered.connect(
            lambda: self._on_playback_action("previous")
        )
        self._tray_play_pause_action = menu.addAction("Play / Pause")
        self._tray_play_pause_action.triggered.connect(self._on_toggle_playback_requested)
        self._tray_next_action = menu.addAction("Next Track")
        self._tray_next_action.triggered.connect(
            lambda: self._on_playback_action("next")
        )

        self._tray_lyrics_action = menu.addAction("Show Lyrics")
        self._tray_lyrics_action.setCheckable(True)
        self._tray_lyrics_action.setChecked(self._settings.show_lyrics)
        self._tray_lyrics_action.triggered.connect(self._on_toggle_lyrics)

        style_menu = menu.addMenu("Animation Style")
        style_group = QActionGroup(style_menu)
        style_group.setExclusive(True)
        self._tray_style_actions: dict[str, QAction] = {}
        for opt in ANIMATION_OPTIONS:
            act = style_menu.addAction(opt.name)
            act.setCheckable(True)
            act.setChecked(opt.id == self._settings.animation_id)
            act.triggered.connect(
                lambda _checked=False, aid=opt.id: self._on_quick_animation_selected(aid)
            )
            style_group.addAction(act)
            self._tray_style_actions[opt.id] = act

        menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self.shutdown)
        return menu

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(build_app_icon(), self)
        tray.setToolTip("Starlo")
        tray.setContextMenu(self._build_tray_menu())
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray
        self._sync_tray_label()

    def _on_tray_overlay_triggered(self) -> None:
        running = any(ov.isVisible() for ov in self._iter_overlays())
        if running:
            self.stop_overlay()
        elif self._creds.is_complete or self._effective_playback_source() == "smtc":
            self.launch_overlay(self._creds, self._settings)
        else:
            self.show_launcher()

    def _on_hotkey_toggle_overlay(self) -> None:
        self._on_tray_overlay_triggered()

    def _on_hotkey_cycle_animation(self) -> None:
        option_ids = [opt.id for opt in ANIMATION_OPTIONS]
        if not option_ids:
            return
        try:
            idx = option_ids.index(self._settings.animation_id)
            next_id = option_ids[(idx + 1) % len(option_ids)]
        except ValueError:
            next_id = option_ids[0]
        self._on_quick_animation_selected(next_id)

    def _iter_overlays(self) -> List[ConstellationOverlay]:
        if self._overlays:
            return self._overlays
        return [self._overlay] if self._overlay is not None else []

    def _resolve_overlay_screen_indices(self, target_idx: int) -> List[int]:
        count = max(1, len(QApplication.screens()))
        if target_idx == -1:
            return list(range(count))
        return [max(0, min(count - 1, int(target_idx)))]

    def _hud_screen_index(self) -> int:
        return 0 if self._settings.target_screen_index == -1 else max(0, self._settings.target_screen_index)

    def _sync_overlay_instances(
        self, settings: AppearanceSettings, show_overlays: bool
    ) -> None:
        targets = self._resolve_overlay_screen_indices(settings.target_screen_index)
        previous_len = len(self._overlays)
        while len(self._overlays) < len(targets):
            ov = ConstellationOverlay(settings)
            ov.set_idle_fade(self._idle_fade)
            if self._lines:
                ov.set_lines(self._lines)
            if self._album_art is not None:
                ov.set_album_art(self._album_art)
            self._overlays.append(ov)
        while len(self._overlays) > len(targets):
            extra = self._overlays.pop()
            extra.hide()
            extra.close()

        self._overlay = self._overlays[0] if self._overlays else None
        for idx, screen_idx in enumerate(targets):
            ov = self._overlays[idx]
            ov.set_appearance(settings)
            ov.set_target_screen(screen_idx)
            if idx >= previous_len and self._playback_state is not None:
                ov.set_track_info(
                    self._playback_state.track_name,
                    self._playback_state.artist_name,
                    self._is_synced,
                    self._is_instrumental,
                )
                cur_ms = (
                    int(round(self._smooth_progress_ms))
                    if self._smooth_progress_ms is not None
                    else SpotifyClient.estimated_progress_ms(self._playback_state)
                )
                ov.set_playback_meta(
                    self._playback_state.duration_ms,
                    self._playback_state.is_playing,
                    cur_ms,
                )
            if show_overlays and not ov.isVisible():
                ov.show()

    def _on_screens_changed(self, _screen=None) -> None:
        self._launcher.refresh_screens()
        hud_screen = self._hud_screen_index()
        if self._overlays:
            was_visible = any(ov.isVisible() for ov in self._overlays)
            self._sync_overlay_instances(self._settings, show_overlays=was_visible)
            self._sync_overlay_album_palette()
        if self._control_pill is not None:
            self._control_pill.set_target_screen(hud_screen)
        if self._playback_center is not None:
            self._playback_center.set_target_screen(hud_screen)
        self._sync_overlay_dock_clearance()

    def _sync_tray_label(self) -> None:
        running = any(ov.isVisible() for ov in self._iter_overlays())
        if hasattr(self, "_tray_overlay_action"):
            self._tray_overlay_action.setText(
                "Stop Overlay" if running else "Launch Overlay"
            )
        has_track = self._playback_state is not None
        is_playing = bool(self._playback_state and self._playback_state.is_playing)
        if hasattr(self, "_tray_play_pause_action"):
            self._tray_play_pause_action.setEnabled(has_track)
            self._tray_play_pause_action.setText(
                "Pause Playback" if is_playing else ("Resume Playback" if has_track else "Play / Pause")
            )
        if hasattr(self, "_tray_prev_action"):
            self._tray_prev_action.setEnabled(has_track)
        if hasattr(self, "_tray_next_action"):
            self._tray_next_action.setEnabled(has_track)
        if hasattr(self, "_tray_lyrics_action"):
            self._tray_lyrics_action.setChecked(self._settings.show_lyrics)
        if hasattr(self, "_tray_style_actions"):
            for aid, act in self._tray_style_actions.items():
                act.setChecked(aid == self._settings.animation_id)

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_launcher()

    def start(self) -> None:
        self._hotkeys.install(self._app)
        self._launcher.show()

    def show_launcher(self) -> None:
        running = self._overlay is not None and self._overlay.isVisible()
        self._launcher.refresh_screens()
        self._launcher.set_overlay_running(running)
        self._launcher.show()
        self._launcher.raise_()
        self._launcher.activateWindow()

    def _on_stop_from_launcher(self) -> None:
        self.stop_overlay()
        self._launcher.set_overlay_running(False)

    def _on_quick_animation_selected(self, animation_id: str) -> None:
        updated = AppearanceSettings.from_dict(
            {**self._settings.to_dict(), "animation_id": animation_id}
        )
        self.apply_settings(updated)
        self._launcher.apply_external_settings(updated)

    def _on_quick_beat_visualizer_selected(self, mode_id: str) -> None:
        updated = AppearanceSettings.from_dict(
            {**self._settings.to_dict(), "beat_visualizer_mode": mode_id}
        )
        self.apply_settings(updated)
        self._launcher.apply_external_settings(updated)

    def _sync_controller_themes(self) -> None:
        if self._settings.album_sync_colors and self._cached_album_palette is not None:
            p_hex, s_hex, st_hex, _ln_hex = self._cached_album_palette
        else:
            p_hex = self._settings.border_primary_hex
            s_hex = self._settings.border_secondary_hex
            st_hex = self._settings.star_color_hex
        if self._control_pill is not None:
            self._control_pill.set_theme_colors(
                p_hex,
                self._settings.glow_intensity,
            )
        if self._playback_center is not None:
            self._playback_center.set_theme_colors(
                p_hex,
                s_hex,
                st_hex,
                self._settings.glow_intensity,
                self._settings.show_progress_bar,
            )
        self._sync_overlay_dock_clearance()

    def _sync_overlay_album_palette(self) -> None:
        overlays = self._iter_overlays()
        if not overlays:
            return
        if self._settings.album_sync_colors and self._album_art is not None:
            if self._cached_album_palette is None:
                self._cached_album_palette = extract_album_palette(self._album_art)
            for ov in overlays:
                ov.set_album_palette(self._cached_album_palette)
        else:
            for ov in overlays:
                ov.set_album_palette(None)
        self._sync_controller_themes()

    def _on_save_custom_preset(self, preset: CustomThemePreset) -> None:
        self._custom_presets = self._store.save_custom_preset(preset)
        self._launcher.set_custom_presets(self._custom_presets)
        updated = AppearanceSettings.from_dict(
            {
                **self._settings.to_dict(),
                "theme_id": preset.id,
                "border_primary_hex": preset.border_primary_hex,
                "border_secondary_hex": preset.border_secondary_hex,
                "star_color_hex": preset.star_color_hex,
                "line_color_hex": preset.line_color_hex,
            }
        )
        self.apply_settings(updated)
        self._launcher.apply_external_settings(updated)

    def _on_delete_custom_preset(self, preset_id: str) -> None:
        self._custom_presets = self._store.delete_custom_preset(preset_id)
        if self._settings.theme_id == preset_id:
            self._settings.theme_id = "custom"
            self._store.save_settings(self._settings)
        self._launcher.set_custom_presets(self._custom_presets)
        self._launcher.apply_external_settings(self._settings)

    def _on_export_themes(self, file_path: str) -> None:
        try:
            self._store.export_theme_bundle(
                Path(file_path), self._settings, self._custom_presets
            )
            self._launcher._show_feedback("Theme bundle exported.", tone="success")
        except OSError:
            self._launcher._show_feedback(
                "Could not export themes to the selected path.", tone="error"
            )

    def _on_import_themes(self, file_path: str) -> None:
        imported_settings, imported_presets = self._store.import_theme_bundle(Path(file_path))
        if imported_settings is None and not imported_presets:
            self._launcher._show_feedback(
                "No valid theme data found in that JSON file.", tone="error"
            )
            return

        for preset in imported_presets:
            self._custom_presets = self._store.save_custom_preset(preset)
        self._launcher.set_custom_presets(self._custom_presets)

        if imported_settings is not None:
            self.apply_settings(imported_settings)
            self._launcher.apply_external_settings(imported_settings)
        self._launcher._show_feedback(
            f"Imported {len(imported_presets)} custom preset(s).", tone="success"
        )

    def apply_settings(self, settings: AppearanceSettings) -> None:
        prev_source = self._effective_playback_source()
        self._settings = settings
        self._store.save_settings(settings)
        self._last_render_key = None
        hud_screen = self._hud_screen_index()
        if self._overlays:
            was_visible = any(ov.isVisible() for ov in self._overlays)
            self._sync_overlay_instances(settings, show_overlays=was_visible)
            self._sync_overlay_album_palette()
        elif self._overlay is not None:
            self._overlay.set_appearance(settings)
            self._overlay.set_target_screen(hud_screen)
            self._sync_overlay_album_palette()
        if self._control_pill is not None:
            self._control_pill.set_current_animation(settings.animation_id)
            self._control_pill.set_current_beat_visualizer(settings.beat_visualizer_mode)
            self._control_pill.set_target_screen(hud_screen)
            if self._control_pill.isVisible():
                self._control_pill.raise_()
        if self._playback_center is not None:
            self._playback_center.set_current_animation(settings.animation_id)
            self._playback_center.set_target_screen(hud_screen)
            self._playback_center.set_show_lyrics(settings.show_lyrics)
            self._sync_playback_center_visibility()
        self._sync_controller_themes()
        self._sync_keep_screen_awake()
        self._sync_audio_worker()
        self._sync_tray_label()
        if (
            self._poll_worker is not None
            and self._effective_playback_source() != prev_source
        ):
            self._start_polling()

    def launch_overlay(
        self, creds: SpotifyCredentials, settings: AppearanceSettings
    ) -> None:
        self._creds = creds
        self._settings = settings
        try:
            self._store.save_credentials(creds)
        except CredentialStoreError as exc:
            self._launcher._show_feedback(str(exc), tone="error")
            return
        self._store.save_settings(settings)
        self._last_render_key = None
        self._paused_since = None
        self._idle_fade = 1.0

        self._launcher.hide()

        self._sync_overlay_instances(settings, show_overlays=True)
        for ov in self._iter_overlays():
            ov.set_idle_fade(1.0)
            if self._lines:
                ov.set_lines(self._lines)
            if self._album_art is not None:
                ov.set_album_art(self._album_art)
            if self._playback_state is not None:
                ov.set_track_info(
                    self._playback_state.track_name,
                    self._playback_state.artist_name,
                    self._is_synced,
                    self._is_instrumental,
                )
                cur_ms = (
                    int(round(self._smooth_progress_ms))
                    if self._smooth_progress_ms is not None
                    else SpotifyClient.estimated_progress_ms(self._playback_state)
                )
                ov.set_playback_meta(
                    self._playback_state.duration_ms,
                    self._playback_state.is_playing,
                    cur_ms,
                )
        self._sync_overlay_album_palette()

        hud_screen = self._hud_screen_index()
        if self._control_pill is None:
            self._control_pill = OverlayControlPill(
                on_exit=self.shutdown,
                on_settings=self.show_launcher,
                on_animation_selected=self._on_quick_animation_selected,
                current_animation_id=settings.animation_id,
                on_beat_visualizer_selected=self._on_quick_beat_visualizer_selected,
                current_beat_visualizer_mode=settings.beat_visualizer_mode,
            )
        else:
            self._control_pill.set_current_animation(settings.animation_id)
            self._control_pill.set_current_beat_visualizer(settings.beat_visualizer_mode)
        self._control_pill.set_target_screen(hud_screen)
        self._control_pill.show()
        self._control_pill.raise_()

        if self._playback_center is None:
            self._playback_center = PlaybackControlCenter(
                on_playback_action=self._on_playback_action,
                current_animation_id=settings.animation_id,
                on_seek=self._on_seek_requested,
                on_skip_delta=self._on_skip_delta_requested,
                on_volume_changed=self._on_volume_changed,
                on_toggle_lyrics=self._on_toggle_lyrics,
                show_lyrics=settings.show_lyrics,
            )
        self._playback_center.set_current_animation(settings.animation_id)
        self._playback_center.set_target_screen(hud_screen)
        self._playback_center.set_show_lyrics(settings.show_lyrics)
        self._playback_center.set_playback_info(
            self._playback_state.track_name if self._playback_state is not None else None,
            self._playback_state.artist_name if self._playback_state is not None else None,
            self._playback_state.is_playing if self._playback_state is not None else None,
        )
        self._playback_center.set_album_art(self._album_art)
        if self._playback_state is not None:
            cur_ms = (
                int(round(self._smooth_progress_ms))
                if self._smooth_progress_ms is not None
                else SpotifyClient.estimated_progress_ms(self._playback_state)
            )
            self._playback_center.set_playback_progress(
                cur_ms,
                self._playback_state.duration_ms,
                self._playback_state.is_playing,
            )
            self._playback_center.set_volume_state(
                self._playback_state.volume_percent,
                self._playback_state.supports_volume,
                self._playback_state.device_type,
            )
        self._sync_controller_themes()
        self._sync_playback_center_visibility()
        self._sync_keep_screen_awake()
        self._launcher.set_overlay_running(True)

        self._start_polling()
        self._sync_audio_worker()
        if not self._tick_timer.isActive():
            self._tick_timer.start(16)
        self._sync_tray_label()

    def stop_overlay(self) -> None:
        self._tick_timer.stop()
        self._stop_audio_worker()
        self._stop_polling()
        self._last_render_key = None
        self._paused_since = None
        self._idle_fade = 1.0
        self._smooth_progress_ms = None
        self._last_tick_mono = None
        if self._control_pill is not None:
            self._control_pill.hide()
        if self._playback_center is not None:
            self._playback_center.hide()
        for ov in self._iter_overlays():
            ov.hide()
        self._sync_keep_screen_awake()
        self._launcher.set_overlay_running(False)
        self._sync_tray_label()

    def _effective_playback_source(self) -> str:
        mode = self._settings.playback_source
        if mode == "spotify_api":
            return "spotify_api"
        if mode == "smtc":
            return "smtc" if is_smtc_supported() else "spotify_api"
        # "auto": use configured Spotify API credentials when available, otherwise zero-config SMTC.
        if self._creds.is_complete:
            return "spotify_api"
        return "smtc" if is_smtc_supported() else "spotify_api"

    def _start_polling(self) -> None:
        self._stop_polling()
        source = self._effective_playback_source()
        if source == "smtc":
            worker: PlaybackSyncWorker | SmtcSyncWorker = SmtcSyncWorker(
                self._lyrics_service,
                poll_ms=1000,
            )
        else:
            worker = PlaybackSyncWorker(
                self._creds,
                str(self._store.cache_path),
                self._lyrics_service,
                poll_ms=2000,
            )
        worker.playback_updated.connect(self._on_playback_updated)
        worker.lyrics_updated.connect(self._on_lyrics_updated)
        worker.lyrics_meta_updated.connect(self._on_lyrics_meta_updated)
        worker.album_art_updated.connect(self._on_album_art_updated)
        worker.status_changed.connect(self._on_worker_status_changed)
        worker.error_occurred.connect(self._on_poll_error)
        worker.start()
        self._poll_worker = worker

    def _stop_polling(self) -> None:
        worker = self._poll_worker
        if worker is not None:
            self._poll_worker = None
            worker.stop()
            if worker.wait(3000):
                worker.deleteLater()
            else:
                self._retiring_workers.append(worker)
                worker.finished.connect(
                    lambda w=worker: (
                        self._retiring_workers.remove(w) if w in self._retiring_workers else None,
                        w.deleteLater(),
                    )
                )

    def _sync_audio_worker(self) -> None:
        overlay_running = self._overlay is not None and self._overlay.isVisible()
        should_run = (
            overlay_running
            and self._settings.audio_reactive_beat
            and is_audio_loopback_supported()
        )
        if should_run:
            if self._audio_worker is None or not self._audio_worker.isRunning():
                self._start_audio_worker()
        else:
            self._stop_audio_worker()

    def _start_audio_worker(self) -> None:
        self._stop_audio_worker()
        worker = AudioBeatWorker(target_fps=35)
        worker.levels_updated.connect(self._on_audio_levels_updated)
        worker.audio_active_changed.connect(self._on_audio_active_changed)
        worker.start()
        self._audio_worker = worker

    def _stop_audio_worker(self) -> None:
        self._audio_beat_active = False
        self._audio_render_dirty = False
        for ov in self._iter_overlays():
            ov.set_audio_levels(0.0, 0.0, (), False)
        worker = self._audio_worker
        if worker is not None:
            self._audio_worker = None
            worker.stop()
            if worker.wait(1500):
                worker.deleteLater()
            else:
                self._retiring_audio_workers.append(worker)
                worker.finished.connect(
                    lambda w=worker: (
                        self._retiring_audio_workers.remove(w)
                        if w in self._retiring_audio_workers
                        else None,
                        w.deleteLater(),
                    )
                )

    def _on_audio_active_changed(self, active: bool) -> None:
        self._audio_beat_active = bool(active)
        if not active:
            for ov in self._iter_overlays():
                ov.set_audio_levels(0.0, 0.0, (), False)

    def _on_audio_levels_updated(
        self,
        bass: float,
        _mid: float,
        _treble: float,
        beat_pulse: float,
        bands: object,
    ) -> None:
        overlays = self._iter_overlays()
        if not overlays or not self._settings.audio_reactive_beat:
            return
        band_tuple = tuple(bands) if isinstance(bands, (list, tuple)) else ()
        for ov in overlays:
            ov.set_audio_levels(bass, beat_pulse, band_tuple, self._audio_beat_active)
        if self._audio_beat_active:
            self._audio_render_dirty = True

    def _sync_overlay_dock_clearance(self) -> None:
        overlays = self._iter_overlays()
        if not overlays:
            return
        hud_target = self._hud_screen_index()
        show_dock = self._playback_center is not None and not self._playback_center.isHidden()
        for ov in overlays:
            if show_dock and self._playback_center is not None and ov._target_screen_index == hud_target:
                clearance = max(
                    0,
                    ov.geometry().bottom()
                    - self._playback_center.geometry().top()
                    + 16,
                )
                ov.set_bottom_dock_clearance(clearance)
            else:
                ov.set_bottom_dock_clearance(0)

    def _sync_playback_center_visibility(self) -> None:
        if self._playback_center is None:
            return
        should_show = (
            any(ov.isVisible() for ov in self._iter_overlays())
            and self._settings.animation_id != "constellation"
        )
        if should_show:
            self._playback_center.show()
            self._playback_center.raise_()
        else:
            self._playback_center.hide()
        self._sync_overlay_dock_clearance()

    def _on_worker_status_changed(self, text: str) -> None:
        if self._playback_state is None:
            self._launcher.set_now_playing_status(text)
        else:
            self._launcher.set_now_playing_track(text, "", self._album_art)

    def _on_playback_updated(self, state: Optional[PlaybackState]) -> None:
        self._playback_state = state
        self._last_render_key = None
        if self._playback_center is not None:
            self._playback_center.set_playback_info(
                state.track_name if state is not None else None,
                state.artist_name if state is not None else None,
                state.is_playing if state is not None else None,
            )
            if state is None or state.track_id != self._last_track_id:
                self._playback_center.set_album_art(None)
        if state is None:
            self._paused_since = None
            self._smooth_progress_ms = None
            self._last_tick_mono = None
            self._idle_fade = 1.0
            for ov in self._iter_overlays():
                ov.set_idle_fade(1.0)
                ov.set_playback_meta(0, False, 0)
                ov.set_state(None, 0)
            if self._playback_center is not None:
                self._playback_center.set_playback_progress(0, 0, False)
                self._playback_center.set_volume_state(None, False, "")
            self._sync_overlay_dock_clearance()
            self._sync_keep_screen_awake()
            self._sync_tray_label()
            self._launcher.set_playback_progress(0, 0, False, show_controls=False)
            return

        if state.is_playing:
            self._paused_since = None
            if self._idle_fade != 1.0:
                self._idle_fade = 1.0
                for ov in self._iter_overlays():
                    ov.set_idle_fade(1.0)
        elif self._paused_since is None:
            self._paused_since = time.monotonic()

        is_new_track = state.track_id != self._last_track_id
        if is_new_track:
            self._last_track_id = state.track_id
            self._smooth_progress_ms = float(SpotifyClient.estimated_progress_ms(state))
            self._last_tick_mono = time.monotonic()
            self._is_synced = True
            self._is_instrumental = False
            self._launcher.set_now_playing_track(
                state.track_name, state.artist_name, self._album_art
            )
            for ov in self._iter_overlays():
                ov.set_track_info(
                    state.track_name, state.artist_name, True, False
                )
        else:
            raw_est = float(SpotifyClient.estimated_progress_ms(state))
            if self._smooth_progress_ms is None or not state.is_playing:
                self._smooth_progress_ms = raw_est
            else:
                drift = raw_est - self._smooth_progress_ms
                if abs(drift) > 300.0:
                    # User seeked or network latency shifted >300ms: snap cleanly.
                    self._smooth_progress_ms = raw_est
                elif abs(drift) > 15.0:
                    # Slew toward Spotify poll to keep tight sync without jarring jumps.
                    self._smooth_progress_ms += drift * 0.55

        cur_ms = max(0, int(round(self._smooth_progress_ms or 0.0)))
        for ov in self._iter_overlays():
            ov.set_playback_meta(state.duration_ms, state.is_playing, cur_ms)
        if self._playback_center is not None:
            prev_h = self._playback_center.height()
            self._playback_center.set_playback_progress(cur_ms, state.duration_ms, state.is_playing)
            self._playback_center.set_volume_state(
                state.volume_percent,
                state.supports_volume,
                state.device_type,
            )
            if self._playback_center.height() != prev_h:
                self._sync_overlay_dock_clearance()
        self._sync_keep_screen_awake()
        self._sync_tray_label()
        self._launcher.set_playback_progress(cur_ms, state.duration_ms, state.is_playing)

    def _sync_keep_screen_awake(self) -> None:
        should_keep = bool(
            any(ov.isVisible() for ov in self._iter_overlays())
            and self._settings.keep_screen_awake
            and self._playback_state is not None
            and self._playback_state.is_playing
        )
        if should_keep == self._screen_awake_active:
            return
        self._screen_awake_active = should_keep
        if sys.platform == "win32":
            try:
                windll = getattr(ctypes, "windll", None)
                kernel32 = getattr(windll, "kernel32", None) if windll is not None else None
                if kernel32 is not None:
                    flags = (
                        (_ES_CONTINUOUS | _ES_DISPLAY_REQUIRED)
                        if should_keep
                        else _ES_CONTINUOUS
                    )
                    kernel32.SetThreadExecutionState(flags)
            except Exception:
                pass

    def _on_toggle_lyrics(self, show_lyrics: bool) -> None:
        updated = AppearanceSettings.from_dict(
            {**self._settings.to_dict(), "show_lyrics": bool(show_lyrics)}
        )
        self.apply_settings(updated)
        self._launcher.apply_external_settings(updated)

    def _on_skip_delta_requested(self, delta_ms: int) -> None:
        state = self._playback_state
        if state is None:
            return
        cur_ms = (
            int(round(self._smooth_progress_ms))
            if self._smooth_progress_ms is not None
            else SpotifyClient.estimated_progress_ms(state)
        )
        target_ms = cur_ms + int(delta_ms)
        if state.duration_ms > 0:
            target_ms = max(0, min(state.duration_ms, target_ms))
        else:
            target_ms = max(0, target_ms)
        self._on_seek_requested(target_ms)

    def _on_seek_requested(self, position_ms: int) -> None:
        state = self._playback_state
        if state is None:
            return
        target_ms = max(0, int(position_ms))
        if state.duration_ms > 0:
            target_ms = min(state.duration_ms, target_ms)
        now = time.monotonic()
        state.progress_ms = target_ms
        state.fetched_at = now
        self._smooth_progress_ms = float(target_ms)
        self._last_tick_mono = now
        self._last_render_key = None
        overlays = self._iter_overlays()
        if overlays:
            lyric_ms = max(0, target_ms + self._settings.lyric_offset_ms)
            line = current_line(self._lines, lyric_ms)
            for ov in overlays:
                ov.set_playback_meta(state.duration_ms, state.is_playing, target_ms)
                ov.set_state(line, lyric_ms)
        if self._playback_center is not None:
            self._playback_center.set_playback_progress(target_ms, state.duration_ms, state.is_playing)
        self._launcher.set_playback_progress(target_ms, state.duration_ms, state.is_playing)
        self._dispatch_playback_worker("seek", value=target_ms, lock_controls=False)

    def _on_volume_changed(self, volume_percent: int) -> None:
        clamped = max(0, min(100, int(volume_percent)))
        if self._playback_state is not None:
            self._playback_state.volume_percent = clamped
        self._pending_volume_value = clamped
        self._volume_debounce_timer.start()

    def _flush_pending_volume(self) -> None:
        if self._pending_volume_value is None:
            return
        val = self._pending_volume_value
        self._pending_volume_value = None
        self._dispatch_playback_worker("volume", value=val, lock_controls=False)

    def _dispatch_playback_worker(
        self,
        action: PlaybackAction,
        value: Optional[int] = None,
        lock_controls: bool = True,
    ) -> None:
        if self._effective_playback_source() == "smtc":
            worker: PlaybackCommandWorker | SmtcCommandWorker = SmtcCommandWorker(
                action,
                value=value,
            )
        else:
            worker = PlaybackCommandWorker(
                self._creds,
                str(self._store.cache_path),
                action,
                value=value,
            )
        self._playback_command_workers.append(worker)
        worker.command_finished.connect(self._on_playback_command_finished)
        worker.finished.connect(
            lambda w=worker: self._on_playback_command_thread_finished(w)
        )
        if lock_controls and self._playback_center is not None:
            self._playback_center.set_playback_controls_busy(True)
        worker.start()

    def _request_immediate_poll(self) -> None:
        if self._poll_worker is not None and self._poll_worker.isRunning():
            self._poll_worker.request_immediate_poll()

    def _on_toggle_playback_requested(self) -> None:
        is_playing = bool(self._playback_state and self._playback_state.is_playing)
        self._on_playback_action("pause" if is_playing else "resume")

    def _on_playback_action(self, action: PlaybackAction) -> None:
        if any(worker.isRunning() for worker in self._playback_command_workers):
            return
        self._dispatch_playback_worker(action, lock_controls=True)

    def _on_playback_command_finished(
        self, action: str, succeeded: bool, message: str
    ) -> None:
        if self._playback_center is not None:
            self._playback_center.set_playback_controls_busy(False)
            if not succeeded:
                self._playback_center.show_playback_error(message)
        if succeeded:
            state = self._playback_state
            if state is not None and action in ("pause", "resume"):
                now = time.monotonic()
                cur_ms = (
                    int(round(self._smooth_progress_ms))
                    if self._smooth_progress_ms is not None
                    else SpotifyClient.estimated_progress_ms(state)
                )
                state.progress_ms = cur_ms
                state.fetched_at = now
                state.is_playing = action == "resume"
                self._smooth_progress_ms = float(cur_ms)
                self._last_tick_mono = now
                self._last_render_key = None
                for ov in self._iter_overlays():
                    ov.set_playback_meta(state.duration_ms, state.is_playing, cur_ms)
                if self._playback_center is not None:
                    self._playback_center.set_playback_info(
                        state.track_name, state.artist_name, state.is_playing
                    )
                    self._playback_center.set_playback_progress(cur_ms, state.duration_ms, state.is_playing)
                self._sync_overlay_dock_clearance()
                self._sync_keep_screen_awake()
                self._sync_tray_label()
                self._launcher.set_playback_progress(cur_ms, state.duration_ms, state.is_playing)
            QTimer.singleShot(260, self._request_immediate_poll)

    def _on_playback_command_thread_finished(
        self, worker: PlaybackCommandWorker
    ) -> None:
        if worker in self._playback_command_workers:
            self._playback_command_workers.remove(worker)
        worker.deleteLater()

    def _on_lyrics_updated(self, _track_id: str, lines: List[Line]) -> None:
        self._lines = lines
        self._last_render_key = None
        for ov in self._iter_overlays():
            ov.set_lines(lines)

    def _on_lyrics_meta_updated(
        self, _track_id: str, is_synced: bool, is_instrumental: bool
    ) -> None:
        self._is_synced = is_synced
        self._is_instrumental = is_instrumental
        if self._playback_state is not None:
            for ov in self._iter_overlays():
                ov.set_track_info(
                    self._playback_state.track_name,
                    self._playback_state.artist_name,
                    is_synced,
                    is_instrumental,
                )

    def _on_album_art_updated(self, _track_id: str, image: Optional[QImage]) -> None:
        self._album_art = image
        self._cached_album_palette = None
        if self._playback_state is not None:
            self._launcher.set_now_playing_track(
                self._playback_state.track_name,
                self._playback_state.artist_name,
                image,
            )
        overlays = self._iter_overlays()
        if overlays:
            for ov in overlays:
                ov.set_album_art(image)
            self._sync_overlay_album_palette()
        if self._playback_center is not None:
            self._playback_center.set_album_art(image)

    def _on_poll_error(self, message: str) -> None:
        self._launcher.set_now_playing_status(f"Sync paused: {message}")

    def _compute_pause_fade(self, is_playing: bool) -> float:
        fade_sec = self._settings.auto_fade_paused_sec
        if is_playing or fade_sec <= 0 or self._paused_since is None:
            return 1.0
        paused_elapsed = time.monotonic() - self._paused_since
        if paused_elapsed <= fade_sec:
            return 1.0
        t = min(1.0, (paused_elapsed - fade_sec) / _PAUSE_FADE_RAMP_SEC)
        return round(1.0 - (1.0 - _PAUSE_MIN_FADE) * t, 3)

    def _tick(self) -> None:
        state = self._playback_state
        overlays = self._iter_overlays()
        if state is None or not overlays:
            return

        target_fade = self._compute_pause_fade(state.is_playing)
        if abs(target_fade - self._idle_fade) > 1e-4:
            self._idle_fade = target_fade
            for ov in overlays:
                ov.set_idle_fade(target_fade)

        now = time.monotonic()
        if self._smooth_progress_ms is None or not state.is_playing:
            self._smooth_progress_ms = float(SpotifyClient.estimated_progress_ms(state))
        elif self._last_tick_mono is not None:
            dt_ms = max(0.0, min(100.0, (now - self._last_tick_mono) * 1000.0))
            self._smooth_progress_ms += dt_ms
            if state.duration_ms > 0:
                self._smooth_progress_ms = min(self._smooth_progress_ms, float(state.duration_ms))
        self._last_tick_mono = now

        raw_progress_ms = max(0, int(round(self._smooth_progress_ms)))
        progress_ms = max(0, raw_progress_ms + self._settings.lyric_offset_ms)
        line = current_line(self._lines, progress_ms)
        render_key = (id(line) if line is not None else None, progress_ms, self._idle_fade)
        if (
            not state.is_playing
            and not self._audio_render_dirty
            and render_key == self._last_render_key
        ):
            return
        self._audio_render_dirty = False
        self._last_render_key = render_key
        for ov in overlays:
            ov.set_playback_meta(state.duration_ms, state.is_playing, raw_progress_ms)
            ov.set_state(line, progress_ms)
        if self._playback_center is not None and self._playback_center.isVisible():
            self._playback_center.set_playback_progress(
                raw_progress_ms, state.duration_ms, state.is_playing
            )
        if self._launcher.isVisible():
            self._launcher.set_playback_progress(
                raw_progress_ms, state.duration_ms, state.is_playing
            )

    def shutdown(self) -> None:
        self._hotkeys.uninstall(self._app)
        self._volume_debounce_timer.stop()
        self.stop_overlay()
        for worker in tuple(self._playback_command_workers):
            if worker.isRunning():
                worker.wait(7000)
        self._launcher.shutdown_workers()
        if self._control_pill is not None:
            self._control_pill.close()
        if self._playback_center is not None:
            self._playback_center.close()
        for ov in self._iter_overlays():
            ov.close()
        self._overlays.clear()
        self._overlay = None
        if self._tray is not None:
            self._tray.hide()
        self._launcher.close()
        self._app.quit()
