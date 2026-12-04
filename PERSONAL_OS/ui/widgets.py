import json
import re
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


def _read_json_total_fast(file_path: Path) -> int:
    """Lee solo el campo 'total' en los primeros bytes sin cargar 7+ MB en RAM."""
    if not file_path.is_file():
        return 0
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(512)
        m = re.search(r'"total"\s*:\s*(\d+)', head)
        if m:
            return int(m.group(1))
        return json.loads(file_path.read_text(encoding="utf-8")).get("total", 0)
    except Exception:
        return 0


class SpinnerWidget(QWidget):
    def __init__(self, size: int = 20, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._active = False
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def _tick(self):
        self._angle = (self._angle + 24) % 360
        self.update()

    def start(self):
        self._active = True
        self.show()
        self._timer.start(40)

    def stop(self):
        self._active = False
        self._timer.stop()
        self.hide()

    def paintEvent(self, event):
        if not self._active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(3, 3, self.width() - 6, self.height() - 6)
        painter.setPen(QPen(QColor("#334155"), 2.5))
        painter.drawEllipse(rect)
        pen = QPen(QColor("#38bdf8"), 2.5, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, -self._angle * 16, 110 * 16)