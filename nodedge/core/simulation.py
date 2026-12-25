"""Time-domain plugin contracts and a synchronous, clock-owning graph adapter."""

from dataclasses import dataclass
from graphlib import TopologicalSorter, CycleError
from math import isfinite
from random import Random
import re
from typing import Callable

from .components import ComponentDescriptor
from .graph import PortDirection
from .persistence import project_from_dict
from .validation import require_valid
from .providers import Provider, ExternalConfig


@dataclass(frozen=True)
class Solver:
    id: str
    version: str
    advance: Callable  # (rhs, time, state tuple, dt) -> state tuple


@dataclass(frozen=True)
class Dynamic:
    """One scalar output. Stateful blocks expose their current state as output."""

    descriptor: ComponentDescriptor
    mode: str  # algebraic, continuous derivative, or discrete next state
    evaluate: Callable  # (time, named inputs, current state, parameters) -> float
    initialize: Callable | None = None  # (parameters, seeded RNG) -> float
    unit: str = ""


class SimulationRegistry:
    def __init__(self):
        self.solvers = {}
        self.blocks = {}
        self.examples = {}
        self.providers = {}

    def runtime(self, provider: Provider):
        if not isinstance(provider, Provider) or provider.id.startswith("nodedge."):
            raise ValueError("Invalid or reserved runtime provider")
        self._insert(self.providers, provider.id, provider)

    def provider(self, key):
        if key not in self.providers:
            raise ValueError(f"Unavailable runtime: {key}")
        return self.providers[key]

    def _insert(self, table, key, value):
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+", key)
            or key in table
        ):
            raise ValueError(f"Invalid or duplicate simulation ID {key}")
        table[key] = value

    def solver(self, solver):
        if (
            not isinstance(solver, Solver)
            or not isinstance(solver.version, str)
            or not solver.version
            or not callable(solver.advance)
        ):
            raise ValueError("Invalid solver")
        self._insert(self.solvers, solver.id, solver)

    def block(self, block):

        d = block.descriptor
        if (
            not isinstance(d, ComponentDescriptor)
            or d.capabilities != ("simulation",)
            or block.mode not in ("continuous", "discrete", "algebraic")
            or not callable(block.evaluate)
            or (block.mode != "algebraic" and not callable(block.initialize))
            or sum(p.direction == PortDirection.OUTPUT for p in d.ports) != 1
            or any(
                p.type_id != "float"
                or (p.direction == PortDirection.INPUT and p.allow_multiple)
                for p in d.ports
            )
        ):
            raise ValueError(
                "Expected a simulation descriptor with single-source float inputs and one float output"
            )
        self._insert(self.blocks, d.id, block)

    def example(self, key, factory):
        if not callable(factory):
            raise ValueError("Expected a project factory")
        self._insert(self.examples, key, factory)

    def check(self, other):
        for name in ("solvers", "blocks", "examples", "providers"):
            if getattr(self, name).keys() & getattr(other, name).keys():
                raise ValueError(f"Duplicate simulation {name}")

    def merge(self, other):
        self.check(other)
        for name in ("solvers", "blocks", "examples", "providers"):
            getattr(self, name).update(getattr(other, name))

    def select(self, config):
        """Pass only the trusted callbacks needed by this graph to the worker."""
        selected = SimulationRegistry()
        if isinstance(config, ExternalConfig):
            selected.runtime(self.provider(config.runtime))
            return selected
        try:
            selected.solver(self.solvers[config.solver])
            for key in dict.fromkeys(
                n["descriptor_id"] for n in config.project["graph"]["nodes"]
            ):
                selected.block(self.blocks[key])
        except KeyError as exc:
            raise ValueError(f"Unavailable simulation contribution {exc}") from exc
        return selected


def finite(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f"Expected a finite scalar, got {value!r}")
    return float(value)


@dataclass(frozen=True)
class RunConfig:
    project: dict
    solver: str
    dt: float = 0.01
    steps: int = 1000
    seed: int = 0
    realtime: bool = False

    def __post_init__(self):
        if (
            type(self.steps) is not int
            or not 1 <= self.steps <= 10_000_000
            or not 0 < finite(self.dt) <= 86400
        ):
            raise ValueError("Invalid simulation step or count")
        if type(self.seed) is not int or type(self.realtime) is not bool:
            raise ValueError("Invalid seed or pacing")


class Model:
    """Compile feedback across stored state, rejecting instantaneous cycles."""

    def __init__(self, registry, config):
        self.config = config
        self.solver = registry.solvers[config.solver]
        self.index = 0
        self.blocks = {}
        self.params = {}
        self.inputs = {}
        self.state = {}
        self.units = {}
        rng = Random(config.seed)
        project = project_from_dict(config.project)
        graph = project.graph
        require_valid(graph, project.types, "structural")
        if not graph.nodes:
            raise ValueError("Empty simulation graph")
        owners = {p.id: n.id for n in graph.nodes.values() for p in n.ports}
        links = {
            e.target_port_id: owners[e.source_port_id]
            for e in graph.connections.values()
        }
        dependencies = {}
        for node in graph.nodes.values():
            key = node.id
            block = registry.blocks[node.descriptor_id]
            self.blocks[key] = block
            params = block.descriptor.validate_node(node)
            self.params[key] = params
            self.units[key] = project.metadata.get("signal_units", {}).get(
                key, block.unit
            )
            if not isinstance(self.units[key], str):
                raise ValueError("Invalid signal unit")
            sources = {}
            for port in node.ports:
                if port.direction == PortDirection.INPUT:
                    if port.id not in links:
                        raise ValueError(f"Missing input {key}.{port.descriptor_id}")
                    sources[port.descriptor_id] = links[port.id]
            self.inputs[key] = sources
            if block.mode == "algebraic":
                dependencies[key] = set(sources.values())
            else:
                dependencies[key] = set()
                self.state[key] = finite(block.initialize(dict(params), rng))
        try:
            self.order = tuple(TopologicalSorter(dependencies).static_order())
        except CycleError as exc:
            raise ValueError("Algebraic loop requires a stateful block") from exc
        self.continuous = tuple(
            k for k in self.state if self.blocks[k].mode == "continuous"
        )

    @property
    def time(self):
        return self.index * self.config.dt

    def _evaluate(self, key, t, values):
        inputs = {name: values[source] for name, source in self.inputs[key].items()}
        return finite(
            self.blocks[key].evaluate(
                t, inputs, values.get(key), dict(self.params[key])
            )
        )

    def outputs(self, t, state):
        values = dict(state)
        for key in self.order:
            if key not in state:
                values[key] = self._evaluate(key, t, values)
        return values

    def sample(self):
        return self.outputs(self.time, self.state)

    def rhs(self, t, y):
        state = {**self.state, **dict(zip(self.continuous, y, strict=True))}
        values = self.outputs(t, state)
        return tuple(self._evaluate(k, t, values) for k in self.continuous)

    def step(self):
        if self.index >= self.config.steps:
            raise ValueError("End of simulation")
        previous = self.sample()
        updated = {
            k: self._evaluate(k, self.time, previous)
            for k in self.state
            if self.blocks[k].mode == "discrete"
        }
        if self.continuous:
            y = tuple(self.state[k] for k in self.continuous)
            result = self.solver.advance(self.rhs, self.time, y, self.config.dt)
            updated.update(
                {k: finite(v) for k, v in zip(self.continuous, result, strict=True)}
            )
        self.state = updated
        self.index += 1
        return self.sample()

    def change(self, key, name, value):
        if key not in self.blocks or self.blocks[key].mode != "algebraic":
            raise ValueError("Only algebraic parameters can be updated while paused")
        self.params[key] = self.blocks[key].descriptor.configure(
            {**self.params[key], name: value}
        )
