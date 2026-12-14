"""Draw the quest tracker rectangle once, on a capture of the primary monitor."""
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget


class AreaSelector(QWidget):
    selected = Signal(tuple)  # (x, y, w, h) as fractions of the primary monitor

    def __init__(self, image, current=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.image = image
        geo = QGuiApplication.primaryScreen().geometry()
        self.setGeometry(geo)
        self.start = self.end = None
        self.current = current
        self.setCursor(Qt.CrossCursor)
        # The Settings dialog is modal: this window must be modal too, or it gets no clicks.
        self.setWindowModality(Qt.ApplicationModal)
        self.setAttribute(Qt.WA_DeleteOnClose)

    def open_on_primary(self):
        """Opened by the user's click: it may take focus (Esc to cancel)."""
        self.setGeometry(QGuiApplication.primaryScreen().geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawImage(self.rect(), self.image)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        r = self._rect()
        if r is None and self.current:
            f = self.current
            r = QRect(int(f[0] * self.width()), int(f[1] * self.height()), int(f[2] * self.width()), int(f[3] * self.height()))
        if r is not None:
            p.drawImage(r, self.image, QRect(int(r.x() * self.image.width() / self.width()),
                                             int(r.y() * self.image.height() / self.height()),
                                             int(r.width() * self.image.width() / self.width()),
                                             int(r.height() * self.image.height() / self.height())))
            p.setPen(QPen(QColor("#E8A23A"), 2))
            p.drawRect(r)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(QFont("Segoe UI", 14))
        p.drawText(self.rect().adjusted(0, 30, 0, 0), Qt.AlignHCenter | Qt.AlignTop,
                   "Draw a rectangle around the quest tracker (zone headers and quests).  Esc = cancel")

    def _rect(self):
        if self.start is None or self.end is None:
            return None
        return QRect(self.start, self.end).normalized()

    def mousePressEvent(self, e):
        self.start = self.end = e.position().toPoint()
        self.update()

    def mouseMoveEvent(self, e):
        if self.start is not None:
            self.end = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e):
        r = self._rect()
        if r and r.width() > 20 and r.height() > 20:
            self.selected.emit((r.x() / self.width(), r.y() / self.height(), r.width() / self.width(),
                                r.height() / self.height()))
            self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()
