"""Read inherited scene JSON without loading Qt or legacy Python blocks."""

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .graph import Connection, GraphModel, NodeInstance, PortDirection, PortInstance
from .persistence import Project
from .types import TypeDescriptor, TypeRegistry
from .validation import Diagnostic, validate_graph


@dataclass(frozen=True)
class MigrationResult:
    project: Project
    diagnostics: tuple[Diagnostic, ...]


def migrate_legacy(data: dict) -> MigrationResult:
    """Preserve legacy identities deterministically and retain opaque configuration.

    Invalid complete links fail rather than silently dropping functional data.
    Unfinished dragged links are omitted with a diagnostic. Unsupported operation
    codes remain descriptors; migration never promises an executor for them.
    """
    if "nodes" not in data or "edges" not in data or "schema_version" in data:
        raise ValueError("Expected an unversioned legacy scene")
    graph, types = GraphModel(), TypeRegistry()
    diagnostics = [
        Diagnostic(
            "legacy-migrated",
            "Legacy IDs preserved; execution requires registered executors",
            severity="info",
        )
    ]
    layout: dict[str, Any] = {
        "nodes": {},
        "connections": {},
        "scene": {
            key: deepcopy(data[key])
            for key in ("sceneWidth", "sceneHeight", "elements")
            if key in data
        },
    }
    registered = set()

    def identity(kind, value):
        if type(value) not in (str, int) or value == "":
            raise ValueError(f"Invalid legacy {kind} ID: {value!r}")
        return f"legacy:{kind}:{value}"

    for raw in data["nodes"]:
        node_id = identity("node", raw["id"])
        ports = []
        for direction, key in (
            (PortDirection.INPUT, "inputSockets"),
            (PortDirection.OUTPUT, "outputSockets"),
        ):
            for socket in raw.get(key, []):
                type_id = f"legacy:socket-type:{socket.get('socketType', 0)}"
                if type_id not in registered:
                    # Inherited socket colors do not define scientific semantics.
                    types.register(TypeDescriptor(type_id, kind="any"))
                    registered.add(type_id)
                ports.append(
                    PortInstance(
                        f"{direction.value}:{socket['index']}",
                        direction,
                        id=identity("port", socket["id"]),
                        type_id=type_id,
                        allow_multiple=socket.get("allowMultiEdges", False),
                    )
                )
        parameters = {
            name: deepcopy(param["value"])
            for name, param in raw.get("params", {}).items()
        }
        # Retain content and parameter metadata losslessly, including expressions.
        parameters["legacy_content"] = deepcopy(raw.get("content", {}))
        descriptor = (
            f"legacy:operation:{raw['operationCode']}"
            if "operationCode" in raw
            else "legacy:node"
        )
        graph.add_node(
            NodeInstance(
                descriptor,
                id=node_id,
                title=raw.get("title", ""),
                ports=tuple(ports),
                parameters=parameters,
            )
        )
        layout["nodes"][node_id] = {
            k: deepcopy(raw[k]) for k in ("posX", "posY") if k in raw
        }
    for raw in data["edges"]:
        edge_id = identity("edge", raw["id"])
        if raw.get("source") is None or raw.get("target") is None:
            diagnostics.append(
                Diagnostic(
                    "unfinished-link",
                    "Omitted unfinished dragged link",
                    edge_id,
                    "warning",
                )
            )
            continue
        source, target = (
            identity("port", raw["source"]),
            identity("port", raw["target"]),
        )
        if (
            source in graph.ports
            and graph.ports[source].direction == PortDirection.INPUT
        ):
            source, target = target, source
        graph.add_connection(Connection(source, target, edge_id))
        layout["connections"][edge_id] = {"edgeType": raw.get("edgeType")}
    metadata = {
        "legacy": {
            key: deepcopy(value)
            for key, value in data.items()
            if key not in {"nodes", "edges", "elements", "sceneWidth", "sceneHeight"}
        },
        "legacy_node_data": {
            identity("node", raw["id"]): deepcopy(raw) for raw in data["nodes"]
        },
    }
    diagnostics.extend(validate_graph(graph, types, "structural"))
    diagnostics.append(
        Diagnostic(
            "legacy-types",
            "Legacy socket types are opaque; assign scientific types before typed execution",
            severity="warning",
        )
    )
    return MigrationResult(Project(graph, layout, metadata, types), tuple(diagnostics))
