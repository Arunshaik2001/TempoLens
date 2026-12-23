"""Package the shared mark as a multi-resolution Windows icon."""
from pathlib import Path
import struct
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage


def build():
    here = Path(__file__).resolve().parent
    source = QImage(str(here.parents[1] / "shared/browser-extension/icon.png"))
    sizes = (16, 20, 24, 32, 40, 48, 64, 128)
    header = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    payload = bytearray()
    for size in sizes:
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.WriteOnly)
        image = source.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        if not image.save(buffer, "PNG"):
            raise RuntimeError("Cannot encode TempoLens icon")
        offset = 6 + 16 * len(sizes) + len(payload)
        header.extend(struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(data), offset))
        payload.extend(bytes(data))
    target = here / "build/TempoLens.ico"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(header + payload)


if __name__ == "__main__":
    build()
