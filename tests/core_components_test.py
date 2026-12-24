import importlib.util
from pathlib import Path

import pytest

from nodedge.core.components import (
    ComponentDescriptor,
    ComponentRegistry,
    Parameter,
    Port,
)
from nodedge.core.graph import (
    Connection,
    GraphModel,
    NodeInstance,
    PortDirection,
    PortInstance,
)
from nodedge.core.execution import ExecutorRegistry, RunPlan, run_workflow
from nodedge.core.plugins import PluginSession, collect_components, discover_plugins


def example():
    path = (
        Path(__file__).resolve().parents[1] / "examples/plugins/scale/example_scale.py"
    )
    spec = importlib.util.spec_from_file_location("external_scale", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_descriptor_and_parameter_validation():
    with pytest.raises(ValueError):
        Parameter("factor", "number", 2, 3, 4)
    with pytest.raises(ValueError):
        Parameter("factor", "number", 2, 5, 1)
    with pytest.raises(ValueError):
        Port("bad name", PortDirection.INPUT)
    with pytest.raises(ValueError):
        ComponentDescriptor("core.scale", "1", "Scale", ())
    descriptor = example().DESCRIPTOR
    with pytest.raises(ValueError):
        descriptor.instantiate(factor=float("nan"))
    with pytest.raises(ValueError):
        descriptor.instantiate(unexpected=1)
    registry = ComponentRegistry()
    registry.register(descriptor, example().scale)
    with pytest.raises(ValueError, match="already"):
        registry.register(descriptor, example().scale)
    with pytest.raises(ValueError, match="Unavailable"):
        registry.resolve("example.scale", "2")


def test_discovery_trust_error_isolation_and_headless_execution(monkeypatch):
    module = example()
    loaded = []

    class Entry:
        def __init__(self, name, factory):
            self.name, self.factory = name, factory

        def load(self):
            loaded.append(self.name)
            if self.name == "bad":
                raise RuntimeError("broken")
            return self.factory

    entries = [
        Entry("example_scale", module.plugin),
        Entry("bad", None),
        Entry("untrusted", module.plugin),
    ]
    monkeypatch.setattr("importlib.metadata.entry_points", lambda **kwargs: entries)
    session = PluginSession()
    errors = discover_plugins(session, {"example_scale", "bad", "missing"})
    assert set(errors) == {"bad", "missing"}
    assert "untrusted" not in loaded
    registry = collect_components(session)
    descriptor, executor = registry.resolve("example.scale", "1")
    source = NodeInstance(
        "core.constant",
        ports=(PortInstance("value", PortDirection.OUTPUT, type_id="float"),),
        parameters={"value": 4.0},
    )
    scale = descriptor.instantiate(factor=3.5)
    graph = GraphModel()
    graph.add_node(source)
    graph.add_node(scale)
    graph.add_connection(Connection(source.ports[0].id, scale.ports[0].id))
    executors = ExecutorRegistry()
    executors.register(
        "core.constant", lambda inputs, params, ctx: {"value": params["value"]}
    )
    executors.register(
        descriptor.id,
        lambda inputs, params, ctx: executor(
            inputs,
            descriptor.configure(
                {k: v for k, v in params.items() if k != "__component_version__"}
            ),
            ctx,
        ),
    )
    result = run_workflow(graph, RunPlan.for_graph(graph), executors)
    assert result.status == "completed", result.errors
    assert result.outputs[scale.ports[1].id] == 14.0
    assert session.close() == ()


def test_generated_block_and_persistence(qtbot):
    from nodedge.adapters.plugin_blocks import editor_blocks
    from nodedge.blocks.block_config import BLOCKS
    from nodedge.mdi_window import MdiWindow

    module = example()
    session = PluginSession()
    session.activate(module.plugin())
    path = (
        Path(__file__).resolve().parents[1] / "plugins/nodedge-basic/nodedge_basic.py"
    )
    spec = importlib.util.spec_from_file_location("test_basic", path)
    basic = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(basic)
    session.activate(basic.plugin())
    with editor_blocks(collect_components(session)) as errors:
        assert not errors
        cls = next(
            block for block in BLOCKS.values() if block.operationTitle == "Scale"
        )
        window = MdiWindow()
        qtbot.addWidget(window)
        window.show()
        subwindow = window.newFile()
        window.mdiArea.setActiveSubWindow(subwindow)
        scene = subwindow.widget().scene
        from nodedge.edge import Edge

        constant_cls = next(
            block for block in BLOCKS.values() if block.operationTitle == "Constant"
        )
        source = constant_cls(scene)
        source.params[0].value = 4.0
        block = cls(scene)
        Edge(scene, source.outputSockets[0], block.inputSockets[0])
        with pytest.raises(ValueError):
            block.params[0].value = 1001.0
        block.params[0].value = 3.5
        assert block.eval() == 14.0
        block.graphicsNode.setSelected(True)
        details = window.sceneItemDetailsWidget
        details.updateParams(block.params)
        factor = details.paramWidgets["factor"]
        assert factor.value() == 3.5
        factor.setValue(-2.0)
        assert block.params[0].value == -2.0
        assert block.isDirty and scene.isModified
        assert block.eval() == -8.0
        factor.setValue(3.5)
        from nodedge.blocks.block_param import BlockParam, BlockParamType

        block.params.append(BlockParam("enabled", False, BlockParamType.Bool))
        details.updateParams(block.params)
        details.paramWidgets["enabled"].setChecked(True)
        assert block.params[-1].value is True
        block.params.pop()
        saved = block.serialize()
        assert saved["component"] == {"id": "example.scale", "version": "1"}
        restored = cls(scene)
        restored.deserialize(saved)
        assert restored.params[0].value == 3.5
        saved["component"]["version"] = "2"
        with pytest.raises(ValueError, match="version"):
            restored.deserialize(saved)
        scene.isModified = False
    assert cls.operationCode not in BLOCKS
    session.close()


def test_duplicate_components_are_isolated():
    module = example()
    session = PluginSession()
    session.activate(module.plugin())
    from nodedge.core.plugins import API_VERSION, Plugin

    cleaned = []
    duplicate = Plugin(
        "example.other",
        API_VERSION,
        lambda context: context.components.register(module.DESCRIPTOR, module.scale),
        lambda: cleaned.append(True),
    )
    with pytest.raises(ValueError, match="Duplicate component"):
        session.activate(duplicate)
    assert cleaned == [True]
    assert session.active_ids == ("example.scale_plugin",)
    session.close()


def test_saved_component_requires_matching_version_and_schema():
    from dataclasses import replace

    descriptor = example().DESCRIPTOR
    node = descriptor.instantiate(factor=3.5)
    assert descriptor.validate_node(node) == {"factor": 3.5}
    for wrong in (
        replace(node, parameters={"factor": 3.5}),
        replace(node, parameters={"factor": 3.5, "__component_version__": "2"}),
        replace(node, ports=node.ports[::-1]),
    ):
        with pytest.raises(ValueError):
            descriptor.validate_node(wrong)
