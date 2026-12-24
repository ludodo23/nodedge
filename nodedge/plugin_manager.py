"""Desktop plugin catalogue. Discovery reads metadata without importing plugins."""

import hashlib
from pathlib import Path

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from .plugin_tools import (
    create,
    github_source,
    installed,
    lock_path,
    package_commands,
    read_lock,
    write_lock,
)


class PluginManager(QDialog):
    def __init__(self, errors=None, parent=None):
        super().__init__(parent)
        self.resize(760, 500)
        self.setWindowTitle("Plugin Manager")
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Select trusted plugins for the next launch. Uncheck to disable.")
        )
        self.list = QListWidget()
        layout.addWidget(self.list)
        self.buttons = []
        bar = QHBoxLayout()
        layout.addLayout(bar)
        for label, action in [
            ("Create plugin…", self.scaffold),
            ("Install Basic", lambda: self.bundled("basic")),
            ("Install Numerics", lambda: self.bundled("numerics")),
            ("Install Dynamics", lambda: self.bundled("dynamics")),
            ("Install Solvers", lambda: self.bundled("solvers")),
        ]:
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            bar.addWidget(button)
            self.buttons.append(button)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        for label, action in [
            ("Add Python file…", self.add_file),
            ("Install folder…", self.folder),
            ("Install wheel…", self.wheel),
            ("Install GitHub…", self.github),
            ("Save selection", self.save),
        ]:
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            bar.addWidget(button)
            self.buttons.append(button)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        layout.addWidget(self.log)
        self.log.appendPlainText(f"Local selection · {lock_path()}")
        for key, message in (errors or {}).items():
            self.log.appendPlainText(f"{key} · {message}")
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.output)
        self.process.finished.connect(self.command_finished)
        self.process.errorOccurred.connect(self.process_error)
        try:
            self.data = read_lock()
        except (ValueError, OSError) as exc:
            self.log.appendPlainText(str(exc))
            self.data = {"installed": {}, "files": {}}
        self.populate()

    def add(self, label, group, key, pin, checked):
        item = QListWidgetItem(label, self.list)
        item.setData(Qt.UserRole, (group, key, pin))
        item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        if not pin:
            item.setFlags(Qt.NoItemFlags)

    def populate(self):
        self.list.clear()
        for name, pin in sorted(installed().items()):
            info = f"{pin[0]} {pin[1]} · {pin[2]}" if pin else "Ambiguous entry point"
            self.add(
                f"{name}   ·   {info}",
                "installed",
                name,
                pin,
                bool(pin and self.data["installed"].get(name) == pin),
            )
        for path, digest in self.data["files"].items():
            self.file_row(path, digest)

    def file_row(self, path, digest=None):
        try:
            actual = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        except OSError as exc:
            self.log.appendPlainText(str(exc))
            return
        if digest and digest != actual:
            self.log.appendPlainText(f"Changed file · review before enabling {path}")
        self.add(path, "files", path, actual, actual == digest)
        return True

    def scaffold(self):
        name, ok = QInputDialog.getText(
            self, "Create plugin", "Lowercase name (example: mechanics)"
        )
        if not ok:
            return
        parent = QFileDialog.getExistingDirectory(self, "Choose parent directory")
        if not parent:
            return
        try:
            path = create(name, Path(parent))
        except (ValueError, OSError) as exc:
            self.log.appendPlainText(str(exc))
            return
        if not self.file_row(str(path)):
            return
        self.list.item(self.list.count() - 1).setCheckState(Qt.Checked)
        self.log.appendPlainText(
            f"Created {path}. Save selection and restart, then connect Source to Gain."
        )

    def bundled(self, name):
        tag = "v0.9.0" if name in ("solvers", "dynamics") else "v0.7.0"
        self.install(
            github_source(f"ludodo23/nodedge@{tag}")
            + f"#subdirectory=plugins/nodedge-{name}"
        )

    def add_file(self):
        path = QFileDialog.getOpenFileName(
            self, "Select trusted source", "", "Python (*.py)"
        )[0]
        if path:
            key = str(Path(path).resolve())
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole)[1] == key:
                    self.list.takeItem(i)
                    break
            self.file_row(key)
            self.log.appendPlainText("Check the file and save to enable it on restart.")

    def selection(self):
        data: dict[str, dict] = {"installed": {}, "files": {}}
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.checkState() == Qt.Checked:
                group, key, pin = item.data(Qt.UserRole)
                data[group][key] = pin
        return data

    def confirm(self, text):
        prompt = QMessageBox(self)
        prompt.setWindowTitle("Trust plugin code?")
        prompt.setTextFormat(Qt.PlainText)
        prompt.setText(text)
        prompt.setInformativeText(
            "Code runs with your permissions. Continue only if you trust its source."
        )
        prompt.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        prompt.setDefaultButton(QMessageBox.No)
        return prompt.exec() == QMessageBox.Yes

    def save(self):
        selected = self.selection()
        added = [
            k
            for group, pins in selected.items()
            for k, v in pins.items()
            if self.data[group].get(k) != v
        ]
        if added and not self.confirm("Enable on every launch?\n" + "\n".join(added)):
            return
        try:
            write_lock(selected)
        except OSError as exc:
            self.log.appendPlainText(str(exc))
            return
        self.data = selected
        self.log.appendPlainText("Saved. Restart Nodedge to apply your selection.")

    def folder(self):
        self.install(QFileDialog.getExistingDirectory(self, "Plugin project folder"))

    def wheel(self):
        self.install(
            QFileDialog.getOpenFileName(self, "Plugin wheel", "", "Wheels (*.whl)")[0]
        )

    def github(self):
        spec, ok = QInputDialog.getText(
            self, "GitHub source", "owner/repository@tag or commit"
        )
        if ok:
            try:
                self.install(github_source(spec))
            except ValueError as exc:
                self.log.appendPlainText(str(exc))

    def install(self, source):
        if not source:
            return
        try:
            self.commands = package_commands(source)
        except ValueError as exc:
            self.log.appendPlainText(str(exc))
            return
        if self.selection() != self.data:
            self.log.appendPlainText(
                "Save or discard selection changes before installing."
            )
            return
        if not self.confirm(
            f"Install {source} into the current environment?\nInstallation may execute build code and replace installed files. Dependencies will only be checked."
        ):
            return
        self.list.setEnabled(False)
        for button in self.buttons:
            button.setEnabled(False)
        self.next_command()

    def next_command(self):
        cmd = self.commands.pop(0)
        self.log.appendPlainText(" ".join(cmd))
        self.process.start(cmd[0], cmd[1:])

    def output(self):
        self.log.appendPlainText(
            self.process.readAllStandardOutput().data().decode(errors="replace")
        )

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.finish(self.process.errorString())

    def command_finished(self, code, status):
        if code or status != QProcess.NormalExit:
            self.finish(
                "Installation or dependency check failed. Review the log before enabling."
            )
        elif self.commands:
            self.next_command()
        else:
            self.finish(
                "Installation and dependency check completed. Select the plugin and save."
            )

    def finish(self, message):
        self.log.appendPlainText(message)
        self.list.setEnabled(True)
        for button in self.buttons:
            button.setEnabled(True)
        self.populate()

    def done(self, result):
        if self.process.state() == QProcess.NotRunning:
            super().done(result)
