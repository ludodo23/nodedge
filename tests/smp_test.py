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
    for name in ("smp", "runtime-smp", "runtime-cadence"):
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


def test_interactive_assembly(smp, project, qtbot):
    from smp_editor import Editor
    from nodedge_smp import interval

    assert interval("100 Hz") == interval("10 ms") == 10000000
    for bad in ("0 Hz", "-3 ms", "abc", "1.2 kHz"):
        with pytest.raises(ValueError):
            interval(bad)
    editor = Editor()
    qtbot.addWidget(editor)
    editor.describe(
        project["catalogue"].replace(
            '<EntryPoint Name="Start"',
            '''<Field Name="Out" Output="true"><Type xlink:href="#Int32"/></Field>
    <Field Name="In" Input="true"><Type xlink:href="#Int32"/></Field>
    <EntryPoint Name="Start"''',
        )
    )
    canvas = editor.canvas
    for i, name in enumerate(("A", "B")):
        canvas.add_instance(name, "Sensor", i * 300, 0)
    canvas.connect_ports("A.Out", "B.In")
    assert list(canvas.rows("links")) == [["A.Out", "B.In"]]
    with pytest.raises(ValueError):
        canvas.connect_ports("A.Out", "B.In")
    editor.load(DEMO / "telemetry.json")
    editor.tables["schedule"].item(0, 2).setText("400 Hz")
    assert editor.project()["schedule"][0][2] == 2500000


@pytest.mark.skipif(
    not os.getenv("NODEDGE_TEST_INTERACTIVE"), reason="requires Cadence 0.8 telemetry"
)
def test_live_session(smp, qtbot):
    from nodedge_runtime_smp import Session

    project = json.loads((DEMO / "interactive.json").read_text())
    dialog = Session(smp.live_project(project))
    qtbot.addWidget(dialog)
    dialog.show()

    def ready():
        qtbot.waitUntil(lambda: not dialog.pending, timeout=4000)

    ready()
    assert dialog.fields.currentText() == "/Sensor/Gain"
    dialog.value.setText("2")
    dialog.write.click()
    ready()
    dialog.period.setText("500 Hz")
    dialog.change.click()
    ready()
    dialog.play.click()
    dialog.pause.click()
    ready()
    assert dialog.state["time_ns"] == 1000000
    assert dialog.state["next_ns"] == 3000000
    dialog.duration.setText("2 ms")
    dialog.until.click()
    qtbot.waitUntil(lambda: not dialog.running)
    assert dialog.state["time_ns"] == 3000000
    dialog.play.click()
    qtbot.waitUntil(lambda: dialog.state["held"])
    assert dialog.history[-1] == (5000000, {CHANNEL: 3, "/Sensor/Reading": 6})
    dialog.stop.click()
    qtbot.waitUntil(dialog.reset.isEnabled)
    dialog.reset.click()
    ready()
    assert dialog.state["time_ns"] == 0
    dialog.reject()


def test_live_project_uses_host_schedule(smp, project, monkeypatch):
    monkeypatch.delenv("NODEDGE_CADENCE", raising=False)
    monkeypatch.setenv("NODEDGE_SMP_CADENCE_HOST", sys.executable)
    monkeypatch.setenv(
        "NODEDGE_CADENCE_MODULES", json.dumps({"telemetry": sys.executable})
    )
    live = smp.live_project(project)
    assert live.schedule == project["schedule"]
    assert "events.smpsed" not in live.xml
    assert "events.smpsed" in smp.documents(project)


@pytest.mark.skipif(
    not os.getenv("NODEDGE_TEST_INTERACTIVE"), reason="requires native SMP host"
)
@pytest.mark.parametrize("manual", [True, False])
def test_smp_boundary(smp, project, tmp_path, manual):
    project["schedule"] = []
    if manual:
        project["modules"] = ["telemetry_manual"]
        project["schedule"] = [["Sensor.Sample", 1000000, 0, 0]] * 2
    live = smp.live_project(project)
    (tmp_path / "schedule.json").write_text(json.dumps(live.schedule))
    requests = [
        {"op": "period", "id": 1, "period_ns": 50},
        {"op": "write", "path": CHANNEL, "value": 10},
        {"op": "step"},
        {"op": "stop"},
    ]
    run = subprocess.run(
        [live.command, *live.modules],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
        input="".join(json.dumps(r) + "\n" for r in requests),
    )
    initial, period, write, step = [
        json.loads(line.split(" ", 1)[1])
        for line in run.stdout.splitlines()
        if line.startswith("NODEDGE-SMP/1 ")
    ]
    assert initial["jobs"] == []
    assert "error" in period and "error" in write
    assert step["time_ns"] == 1000000
    assert step["fields"][CHANNEL]["value"] == (2 if manual else 1)
