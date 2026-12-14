"""Screen capture of the PRIMARY monitor only, into RAM (never a file).
Must be called on the UI thread (Qt)."""
import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage


def grab(rect: tuple[float, float, float, float] | None = None) -> QImage:
    """rect: (x, y, w, h) as fractions of the primary monitor, or None for all of it."""
    screen = QGuiApplication.primaryScreen()
    g = screen.geometry()
    if rect:
        x, y, w, h = (int(rect[0] * g.width()), int(rect[1] * g.height()),
                      max(1, int(rect[2] * g.width())), max(1, int(rect[3] * g.height())))
        return screen.grabWindow(0, x, y, w, h).toImage()
    return screen.grabWindow(0).toImage()


def to_bgra(img: QImage, scale: float = 1.0, enhance: bool = False) -> tuple[bytes, int, int]:
    """Raw BGRA bytes for Windows OCR. enhance: brightest colour channel, contrast
    stretched (tracker text over a transparent, changing background)."""
    if scale != 1.0:
        img = img.scaled(int(img.width() * scale), int(img.height() * scale), Qt.IgnoreAspectRatio,
                         Qt.SmoothTransformation)
    img = img.convertToFormat(QImage.Format_ARGB32)  # memory order B, G, R, A on Windows
    w, h = img.width(), img.height()
    a = np.frombuffer(img.constBits(), np.uint8, count=img.bytesPerLine() * h).reshape(h, img.bytesPerLine())[:, :w * 4]
    a = a.reshape(h, w, 4).copy()
    if enhance:
        v = a[:, :, :3].max(axis=2).astype(np.float32)
        lo, hi = np.percentile(v, 50), np.percentile(v, 99.5)
        v = np.clip((v - lo) / max(1.0, hi - lo), 0, 1) * 255
        a[:, :, 0] = a[:, :, 1] = a[:, :, 2] = v.astype(np.uint8)
        a[:, :, 3] = 255
    return a.tobytes(), w, h


def to_png(img: QImage, max_width: int = 1280) -> bytes:
    if img.width() > max_width:
        img = img.scaledToWidth(max_width, Qt.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data
