"""Declarative, Qt-independent component descriptors and registry."""

from dataclasses import dataclass
from math import isfinite
import re
from typing import Any

from .graph import NodeInstance, PortDirection, PortInstance
from .types import TypeDescriptor

_ID = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")
_NAME = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True)
class Parameter:
    name: str
    kind: str
    default: Any
    minimum: float | None = None
    maximum: float | None = None
    unit: str | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not _NAME.fullmatch(self.name):
            raise ValueError("Invalid parameter name")
        if self.kind not in ("number", "integer", "boolean", "string"):
            raise ValueError(f"Unsupported parameter type {self.kind}")
        for bound in (self.minimum, self.maximum):
            if bound is not None and (
                self.kind not in ("number", "integer")
                or type(bound) not in (int, float)
                or not isfinite(bound)
            ):
                raise ValueError("Invalid parameter bound")
        if (
            self.minimum is not None
            and self.maximum is not None
            and self.minimum > self.maximum
        ):
            raise ValueError("Invalid parameter range")
        if self.unit is not None and (
            not isinstance(self.unit, str) or not self.unit.strip()
        ):
            raise ValueError("Invalid unit")
        self.validate(self.default)

    def validate(self, value):
        kinds = {
            "number": (int, float),
            "integer": (int,),
            "boolean": (bool,),
            "string": (str,),
        }
        if type(value) not in kinds[self.kind]:
            raise ValueError(f"{self.name}: expected {self.kind}")
        if self.kind in ("number", "integer"):
            if (
                not isfinite(value)
                or (self.minimum is not None and value < self.minimum)
                or (self.maximum is not None and value > self.maximum)
            ):
                raise ValueError(f"{self.name}: outside allowed range")
        return value


@dataclass(frozen=True)
class Port:
    name: str
    direction: PortDirection
    type_id: str = "float"
    allow_multiple: bool = False

    def __post_init__(self):
        if not isinstance(self.name, str) or not _NAME.fullmatch(self.name):
            raise ValueError("Invalid port name")
        object.__setattr__(self, "direction", PortDirection(self.direction))
        if not isinstance(self.type_id, str) or not self.type_id:
            raise ValueError("Invalid port type")
        if type(self.allow_multiple) is not bool:
            raise ValueError("Invalid port cardinality")


@dataclass(frozen=True)
class ComponentDescriptor:
    id: str
    version: str
    title: str
    ports: tuple[Port, ...]
    parameters: tuple[Parameter, ...] = ()
    capabilities: tuple[str, ...] = ("workflow", "reactive")
    documentation: str = ""

    def __post_init__(self):
        if (
            not isinstance(self.id, str)
            or not _ID.fullmatch(self.id)
            or self.id.split(".")[0] in ("core", "nodedge", "legacy", "numpy")
        ):
            raise ValueError("Invalid or reserved component ID")
        if (
            not isinstance(self.version, str)
            or not self.version
            or not isinstance(self.title, str)
            or not self.title
        ):
            raise ValueError("Component version and title are required")
        if not isinstance(self.documentation, str):
            raise ValueError("Invalid documentation")
        if not isinstance(self.ports, tuple) or not all(
            isinstance(p, Port) for p in self.ports
        ):
            raise ValueError("Invalid ports")
        if not isinstance(self.parameters, tuple) or not all(
            isinstance(p, Parameter) for p in self.parameters
        ):
            raise ValueError("Invalid parameters")
        if len({p.name for p in self.ports}) != len(self.ports) or len(
            {p.name for p in self.parameters}
        ) != len(self.parameters):
            raise ValueError("Duplicate port or parameter")
        if not self.capabilities or set(self.capabilities) - {
            "workflow",
            "reactive",
            "simulation",
        }:
            raise ValueError("Invalid capabilities")

    def configure(self, values):
        if set(values) - {p.name for p in self.parameters}:
            raise ValueError("Unknown component parameter")
        return {
            p.name: p.validate(values.get(p.name, p.default)) for p in self.parameters
        }

    def validate_node(self, node):
        if node.descriptor_id != self.id:
            raise ValueError(f"{self.id}: wrong component ID")
        expected = tuple(
            (p.name, p.direction, p.type_id, p.allow_multiple) for p in self.ports
        )
        actual = tuple(
            (p.descriptor_id, p.direction, p.type_id, p.allow_multiple)
            for p in node.ports
        )
        if actual != expected:
            raise ValueError(f"{self.id}: incompatible port schema")
        values = dict(node.parameters)
        if values.pop("__component_version__", None) != self.version:
            raise ValueError(f"{self.id}: incompatible or missing component version")
        return self.configure(values)

    def instantiate(self, **parameters):
        return NodeInstance(
            self.id,
            title=self.title,
            ports=tuple(
                PortInstance(
                    p.name,
                    p.direction,
                    type_id=p.type_id,
                    allow_multiple=p.allow_multiple,
                )
                for p in self.ports
            ),
            parameters={
                **self.configure(parameters),
                "__component_version__": self.version,
            },
        )


class ComponentRegistry:
    def __init__(self):
        self._items = {}
        self._types = {}
        from .simulation import SimulationRegistry

        self.simulation = SimulationRegistry()
        self._widgets = {}

    def register_widget(self, name, kinds, factory):
        """Register a lazy read-only view factory without importing Qt."""
        if (
            not isinstance(name, str)
            or not _ID.fullmatch(name)
            or name.startswith("panel.")
            or name in self._widgets
            or not isinstance(kinds, tuple)
            or not kinds
            or set(kinds) - {"number", "integer", "boolean", "string"}
            or not callable(factory)
        ):
            raise ValueError(f"Invalid or duplicate widget: {name}")
        self._widgets[name] = (kinds, factory)

    @property
    def widgets(self):
        return self._widgets.copy()

    def register_type(self, descriptor):
        if (
            not isinstance(descriptor, TypeDescriptor)
            or not _ID.fullmatch(descriptor.id)
            or descriptor.id.split(".")[0] in ("core", "nodedge", "legacy", "numpy")
        ):
            raise ValueError("Plugin types need a non-reserved namespaced ID")
        if descriptor.id in self._types:
            raise ValueError(f"Type already registered: {descriptor.id}")
        self._types[descriptor.id] = descriptor

    @property
    def types(self):
        return tuple(self._types.values())

    def register(self, descriptor, executor):
        if not isinstance(descriptor, ComponentDescriptor) or not callable(executor):
            raise ValueError("Expected descriptor and executor")
        # M1 identifies executors by ID. Reject a second version instead of
        # silently selecting one for a saved graph.
        if descriptor.id in self._items:
            raise ValueError(f"Component already registered: {descriptor.id}")
        self._items[descriptor.id] = (descriptor, executor)

    def resolve(self, component_id, version):
        item = self._items.get(component_id)
        if item is None or item[0].version != version:
            raise ValueError(f"Unavailable component: {component_id}@{version}")
        return item

    @property
    def components(self):
        return tuple(self._items.values())
