"""Design and run ordered panels attached to a versioned project."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from pyqtgraph import PlotWidget, mkPen

from .core.execution import CancellationToken
from .core.panels import Panel, PanelModel, Widget
from .core.persistence import load_project


class Trace(PlotWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setMinimumHeight(155)
        self.setLabel("bottom", "Completed runs")
        self.samples = deque(maxlen=256)
        self.count = 0
        self.showGrid(x=True, y=True, alpha=0.15)
        self.curve = self.plot(
            pen=mkPen("#47bdde", width=2),
            symbol="o",
            symbolSize=5,
            symbolBrush="#47bdde",
        )

    def setValue(self, value):
        self.samples.append(value)
        self.count += 1
        self.curve.setData(
            list(range(self.count - len(self.samples) + 1, self.count + 1)),
            list(self.samples),
        )


class Readout(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setTextFormat(Qt.PlainText)

    def setValue(self, value):
        self.setText(str(value))


def button(layout, title, callback):
    item = QPushButton(title)
    item.setAutoDefault(False)
    item.clicked.connect(lambda: callback())
    layout.addWidget(item)
    return item


class Designer(QDialog):
    def __init__(self, registry, parent=None):
        super().__init__(parent)
        self.registry = registry
        self.setWindowTitle("Panel Designer")
        self.resize(740, 540)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.future = None
        self.stopping = False
        self.closing = False
        self.stack = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.addWidget(self.stack)
        self.status = Readout(self)
        self.status.setWordWrap(True)
        self.status.setText(
            "Open a versioned project to bind its parameters and outputs."
        )
        layout.addWidget(self.status)
        design = QWidget()
        self.stack.addWidget(design)
        column = QVBoxLayout(design)
        bar = QHBoxLayout()
        column.addLayout(bar)
        button(bar, "Open project…", self.choose)
        self.save = button(bar, "Save project as…", self.save_as)
        self.start = button(bar, "Run panel", lambda: self.attempt(self.run))
        self.rows = QListWidget()
        self.rows.setSpacing(4)
        self.rows.currentRowChanged.connect(self.select)
        column.addWidget(self.rows)
        self.config = QWidget()
        column.addWidget(self.config)
        fields = QFormLayout(self.config)
        self.label = QLineEdit()
        self.kind = QComboBox()
        for title, key in [
            ("Value", "panel.value"),
            ("Numeric history", "panel.plot"),
            ("Parameter control (write)", "panel.control"),
        ]:
            self.kind.addItem(title, key)
        for key in registry.widgets:
            self.kind.addItem(key, key)
        self.path = QComboBox()
        fields.addRow("Label", self.label)
        fields.addRow("Widget", self.kind)
        fields.addRow("Binding", self.path)
        actions = QHBoxLayout()
        fields.addRow(actions)
        for title, step in [
            ("Add", "add"),
            ("Apply", "edit"),
            ("Move up", -1),
            ("Move down", 1),
            ("Remove", "remove"),
        ]:
            button(actions, title, lambda s=step: self.attempt(lambda: self.edit(s)))
        for item in (self.config, self.save, self.start):
            item.setEnabled(False)
        runtime = QWidget()
        self.stack.addWidget(runtime)
        column = QVBoxLayout(runtime)
        bar = QHBoxLayout()
        column.addLayout(bar)
        button(bar, "Back to design", self.stop)
        self.live = QCheckBox("Repeat workflow")
        bar.addWidget(self.live)
        button(bar, "Run once", self.request)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        column.addWidget(self.area)

    def attempt(self, action):
        try:
            action()
        except Exception as exc:
            self.status.setText(str(exc))

    def choose(self):
        path = QFileDialog.getOpenFileName(
            self, "Open project", "", "Projects (*.json)"
        )[0]
        if path:
            self.attempt(lambda: self.load(path))

    def load(self, path):
        model = PanelModel(load_project(path), self.registry)
        self.model = model
        self.path.clear()
        for key, b in model.bindings.items():
            node = model.project.graph.nodes[b.node_id]
            target = "parameter" if b.parameter else "output"
            self.path.addItem(
                f"{node.title} [{node.id[:8]}] · {target} · {b.name} ({b.unit or b.kind})",
                key,
            )
        self.save.setEnabled(True)
        self.config.setEnabled(bool(model.bindings))
        self.refresh(0)
        self.status.setText(str(path))

    def save_as(self):
        path = QFileDialog.getSaveFileName(
            self, "Save panel and model", "", "Projects (*.json)"
        )[0]
        if path:

            def write():
                self.model.save(path)
                self.status.setText(f"Saved {path}")

            self.attempt(write)

    def refresh(self, index):
        self.rows.clear()
        for position, row in enumerate(self.model.panel.rows):
            kind = self.kind.itemText(self.kind.findData(row.kind))
            binding = self.path.itemText(self.path.findData(row.path))
            self.rows.addItem(f"{row.label}   ·   {kind}   ·   {binding}")
            self.rows.item(position).setToolTip(row.path)
        self.rows.setCurrentRow(min(index, self.rows.count() - 1))
        self.start.setEnabled(bool(self.rows.count()))

    def select(self, index):
        if index >= 0:
            row = self.model.panel.rows[index]
            self.label.setText(row.label)
            self.kind.setCurrentIndex(self.kind.findData(row.kind))
            self.path.setCurrentIndex(self.path.findData(row.path))

    def edit(self, step):
        rows = list(self.model.panel.rows)
        index = self.rows.currentRow()
        if step != "add" and index < 0:
            raise ValueError("Select a row")
        if step in ("add", "edit"):
            kind = self.kind.currentData()
            row = Widget.create(
                kind,
                self.label.text(),
                self.path.currentData(),
                kind == "panel.control",
            )
            if step == "add":
                index = len(rows)
                rows.append(row)
            else:
                rows[index] = replace(row, id=rows[index].id)
        elif step == "remove":
            rows.pop(index)
        elif 0 <= index + step < len(rows):
            rows.insert(index + step, rows.pop(index))
            index += step
        self.model.configure(Panel(tuple(rows)))
        self.refresh(index)
        self.status.setText("Design changed. Save the project to keep it.")

    def control(self, row, b, parent):
        if b.kind == "boolean":
            item = QCheckBox(parent)
            item.setChecked(self.model.value(row.path, {}))
            item.clicked.connect(lambda: self.change(row, item, item.isChecked()))
        else:
            item = QLineEdit(str(self.model.value(row.path, {})), parent)
            item.setToolTip(
                f"{b.kind} · minimum {b.parameter.minimum} · maximum {b.parameter.maximum}"
            )
            item.editingFinished.connect(lambda: self.change(row, item, item.text()))
        return item

    def change(self, row, item, value):
        if self.stopping:
            return
        b = self.model.bindings[row.path]
        try:
            parsed = {"number": float, "integer": int, "string": str, "boolean": bool}[
                b.kind
            ](value)
            if parsed != self.model.value(row.path, {}):
                self.model.command(row.id, parsed)
                self.request()
        except (ValueError, OverflowError) as exc:
            item.setText(str(self.model.value(row.path, {})))
            self.status.setText(str(exc))

    def run(self):
        container = QWidget()
        form = QFormLayout(container)
        self.views = {}
        for row in self.model.panel.rows:
            b = self.model.bindings[row.path]
            if row.writable:
                item = self.control(row, b, container)
            else:
                factory = {"panel.plot": Trace, "panel.value": Readout}.get(row.kind)
                if factory is None:
                    factory = self.model.widgets[row.kind][1]
                item = factory(container)
                if not isinstance(item, QWidget) or not callable(
                    getattr(item, "setValue", None)
                ):
                    raise ValueError(f"Invalid widget factory for {row.kind}")
                self.views[row.id] = item
            label = Readout(container)
            label.setValue(row.label + (f" [{b.unit}]" if b.unit else ""))
            form.addRow(label, item)
        self.area.setWidget(container)
        self.stack.setCurrentIndex(1)
        self.live.setChecked(False)
        self.stopping = False
        self.request()
        self.timer.start()

    def request(self):
        self.pending = True
        self.status.setText("Workflow queued")

    def tick(self):
        if self.future is not None:
            if not self.future.done():
                return
            future, self.future = self.future, None
            if self.stopping:
                self.stop()
                return
            try:
                result = future.result()
                if result.status != "completed":
                    raise ValueError(str(result.errors or result.status))
                if not self.pending:
                    for w in self.model.panel.rows:
                        if not w.writable:
                            self.views[w.id].setValue(
                                self.model.value(w.path, result.outputs)
                            )
                    self.status.setText("Completed")
            except Exception as exc:
                self.live.setChecked(False)
                self.status.setText(f"Run failed · {exc}")
                return
        if self.pending or self.live.isChecked():
            self.pending = False
            self.token = CancellationToken()
            self.future = self.pool.submit(self.model.run, self.token)

    def stop(self):
        self.stopping = True
        if self.future is not None:
            self.token.cancel()
            self.status.setText("Waiting for workflow to stop…")
            return
        self.timer.stop()
        self.stack.setCurrentIndex(0)
        self.area.takeWidget().deleteLater()
        self.views.clear()
        self.status.setText("Design mode")
        if self.closing:
            self.reject()

    def done(self, result):
        if self.future is not None:
            self.closing = True
            self.stop()
            return
        self.timer.stop()
        self.pool.shutdown(wait=False)
        super().done(result)
