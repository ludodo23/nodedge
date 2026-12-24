"""Exercise the installed example plugin and host wheel outside the checkout."""

import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from nodedge.core.execution import ExecutorRegistry, RunPlan, run_workflow
from nodedge.core.graph import (
    Connection,
    GraphModel,
)
from nodedge.core.persistence import Project, save_project
from nodedge.core.plugins import PluginSession, collect_components, discover_plugins


def main():
    session = PluginSession()
    assert (
        discover_plugins(
            session, {"example_scale", "nodedge_basic", "nodedge_numerics"}
        )
        == {}
    )
    registry = collect_components(session)
    descriptor, executor = registry.resolve("example.scale", "1")
    constant_descriptor, constant_executor = registry.resolve("basic.constant", "1")
    source = constant_descriptor.instantiate(value=4.0)
    scale = descriptor.instantiate(factor=3.5)
    graph = GraphModel()
    graph.add_node(source)
    graph.add_node(scale)
    graph.add_connection(Connection(source.ports[0].id, scale.ports[0].id))
    executors = ExecutorRegistry()
    executors.register("basic.constant", constant_executor)
    executors.register(descriptor.id, executor)
    result = run_workflow(graph, RunPlan.for_graph(graph), executors)
    assert result.status == "completed" and result.outputs[scale.ports[1].id] == 14
    assert not any(name.startswith("PySide6") for name in sys.modules)
    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory) / "project.json"
        save_project(Project(graph), project)
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "nodedge.core",
                "run",
                str(project),
                "--mode",
                "workflow",
                "--trust-plugin",
                "example_scale",
                "--trust-plugin",
                "nodedge_basic",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(result.stdout)["outputs"][scale.ports[1].id] == 14
        add_descriptor, _ = registry.resolve("basic.add", "1")
        left = constant_descriptor.instantiate(value=2)
        right = constant_descriptor.instantiate(value=3)
        add = add_descriptor.instantiate()
        basic_graph = GraphModel()
        for item in (left, right, add):
            basic_graph.add_node(item)
        basic_graph.add_connection(Connection(left.ports[0].id, add.ports[0].id))
        basic_graph.add_connection(Connection(right.ports[0].id, add.ports[1].id))
        save_project(Project(basic_graph), project)
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "nodedge.core",
                "run",
                str(project),
                "--mode",
                "workflow",
                "--trust-plugin",
                "nodedge_basic",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(result.stdout)["outputs"][add.ports[-1].id] == 5
        sqrt_descriptor, _ = registry.resolve("numerics.sqrt", "1")
        root = sqrt_descriptor.instantiate()
        square_source = constant_descriptor.instantiate(value=4)
        numeric_graph = GraphModel()
        numeric_graph.add_node(square_source)
        numeric_graph.add_node(root)
        numeric_graph.add_connection(
            Connection(square_source.ports[0].id, root.ports[0].id)
        )
        save_project(Project(numeric_graph), project)
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "nodedge.core",
                "run",
                str(project),
                "--mode",
                "workflow",
                "--trust-plugin",
                "nodedge_basic",
                "--trust-plugin",
                "nodedge_numerics",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(result.stdout)["outputs"][root.ports[-1].id] == 2
        from nodedge.core.types import TypeRegistry

        vector_constant, _ = registry.resolve("numerics.vector_constant", "1")
        vector_sqrt, _ = registry.resolve("numerics.vector_sqrt", "1")
        vector_source = vector_constant.instantiate(values="[1, 4, 9]")
        vector_result = vector_sqrt.instantiate()
        vector_graph = GraphModel()
        vector_graph.add_node(vector_source)
        vector_graph.add_node(vector_result)
        vector_graph.add_connection(
            Connection(vector_source.ports[0].id, vector_result.ports[0].id)
        )
        vector_types = TypeRegistry()
        for item in registry.types:
            vector_types.register(item)
        save_project(Project(vector_graph, types=vector_types), project)
        command = [
            sys.executable,
            "-I",
            "-m",
            "nodedge.core",
            "run",
            str(project),
            "--mode",
            "workflow",
            "--trust-plugin",
            "nodedge_numerics",
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        assert json.loads(result.stdout)["outputs"][vector_result.ports[-1].id] == [
            1,
            2,
            3,
        ]
        content = json.loads(project.read_text())
        for item in content["types"]:
            if item["id"] == "numerics.vector":
                item["unit"], item["dimension"] = "m", "length"
        project.write_text(json.dumps(content))
        rejected = subprocess.run(command, capture_output=True, text=True)
        assert (
            rejected.returncode != 0 and "Incompatible plugin type" in rejected.stderr
        )
    from PySide6.QtWidgets import QApplication
    from nodedge.adapters.plugin_blocks import editor_blocks
    from nodedge.blocks.block_config import BLOCKS
    from nodedge.mdi_window import MdiWindow

    app = QApplication([])
    kinds, factory = registry.widgets["example.lcd"]
    display = factory(None)
    display.setValue(14)
    display.show()
    app.processEvents()
    assert "number" in kinds and display.value() == 14 and not display.grab().isNull()
    display.close()
    with editor_blocks(registry) as errors:
        assert not errors, errors
        cls = next(
            block for block in BLOCKS.values() if block.operationTitle == "Scale"
        )
        window = MdiWindow()
        scene = window.newFile().widget().scene
        block = cls(scene)
        block.params[0].value = 3.5
        saved = block.serialize()
        restored = cls(scene)
        restored.deserialize(saved)
        assert restored.params[0].value == 3.5
        from nodedge.edge import Edge

        basic = next(
            block for block in BLOCKS.values() if block.operationTitle == "Constant"
        )
        sine = next(block for block in BLOCKS.values() if block.operationTitle == "Sin")
        start, end = basic(scene), sine(scene)
        start.params[0].value = math.pi / 2
        Edge(scene, start.outputSockets[0], end.inputSockets[0])
        assert abs(end.eval() - 1.0) < 1e-12
        vector = next(
            block
            for block in BLOCKS.values()
            if block.operationTitle == "Vector Constant"
        )
        vector_sqrt = next(
            block for block in BLOCKS.values() if block.operationTitle == "Vector Sqrt"
        )
        v, root = vector(scene), vector_sqrt(scene)
        v.params[0].value = "[1, 4, 9]"
        Edge(scene, v.outputSockets[0], root.inputSockets[0])
        assert root.eval() == [1.0, 2.0, 3.0]
        restored_root = vector_sqrt(scene)
        restored_root.deserialize(root.serialize())
        scene.isModified = False
        app.processEvents()
        window.close()
    assert session.close() == ()
    print("Installed plugin discovery, headless workflow and Qt block verified")


if __name__ == "__main__":
    main()
