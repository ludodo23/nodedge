"""Semantic icons rendered using the current Qt palette."""
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication


class _PaletteIconEngine(QIconEngine):
    def __init__(self, source):
        super().__init__()
        self.source = source

    def clone(self):
        return _PaletteIconEngine(self.source)

    def paint(self, painter, rect, mode, state):
        palette = QApplication.palette()
        group = QPalette.ColorGroup.Disabled if mode == QIcon.Mode.Disabled else QPalette.ColorGroup.Active
        color = palette.color(group, QPalette.ColorRole.ButtonText).name()
        renderer = QSvgRenderer(QByteArray(self.source.replace("currentColor", color).encode("utf-8")))
        renderer.render(painter, QRectF(rect))

    def pixmap(self, size, mode, state):
        from PySide6.QtCore import Qt
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        try:
            self.paint(painter, pixmap.rect(), mode, state)
        finally:
            painter.end()
        return pixmap


class IconRegistry:
    """Resolve semantic identifiers independently of the icon provider."""

    _catalogue = {
        "simulation.start": "play",
        "simulation.stop": "square",
        "simulation.pause": "pause",
        "simulation.realtime": "alarm-check",
    }

    @classmethod
    def icon(cls, identifier: str) -> QIcon:
        name = cls._catalogue[identifier]
        source = (Path(__file__).parent / "icons" / f"{name}.svg").read_text(encoding="utf-8")
        return QIcon(_PaletteIconEngine(source))
