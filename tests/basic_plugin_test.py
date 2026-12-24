import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from nodedge.core.execution import ExecutorRegistry, RunPlan, run_workflow
from nodedge.core.graph import Connection, GraphModel
from nodedge.core.plugins import PluginSession, collect_components


def load_basic():
    path = (
        Path(__file__).resolve().parents[1] / "plugins/nodedge-basic/nodedge_basic.py"
    )
    spec = importlib.util.spec_from_file_location("basic_test_plugin", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_host_has_no_computational_blocks():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from nodedge.blocks.block_config import BLOCKS; assert not BLOCKS; import nodedge.blocks; assert not BLOCKS",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name, expected",
    [("add", 7.0), ("subtract", 3.0), ("multiply", 10.0), ("divide", 2.5)],
)
def test_headless_basic_components(name, expected):
    session = PluginSession()
    session.activate(load_basic().plugin())
    registry = collect_components(session)
    constant, constant_executor = registry.resolve("basic.constant", "1")
    operation, operation_executor = registry.resolve(f"basic.{name}", "1")
    a, b = constant.instantiate(value=5), constant.instantiate(value=2)
    node = operation.instantiate()
    graph = GraphModel()
    for component in (a, b, node):
        graph.add_node(component)
    graph.add_connection(Connection(a.ports[0].id, node.ports[0].id))
    graph.add_connection(Connection(b.ports[0].id, node.ports[1].id))
    executors = ExecutorRegistry()
    executors.register(constant.id, constant_executor)
    executors.register(operation.id, operation_executor)
    result = run_workflow(graph, RunPlan.for_graph(graph), executors)
    assert result.status == "completed", result.errors
    assert result.outputs[node.ports[-1].id] == expected
    assert session.close() == ()


def test_gui_basic_plugin_and_missing_plugin_diagnostic(qtbot, tmp_path):
    from nodedge.adapters.plugin_blocks import editor_blocks
    from nodedge.blocks.block_config import BLOCKS
    from nodedge.edge import Edge
    from nodedge.mdi_widget import MdiWidget
    from nodedge.scene import InvalidFile

    assert not BLOCKS
    session = PluginSession()
    session.activate(load_basic().plugin())
    with editor_blocks(collect_components(session)) as errors:
        assert not errors
        editor = MdiWidget()
        qtbot.addWidget(editor)
        constant = next(
            cls for cls in BLOCKS.values() if cls.operationTitle == "Constant"
        )
        add = next(cls for cls in BLOCKS.values() if cls.operationTitle == "Add")
        first, second, result = (
            constant(editor.scene),
            constant(editor.scene),
            add(editor.scene),
        )
        first.params[0].value, second.params[0].value = 2.0, 3.0
        Edge(editor.scene, first.outputSockets[0], result.inputSockets[0])
        Edge(editor.scene, second.outputSockets[0], result.inputSockets[1])
        assert result.eval() == 5.0
        assert result.result_label.text() == "5.0"
        with pytest.raises(NotImplementedError, match="plugin"):
            editor.scene.coder.generateCode()
        from nodedge.graph_adapter import graph_from_scene

        graph = graph_from_scene(editor.scene)
        descriptors = {
            d.id: (d, executor)
            for d, executor in collect_components(session).components
        }
        executors = ExecutorRegistry()
        for name, (descriptor, executor) in descriptors.items():
            executors.register(name, executor)
        for node in graph.nodes.values():
            descriptors[node.descriptor_id][0].validate_node(node)
        outcome = run_workflow(graph, RunPlan.for_graph(graph), executors)
        assert outcome.status == "completed", outcome.errors
        assert outcome.outputs[f"legacy:port:{result.outputSockets[0].id}"] == 5.0
        filename = tmp_path / "model.json"
        editor.scene.saveToFile(str(filename))
        editor.scene.isModified = False
        reopened = MdiWidget()
        qtbot.addWidget(reopened)
        reopened.scene.loadFromFile(str(filename))
        assert len(reopened.scene.nodes) == 3
        before = tuple(node.id for node in reopened.scene.nodes)
        document = json.loads(filename.read_text())
        document["nodes"][0]["outputSockets"][0]["socketType"] = 999
        invalid = tmp_path / "incompatible.json"
        invalid.write_text(json.dumps(document))
        with pytest.raises(InvalidFile, match="incompatible"):
            reopened.scene.loadFromFile(str(invalid))
        assert tuple(node.id for node in reopened.scene.nodes) == before
        reopened.scene.isModified = False
    assert not BLOCKS
    empty = MdiWidget()
    qtbot.addWidget(empty)
    from nodedge.node import Node

    existing = Node(empty.scene, "Existing")
    with pytest.raises(InvalidFile, match="basic.*unavailable"):
        empty.scene.loadFromFile(str(filename))
    assert empty.scene.nodes == [existing]
    empty.scene.isModified = False
    assert session.close() == ()


def test_fanout_and_zero_division_are_handled():
    session = PluginSession()
    session.activate(load_basic().plugin())
    registry = collect_components(session)
    constant, constant_executor = registry.resolve("basic.constant", "1")
    divide, divide_executor = registry.resolve("basic.divide", "1")
    value = constant.instantiate(value=0.0)
    node = divide.instantiate()
    graph = GraphModel()
    graph.add_node(value)
    graph.add_node(node)
    graph.add_connection(Connection(value.ports[0].id, node.ports[0].id))
    graph.add_connection(Connection(value.ports[0].id, node.ports[1].id))
    executors = ExecutorRegistry()
    executors.register(constant.id, constant_executor)
    executors.register(divide.id, divide_executor)
    outcome = run_workflow(graph, RunPlan.for_graph(graph), executors)
    assert outcome.status == "failed"
    assert outcome.errors[0].exception_type == "ZeroDivisionError"
    assert session.close() == ()


def test_basic_plugin_rejects_nonfinite_inputs_and_results():
    from nodedge.core.execution import CancellationToken, ExecutionContext

    session = PluginSession()
    session.activate(load_basic().plugin())
    _, multiply = collect_components(session).resolve("basic.multiply", "1")
    context = ExecutionContext("test", CancellationToken())
    for left, right in ((float("nan"), 1.0), (float("inf"), 1.0), (1e308, 1e308)):
        with pytest.raises(ValueError, match="finite"):
            multiply({"left": left, "right": right}, {}, context)
    assert session.close() == ()


def test_gui_snapshot_preserves_descriptor_port_order(qtbot):
    from nodedge.adapters.plugin_blocks import block_class
    from nodedge.core.components import ComponentDescriptor, Port
    from nodedge.core.graph import PortDirection
    from nodedge.graph_adapter import graph_from_scene
    from nodedge.scene import Scene

    descriptor = ComponentDescriptor(
        "example.interleaved",
        "1",
        "Interleaved",
        (Port("result", PortDirection.OUTPUT), Port("value", PortDirection.INPUT)),
    )
    cls = block_class(
        descriptor, lambda inputs, params, ctx: {"result": inputs["value"]}
    )
    scene = Scene()
    block = cls(scene)
    graph = graph_from_scene(scene)
    node = graph.nodes[f"legacy:node:{block.id}"]
    assert tuple(port.descriptor_id for port in node.ports) == ("result", "value")
    assert descriptor.validate_node(node) == {}
    scene.clear()


def test_gui_rejects_multiple_input_links(qtbot):
    from nodedge.adapters.plugin_blocks import block_class
    from nodedge.core.components import ComponentDescriptor, Port
    from nodedge.core.graph import PortDirection

    descriptor = ComponentDescriptor(
        "example.multi",
        "1",
        "Multi",
        (
            Port("values", PortDirection.INPUT, allow_multiple=True),
            Port("value", PortDirection.OUTPUT),
        ),
    )
    with pytest.raises(ValueError, match="multiple links"):
        block_class(descriptor, lambda inputs, params, ctx: {"value": 0.0})
