"""Cadence 0.7 launcher adapter. All native paths are operator supplied."""

import csv
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from nodedge.sdk import Plugin
from nodedge_smp import documents, MAX_NS

plugin = Plugin("smp")


def trusted(path):
    if not Path(path).is_absolute() or not Path(path).is_file():
        raise ValueError(f"Expected absolute file path for Cadence: {path}")
    return path


def rows(process, path, cancel):
    """Tail complete lines only, including the final flush on normal exit."""
    while not path.exists():
        if cancel.wait(0.02):
            return
        if process.poll() is not None and not path.exists():
            raise RuntimeError(
                f"Cadence exited without telemetry ({process.returncode})"
            )
    with path.open("rb") as stream:
        while not cancel.is_set():
            finished = process.poll() is not None
            offset = stream.tell()
            line = stream.readline(4097)
            if len(line) > 4096:
                raise ValueError("Oversized telemetry record")
            if line.endswith(b"\n"):
                yield next(csv.reader([line.decode("utf8")], strict=True))
            elif finished:
                if line or process.returncode:
                    raise RuntimeError(f"Incomplete Cadence run ({process.returncode})")
                return
            else:
                stream.seek(offset)
                cancel.wait(0.02)


def frames(records, units):
    if next(records, None) != ["time_ns", "name", "value"]:
        raise ValueError("Missing Cadence CSV header")
    previous = None
    values = {}
    for stamp, name, raw in records:
        ns = int(stamp)
        value = float(raw)
        if name not in units or not math.isfinite(value) or not 0 <= ns <= MAX_NS:
            raise ValueError("Invalid Cadence telemetry")
        if previous is not None and previous != ns:
            if ns < previous or values.keys() != units.keys():
                raise ValueError("Unordered or incomplete Cadence frame")
            yield previous / 1e9, values
            values = {}
        previous = ns
        values[name] = value
    if previous is None or values.keys() != units.keys():
        raise ValueError("Missing Cadence samples")
    yield previous / 1e9, values


def edit(parent, path):
    from smp_editor import Editor

    dialog = Editor(parent)
    if path:
        dialog.load(Path(path))
    dialog.exec()
    return dialog.saved


def modules_for(config):
    modules = json.loads(os.environ["NODEDGE_CADENCE_MODULES"])
    return [trusted(modules[key]) for key in config["modules"]]


def live_project(config):
    from nodedge_runtime_smp import LiveProject

    return LiveProject(
        config, trusted(os.environ["NODEDGE_SMP_CADENCE_HOST"]), modules_for(config)
    )


def live(parent, config):
    from nodedge_runtime_smp import Session

    dialog = Session(live_project(config), parent)
    dialog.exec()


@plugin.runtime(
    "cadence",
    title="Cadence SMP",
    version="0.2.0",
    backends=("thread",),
    editor=edit,
    live=live,
)
class Cadence:
    def __init__(self, config):
        self.xml = documents(config)
        self.units = config["fields"].copy()
        self.command = trusted(os.environ["NODEDGE_CADENCE"])
        self.modules = modules_for(config)
        self.process = None

    def samples(self, cancel):
        if cancel.is_set():
            return
        with TemporaryDirectory(prefix="nodedge-") as work:
            folder = Path(work)
            recording = dict(format="csv", file="samples.csv", fields=list(self.units))
            (folder / "run.json").write_text(
                json.dumps(dict(recording=recording)), encoding="utf8"
            )
            for name, text in self.xml.items():
                (folder / name).write_text(text, encoding="utf8")
            self.process = subprocess.Popen(
                [self.command, "--config", "run.json", *self.modules, *self.xml],
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                records = rows(self.process, folder / "samples.csv", cancel)
                try:
                    yield from frames(records, self.units)
                except (ValueError, RuntimeError):
                    if not cancel.is_set():
                        raise
                finally:
                    records.close()
            finally:
                self.close()

    def close(self):
        process = self.process
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
