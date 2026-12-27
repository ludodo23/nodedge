"""One outstanding NODEDGE-SMP/1 request at a time, driven by Qt signals."""

from collections import deque
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QPlainTextEdit,
)
from pyqtgraph import PlotWidget
from nodedge_smp import interval, MAX_NS


class LiveProject:
    """Host-managed scheduling keeps SMP event identifiers available for edits."""

    def __init__(self, config, command, modules):
        from nodedge_smp import documents

        self.xml = documents(config)
        self.xml.pop("events.smpsed", None)
        self.units = config["fields"].copy()
        self.modules = modules
        self.command = command
        self.schedule = config["schedule"]


class Session(QDialog):
    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SMP • Interactive simulation")
        self.resize(820, 640)
        self.engine = engine
        self.work = TemporaryDirectory(prefix="smp-")
        (Path(self.work.name) / "schedule.json").write_text(
            json.dumps(engine.schedule), encoding="utf8"
        )
        for name, text in engine.xml.items():
            (Path(self.work.name) / name).write_text(text, encoding="utf8")
        self.process = QProcess(self)
        self.process.setWorkingDirectory(self.work.name)
        self.process.readyReadStandardOutput.connect(self.receive)
        self.process.readyReadStandardError.connect(self.diagnostics)
        self.process.finished.connect(self.ended)
        self.process.errorOccurred.connect(self.failure)
        self.finished.connect(self.cleanup)
        self.history = deque(maxlen=4096)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.advance)
        self.stop_timeout = QTimer(self)
        self.stop_timeout.setSingleShot(True)
        self.stop_timeout.timeout.connect(self.process.kill)
        box = QVBoxLayout(self)
        self.status = QLabel()
        box.addWidget(self.status)

        def row(*items):
            bar = QHBoxLayout()
            box.addLayout(bar)
            for item in items:
                bar.addWidget(item)

        def button(label, fn):
            b = QPushButton(label)
            b.setAutoDefault(False)
            b.clicked.connect(lambda: fn())
            return b

        self.play = button("Play / Resume", self.run)
        self.pause = button("Pause", self.hold)
        self.step = button("Step instant", lambda: self.send("step"))
        self.stop = button("Stop", self.shutdown)
        self.reset = button("Reset", self.start)
        row(self.play, self.pause, self.step, self.stop, self.reset)
        self.duration = QLineEdit("1 ms")
        self.until = button("Advance by", self.advance_by)
        self.signal = QComboBox()
        self.signal.addItems(list(engine.units))
        self.signal.currentIndexChanged.connect(self.plot)
        row(self.until, self.duration, QLabel("Signal"), self.signal)
        self.graph = PlotWidget()
        self.graph.setLabel("bottom", "Simulation time", units="s")
        self.curve = self.graph.plot(pen="c", symbol="o", symbolSize=4)
        box.addWidget(self.graph, 2)
        self.inspector = QPlainTextEdit()
        self.inspector.setReadOnly(True)
        box.addWidget(self.inspector, 1)
        self.jobs = QComboBox()
        self.period = QLineEdit("100 Hz")
        self.change = button("Set cycle", self.set_period)
        row(self.jobs, self.period, self.change)
        self.fields = QComboBox()
        self.value = QLineEdit("1")
        self.write = button("Write input", self.set_value)
        row(self.fields, self.value, self.write)
        self.start()

    def start(self):
        if self.process.state() != QProcess.NotRunning:
            return
        self.history.clear()
        self.curve.clear()
        self.inspector.clear()
        self.fields.clear()
        self.jobs.clear()
        self.state = {}
        self.pending = True
        self.running = self.stopping = False
        self.target = None
        self.error = ""
        self.status.setText("Connecting…")
        self.process.start(
            self.engine.command,
            [*self.engine.modules, *self.engine.xml],
        )
        self.controls()

    def controls(self):
        alive = self.process.state() != QProcess.NotRunning
        idle = (
            alive
            and not self.stopping
            and not self.pending
            and not self.running
            and bool(self.state)
        )
        for b in (self.play, self.step, self.until):
            b.setEnabled(idle and self.state["next_ns"] != MAX_NS)
        self.pause.setEnabled(self.running)
        self.stop.setEnabled(alive and not self.stopping)
        self.reset.setEnabled(not alive)
        self.write.setEnabled(idle and self.fields.count() > 0)
        self.change.setEnabled(idle and self.jobs.count() > 0)

    def send(self, op, **args):
        if self.pending or self.stopping or not self.state:
            return
        payload = json.dumps(dict(op=op, **args), allow_nan=False)
        self.pending = True
        self.controls()
        self.process.write((payload + "\n").encode())

    def set_value(self):
        try:
            self.send(
                "write", path=self.fields.currentText(), value=float(self.value.text())
            )
        except ValueError:
            self.status.setText("Enter a finite numeric value.")

    def set_period(self):
        try:
            self.send(
                "period",
                id=self.jobs.currentData(),
                period_ns=interval(self.period.text()),
            )
        except ValueError as exc:
            self.status.setText(str(exc))

    def advance_by(self):
        try:
            self.run(self.state["time_ns"] + interval(self.duration.text()))
        except ValueError as exc:
            self.status.setText(str(exc))

    def run(self, target=None):
        self.target = target
        self.running = True
        self.advance()

    def advance(self):
        if not self.running:
            return
        if self.state["next_ns"] == MAX_NS or (
            self.target is not None and self.state["next_ns"] > self.target
        ):
            self.hold()
        else:
            self.send("step")

    def hold(self):
        self.timer.stop()
        self.running = False
        self.controls()
        if self.state:
            self.status.setText(f"Paused • {self.state['time_ns']} ns")

    def receive(self):
        while self.process.canReadLine():
            line = bytes(self.process.readLine())
            if not line.startswith(b"NODEDGE-SMP/1 ") or self.stopping:
                continue
            self.pending = False
            try:
                reply = json.loads(line.split(b" ", 1)[1])
                if "error" in reply:
                    self.hold()
                    self.status.setText(reply["error"])
                    continue
                self.update_state(reply)
            except (KeyError, ValueError, TypeError) as exc:
                self.error = f"Invalid or missing SMP telemetry: {exc}"
                self.process.kill()
                return

    def update_state(self, state):
        stamp = state["time_ns"]
        values = {
            name: float(state["fields"][name]["value"]) for name in self.engine.units
        }
        if self.history and self.history[-1][0] == stamp:
            self.history.pop()
        self.history.append((stamp, values))
        self.state = state
        self.plot()
        self.inspector.setPlainText(
            "   ".join(state["components"])
            + "\n"
            + "\n".join(f"{k}    {v['value']}" for k, v in state["fields"].items())
        )
        self.fields.clear()
        self.jobs.clear()
        for name, f in state["fields"].items():
            if f["writable"]:
                self.fields.addItem(name)
        for job in state["jobs"]:
            self.jobs.addItem(
                f"#{job['id']}  {job['path']} • {job['period_ns']} ns", job["id"]
            )
        if state["held"] or state["next_ns"] == MAX_NS or not self.running:
            self.hold()
        else:
            self.status.setText(f"Playing • {stamp} ns")
            self.timer.start(40)
        self.controls()

    def plot(self):
        name = self.signal.currentText()
        self.graph.setLabel("left", name, units=self.engine.units[name])
        self.curve.setData(
            [t / 1e9 for t, _ in self.history], [v[name] for _, v in self.history]
        )

    def diagnostics(self):
        self.error = bytes(self.process.readAllStandardError())[-512:].decode(
            errors="replace"
        )

    def failure(self, error):
        if error == QProcess.FailedToStart:
            self.status.setText(self.process.errorString())
            self.controls()

    def ended(self, *args):
        self.stop_timeout.stop()
        self.timer.stop()
        self.running = False
        self.status.setText(
            "Stopped"
            if self.stopping
            else self.error or "Session ended. Check the SMP host."
        )
        self.controls()

    def shutdown(self):
        self.hold()
        self.stopping = True
        self.controls()
        if self.process.state() != QProcess.NotRunning:
            self.process.write(b'{"op":"stop"}\n')
            self.process.closeWriteChannel()
            self.stop_timeout.start(1500)

    def cleanup(self, *args):
        self.shutdown()
        if not self.process.waitForFinished(500):
            self.process.kill()
            self.process.waitForFinished(500)
        self.work.cleanup()
