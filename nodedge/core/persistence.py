"""Versioned JSON project documents with separate functional and layout sections.

A single atomic replacement commits graph, layout and metadata together, avoiding
partially updated multi-file projects. No project data imports or executes code.
"""

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from .graph import Connection, GraphModel, NodeInstance, PortInstance
from .types import TypeDescriptor, TypeRegistry

SCHEMA_VERSION = 1


@dataclass
class Project:
    graph: GraphModel = field(default_factory=GraphModel)
    layout: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    types: TypeRegistry = field(default_factory=TypeRegistry)


def graph_to_dict(graph: GraphModel) -> dict:
    return {
        "nodes": [
            {
                "id": node.id,
                "descriptor_id": node.descriptor_id,
                "title": node.title,
                "parameters": dict(node.parameters),
                "ports": [asdict(port) for port in node.ports],
            }
            for node in graph.nodes.values()
        ],
        "connections": [asdict(edge) for edge in graph.connections.values()],
    }


def graph_from_dict(data: dict) -> GraphModel:
    if not isinstance(data, dict) or set(data) != {"nodes", "connections"}:
        raise ValueError("Graph requires nodes and connections")
    if not isinstance(data["nodes"], list) or not isinstance(data["connections"], list):
        raise ValueError("Graph nodes and connections must be arrays")
    graph = GraphModel()
    for raw in data["nodes"]:
        node = dict(raw)
        node["ports"] = tuple(PortInstance(**p) for p in raw["ports"])
        graph.add_node(NodeInstance(**node))
    for raw in data["connections"]:
        graph.add_connection(Connection(**raw))
    return graph


def project_to_dict(project: Project) -> dict:
    return {
        "format": "nodedge.project",
        "schema_version": SCHEMA_VERSION,
        "graph": graph_to_dict(project.graph),
        "types": [asdict(t) for t in project.types.descriptors],
        "layout": project.layout,
        "metadata": project.metadata,
    }


def project_from_dict(data: dict) -> Project:
    if not isinstance(data, dict) or data.get("format") != "nodedge.project":
        raise ValueError(
            "Expected a nodedge.project document; migrate legacy scenes first"
        )
    if (
        type(data.get("schema_version")) is not int
        or data["schema_version"] != SCHEMA_VERSION
    ):
        raise ValueError(
            f"Unsupported project schema version: {data.get('schema_version')}"
        )
    if set(data) != {
        "format",
        "schema_version",
        "graph",
        "types",
        "layout",
        "metadata",
    }:
        raise ValueError("Unexpected or missing project fields")
    if not isinstance(data["layout"], dict) or not isinstance(data["metadata"], dict):
        raise ValueError("Layout and metadata must be objects")
    types = TypeRegistry()
    builtins = {t.id: t for t in types.descriptors}
    seen = set()
    for raw in data["types"]:
        descriptor = TypeDescriptor(**raw)
        if descriptor.id in seen:
            raise ValueError(f"Duplicate type: {descriptor.id}")
        seen.add(descriptor.id)
        if descriptor.id in builtins:
            if descriptor != builtins[descriptor.id]:
                raise ValueError(f"Cannot redefine builtin type: {descriptor.id}")
        else:
            types.register(descriptor)
    for descriptor in types.descriptors:
        for _, field_type in descriptor.fields:
            types.get(field_type)
    graph = graph_from_dict(data["graph"])
    for port in graph.ports.values():
        types.get(port.type_id)
    return Project(graph, data["layout"], data["metadata"], types)


def save_project(project: Project, path: str | Path) -> None:
    """Serialize fully before touching the destination; replace on its filesystem."""

    def check_json(value):
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                raise ValueError("JSON object keys must be strings")
            for item in value.values():
                check_json(item)
        elif isinstance(value, list):
            for item in value:
                check_json(item)
        elif value is not None and type(value) not in (str, int, float, bool):
            raise ValueError("Project configuration must use JSON values")

    for node in project.graph.nodes.values():
        check_json(dict(node.parameters))
    check_json(project.layout)
    check_json(project.metadata)
    document = project_to_dict(project)
    project_from_dict(document)
    payload = json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    destination = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_project(path: str | Path) -> Project:
    def reject_constant(value):
        raise ValueError(f"Non-finite JSON number: {value}")

    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    with Path(path).open(encoding="utf-8") as stream:
        data = json.load(
            stream, parse_constant=reject_constant, object_pairs_hook=unique_keys
        )
    return project_from_dict(data)
