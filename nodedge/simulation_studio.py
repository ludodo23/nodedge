"""Simulation Studio polls bounded worker telemetry on the GUI thread."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from html import escape

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from pyqtgraph import PlotWidget, mkPen

from nodedge.core.persistence import load_project, project_to_dict, save_project
from nodedge.core.providers import ExternalConfig
from nodedge.core.runtime import Runtime, RunConfig, TERMINAL, COMMANDS
from nodedge.dats.simulation import export_mdf


class Studio(QDialog):
    def __init__(self, registry, parent=None, root=None):
        super().__init__(parent)
        self.registry = registry
        self.root = root or Path.home() / ".nodedge" / "runs"
        self.runtime = None
        self.project = None
        self.intent = None
        self.export = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.dataset = None
        self.setWindowTitle("Simulation Studio")
        self.resize(930, 560)
        layout = QVBoxLayout(self)
        body = QHBoxLayout()
        layout.addLayout(body)
        self.settings = QWidget()
        form = QFormLayout(self.settings)
        body.addWidget(self.settings)
        self.form = form
        self.provider = None
        self.selector = QComboBox()
        self.selector.setMinimumContentsLength(24)
        if (registry.blocks and registry.solvers) or not registry.providers:
            self.selector.addItem("Nodedge native", "nodedge.native")
        for provider in registry.providers.values():
            self.selector.addItem(provider.title, provider.id)
        form.addRow("Runtime", self.selector)
        self.configuration = QLineEdit()
        self.configuration.setPlaceholderText("Runtime configuration (.json)")
        form.addRow("Configuration", self.configuration)
        self.browse = self.button(form, "Browse configuration…", self.choose_config)
        self.edit_config = self.button(form, "Edit configuration…", self.open_editor)
        self.live = self.button(form, "Interactive session…", self.open_live)
        self.examples = QComboBox()
        self.examples.addItem("Select a scenario…")
        for key in registry.examples:
            self.examples.addItem(
                key.replace("_", " ").replace(".", " · ").title(), key
            )
        self.examples.setMinimumContentsLength(32)
        self.examples.currentIndexChanged.connect(self.example)
        form.addRow("Scenario", self.examples)
        self.open_button = self.button(form, "Open project…", self.open_project)
        self.save_button = self.button(form, "Save project as…", self.save_project)
        self.backend = QComboBox()
        self.backend.addItems(["thread", "process"])
        form.addRow("Execution", self.backend)
        self.solver = QComboBox()
        self.solver.addItems(list(registry.solvers))
        form.addRow("Solver", self.solver)
        self.dt = QDoubleSpinBox()
        self.dt.setDecimals(8)
        self.dt.setRange(1e-8, 86400)
        self.dt.setValue(0.01)
        self.dt.setSingleStep(0.001)
        form.addRow("Step (s)", self.dt)
        self.steps = QSpinBox()
        self.steps.setRange(1, 10_000_000)
        self.steps.setValue(1000)
        form.addRow("Steps", self.steps)
        self.seed = QSpinBox()
        self.seed.setRange(0, 2**31 - 1)
        form.addRow("Seed", self.seed)
        self.realtime = QCheckBox("Real-time pacing")
        self.realtime.setChecked(True)
        form.addRow(self.realtime)
        right = QVBoxLayout()
        body.addLayout(right, 1)
        self.clock = QLabel("0.000000 s")
        self.clock.setStyleSheet("font-size: 24px; font-weight: bold;")
        right.addWidget(self.clock)
        self.latest = QLabel()
        self.latest.setTextFormat(Qt.PlainText)
        right.addWidget(self.latest)
        self.signal = QComboBox()
        right.addWidget(self.signal)
        self.plot = PlotWidget()
        self.plot.setLabel("bottom", "Simulation time", units="s")
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.curve = self.plot.plot(pen=mkPen("#49c6dc", width=2))
        right.addWidget(self.plot)
        self.parameters = QComboBox()
        self.parameters.currentIndexChanged.connect(self.display_value)
        self.value = QLineEdit()
        parameters = QHBoxLayout()
        right.addLayout(parameters)
        parameters.addWidget(self.parameters)
        parameters.addWidget(self.value)
        self.apply = self.button(parameters, "Apply parameter", self.change)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.controls = {}
        for name in ("start", "pause", "resume", "step", "stop", "reset"):
            self.controls[name] = self.button(
                controls, name.title(), lambda a=name: self.dispatch(a)
            )
        self.dats = self.button(controls, "Open in Dats", self.export_data)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.values = {}
        if registry.examples:
            self.examples.setCurrentIndex(1)
        self.selector.currentIndexChanged.connect(self.select_runtime)
        self.select_runtime()
        if not self.provider and (not registry.solvers or not registry.blocks):
            self.status.setText(
                "Enable an autonomous runtime or a dynamics plugin and a solver plugin in View → Plugin Manager. Restart Nodedge."
            )
        self.refresh()

    def select_runtime(self):
        self.provider = self.registry.providers.get(self.selector.currentData())
        native = self.provider is None
        self.backend.clear()
        self.backend.addItems(
            ("thread", "process") if native else self.provider.backends
        )
        for widget in (
            self.examples,
            self.open_button,
            self.save_button,
            self.solver,
            self.dt,
            self.steps,
            self.seed,
            self.realtime,
        ):
            self.form.setRowVisible(widget, native)
        for widget in (self.configuration, self.browse):
            self.form.setRowVisible(widget, not native)
        for widget in (self.value, self.parameters, self.apply):
            widget.setVisible(native)
        self.form.setRowVisible(
            self.edit_config, bool(self.provider and self.provider.editor)
        )
        self.form.setRowVisible(self.live, bool(self.provider and self.provider.live))
        self.configuration.clear()
        self.signal.clear()
        if native and self.project:
            self.signal.addItems(list(self.project.graph.nodes))
        self.status.setText(
            "Open a simulation project or select an example."
            if native
            else "Choose a JSON configuration. This runtime supplies its own timestamps and channels."
        )
        self.refresh()

    def open_live(self):
        if self.provider and self.provider.live:
            config = ExternalConfig.read(self.provider.id, self.configuration.text())
            self.provider.live(self, config.configuration)

    def open_editor(self):
        if self.provider and self.provider.editor:
            path = self.provider.editor(self, self.configuration.text())
            if path:
                self.configuration.setText(path)

    def choose_config(self):
        path = QFileDialog.getOpenFileName(
            self, "Runtime configuration", "", "Configuration (*.json)"
        )[0]
        if path:
            self.configuration.setText(path)

    def button(self, layout, text, action):
        item = QPushButton(text)
        item.setAutoDefault(False)
        item.clicked.connect(lambda: self.attempt(action))
        if isinstance(layout, QFormLayout):
            layout.addRow(item)
        else:
            layout.addWidget(item)
        return item

    def attempt(self, action):
        try:
            action()
        except Exception as exc:
            self.status.setText(str(exc))
        self.refresh()

    def example(self, index):
        if index:
            self.attempt(
                lambda: self.load(self.registry.examples[self.examples.currentData()]())
            )

    def open_project(self):
        path = QFileDialog.getOpenFileName(
            self, "Simulation project", "", "Projects (*.json)"
        )[0]
        if path:
            self.load(load_project(path))
            self.examples.setCurrentIndex(0)

    def save_project(self):
        if self.project:
            path = QFileDialog.getSaveFileName(
                self, "Save simulation project", "", "Projects (*.json)"
            )[0]
            if path:
                save_project(self.project, path)

    def load(self, project):
        values = {}
        units = {}
        for node in project.graph.nodes.values():
            if node.descriptor_id not in self.registry.blocks:
                raise ValueError(f"Missing simulation block {node.descriptor_id}")
            block = self.registry.blocks[node.descriptor_id]
            params = block.descriptor.validate_node(node)
            units[node.id] = project.metadata.get("signal_units", {}).get(
                node.id, block.unit
            )
            if not isinstance(units[node.id], str):
                raise ValueError("Invalid signal unit")
            for spec in block.descriptor.parameters:
                values[node.id, spec.name] = (spec, params[spec.name])
        self.project = project
        self.units = units
        self.values = values
        self.signal.clear()
        self.signal.addItems(list(project.graph.nodes))
        self.parameters.clear()
        for key, (spec, _) in values.items():
            label = ".".join(key)
            self.parameters.addItem(
                label + (f" [{spec.unit}]" if spec.unit else ""), key
            )
        self.status.setText(
            "Select a parameter and apply changes before starting or while paused."
        )

    def display_value(self):
        key = self.parameters.currentData()
        if key:
            self.value.setText(str(self.values[key][1]))

    def change(self):
        key = self.parameters.currentData()
        spec, _ = self.values[key]
        text = self.value.text()
        if spec.kind == "boolean":
            if text.lower() not in ("true", "false"):
                raise ValueError("Enter true or false")
            value = text.lower() == "true"
        else:
            value = {"integer": int, "number": float, "string": str}[spec.kind](text)
        spec.validate(value)
        node = self.project.graph.nodes[key[0]]
        if self.runtime:
            if self.registry.blocks[node.descriptor_id].mode != "algebraic":
                raise ValueError(
                    "Reset to change initial state or discrete coefficients."
                )
            self.runtime.command("change", *key, value)
        self.project.graph.replace_node(
            replace(node, parameters={**node.parameters, spec.name: value})
        )
        self.values[key] = (spec, value)
        self.status.setText(f"Applied {spec.name} = {value}")

    def dispatch(self, action):
        if action == "reset":
            self.runtime.reset()
            self.runtime = None
            self.curve.clear()
            self.latest.clear()
            if self.provider:
                self.signal.clear()
            self.previous = None
            self.clock.setText("0.000000 s")
            self.status.setText("Reset")
        elif not self.runtime:
            if self.provider:
                config = ExternalConfig.read(
                    self.provider.id, self.configuration.text()
                )
            else:
                config = RunConfig(
                    project_to_dict(self.project),
                    self.solver.currentText(),
                    self.dt.value(),
                    self.steps.value(),
                    self.seed.value(),
                    self.realtime.isChecked(),
                )
            runner = Runtime(self.registry, self.root, self.backend.currentText())
            runner.initialize(config)
            self.runtime = runner
            self.intent = action
        else:
            self.runtime.command(action)

    def export_data(self):
        self.status.setText("Creating MF4 dataset…")
        self.export = self.pool.submit(export_mdf, self.runtime.folder)

    def refresh(self):
        if self.export and self.export.done():
            future, self.export = self.export, None
            try:
                self.dataset = str(future.result())
                self.accept()
                return
            except Exception as exc:
                self.status.setText(str(exc))
        runner = self.runtime
        state = runner.poll() if runner else "idle"
        if state == "ready" and self.intent:
            runner.command(self.intent)
            self.intent = None
        busy = bool(self.export or (runner and runner.pending))
        self.settings.setEnabled(not runner)
        capabilities = (
            self.provider.capabilities if self.provider else Runtime.capabilities
        )
        if runner and self.provider and runner.units and not self.signal.count():
            self.signal.addItems(list(runner.units))
        for action, item in self.controls.items():
            available = action in COMMANDS.get(state, set())
            if not runner:
                available = bool(
                    (
                        self.configuration.text().strip()
                        if self.provider
                        else self.project and self.solver.count()
                    )
                    and action in ("start", "step")
                )
            elif action == "reset":
                available = state in TERMINAL
            elif action == "stop":
                available = state in ("initializing", "ready", "paused", "running")
            item.setVisible(action in capabilities)
            item.setEnabled(
                action in capabilities and available and (not busy or action == "stop")
            )
        editable = bool(self.values and state in ("idle", "paused") and not busy)
        for control in (self.parameters, self.value, self.apply):
            control.setEnabled(editable)
        self.dats.setEnabled(
            bool(
                runner
                and runner.history
                and not busy
                and state in ("completed", "stopped")
            )
        )
        if runner:
            if getattr(self, "previous", None) != (runner, state):
                self.status.setText(f"{state} · {runner.error or runner.folder}")
                self.previous = (runner, state)
            if runner.history:
                key = self.signal.currentText()
                stamp = f"{runner.history[-1][0]:.8f}".rstrip("0").rstrip(".")
                self.clock.setText(f"{stamp} s")
                self.latest.setText(
                    f"{key}   {runner.history[-1][1][key]:.8g} {runner.units[key]}"
                )
                self.plot.setLabel(
                    "left", "Value", units=escape(runner.units[key]) or None
                )
                self.curve.setData(
                    [t for t, _ in runner.history], [v[key] for _, v in runner.history]
                )

    def done(self, result):
        if self.export:
            return
        if self.runtime:
            try:
                self.runtime.close()
            except TimeoutError as exc:
                self.status.setText(str(exc))
                return
        self.timer.stop()
        self.pool.shutdown(wait=False)
        super().done(result)
