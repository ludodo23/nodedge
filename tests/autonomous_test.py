"""Conformance checks with an autonomous plugin and no numerical providers."""

from dataclasses import replace
import json
from pathlib import Path
import time

import pytest

from nodedge.core.plugins import PluginSession, collect_components
from nodedge.core.providers import ExternalConfig, Provider
from nodedge.core.runtime import Runtime, replay
from nodedge.core.simulation import SimulationRegistry

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/plugins/timeline"
CONFIG = EXAMPLE / "timeline.json"


@pytest.fixture
def standalone(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLE))
    import nodedge_runtime_timeline

    session = PluginSession()
    session.activate(nodedge_runtime_timeline.plugin())
    registry = collect_components(session).simulation
    assert not registry.solvers and not registry.blocks
    yield registry
    session.close()


def wait(runner, expected):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        runner.poll()
        if runner.status == expected and not runner.pending:
            return
        assert runner.status != "failed", runner.error
        time.sleep(0.005)
    pytest.fail(f"{runner.status} instead of {expected}")


@pytest.mark.parametrize("backend", ["process", "thread"])
def test_external_clock_and_replay(standalone, tmp_path, backend):
    config = ExternalConfig.read("demo.timeline", CONFIG)
    runner = Runtime(standalone, tmp_path, backend)
    try:
        runner.initialize(config)
        wait(runner, "ready")
        assert not runner.history
        runner.command("step")
        wait(runner, "paused")
        assert runner.history[-1][0] == 2
        with pytest.raises(ValueError):
            runner.command("change", "position", "initial", 4)
        runner.command("resume")
        wait(runner, "completed")
        assert [t for t, _ in runner.history] == [2, 2.25, 3.5, 4, 7.75]
        path = runner.folder / "manifest.json"
        doc = json.loads(path.read_text())
        assert doc["config"] == {
            "runtime": "demo.timeline",
            "configuration": config.configuration,
        }
        assert doc["versions"]["runtimes"] == {"demo.timeline": "0.1.0"}
        assert [list(row) for row in replay(standalone, path)] == config.configuration[
            "events"
        ]
        assert runner.units["flow"] == "L/s"
    finally:
        runner.close()


def test_runtime_selection(qtbot, tmp_path, standalone):
    from nodedge.simulation_studio import Studio
    from nodedge.dats.simulation import export_mdf
    from asammdf import MDF

    dialog = Studio(standalone, root=tmp_path)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.selector.currentData() == "demo.timeline"
    assert dialog.configuration.isVisible()
    for control in (
        dialog.solver,
        dialog.steps,
        dialog.dt,
        dialog.seed,
        dialog.realtime,
        dialog.parameters,
    ):
        assert not control.isVisible()
    dialog.configuration.setText(str(CONFIG))
    qtbot.waitUntil(dialog.controls["start"].isEnabled)
    dialog.controls["start"].click()
    qtbot.waitUntil(dialog.dats.isEnabled, timeout=5000)
    assert dialog.signal.currentText() == "level"
    assert "7.75" in dialog.clock.text()
    with MDF(export_mdf(dialog.runtime.folder)) as log:
        signal = log.get("flow")
        assert list(signal.timestamps) == [2, 2.25, 3.5, 4, 7.75]
        assert signal.unit == "L/s"
    dialog.controls["reset"].click()
    assert not dialog.runtime and not dialog.signal.count()


def test_contributions_and_limits(standalone, qtbot, tmp_path):
    from nodedge.simulation_studio import Studio

    source = standalone.provider("demo.timeline")
    limited = replace(
        source,
        id="limited.engine",
        controls=frozenset(),
        backends=("thread",),
        reproducible=False,
    )
    standalone.runtime(limited)
    with pytest.raises(ValueError):
        standalone.runtime(limited)
    with pytest.raises(ValueError):
        standalone.runtime(replace(limited, id="nodedge.native"))
    with pytest.raises(ValueError):
        replace(limited, controls=frozenset({"step"}))
    with pytest.raises(ValueError):
        Runtime(standalone, tmp_path, "process").initialize(
            ExternalConfig.read(limited.id, CONFIG)
        )
    dialog = Studio(standalone, root=tmp_path)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.selector.setCurrentIndex(1)
    assert dialog.backend.count() == 1
    assert all(
        not dialog.controls[name].isVisible() for name in ("step", "pause", "resume")
    )
    dialog.configuration.setText(str(CONFIG))
    dialog.dispatch("start")
    qtbot.waitUntil(dialog.dats.isEnabled)
    with pytest.raises(ValueError, match="support replay"):
        list(replay(standalone, dialog.runtime.folder / "manifest.json"))


@pytest.mark.parametrize(
    "events",
    [[], [[0, {"foo": 1}]], [[0, {"a": False}]], [[1, {"a": 1}], [1, {"a": 2}]]],
)
def test_bad_stream_closes_engine(tmp_path, events):
    closed = []

    class BadStream:
        units = {"a": "m"}

        def samples(self, cancel):
            yield from events

        def close(self):
            closed.append(True)

    registry = SimulationRegistry()
    registry.runtime(Provider("test.engine", "1", "Fail", lambda config: BadStream()))
    runner = Runtime(registry, tmp_path)
    try:
        runner.initialize(ExternalConfig("test.engine", {}))
        wait(runner, "ready")
        runner.command("start")
        wait(runner, "failed")
        assert runner.error and closed == [True]
    finally:
        runner.close()


def test_untrusted_or_invalid_config(tmp_path):
    path = tmp_path / "test.json"
    path.write_text('{"engine":1, "engine":2}')
    with pytest.raises(ValueError):
        ExternalConfig.read("invalid.runtime", path)
    with pytest.raises(ValueError, match="Unavailable runtime"):
        Runtime(SimulationRegistry(), tmp_path).initialize(
            ExternalConfig("invalid.runtime", {})
        )


def test_engine_controls_and_cancellation(tmp_path):
    actions = []

    class Engine:
        units = {"signal": "m"}

        def control(self, action):
            actions.append(action)

        def samples(self, cancel):
            stamp = 0
            while not cancel.wait(0.01):
                stamp += 0.2
                yield stamp, {"signal": stamp}

        def close(self):
            actions.append("close")

    registry = SimulationRegistry()
    registry.runtime(
        Provider(
            "demo.controls",
            "1",
            "Control",
            lambda c: Engine(),
            controls=frozenset({"pause", "resume", "step"}),
        )
    )
    runner = Runtime(registry, tmp_path)
    try:
        runner.initialize(ExternalConfig("demo.controls", {}))
        wait(runner, "ready")
        for action, state in [
            ("start", "running"),
            ("pause", "paused"),
            ("step", "paused"),
            ("resume", "running"),
            ("stop", "stopped"),
        ]:
            runner.command(action)
            wait(runner, state)
        assert actions == ["start", "pause", "step", "resume", "stop", "close"]
    finally:
        runner.close()


def test_switch_runtime(qtbot, standalone, monkeypatch, tmp_path):
    from nodedge.simulation_studio import Studio

    for name in ("dynamics", "solvers"):
        monkeypatch.syspath_prepend(
            str(EXAMPLE.parents[2] / "plugins" / f"nodedge-{name}")
        )
    import nodedge_dynamics
    import nodedge_solvers

    session = PluginSession()
    for module in (nodedge_dynamics, nodedge_solvers):
        session.activate(module.plugin())
    standalone.merge(collect_components(session).simulation)
    dialog = Studio(standalone, root=tmp_path)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.solver.isVisible()
    dialog.selector.setCurrentIndex(1)
    assert dialog.configuration.isVisible() and not dialog.solver.isVisible()
    dialog.selector.setCurrentIndex(0)
    assert dialog.solver.isVisible() and dialog.signal.count() == 3
    session.close()
