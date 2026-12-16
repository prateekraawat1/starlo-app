"""
Starlo — Windows desktop entrypoint.

Run: python main.py
"""
from __future__ import annotations

import ctypes
import sys

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from constellation import __app_id__, __app_name__
from constellation.config.dpapi import CredentialStoreError
from constellation.services.controller import AppController
from constellation.ui.themes import build_app_icon

_INSTANCE_SERVER_NAME = "StarloSingleInstanceSocket"


def _set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(__app_id__)
        except Exception:
            pass


def _notify_running_instance() -> bool:
    socket = QLocalSocket()
    socket.connectToServer(_INSTANCE_SERVER_NAME)
    if socket.waitForConnected(250):
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(250)
        socket.disconnectFromServer()
        return True
    return False


def main() -> None:
    _set_windows_app_id()

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setWindowIcon(build_app_icon())
    app.setQuitOnLastWindowClosed(False)

    if _notify_running_instance():
        sys.exit(0)

    QLocalServer.removeServer(_INSTANCE_SERVER_NAME)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(_INSTANCE_SERVER_NAME)

    try:
        controller = AppController(app)
    except CredentialStoreError as exc:
        QMessageBox.critical(None, "Starlo couldn't access secure credential storage", str(exc))
        return

    def _on_new_instance():
        conn = server.nextPendingConnection()
        if conn:
            conn.close()
        controller.show_launcher()

    server.newConnection.connect(_on_new_instance)
    controller.start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
