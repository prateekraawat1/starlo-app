"""
Application controller coordinating persistent config, background Spotify sync,
system tray integration, launcher window, and fullscreen overlay.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from constellation.config.models import AppearanceSettings, SpotifyCredentials
from constellation.config.store import ConfigStore
from constellation.services.lyrics_service import Line, LyricsService, current_line
from constellation.services.spotify_service import (
    PlaybackState,
    PlaybackSyncWorker,
    SpotifyClient,
)
from constellation.ui.control_pill import OverlayControlPill
from constellation.ui.launcher_window import LauncherWindow
from constellation.ui.overlay_window import ConstellationOverlay
from constellation.ui.themes import build_app_icon


class AppController(QObject):
    """Central coordinator following the MVC/Controller lifecycle pattern."""

    def __init__(self, app: QApplication):
        super().__init__()
        self._app = app
        self._store = ConfigStore()
        self._creds = self._store.load_credentials()
        self._settings = self._store.load_settings()
        self._lyrics_service = LyricsService()

        self._playback_state: Optional[PlaybackState] = None
        self._lines: List[Line] = []
        self._album_art: Optional[QImage] = None
        self._poll_worker: Optional[PlaybackSyncWorker] = None
        self._last_render_key: Optional[Tuple[Optional[int], int]] = None

        self._launcher = LauncherWindow(
            self._creds, self._settings, str(self._store.cache_path)
        )
        self._launcher.launch_requested.connect(self.launch_overlay)
        self._launcher.stop_overlay_requested.connect(self._on_stop_from_launcher)
        self._launcher.hide_to_overlay_requested.connect(self._launcher.hide)
        self._launcher.settings_changed.connect(self.apply_settings)
        self._launcher.clear_cache_requested.connect(self._store.clear_cache)
        self._launcher.quit_requested.connect(self.shutdown)

        self._overlay: Optional[ConstellationOverlay] = None
        self._control_pill: Optional[OverlayControlPill] = None

        self._tick_timer = QTimer(self)
        self._tick_timer.setTimerType(Qt.PreciseTimer)
        self._tick_timer.timeout.connect(self._tick)

        self._tray: Optional[QSystemTrayIcon] = None
        self._setup_tray()

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(build_app_icon(), self)
        tray.setToolTip("Verse")

        menu = QMenu()
        open_action = menu.addAction("Open Setup && Customize")
        open_action.triggered.connect(self.show_launcher)

        overlay_action = menu.addAction("Launch Overlay")
        overlay_action.triggered.connect(self._on_tray_overlay_triggered)
        self._tray_overlay_action = overlay_action

        menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self.shutdown)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray
        self._sync_tray_label()

    def _on_tray_overlay_triggered(self) -> None:
        running = self._overlay is not None and self._overlay.isVisible()
        if running:
            self.stop_overlay()
        elif self._creds.is_complete:
            self.launch_overlay(self._creds, self._settings)
        else:
            self.show_launcher()

    def _sync_tray_label(self) -> None:
        if hasattr(self, "_tray_overlay_action"):
            running = self._overlay is not None and self._overlay.isVisible()
            self._tray_overlay_action.setText(
                "Stop Overlay" if running else "Launch Overlay"
            )

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_launcher()

    def start(self) -> None:
        self._launcher.show()

    def show_launcher(self) -> None:
        running = self._overlay is not None and self._overlay.isVisible()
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

    def apply_settings(self, settings: AppearanceSettings) -> None:
        self._settings = settings
        self._store.save_settings(settings)
        if self._overlay is not None:
            self._overlay.set_appearance(settings)
        if self._control_pill is not None:
            self._control_pill.set_current_animation(settings.animation_id)

    def launch_overlay(
        self, creds: SpotifyCredentials, settings: AppearanceSettings
    ) -> None:
        self._creds = creds
        self._settings = settings
        self._store.save_credentials(creds)
        self._store.save_settings(settings)
        self._last_render_key = None

        self._launcher.hide()

        if self._overlay is None:
            self._overlay = ConstellationOverlay(settings)
        else:
            self._overlay.set_appearance(settings)
        if self._album_art is not None:
            self._overlay.set_album_art(self._album_art)
        self._overlay.show()

        if self._control_pill is None:
            self._control_pill = OverlayControlPill(
                on_exit=self.shutdown,
                on_settings=self.show_launcher,
                on_animation_selected=self._on_quick_animation_selected,
                current_animation_id=settings.animation_id,
            )
        else:
            self._control_pill.set_current_animation(settings.animation_id)
        self._control_pill.show()
        self._launcher.set_overlay_running(True)

        self._start_polling()
        if not self._tick_timer.isActive():
            self._tick_timer.start(16)
        self._sync_tray_label()

    def stop_overlay(self) -> None:
        self._tick_timer.stop()
        self._stop_polling()
        self._last_render_key = None
        if self._control_pill is not None:
            self._control_pill.hide()
        if self._overlay is not None:
            self._overlay.hide()
        self._launcher.set_overlay_running(False)
        self._sync_tray_label()

    def _start_polling(self) -> None:
        self._stop_polling()
        worker = PlaybackSyncWorker(
            self._creds,
            str(self._store.cache_path),
            self._lyrics_service,
            poll_ms=2000,
        )
        worker.playback_updated.connect(self._on_playback_updated)
        worker.lyrics_updated.connect(self._on_lyrics_updated)
        worker.album_art_updated.connect(self._on_album_art_updated)
        worker.status_changed.connect(self._launcher.set_now_playing_status)
        worker.error_occurred.connect(self._on_poll_error)
        worker.start()
        self._poll_worker = worker

    def _stop_polling(self) -> None:
        worker = self._poll_worker
        if worker is not None:
            self._poll_worker = None
            worker.stop()
            if not worker.wait(3000):
                worker.terminate()
                worker.wait(500)
            worker.deleteLater()

    def _on_playback_updated(self, state: Optional[PlaybackState]) -> None:
        self._playback_state = state
        self._last_render_key = None
        if state is None and self._overlay is not None:
            self._overlay.set_state(None, 0)

    def _on_lyrics_updated(self, _track_id: str, lines: List[Line]) -> None:
        self._lines = lines
        self._last_render_key = None

    def _on_album_art_updated(self, _track_id: str, image: Optional[QImage]) -> None:
        self._album_art = image
        if self._overlay is not None:
            self._overlay.set_album_art(image)

    def _on_poll_error(self, message: str) -> None:
        self._launcher.set_now_playing_status(f"Sync paused: {message}")

    def _tick(self) -> None:
        state = self._playback_state
        if state is None or self._overlay is None:
            return
        progress_ms = SpotifyClient.estimated_progress_ms(state)
        line = current_line(self._lines, progress_ms)
        render_key = (id(line) if line is not None else None, progress_ms)
        if not state.is_playing and render_key == self._last_render_key:
            return
        self._last_render_key = render_key
        self._overlay.set_state(line, progress_ms)

    def shutdown(self) -> None:
        self.stop_overlay()
        self._launcher.shutdown_workers()
        if self._control_pill is not None:
            self._control_pill.close()
        if self._overlay is not None:
            self._overlay.close()
        if self._tray is not None:
            self._tray.hide()
        self._launcher.close()
        self._app.quit()
