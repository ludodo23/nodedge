"""Exercise the installed example plugin and host wheel outside the checkout."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from nodedge.core.execution import ExecutorRegistry, RunPlan, run_workflow
from nodedge.core.graph import (
    Connection,
    GraphModel,
    NodeInstance,
    PortDirection,
    PortInstance,
)
from nodedge.core.persistence import Project, save_project
from nodedge.core.plugins import PluginSession, collect_components, discover_plugins


def main():
    session = PluginSession()
    assert discover_plugins(session, {"example_scale"}) == {}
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
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(result.stdout)["outputs"][scale.ports[1].id] == 14
    from PySide6.QtWidgets import QApplication
    from nodedge.adapters.plugin_blocks import editor_blocks
    from nodedge.blocks.block_config import BLOCKS
    from nodedge.mdi_window import MdiWindow

    app = QApplication([])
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
        scene.isModified = False
        app.processEvents()
        window.close()
    assert session.close() == ()
    print("Installed plugin discovery, headless workflow and Qt block verified")


if __name__ == "__main__":
    main()
