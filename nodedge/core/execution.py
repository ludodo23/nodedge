"""Synchronous headless DAG execution with explicit trusted executor registration."""

from copy import deepcopy
from dataclasses import dataclass, field, replace
from threading import Event
from typing import Any, Callable, Mapping

from .graph import GraphModel, NodeInstance, PortDirection
from .persistence import graph_from_dict, graph_to_dict
from .types import TypeRegistry
from .validation import dependencies, require_valid, topological_order


class CancelledError(Exception):
    pass


class CancellationToken:
    """Cooperative cancellation; executors may poll between long operations."""

    def __init__(self) -> None:
        self._event = Event()

    def cancel(self) -> None:
        self._event.set()

    def check(self) -> None:
        if self._event.is_set():
            raise CancelledError("Execution cancelled")


@dataclass(frozen=True)
class ExecutionContext:
    node_id: str
    cancellation: CancellationToken


Executor = Callable[
    [Mapping[str, Any], Mapping[str, Any], ExecutionContext], Mapping[str, Any]
]


class ExecutorRegistry:
    """Registration is application code; project files cannot name imports."""

    def __init__(self) -> None:
        self._executors: dict[str, Executor] = {}
        self.revision = 0

    def register(self, descriptor_id: str, executor: Executor) -> None:
        if descriptor_id in self._executors:
            raise ValueError(f"Executor already registered: {descriptor_id}")
        self._executors[descriptor_id] = executor
        self.revision += 1

    def get(self, descriptor_id: str) -> Executor:
        try:
            return self._executors[descriptor_id]
        except KeyError:
            raise ValueError(f"No executor registered for {descriptor_id}") from None


@dataclass(frozen=True)
class ExecutionError:
    node_id: str
    exception_type: str
    message: str


@dataclass
class RunResult:
    status: str = "completed"
    outputs: dict[str, Any] = field(default_factory=dict)  # port instance IDs
    executed: list[str] = field(default_factory=list)
    errors: list[ExecutionError] = field(default_factory=list)


@dataclass(frozen=True)
class RunPlan:
    """An explicit dependency-closed node sequence and optional output selection."""

    node_ids: tuple[str, ...]
    output_port_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "node_ids", tuple(self.node_ids))
        object.__setattr__(self, "output_port_ids", tuple(self.output_port_ids))

    @classmethod
    def for_graph(cls, graph: GraphModel) -> "RunPlan":
        return cls(topological_order(graph))


def _snapshot(graph: GraphModel) -> GraphModel:
    return graph_from_dict(deepcopy(graph_to_dict(graph)))


def _validate_execution(
    graph: GraphModel, registry: ExecutorRegistry, types: TypeRegistry
) -> None:
    require_valid(graph, types)
    for node in graph.nodes.values():
        names = [p.descriptor_id for p in node.ports]
        if len(set(names)) != len(names):
            raise ValueError(f"Node {node.id} requires unique port descriptor IDs")
        registry.get(node.descriptor_id)


def _execute_node(
    graph: GraphModel,
    node: NodeInstance,
    registry: ExecutorRegistry,
    types: TypeRegistry,
    values: Mapping[str, Any],
    token: CancellationToken,
) -> dict[str, Any]:
    token.check()
    inputs: dict[str, Any] = {}
    for port in node.ports:
        if port.direction != PortDirection.INPUT:
            continue
        incoming = [
            edge.source_port_id
            for edge in graph.connections.values()
            if edge.target_port_id == port.id
        ]
        if not incoming:
            raise ValueError(f"Input {node.id}/{port.descriptor_id} is unconnected")
        for source in incoming:
            types.validate_value(port.type_id, values[source])
        inputs[port.descriptor_id] = (
            [deepcopy(values[p]) for p in incoming]
            if port.allow_multiple
            else deepcopy(values[incoming[0]])
        )
    # Executors receive copies: mutations never modify the graph or cached inputs.
    outputs = registry.get(node.descriptor_id)(
        inputs, deepcopy(dict(node.parameters)), ExecutionContext(node.id, token)
    )
    token.check()
    ports = [p for p in node.ports if p.direction == PortDirection.OUTPUT]
    if not isinstance(outputs, Mapping) or set(outputs) != {
        p.descriptor_id for p in ports
    }:
        raise ValueError(
            f"Executor {node.descriptor_id} must return exactly its declared outputs"
        )
    result = {}
    for port in ports:
        types.validate_value(port.type_id, outputs[port.descriptor_id])
        result[port.id] = deepcopy(outputs[port.descriptor_id])
    return result


class ReactiveDataflow:
    """Cache pure executor results; invalidate changed nodes and their descendants.

    Graph edits are detected at each evaluate call, including in-place parameter
    changes. External state changes require invalidate(). Do not use this engine
    for side-effecting executors: explicit workflows execute every step per run.
    """

    def __init__(
        self,
        graph: GraphModel,
        executors: ExecutorRegistry,
        types: TypeRegistry | None = None,
    ):
        self.graph, self.executors = graph, executors
        self.types = types or TypeRegistry()
        self._previous: GraphModel | None = None
        self._values: dict[str, Any] = {}
        self._dirty: set[str] = set()
        self._revision = -1

    def invalidate(self, node_id: str | None = None) -> None:
        if node_id is None:
            self._dirty.update(self.graph.nodes)
        elif node_id not in self.graph.nodes:
            raise ValueError(f"Unknown node: {node_id}")
        else:
            self._dirty.add(node_id)

    def set_parameters(self, node_id: str, parameters: Mapping[str, Any]) -> None:
        self.graph.replace_node(
            replace(self.graph.nodes[node_id], parameters=deepcopy(dict(parameters)))
        )
        self.invalidate(node_id)

    def evaluate(self, cancellation: CancellationToken | None = None) -> RunResult:
        graph = _snapshot(self.graph)
        _validate_execution(graph, self.executors, self.types)
        order = topological_order(graph)
        _, children = dependencies(graph)
        changed = set(self._dirty) & graph.nodes.keys()
        if self._previous is None or self._revision != self.executors.revision:
            changed.update(graph.nodes)
        else:
            for node_id, node in graph.nodes.items():
                if self._previous.nodes.get(node_id) != node:
                    changed.add(node_id)
            for node_id, node in graph.nodes.items():
                ports = {p.id for p in node.ports}
                old_links = {
                    e
                    for e in self._previous.connections.values()
                    if e.target_port_id in ports
                }
                new_links = {
                    e for e in graph.connections.values() if e.target_port_id in ports
                }
                if old_links != new_links:
                    changed.add(node_id)
        pending = list(changed)
        for node_id in pending:
            for child in children[node_id]:
                if child not in changed:
                    changed.add(child)
                    pending.append(child)
        dirty_ports = {p.id for n in changed for p in graph.nodes[n].ports}
        self._values = {
            p: v
            for p, v in self._values.items()
            if p in graph.ports and p not in dirty_ports
        }
        self._dirty = changed
        self._previous = graph
        self._revision = self.executors.revision
        token, result = cancellation or CancellationToken(), RunResult()
        for node_id in order:
            try:
                token.check()
                if node_id in self._dirty:
                    self._values.update(
                        _execute_node(
                            graph,
                            graph.nodes[node_id],
                            self.executors,
                            self.types,
                            self._values,
                            token,
                        )
                    )
                    self._dirty.remove(node_id)
                    result.executed.append(node_id)
            except CancelledError:
                result.status = "cancelled"
                break
            except Exception as error:
                result.status = "failed"
                result.errors.append(
                    ExecutionError(node_id, type(error).__name__, str(error))
                )
                break
        result.outputs = deepcopy(self._values)
        return result


def run_workflow(
    graph: GraphModel,
    plan: RunPlan,
    executors: ExecutorRegistry,
    types: TypeRegistry | None = None,
    cancellation: CancellationToken | None = None,
) -> RunResult:
    """Validate the entire plan before side effects; stop at the first error."""
    graph, types = _snapshot(graph), types or TypeRegistry()
    require_valid(graph, types, "workflow")
    parents, _ = dependencies(graph)
    seen: set[str] = set()
    for node_id in plan.node_ids:
        if node_id not in graph.nodes or node_id in seen:
            raise ValueError(f"Unknown or repeated plan node: {node_id}")
        if not parents[node_id] <= seen:
            raise ValueError(f"Plan must schedule dependencies before {node_id}")
        executors.get(graph.nodes[node_id].descriptor_id)
        names = [p.descriptor_id for p in graph.nodes[node_id].ports]
        if len(set(names)) != len(names):
            raise ValueError(f"Node {node_id} requires unique port descriptor IDs")
        seen.add(node_id)
    available = {
        p.id
        for n in seen
        for p in graph.nodes[n].ports
        if p.direction == PortDirection.OUTPUT
    }
    if not set(plan.output_port_ids) <= available:
        raise ValueError("Plan outputs must belong to scheduled output ports")
    token, result = cancellation or CancellationToken(), RunResult()
    values: dict[str, Any] = {}
    for node_id in plan.node_ids:
        try:
            token.check()
            values.update(
                _execute_node(
                    graph, graph.nodes[node_id], executors, types, values, token
                )
            )
            result.executed.append(node_id)
        except CancelledError:
            result.status = "cancelled"
            break
        except Exception as error:
            result.status = "failed"
            result.errors.append(
                ExecutionError(node_id, type(error).__name__, str(error))
            )
            break
    result.outputs = deepcopy(
        {
            p: v
            for p, v in values.items()
            if not plan.output_port_ids or p in plan.output_port_ids
        }
    )
    return result
