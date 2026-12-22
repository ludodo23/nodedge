"""Actionable graph diagnostics and deterministic dependency ordering."""

from dataclasses import dataclass

from .graph import GraphModel, PortDirection
from .types import TypeRegistry


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    entity_id: str = ""
    severity: str = "error"


class GraphValidationError(ValueError):
    def __init__(self, diagnostics):
        self.diagnostics = tuple(diagnostics)
        super().__init__("; ".join(d.message for d in self.diagnostics))


def dependencies(graph: GraphModel):
    owners = {p.id: n.id for n in graph.nodes.values() for p in n.ports}
    parents: dict[str, set[str]] = {n: set() for n in graph.nodes}
    children: dict[str, set[str]] = {n: set() for n in graph.nodes}
    for edge in graph.connections.values():
        source, target = owners[edge.source_port_id], owners[edge.target_port_id]
        parents[target].add(source)
        children[source].add(target)
    return parents, children


def topological_order(graph: GraphModel) -> tuple[str, ...]:
    parents, children = dependencies(graph)
    ready = [n for n in graph.nodes if not parents[n]]
    order = []
    for node in ready:
        order.append(node)
        for child in sorted(children[node]):
            parents[child].remove(node)
            if not parents[child]:
                ready.append(child)
    if len(order) != len(graph.nodes):
        blocked = sorted(n for n, incoming in parents.items() if incoming)
        raise GraphValidationError(
            [
                Diagnostic(
                    "cycle",
                    f"Cycle blocks nodes {blocked}; remove feedback for DAG execution",
                )
            ]
        )
    return tuple(order)


def validate_graph(
    graph: GraphModel, types: TypeRegistry | None = None, mode: str = "dataflow"
) -> tuple[Diagnostic, ...]:
    if mode not in {"dataflow", "workflow", "structural"}:
        raise ValueError(f"Unknown execution mode: {mode}")
    types = types or TypeRegistry()
    diagnostics = []
    for port in graph.ports.values():
        try:
            types.get(port.type_id)
        except ValueError as error:
            diagnostics.append(Diagnostic("unknown-type", str(error), port.id))
    links: set[tuple[str, str]] = set()
    counts: dict[str, int] = {}
    for edge in graph.connections.values():
        source, target = (
            graph.ports[edge.source_port_id],
            graph.ports[edge.target_port_id],
        )
        if (
            source.direction != PortDirection.OUTPUT
            or target.direction != PortDirection.INPUT
        ):
            diagnostics.append(
                Diagnostic("direction", "Connect output to input", edge.id)
            )
        pair = (source.id, target.id)
        if pair in links:
            diagnostics.append(
                Diagnostic("duplicate-link", "Remove duplicate link", edge.id)
            )
        links.add(pair)
        for port in (source, target):
            counts[port.id] = counts.get(port.id, 0) + 1
            if counts[port.id] > 1 and not port.allow_multiple:
                diagnostics.append(
                    Diagnostic(
                        "cardinality",
                        f"Port {port.id} permits one link; disconnect extras",
                        port.id,
                    )
                )
        try:
            if not types.compatible(source.type_id, target.type_id):
                diagnostics.append(
                    Diagnostic(
                        "incompatible-type",
                        f"{source.type_id} -> {target.type_id} requires an explicit conversion node",
                        edge.id,
                    )
                )
        except ValueError:
            pass  # Unknown endpoint types already have port diagnostics.
    if mode != "structural":
        try:
            topological_order(graph)
        except GraphValidationError as error:
            diagnostics.extend(error.diagnostics)
    return tuple(diagnostics)


def require_valid(graph, types=None, mode="dataflow"):
    diagnostics = validate_graph(graph, types, mode)
    if diagnostics:
        raise GraphValidationError(diagnostics)
