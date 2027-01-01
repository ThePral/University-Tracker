"""Build the Windows icon and load the same artwork in Qt."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSaveFile, Qt
from PySide6.QtGui import QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.bmp *.ico *.svg)"
DEFAULT = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
<defs><linearGradient id="blue" x2=".6" y2="1">
<stop stop-color="#328aff"/><stop offset="1" stop-color="#103da8"/>
</linearGradient></defs>
<rect x="6" y="6" width="244" height="244" rx="56" fill="url(#blue)"/>
<path fill="#c3ebff" d="M62 132l66 30 66-30v39q-66 58-132 0z"/>
<path fill="#fff" d="M26 100l102-49 102 49-102 46z"/>
<path stroke="#ffce55" stroke-width="10" stroke-linecap="round" fill="none"
 d="M128 99l86 20v43"/>
<circle cx="214" cy="165" r="11" fill="#ffce55"/>
</svg>"""


def _artwork(source: Path | None) -> QImage:
    if source is None:
        image = QImage(512, 512, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as painter:
            QSvgRenderer(DEFAULT).render(painter)
        return image

    reader = QImageReader(str(source))
    reader.setAutoTransform(True)
    if reader.format() == b"ico":
        # ICO files often put the smallest frame first.
        best = QImage()
        for index in range(reader.imageCount()):
            if reader.jumpToImage(index):
                frame = reader.read()
                if frame.width() > best.width():
                    best = frame
        if not best.isNull():
            return best
    image = reader.read()
    if image.isNull():
        raise ValueError(f"Cannot read {source.name}. {reader.errorString()}")
    return image


def icon_bytes(source: Path | None = None) -> bytes:
    """Fit the artwork inside each square without stretching or cropping."""
    artwork = _artwork(source)
    directory = bytearray(struct.pack("<HHH", 0, 1, len(SIZES)))
    images = bytearray()
    for size in SIZES:
        scaled = artwork.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
        square = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        square.fill(Qt.GlobalColor.transparent)
        with QPainter(square) as painter:
            painter.drawImage((size - scaled.width()) // 2, (size - scaled.height()) // 2, scaled)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not square.save(buffer, "PNG"):
            raise ValueError("Could not encode the icon.")
        data = buffer.data()
        offset = 6 + 16 * len(SIZES) + len(images)
        # Windows represents a 256-pixel dimension with zero in the ICO directory.
        directory.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
        images.extend(bytes(data))
    return bytes(directory + images)


def default_icon() -> bytes:
    bundled = Path(__file__).with_name("UniversityTracker.ico")
    if getattr(sys, "frozen", False) and bundled.is_file():
        return bundled.read_bytes()
    return icon_bytes()


def window_icon(data: bytes) -> QIcon:
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, b"ico")
    icon = QIcon()
    for index in range(reader.imageCount()):
        if reader.jumpToImage(index):
            frame = reader.read()
            if not frame.isNull():
                icon.addPixmap(QPixmap.fromImage(frame))
    if icon.isNull():
        raise ValueError("The saved icon is unreadable.")
    return icon


def update_shortcut(path: Path, data: bytes):
    """Update the icon file referenced by the installer's per-user shortcuts."""
    if path.is_file() and path.read_bytes() == data:
        return
    target = QSaveFile(str(path))
    if not target.open(QIODevice.OpenModeFlag.WriteOnly) or target.write(data) != len(data) or not target.commit():
        raise OSError(target.errorString())
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    source = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else None
    output.write_bytes(icon_bytes(source))
