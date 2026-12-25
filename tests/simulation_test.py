from dataclasses import replace
import gc
import json
import math
from pathlib import Path
import time

import pytest

from nodedge.core.graph import Connection
from nodedge.core.persistence import project_to_dict, Project
from nodedge.core.plugins import PluginSession, collect_components
from nodedge.core.runtime import Runtime, replay
from nodedge.core.simulation import RunConfig, Model, Solver


@pytest.fixture(scope="module", autouse=True)
def finalize_pending_widgets():
    """Drain Qt teardown on the GUI thread before starting background workers."""
    from PySide6.QtCore import QCoreApplication, QEvent

    app = QCoreApplication.instance()
    if app is not None:
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        gc.collect()
        app.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture
def registry(monkeypatch):
    root = Path(__file__).resolve().parents[1] / "plugins"
    for package in ("solvers", "dynamics"):
        monkeypatch.syspath_prepend(str(root / ("nodedge-" + package)))
    import nodedge_solvers
    import nodedge_dynamics

    session = PluginSession()
    for module in (nodedge_solvers, nodedge_dynamics):
        session.activate(module.plugin())
    yield collect_components(session).simulation
    session.close()


def config(registry, example="mass_spring_damper", solver="rk4", **kwargs):
    project = registry.examples["dynamics." + example]()
    return RunConfig(project_to_dict(project), "solvers." + solver, **kwargs)


def wait(runner, state):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        runner.poll()
        if runner.status == state and not runner.pending:
            return
        if runner.status == "failed":
            pytest.fail(runner.error)
        time.sleep(0.005)
    pytest.fail(f"{runner.status} pending={runner.pending} expected {state}")


@pytest.mark.parametrize(
    "solver,tolerance", [("euler", 0.025), ("rk4", 1e-8), ("scipy", 1e-9)]
)
def test_analytical_damped_motion(registry, solver, tolerance):
    model = Model(registry, config(registry, solver=solver, steps=100))
    omega = math.sqrt(4 - 0.2**2)
    for _ in range(100):
        sample = model.step()
        t = model.time
        expected = math.exp(-0.2 * t) * (
            math.cos(omega * t) + 0.2 / omega * math.sin(omega * t)
        )
        assert sample["position"] == pytest.approx(expected, abs=tolerance)
    assert model.time == 1
    with pytest.raises(ValueError):
        model.step()


def test_mock_solver_and_discrete(registry):
    registry.solver(Solver("mock.hold", "1", lambda rhs, t, y, h: y))
    model = Model(registry, replace(config(registry), solver="mock.hold"))
    assert (
        model.step()
        == model.sample()
        == {"position": 1, "velocity": 0, "acceleration": -4}
    )
    discrete = Model(registry, config(registry, "discrete_transfer"))
    assert [discrete.step()["filtered"] for _ in range(3)] == [0.5, 0.75, 0.875]


def test_simulation_validation(registry):
    with pytest.raises(ValueError):
        config(registry, dt=float("nan"))
    with pytest.raises(ValueError):
        registry.solver(registry.solvers["solvers.rk4"])
    invalid = config(registry)
    invalid.project["graph"]["nodes"][-1]["parameters"]["mass"] = 0
    with pytest.raises(ValueError):
        Model(registry, invalid)
    node = registry.blocks["dynamics.acceleration"].descriptor.instantiate()
    project = Project()
    project.graph.add_node(node)
    for p in node.ports[:-1]:
        project.graph.add_connection(Connection(node.ports[-1].id, p.id))
    with pytest.raises(ValueError, match="Algebraic loop"):
        Model(registry, RunConfig(project_to_dict(project), "solvers.rk4"))


@pytest.mark.parametrize("backend", ["thread", "process"])
def test_lifecycle_and_replay(registry, tmp_path, backend):
    runner = Runtime(registry, tmp_path, backend)
    try:
        runner.initialize(config(registry, steps=2000, seed=12))
        wait(runner, "ready")
        with pytest.raises(ValueError):
            runner.command("pause")
        runner.command("step")
        wait(runner, "paused")
        assert runner.history[-1][0] == 0.01
        runner.command("change", "acceleration", "force", 2.0)
        wait(runner, "paused")
        runner.command("resume")
        time.sleep(0.2)
        wait(runner, "completed")
        assert runner.history[-1][0] == 20
        assert len(runner.history) <= 512
        records = [
            json.loads(line)
            for line in (runner.folder / "samples.jsonl").read_text().splitlines()
        ]
        assert len(records) == 2001
        path = runner.folder / "manifest.json"
        assert records == [list(row) for row in replay(registry, path)]
        doc = json.loads(path.read_text())
        doc["versions"]["python"] = "other"
        path.write_text(json.dumps(doc))
        with pytest.raises(ValueError, match="version"):
            list(replay(registry, path))
        runner.reset()
        assert runner.status == "idle" and not runner.history
        runner.initialize(config(registry, realtime=True, dt=0.1))
        wait(runner, "ready")
        runner.command("start")
        wait(runner, "running")
        runner.command("pause")
        wait(runner, "paused")
        stamp = runner.history[-1][0]
        time.sleep(0.12)
        assert runner.poll() == "paused" and runner.history[-1][0] == stamp
        runner.command("resume")
        wait(runner, "running")
        runner.command("stop")
        wait(runner, "stopped")
        assert (
            json.loads((runner.folder / "manifest.json").read_text())["status"]
            == "stopped"
        )
    finally:
        runner.close()


def test_process_death(registry, tmp_path):
    runner = Runtime(registry, tmp_path, "process")
    try:
        runner.initialize(config(registry))
        wait(runner, "ready")
        runner.worker.terminate()
        runner.worker.join(5)
        assert runner.poll() == "failed"
        assert runner.error
    finally:
        runner.close()


def test_failed_solver(registry, tmp_path):
    registry.solver(Solver("test.bad", "1", lambda *args: [float("nan"), 0]))
    runner = Runtime(registry, tmp_path)
    try:
        runner.initialize(replace(config(registry), solver="test.bad"))
        wait(runner, "ready")
        runner.command("start")
        wait(runner, "failed")
        assert "finite" in runner.error
    finally:
        runner.close()


def test_studio_and_dats(qtbot, tmp_path, registry, monkeypatch):
    from nodedge.simulation_studio import Studio
    from nodedge.dats.dats_window import DatsWindow
    from asammdf import MDF

    dialog = Studio(registry, root=tmp_path)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.steps.setValue(30)
    dialog.realtime.setChecked(False)
    dialog.controls["step"].click()
    qtbot.waitUntil(lambda: dialog.controls["resume"].isEnabled(), timeout=5000)
    assert dialog.runtime.history[-1][0] == 0.01
    dialog.parameters.setCurrentIndex(
        dialog.parameters.findText("acceleration.mass [kg]")
    )
    dialog.value.setText("2")
    dialog.apply.click()
    qtbot.waitUntil(lambda: dialog.controls["resume"].isEnabled())
    dialog.controls["resume"].click()
    qtbot.waitUntil(dialog.dats.isEnabled, timeout=5000)
    assert dialog.runtime.status == "completed"
    dialog.dats.click()
    qtbot.waitUntil(lambda: dialog.dataset is not None, timeout=5000)
    with MDF(dialog.dataset) as data:
        channel = data.get("position")
        assert channel.unit == "m"
        assert channel.timestamps[-1] == pytest.approx(0.3)
        assert len(channel.samples) == 31
    window = DatsWindow()
    qtbot.addWidget(
        window, before_close_func=lambda w: setattr(w, "modifiedConfig", False)
    )
    monkeypatch.setattr(window, "addToRecentFiles", lambda path: None)
    assert window.openLog(dialog.dataset)
    window.plotCurves(["position"])
    sheet = window.workbooksTabWidget.currentWidget().currentWidget()
    assert "position" in sheet.plotItems[0].vb.curves


def test_adapter_contract(registry, tmp_path):
    from collections import deque
    from nodedge.core.runtime import RuntimeAdapter

    class Mock:
        capabilities = frozenset({"initialize", "step", "reset"})
        status = "idle"
        history = deque()
        pending = False
        error = ""

        def initialize(self, config):
            self.status = "ready"

        def command(self, action, *args):
            if action != "step":
                raise ValueError(action)
            self.status = "paused"

        def poll(self):
            return self.status

        def close(self, timeout=2):
            self.status = "stopped"

        def reset(self):
            self.status = "idle"

    for adapter in (Mock(), Runtime(registry, tmp_path)):
        assert isinstance(adapter, RuntimeAdapter)
        assert "step" in adapter.capabilities
        try:
            adapter.initialize(config(registry))
            wait(adapter, "ready")
            adapter.command("step")
            wait(adapter, "paused")
            adapter.reset()
            assert adapter.poll() == "idle"
        finally:
            adapter.close()


def test_no_plugins_and_invalid_project(qtbot, tmp_path, registry):
    from nodedge.simulation_studio import Studio
    from nodedge.core.simulation import SimulationRegistry

    empty = Studio(SimulationRegistry(), root=tmp_path)
    qtbot.addWidget(empty)
    assert not empty.controls["start"].isEnabled()
    dialog = Studio(registry, root=tmp_path)
    qtbot.addWidget(dialog)
    previous = dialog.project
    invalid = registry.examples["dynamics.discrete_transfer"]()
    invalid.metadata["signal_units"] = {"source": 4}
    with pytest.raises(ValueError):
        dialog.load(invalid)
    assert dialog.project is previous and dialog.units["position"] == "m"
