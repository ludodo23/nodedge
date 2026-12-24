from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

from nodedge.core.panels import Panel, PanelModel, Widget
from nodedge.core.persistence import load_project
from nodedge.core.plugins import PluginSession, collect_components
from tests.basic_plugin_test import load_basic

REFERENCE = (
    Path(__file__).resolve().parents[1]
    / "plugins/nodedge-basic/examples/addition.panel.json"
)


@pytest.fixture
def model():
    session = PluginSession()
    session.activate(load_basic().plugin())
    yield PanelModel(load_project(REFERENCE), collect_components(session))
    session.close()


def test_reference_roundtrip(model, tmp_path):
    a, b, total, trace = model.panel.rows
    assert not total.writable
    with pytest.raises(ValueError):
        model.command(total.id, 123)
    for invalid in [True, "2", float("inf")]:
        with pytest.raises(ValueError):
            model.command(a.id, invalid)
    assert model.value(a.path, {}) == 2
    model.command(a.id, 4)
    path = tmp_path / "panel.json"
    model.save(path)
    project = load_project(path)
    assert Panel.read(project) == model.panel
    assert project.graph.nodes[model.bindings[a.path].node_id].parameters["value"] == 4
    result = model.run()
    assert model.value(trace.path, result.outputs) == 7


@pytest.mark.parametrize(
    "mutation",
    [
        {"path": "missing"},
        {"kind": "unknown.view"},
        {"kind": "panel.control"},
        {"writable": True},
        {"id": ""},
    ],
)
def test_bad_row(model, mutation):
    before = model.panel
    with pytest.raises(ValueError):
        model.configure(Panel((replace(before.rows[-1], **mutation),)))
    assert model.panel == before


def test_reject_duplicate_and_future_version(model):
    a = model.panel.rows[0]
    with pytest.raises(ValueError):
        Panel((a, a))
    with pytest.raises(ValueError):
        model.configure(Panel((a, replace(a, id="other"))))
    model.project.metadata["panel"]["version"] = True
    with pytest.raises(ValueError):
        Panel.read(model.project)


def test_plugin_widget_and_limits(qtbot):
    from nodedge.core.components import (
        ComponentRegistry,
        ComponentDescriptor,
        Parameter,
    )
    from nodedge.core.persistence import Project
    from nodedge.panel_designer import Designer, Trace
    from PySide6.QtWidgets import QLineEdit
    from examples.plugins.scale.example_scale import create_lcd

    registry = ComponentRegistry()
    registry.register_widget("external.lcd", ("number",), create_lcd)
    with pytest.raises(ValueError):
        registry.register_widget("external.lcd", ("number",), create_lcd)
    descriptor = ComponentDescriptor(
        "test.distance",
        "1",
        "Distance",
        (),
        (Parameter("length", "number", 1, 0, 10, "m"),),
    )
    registry.register(descriptor, lambda *args: {})
    project = Project()
    project.graph.add_node(descriptor.instantiate())
    model = PanelModel(project, registry)
    path = next(iter(model.bindings))
    assert model.bindings[path].unit == "m"
    control = Widget.create("panel.control", "Length", path, True)
    lcd = Widget.create("external.lcd", "Display", path)
    model.configure(Panel((control, lcd)))
    with pytest.raises(ValueError):
        model.command(control.id, -1)
    dialog = Designer(registry)
    qtbot.addWidget(dialog)
    dialog.model = model
    dialog.run()
    qtbot.waitUntil(lambda: dialog.status.text() == "Completed", timeout=3000)
    assert dialog.views[lcd.id].value() == 1
    edit = dialog.area.findChild(QLineEdit)
    edit.setText("11")
    edit.editingFinished.emit()
    assert edit.text() == "1"
    dialog.reject()
    trace = Trace(None)
    qtbot.addWidget(trace)
    for i in range(260):
        trace.setValue(i)
    assert len(trace.samples) == 256 and trace.samples[0] == 4


def test_designer_and_nonblocking_runtime(qtbot, tmp_path):
    from nodedge.panel_designer import Designer
    from PySide6.QtWidgets import QLineEdit

    session = PluginSession()
    session.activate(load_basic().plugin())
    dialog = Designer(collect_components(session))
    qtbot.addWidget(dialog)
    dialog.load(REFERENCE)
    dialog.label.setText("New")
    dialog.kind.setCurrentIndex(0)
    dialog.edit("add")
    dialog.edit(-1)
    dialog.label.setText("Renamed")
    dialog.edit("edit")
    rows = dialog.model.panel.rows
    assert rows[-2].label == "Renamed"
    path = tmp_path / "saved.json"
    dialog.model.save(path)
    dialog.load(path)
    assert dialog.model.panel.rows == rows
    dialog.rows.setCurrentRow(3)
    dialog.edit("remove")
    wait = Event()
    entered = Event()
    run = dialog.model.run

    def slow(*args):
        entered.set()
        wait.wait(3)
        return run(*args)

    dialog.model.run = slow
    dialog.run()
    qtbot.waitUntil(entered.is_set)
    assert not dialog.future.done()
    edit = dialog.area.widget().findChildren(QLineEdit)[0]
    edit.setText("8")
    edit.editingFinished.emit()
    wait.set()
    qtbot.waitUntil(lambda: dialog.status.text() == "Completed", timeout=3000)
    assert dialog.views["value"].text() == "11.0"
    assert list(dialog.views["plot"].samples) == [11]
    dialog.stop()
    assert dialog.stack.currentIndex() == 0
    dialog.reject()
    session.close()


def test_cancel_before_close(qtbot):
    from nodedge.panel_designer import Designer

    session = PluginSession()
    session.activate(load_basic().plugin())
    dialog = Designer(collect_components(session))
    qtbot.addWidget(dialog)
    dialog.load(REFERENCE)
    entered = Event()

    def wait_for_cancel(token):
        entered.set()
        for _ in range(300):
            token.check()
            Event().wait(0.01)

    dialog.model.run = wait_for_cancel
    dialog.show()
    dialog.run()
    qtbot.waitUntil(entered.is_set)
    dialog.reject()
    qtbot.waitUntil(lambda: not dialog.isVisible(), timeout=2000)
    assert dialog.future is None and not dialog.timer.isActive()
    session.close()
