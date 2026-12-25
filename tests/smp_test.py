import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from xml.etree import ElementTree as ET

import pytest

from nodedge.core.plugins import PluginSession

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/smp"
CHANNEL = "/Counter/Samples"


@pytest.fixture
def smp(monkeypatch):
    for name in ("smp", "runtime-cadence"):
        monkeypatch.syspath_prepend(str(ROOT / "plugins" / ("nodedge-" + name)))
    import nodedge_runtime_cadence as adapter

    return adapter


@pytest.fixture
def project():
    return json.loads((DEMO / "telemetry.json").read_text())


def test_assembly(smp, project):
    from nodedge_smp import catalogue

    xml = project["catalogue"].replace(
        '<EntryPoint Name="Start"',
        '''<EventSource Name="Pulse"/><EventSink Name="Sink"/>
    <Reference Name="Bus"/><Operation Name="Other"/>
    <Field Name="Out" Output="true"><Type xlink:href="#Int32"/></Field>
    <Field Name="In" Input="true"><Type xlink:href="#Int32"/></Field>
    <EntryPoint Name="Start"''',
    )
    types, warnings = catalogue(xml)
    assert types["Counter"].kind == "Service"
    sensor = types["Sensor"].members
    assert sensor["Pulse"].kind == "EventSource" and sensor["Sink"].kind == "EventSink"
    assert sensor["Bus"].kind == "Reference"
    assert warnings == ["Sensor: unsupported Operation"]
    project.update(catalogue=xml, links=[["Sensor.Out", "Receiver.In"]])
    project["instances"].append(["Receiver", "Sensor", "factory"])
    project["links"].append(["Sensor.Pulse", "Receiver.Sink"])
    files = smp.documents(project)
    assert "l:EventLink" in files["connections.smplnk"]
    assert ET.fromstring(files["model0.smpasb"]).find("Model").attrib == {
        "Name": "Receiver",
        "Implementation": "Sensor",
    }
    assert (
        ET.fromstring(files["connections.smplnk"]).findtext(".//ClientPath")
        == "/Receiver.In"
    )
    assert (
        ET.fromstring(files["events.smpsed"]).find("Event").get("SimulationTime")
        == "PT0.000500000S"
    )
    for link in (["Sensor.In", "Receiver.Out"], ["Sensor.Out", "Missing.In"]):
        project["links"] = [link]
        with pytest.raises(ValueError):
            smp.documents(project)
    for invalid in (
        "<!DOCTYPE x>" + xml,
        xml.replace('Id="Start"', 'Id="Sample"'),
        xml.replace("/2025/", "/2019/"),
    ):
        with pytest.raises(ValueError):
            catalogue(invalid)


@pytest.mark.parametrize(
    "event",
    [
        ["Sensor.Sample", 0, 0, 1],
        ["Sensor.Sample", -1, 1, 1],
        ["Sensor.Sample", 2**63 - 1, 2, 1],
        ["Counter.Samples", 1, 1, 1],
    ],
)
def test_invalid_schedule(smp, project, event):
    project["schedule"] = [event]
    with pytest.raises(ValueError):
        smp.documents(project)


def test_editor_roundtrip(smp, qtbot, project):
    from smp_editor import Editor

    dialog = Editor()
    qtbot.addWidget(dialog)
    dialog.load(DEMO / "telemetry.json")
    assert dialog.project() == project
    dialog.tables["schedule"].item(0, 1).setText("999")
    assert dialog.project()["schedule"][0][1] == 999


def test_frames_and_controls(smp):
    provider = (
        PluginSession()
        .activate(smp.plugin())
        .components.simulation.providers["smp.cadence"]
    )
    assert provider.editor and provider.controls == frozenset()
    header = ["time_ns", "name", "value"]
    rows = [header, ["1", "a", "2"], ["1", "a", "4"], ["1", "b", "3"]]
    assert list(smp.frames(iter(rows), {"a": "", "b": ""})) == [
        (1e-9, {"a": 4, "b": 3})
    ]
    for bad in (["2", "b", "2"], ["0", "a", "3"], ["1", "x", "3"], ["1", "a", "nan"]):
        with pytest.raises(ValueError):
            list(smp.frames(iter([*rows, bad]), {"a": "", "b": ""}))


def test_cancel(smp, project, monkeypatch):
    monkeypatch.setenv("NODEDGE_CADENCE", sys.executable)
    monkeypatch.setenv(
        "NODEDGE_CADENCE_MODULES", json.dumps({"telemetry": sys.executable})
    )
    engine = smp.Cadence(project)
    real = subprocess.Popen
    cancel = threading.Event()

    def launch(args, **kwargs):
        process = real([sys.executable, "-c", "import time; time.sleep(10)"], **kwargs)
        cancel.set()
        return process

    monkeypatch.setattr(subprocess, "Popen", launch)
    assert list(engine.samples(cancel)) == []
    assert engine.process.poll() is not None
    project["modules"] = ["../plugin"]
    with pytest.raises(ValueError):
        smp.Cadence(project)


@pytest.mark.skipif(
    not os.getenv("NODEDGE_TEST_CADENCE"),
    reason="requires Cadence 0.7 telemetry example",
)
def test_real_kernel(smp, project, tmp_path):
    engine = smp.Cadence(project)
    (tmp_path / "run.json").write_text(
        json.dumps(
            {
                "recording": {
                    "format": "csv",
                    "fields": [CHANNEL],
                    "file": "reference.csv",
                }
            }
        )
    )
    for name, xml in smp.documents(project).items():
        (tmp_path / name).write_text(xml)
    subprocess.run(
        [engine.command, "--config", "run.json", *engine.modules, "events.smpsed"],
        cwd=tmp_path,
        check=True,
        timeout=10,
    )
    with (tmp_path / "reference.csv").open() as stream:
        direct = [
            [int(row["time_ns"]), float(row["value"])] for row in csv.DictReader(stream)
        ]
    assert direct == json.loads((DEMO / "expected.json").read_text())
    assert engine.units == {CHANNEL: "1"}
    assert list(engine.samples(threading.Event())) == [
        (ns / 1e9, {CHANNEL: value}) for ns, value in dict(direct).items()
    ]
