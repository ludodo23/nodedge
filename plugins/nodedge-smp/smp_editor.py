"""Optional Qt front end for nodedge_smp."""

import json
from pathlib import Path
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from smp_canvas import Canvas
from nodedge_smp import catalogue, documents, interval
from nodedge.core.providers import ExternalConfig


class Editor(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SMP • Assembly and schedule")
        self.resize(800, 580)
        self.saved = None
        self.xml = ""
        layout = QVBoxLayout(self)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        for label, action in (
            ("Import catalogue…", self.import_file),
            ("Open project…", self.open_file),
            ("Validate", self.validate),
            ("Export SMP…", self.export),
            ("Save project…", self.save),
        ):
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _, fn=action: self.attempt(fn))
            buttons.addWidget(button)
        layout.addWidget(QLabel("Trusted module names (comma separated)"))
        self.modules = QLineEdit()
        layout.addWidget(self.modules)
        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setPlaceholderText("Import a 2025 .smpcat or open an SMP project.")
        layout.addWidget(self.summary, 1)
        tabs = QTabWidget()
        layout.addWidget(tabs, 2)
        self.tables = {}
        for key, headers in {
            "instances": ["Instance", "Model or service", "factory / existing"],
            "links": ["Output or source (A.Out)", "Input or sink (B.In)"],
            "schedule": [
                "Entry (A.Tick)",
                "Start (ns)",
                "Cycle (Hz, ms, ns)",
                "Repeats",
            ],
            "fields": ["Recorded path (/A/Out)", "Unit"],
        }.items():
            page = QWidget()
            box = QVBoxLayout(page)
            table = self.tables[key] = QTableWidget(0, len(headers))
            table.setHorizontalHeaderLabels(headers)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            box.addWidget(table)
            bar = QHBoxLayout()
            for title, fn in [
                ("Add row", lambda _, t=table: t.insertRow(t.rowCount())),
                ("Remove current row", lambda _, t=table: t.removeRow(t.currentRow())),
            ]:
                button = QPushButton(title)
                button.setAutoDefault(False)
                button.clicked.connect(fn)
                bar.addWidget(button)
            box.addLayout(bar)
            tabs.addTab(page, key.title())

        self.types = {}
        graph = QWidget()
        panel = QVBoxLayout(graph)
        self.hint = QLabel(
            "Drag a type onto the canvas. Click an output, then an input."
        )
        panel.addWidget(self.hint)
        row = QHBoxLayout()
        self.palette = QListWidget()
        self.palette.setDragEnabled(True)
        self.palette.setMaximumWidth(170)
        self.canvas = Canvas(self)
        row.addWidget(self.palette)
        row.addWidget(self.canvas)
        panel.addLayout(row)
        tabs.addTab(graph, "Assembly")
        tabs.currentChanged.connect(lambda _: self.canvas.render_graph())

    def attempt(self, action):
        try:
            action()
        except Exception as exc:
            QMessageBox.warning(self, "SMP project", str(exc))

    def import_file(self):
        path = QFileDialog.getOpenFileName(
            self, "Import catalogue", "", "SMP (*.smpcat)"
        )[0]
        if path:
            self.describe(Path(path).read_text(encoding="utf8"))

    def describe(self, xml):
        types, warnings = catalogue(xml)
        lines = []
        for component in types.values():
            lines.append(f"{component.kind} {component.name}  {component.uuid}")
            for name, m in component.members.items():
                direction = ("in " if m.input else "") + ("out " if m.output else "")
                lines.append(f"    {direction}{m.kind} {name}  {m.type_ref} {m.unit}")
        self.summary.setPlainText("\n".join(warnings + lines))
        self.xml = xml
        self.types = types
        self.palette.clear()
        self.palette.addItems(list(types))
        self.canvas.render_graph()

    def open_file(self):
        path = QFileDialog.getOpenFileName(self, "Open project", "", "JSON (*.json)")[0]
        if path:
            self.load(Path(path))

    def load(self, path):
        data = ExternalConfig.read("smp.project", path).configuration
        documents(data)
        self.describe(data["catalogue"])
        self.modules.setText(", ".join(data["modules"]))
        for key, table in self.tables.items():
            rows = data[key].items() if key == "fields" else data[key]
            table.setRowCount(0)
            for i, row in enumerate(rows):
                table.insertRow(i)
                for j, value in enumerate(row):
                    table.setItem(i, j, QTableWidgetItem(str(value)))

        self.canvas.positions.clear()
        self.canvas.render_graph()

    def project(self):
        data = dict(
            catalogue=self.xml,
            modules=[m.strip() for m in self.modules.text().split(",")],
        )
        for key, table in self.tables.items():
            rows = []
            for i in range(table.rowCount()):
                row = [
                    table.item(i, j).text().strip() if table.item(i, j) else ""
                    for j in range(table.columnCount())
                ]
                if key == "schedule":
                    row[1:] = [
                        int(row[1]),
                        interval(row[2]) if row[2] != "0" else 0,
                        int(row[3]),
                    ]
                rows.append(row)
            data[key] = rows
        fields = dict(data["fields"])
        if len(fields) != len(data["fields"]):
            raise ValueError("Duplicate telemetry path")
        data["fields"] = fields
        documents(data)
        return data

    def validate(self):
        self.project()
        QMessageBox.information(
            self,
            "SMP project",
            "Document profile validated. Factory availability is checked by the kernel.",
        )

    def save(self):
        data = self.project()
        path = QFileDialog.getSaveFileName(
            self, "Save project", "scenario.json", "JSON (*.json)"
        )[0]
        if path:
            Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
            self.saved = path
            self.accept()

    def export(self):
        files = documents(self.project())
        if not files:
            raise ValueError(
                "No factory instances, links or scheduled events to export"
            )
        path = QFileDialog.getExistingDirectory(self, "Choose an empty export folder")
        if path:
            folder = Path(path)
            if any(folder.iterdir()):
                raise ValueError("Choose an empty directory")
            for name, text in files.items():
                (folder / name).write_text(text, encoding="utf8")


def main():
    app = QApplication([])
    dialog = Editor()
    dialog.show()
    return app.exec()
