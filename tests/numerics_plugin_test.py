import importlib.util
import math
from pathlib import Path

import pytest

from nodedge.core.execution import (
    CancellationToken,
    ExecutionContext,
    ExecutorRegistry,
    RunPlan,
    run_workflow,
)
from nodedge.core.graph import Connection, GraphModel
from nodedge.core.plugins import PluginSession, collect_components
from nodedge.core.types import TypeDescriptor, TypeRegistry


def load_plugin(directory, name):
    path = Path(__file__).resolve().parents[1] / "plugins" / directory / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"test_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "name,value,expected",
    [
        ("sin", math.pi / 2, 1.0),
        ("cos", 0.0, 1.0),
        ("sqrt", 4.0, 2.0),
        ("exp", 0.0, 1.0),
        ("log", 1.0, 0.0),
        ("square", 3.0, 9.0),
        ("negative", 3.0, -3.0),
        ("deg2rad", 180.0, math.pi),
    ],
)
def test_known_scalar_results(name, value, expected):
    session = PluginSession()
    session.activate(load_plugin("nodedge-numerics", "nodedge_numerics").plugin())
    descriptor, executor = collect_components(session).resolve(f"numerics.{name}", "1")
    result = executor(
        {"value": value}, {}, ExecutionContext("test", CancellationToken())
    )
    assert result["result"] == pytest.approx(expected)
    assert descriptor.ports[-1].type_id == "float"
    assert session.close() == ()


def test_predicates_invalid_domain_and_units():
    session = PluginSession()
    session.activate(load_plugin("nodedge-numerics", "nodedge_numerics").plugin())
    registry = collect_components(session)
    greater, compare = registry.resolve("numerics.greater", "1")
    context = ExecutionContext("test", CancellationToken())
    assert compare({"left": 3.0, "right": 2.0}, {}, context) == {"result": True}
    assert greater.ports[-1].type_id == "bool"
    _, square_root = registry.resolve("numerics.sqrt", "1")
    with pytest.raises(FloatingPointError):
        square_root({"value": -1.0}, {}, context)
    for value in (float("nan"), float("inf"), [1.0, 2.0], True):
        with pytest.raises(ValueError):
            square_root({"value": value}, {}, context)
    types = TypeRegistry()
    types.register(TypeDescriptor("length.m", unit="m", dimension="length"))
    assert not types.compatible("length.m", "float")
    session.close()


def test_headless_and_gui_numeric_plugins(qtbot):
    from nodedge.adapters.plugin_blocks import editor_blocks
    from nodedge.blocks.block_config import BLOCKS
    from nodedge.edge import Edge
    from nodedge.mdi_widget import MdiWidget

    session = PluginSession()
    basic = load_plugin("nodedge-basic", "nodedge_basic")
    numerical = load_plugin("nodedge-numerics", "nodedge_numerics")
    session.activate(basic.plugin())
    session.activate(numerical.plugin())
    registry = collect_components(session)
    assert len(registry.components) == 6 + 2 * (
        len(numerical.UNARY) + len(numerical.BINARY)
    )
    source_spec, source_executor = registry.resolve("basic.constant", "1")
    sin_spec, sin_executor = registry.resolve("numerics.sin", "1")
    source = source_spec.instantiate(value=math.pi / 2)
    sine = sin_spec.instantiate()
    graph = GraphModel()
    graph.add_node(source)
    graph.add_node(sine)
    graph.add_connection(Connection(source.ports[0].id, sine.ports[0].id))
    executors = ExecutorRegistry()
    executors.register(source_spec.id, source_executor)
    executors.register(sin_spec.id, sin_executor)
    result = run_workflow(graph, RunPlan.for_graph(graph), executors)
    assert result.status == "completed", result.errors
    assert result.outputs[sine.ports[-1].id] == pytest.approx(1.0)
    with editor_blocks(registry) as errors:
        assert not errors
        editor = MdiWidget()
        qtbot.addWidget(editor)
        constant = next(
            cls for cls in BLOCKS.values() if cls.operationTitle == "Constant"
        )
        sin_block = next(cls for cls in BLOCKS.values() if cls.operationTitle == "Sin")
        a, b = constant(editor.scene), sin_block(editor.scene)
        a.params[0].value = math.pi / 2
        Edge(editor.scene, a.outputSockets[0], b.inputSockets[0])
        assert b.eval() == pytest.approx(1.0)
        editor.scene.isModified = False
    assert not BLOCKS
    session.close()


def test_every_advertised_operation_executes_on_valid_scalars():
    module = load_plugin("nodedge-numerics", "nodedge_numerics")
    session = PluginSession()
    session.activate(module.plugin())
    registry = collect_components(session)
    context = ExecutionContext("test", CancellationToken())
    for name in module.UNARY:
        _, executor = registry.resolve(f"numerics.{name}", "1")
        value = 2.0 if name == "arccosh" else 0.5
        result = executor({"value": value}, {}, context)["result"]
        assert type(result) is float and math.isfinite(result), name
    for name in module.BINARY:
        _, executor = registry.resolve(f"numerics.{name}", "1")
        result = executor({"left": 0.5, "right": 2.0}, {}, context)["result"]
        assert type(result) is (bool if name in module.PREDICATES else float), name
    assert session.close() == ()


def test_vector_components_validate_shapes_and_nonfinite_values():
    session = PluginSession()
    session.activate(load_plugin("nodedge-numerics", "nodedge_numerics").plugin())
    registry = collect_components(session)
    types = TypeRegistry()
    for spec in registry.types:
        types.register(spec)
    types.validate_value("numerics.vector", [1.0, 2.0, 3.0])
    types.validate_value("numerics.vector", [])
    for invalid in ([1.0, float("nan")], [[1.0]], [True]):
        with pytest.raises(ValueError):
            types.validate_value("numerics.vector", invalid)
    context = ExecutionContext("test", CancellationToken())
    _, source = registry.resolve("numerics.vector_constant", "1")
    assert source({}, {"values": "[1, 4, 9]"}, context) == {"result": [1.0, 4.0, 9.0]}
    for invalid in ("not json", "[1, true]", "[NaN]"):
        with pytest.raises(ValueError):
            source({}, {"values": invalid}, context)
    _, root = registry.resolve("numerics.vector_sqrt", "1")
    assert root({"value": [1, 4, 9]}, {}, context) == {"result": [1.0, 2.0, 3.0]}
    _, compare = registry.resolve("numerics.vector_greater", "1")
    assert compare({"left": [1, 3], "right": [2, 2]}, {}, context) == {
        "result": [False, True]
    }
    with pytest.raises(ValueError, match="shapes"):
        compare({"left": [1, 2], "right": [1]}, {}, context)
    with pytest.raises(FloatingPointError):
        root({"value": [1, -1]}, {}, context)
    assert session.close() == ()


def test_variable_shapes_remain_rectangular_and_units_do_not_convert():
    types = TypeRegistry()
    types.register(TypeDescriptor("test.dynamic", kind="array", shape=(-1, -1)))
    types.register(TypeDescriptor("test.empty", kind="array", shape=(0,)))
    types.validate_value("test.dynamic", [[1, 2], [3, 4]])
    types.validate_value("test.empty", [])
    with pytest.raises(ValueError, match="rectangular"):
        types.validate_value("test.dynamic", [[1], [2, 3]])
    with pytest.raises(ValueError, match="shape"):
        types.validate_value("test.empty", [1])
    types.register(
        TypeDescriptor(
            "test.metres", kind="array", shape=(-1,), unit="m", dimension="length"
        )
    )
    types.register(TypeDescriptor("test.unitless", kind="array", shape=(-1,)))
    assert not types.compatible("test.metres", "test.unitless")


def test_vector_graph_executes_headless_and_in_editor(qtbot):
    from nodedge.adapters.plugin_blocks import editor_blocks
    from nodedge.blocks.block_config import BLOCKS
    from nodedge.edge import Edge
    from nodedge.graph_adapter import graph_from_scene
    from nodedge.mdi_widget import MdiWidget

    session = PluginSession()
    session.activate(load_plugin("nodedge-numerics", "nodedge_numerics").plugin())
    registry = collect_components(session)
    types = TypeRegistry()
    for spec in registry.types:
        types.register(spec)
    with editor_blocks(registry) as errors:
        assert not errors
        editor = MdiWidget()
        qtbot.addWidget(editor)
        constant = next(
            cls for cls in BLOCKS.values() if cls.operationTitle == "Vector Constant"
        )
        sqrt = next(
            cls for cls in BLOCKS.values() if cls.operationTitle == "Vector Sqrt"
        )
        source, root = constant(editor.scene), sqrt(editor.scene)
        source.params[0].value = "[1, 4, 9]"
        Edge(editor.scene, source.outputSockets[0], root.inputSockets[0])
        assert root.eval() == [1.0, 2.0, 3.0]
        graph = graph_from_scene(editor.scene)
        executors = ExecutorRegistry()
        for descriptor, executor in registry.components:
            executors.register(descriptor.id, executor)
        for node in graph.nodes.values():
            registry.resolve(node.descriptor_id, "1")[0].validate_node(node)
        result = run_workflow(graph, RunPlan.for_graph(graph), executors, types)
        assert result.status == "completed", result.errors
        assert result.outputs[f"legacy:port:{root.outputSockets[0].id}"] == [
            1.0,
            2.0,
            3.0,
        ]
        editor.scene.isModified = False
    assert session.close() == ()


def test_every_vector_operation_runs_and_reports_declared_type():
    module = load_plugin("nodedge-numerics", "nodedge_numerics")
    session = PluginSession()
    session.activate(module.plugin())
    registry = collect_components(session)
    types = TypeRegistry()
    for spec in registry.types:
        types.register(spec)
    context = ExecutionContext("test", CancellationToken())
    for name in module.UNARY:
        descriptor, executor = registry.resolve(f"numerics.vector_{name}", "1")
        values = [2.0, 3.0] if name == "arccosh" else [0.5, 0.75]
        result = executor({"value": values}, {}, context)["result"]
        types.validate_value(descriptor.ports[-1].type_id, result)
        assert len(result) == len(values), name
    for name in module.BINARY:
        descriptor, executor = registry.resolve(f"numerics.vector_{name}", "1")
        result = executor({"left": [0.5, 1.0], "right": [2.0, 2.0]}, {}, context)[
            "result"
        ]
        types.validate_value(descriptor.ports[-1].type_id, result)
        assert len(result) == 2, name
    assert session.close() == ()


def test_plugin_type_registration_collisions_are_isolated():
    from nodedge.core.components import ComponentRegistry
    from nodedge.core.plugins import API_VERSION, Plugin

    module = load_plugin("nodedge-numerics", "nodedge_numerics")
    session = PluginSession()
    session.activate(module.plugin())
    cleaned = []
    other = Plugin(
        "example.copy",
        API_VERSION,
        lambda ctx: ctx.components.register_type(module.VECTOR),
        lambda: cleaned.append(True),
    )
    with pytest.raises(ValueError, match="Duplicate plugin type"):
        session.activate(other)
    assert cleaned == [True]
    assert session.active_ids == ("numerics.components",)
    with pytest.raises(ValueError, match="namespaced"):
        ComponentRegistry().register_type(TypeDescriptor("float"))
    assert session.close() == ()
