"""Graphical view over the same instance and link rows as the SMP editor."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPen, QPainterPath
from PySide6.QtWidgets import (
    QGraphicsScene,
    QGraphicsView,
    QInputDialog,
    QTableWidgetItem,
)
from nodedge_smp import identifier


class Canvas(QGraphicsView):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setScene(QGraphicsScene(self))
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.source = None
        self.positions = {}
        self.setBackgroundBrush(QColor("#182231"))

    def dragEnterEvent(self, event):
        if event.source() is self.editor.palette:
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if event.source() is not self.editor.palette:
            return
        model = event.source().currentItem().text()
        name, ok = QInputDialog.getText(
            self, "Instance", f"Instance of {model}", text=model
        )
        if ok:
            point = self.mapToScene(event.position().toPoint())
            self.editor.attempt(
                lambda: self.add_instance(name, model, point.x(), point.y())
            )
            event.acceptProposedAction()

    def append(self, key, values):
        table = self.editor.tables[key]
        i = table.rowCount()
        table.insertRow(i)
        for j, value in enumerate(values):
            table.setItem(i, j, QTableWidgetItem(value))
        self.render_graph()

    def add_instance(self, name, model, x, y):
        identifier(name)
        if any(name == r[0] for r in self.rows("instances")):
            raise ValueError(f"Duplicate instance {name}")
        self.positions[name] = (max(0, x), max(0, y))
        kind = self.editor.types[model].kind
        self.append(
            "instances", [name, model, "existing" if kind == "Service" else "factory"]
        )

    def rows(self, key):
        table = self.editor.tables[key]
        for i in range(table.rowCount()):
            yield [
                table.item(i, j).text() if table.item(i, j) else ""
                for j in range(table.columnCount())
            ]

    def render_graph(self):
        scene = self.scene()
        scene.clear()
        self.source = None
        self.ports = {}
        pen = QPen(QColor("#52cfca"), 2)

        def label(x, y, text, color):
            item = scene.addSimpleText(text)
            item.setPos(x, y)
            item.setBrush(QColor(color))
            return item

        bottom = 10
        for name, model, _ in self.rows("instances"):
            component = self.editor.types.get(model)
            if not component:
                continue
            ports = []
            for key, m in component.members.items():
                if m.input or m.kind == "EventSink":
                    ports.append((key, m, False))
                if m.output or m.kind == "EventSource":
                    ports.append((key, m, True))
            x, y = self.positions.get(name, (12, bottom))
            height = 55 + 24 * len(ports)
            bottom = max(bottom, y + height + 15)
            scene.addRect(x, y, 230, height, pen, QColor("#233448"))
            label(x + 10, y + 8, f"{name}   ·   {model}", "#ffffff")
            for i, (key, m, out) in enumerate(ports):
                path = name + "." + key
                px, py = x + (230 if out else 0), y + 46 + 24 * i
                port = scene.addEllipse(px - 6, py - 6, 12, 12, pen, QColor("#52cfca"))
                port.setZValue(2)
                text = label(
                    x + 14, py - 10, ("OUT  " if out else "IN  ") + key, "#96e8e4"
                )
                for item in (port, text):
                    item.setData(0, (path, out))
                    item.setCursor(Qt.PointingHandCursor)
                self.ports[path, out] = (px, py, m)
        for a, b in self.rows("links"):
            if (a, True) in self.ports and (b, False) in self.ports:
                x, y, _ = self.ports[a, True]
                u, v, _ = self.ports[b, False]
                curve = QPainterPath()
                curve.moveTo(x, y)
                curve.cubicTo(x + 65, y, u - 65, v, u, v)
                scene.addPath(curve, pen)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-10, -10, 20, 20))

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item and item.data(0):
            path, out = item.data(0)
            if out:
                self.source = path
                self.editor.hint.setText(f"{path} → select an input")
            elif self.source:
                self.editor.attempt(lambda: self.connect_ports(self.source, path))
            return
        super().mousePressEvent(event)

    def connect_ports(self, source, target):
        from nodedge_smp import check_link

        check_link(self.ports[source, True][2], self.ports[target, False][2])
        if any(b == target for _, b in self.rows("links")):
            raise ValueError("This input is already connected")
        self.append("links", [source, target])
        self.editor.hint.setText(f"Connected {source} → {target}")
