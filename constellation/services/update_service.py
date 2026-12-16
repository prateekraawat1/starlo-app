"""Non-blocking GitHub Releases version check worker for Starlo."""
from __future__ import annotations

import json
import re
from typing import Tuple

import requests
from PySide6.QtCore import QThread, Signal

from constellation import __version__

GITHUB_RELEASES_API_URL = (
    "https://api.github.com/repos/prateekraawat1/starlo-app/releases/latest"
)
_ALLOWED_RELEASE_PREFIX = "https://github.com/prateekraawat1/starlo-app/releases"
_MAX_RELEASE_JSON_BYTES = 262_144


def parse_version_tuple(raw: str) -> Tuple[int, ...]:
    """Extract numeric version tuple from tags such as 'v1.2.0' or '1.2.0-beta.1'."""
    cleaned = str(raw or "").strip().lstrip("vV")
    core = cleaned.split("-", 1)[0].split("+", 1)[0]
    parts = re.findall(r"\d+", core)
    if not parts:
        return (0,)
    return tuple(int(p) for p in parts[:4])


def is_newer_version(latest_tag: str, current_version: str = __version__) -> bool:
    """Return True when `latest_tag` is strictly newer than `current_version`."""
    latest = parse_version_tuple(latest_tag)
    current = parse_version_tuple(current_version)
    length = max(len(latest), len(current))
    latest_padded = latest + (0,) * (length - len(latest))
    current_padded = current + (0,) * (length - len(current))
    return latest_padded > current_padded


class UpdateCheckWorker(QThread):
    """Checks GitHub Releases for a newer Starlo version off the GUI thread."""

    check_finished = Signal(bool, str, str, str)  # has_update, latest_tag, release_url, message

    def __init__(self, current_version: str = __version__, parent=None):
        super().__init__(parent)
        self._current_version = current_version

    def run(self) -> None:
        try:
            resp = requests.get(
                GITHUB_RELEASES_API_URL,
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": f"Starlo/{self._current_version}",
                },
                timeout=4,
                stream=True,
            )
            resp.raise_for_status()
            chunks = []
            total = 0
            for chunk in resp.iter_content(chunk_size=8192):
                if not chunk:
                    continue
                total += len(chunk)
                if total > _MAX_RELEASE_JSON_BYTES:
                    raise ValueError("Update response exceeded size limit.")
                chunks.append(chunk)
            payload = json.loads(b"".join(chunks).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Invalid release metadata format.")
        except Exception:
            self.check_finished.emit(
                False,
                "",
                "",
                "Unable to check for updates right now. Please try again later.",
            )
            return

        tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
        html_url = str(payload.get("html_url") or "").strip()
        if not html_url.startswith(_ALLOWED_RELEASE_PREFIX):
            html_url = f"{_ALLOWED_RELEASE_PREFIX}/latest"

        if not tag:
            self.check_finished.emit(
                False,
                "",
                html_url,
                f"You are on Starlo v{self._current_version}. No published releases found.",
            )
            return

        if is_newer_version(tag, self._current_version):
            display_tag = tag if tag.lower().startswith("v") else f"v{tag}"
            self.check_finished.emit(
                True,
                display_tag,
                html_url,
                f"Update available: {display_tag} (current v{self._current_version}).",
            )
        else:
            self.check_finished.emit(
                False,
                tag,
                html_url,
                f"You're up to date (Starlo v{self._current_version}).",
            )
