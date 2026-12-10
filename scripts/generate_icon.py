"""Generate the multi-resolution Windows .ico asset from Starlo's vector badge."""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402

from constellation.ui.themes import paint_app_badge  # noqa: E402

ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _render_png_frame(size: int) -> bytes:
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    paint_app_badge(painter, size, size)
    painter.end()

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not image.save(buf, "PNG"):
        raise RuntimeError(f"Failed to encode {size}x{size} icon frame as PNG")
    return bytes(buf.data())


def build_ico_bytes(sizes: tuple[int, ...] = ICON_SIZES) -> bytes:
    """Pack PNG frames into a standard multi-resolution Windows ICO container."""
    frames = [(size, _render_png_frame(size)) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    payload = bytearray()

    for size, png_data in frames:
        dim = 0 if size >= 256 else size
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_data), offset))
        payload.extend(png_data)
        offset += len(png_data)

    return header + b"".join(entries) + bytes(payload)


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app
    out_path = ROOT / "assets" / "starlo.ico"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(build_ico_bytes())
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
