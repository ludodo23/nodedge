"""Scientific metadata and explicitly registered conversions (no Qt dependency)."""

from dataclasses import dataclass
from math import isfinite
from typing import Any, Callable


@dataclass(frozen=True)
class TypeDescriptor:
    id: str
    kind: str = "scalar"
    dtype: str = "float"
    shape: tuple[int, ...] = ()
    unit: str | None = None
    dimension: str | None = None
    frame: str | None = None
    epoch: str | None = None
    fields: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "shape", tuple(self.shape))
        object.__setattr__(self, "fields", tuple(tuple(f) for f in self.fields))
        if (
            not isinstance(self.id, str)
            or not self.id
            or self.kind not in {"scalar", "array", "record", "any"}
        ):
            raise ValueError("Type requires an ID and a supported kind")
        if self.dtype not in {"float", "int", "bool", "str"}:
            raise ValueError(f"Unsupported scalar dtype: {self.dtype}")
        if any(type(n) is not int or n < -1 for n in self.shape):
            raise ValueError("Shape dimensions must be nonnegative integers or -1")
        if (self.kind == "array") != bool(self.shape):
            raise ValueError("Only arrays require a nonempty shape")
        if self.fields and self.kind != "record":
            raise ValueError("Only records have fields")
        if len(dict(self.fields)) != len(self.fields):
            raise ValueError("Record field names must be unique")
        if any(
            not isinstance(name, str)
            or not name
            or not isinstance(type_id, str)
            or not type_id
            for name, type_id in self.fields
        ):
            raise ValueError("Record fields require nonempty names and type IDs")
        if any(
            value is not None and (not isinstance(value, str) or not value)
            for value in (self.unit, self.dimension, self.frame, self.epoch)
        ):
            raise ValueError("Scientific metadata must be nonempty strings or None")
        if self.unit is not None and not self.dimension:
            raise ValueError("A unit requires an explicit physical dimension")


class TypeRegistry:
    def __init__(self) -> None:
        self._types: dict[str, TypeDescriptor] = {}
        self._conversions: dict[tuple[str, str], Callable[[Any], Any]] = {}
        for descriptor in (
            TypeDescriptor("any", kind="any"),
            TypeDescriptor("float"),
            TypeDescriptor("int", dtype="int"),
            TypeDescriptor("bool", dtype="bool"),
            TypeDescriptor("str", dtype="str"),
        ):
            self.register(descriptor)

    @property
    def descriptors(self) -> tuple[TypeDescriptor, ...]:
        return tuple(self._types.values())

    def register(self, descriptor: TypeDescriptor) -> None:
        if descriptor.id in self._types:
            raise ValueError(f"Type already registered: {descriptor.id}")
        self._types[descriptor.id] = descriptor

    def get(self, type_id: str) -> TypeDescriptor:
        try:
            return self._types[type_id]
        except KeyError:
            raise ValueError(f"Unknown type: {type_id}") from None

    def compatible(self, source: str, target: str) -> bool:
        left, right = self.get(source), self.get(target)
        return (
            left.kind == "any"
            or right.kind == "any"
            or all(
                getattr(left, key) == getattr(right, key)
                for key in (
                    "kind",
                    "dtype",
                    "shape",
                    "unit",
                    "dimension",
                    "frame",
                    "epoch",
                    "fields",
                )
            )
        )

    def register_conversion(
        self, source: str, target: str, convert: Callable[[Any], Any]
    ) -> None:
        left, right = self.get(source), self.get(target)
        if left.kind == "any" or right.kind == "any":
            raise ValueError("Conversions require concrete types")
        if left.dimension != right.dimension:
            raise ValueError("Conversions cannot change physical dimension")
        if (source, target) in self._conversions:
            raise ValueError("Conversion already registered")
        self._conversions[source, target] = convert

    def convert(self, value: Any, source: str, target: str) -> Any:
        """Never used implicitly by a connection; frame/epoch changes need code."""
        self.validate_value(source, value)
        try:
            convert = self._conversions[source, target]
        except KeyError:
            raise ValueError(f"No explicit conversion: {source} -> {target}") from None
        result = convert(value)
        self.validate_value(target, result)
        return result

    def validate_value(
        self, type_id: str, value: Any, _seen: frozenset[str] = frozenset()
    ) -> None:
        descriptor = self.get(type_id)
        if descriptor.kind == "any":
            return
        if type_id in _seen:
            raise ValueError(f"Recursive record type: {type_id}")
        if descriptor.kind == "record":
            if (
                not isinstance(value, dict)
                or set(value) != dict(descriptor.fields).keys()
            ):
                raise ValueError(f"Expected record fields for {type_id}")
            for name, field_type in descriptor.fields:
                self.validate_value(field_type, value[name], _seen | {type_id})
            return

        dimensions: dict[int, int] = {}

        def check(item, shape, axis=0):
            if shape:
                if not isinstance(item, (list, tuple)):
                    raise ValueError(f"Expected shape {descriptor.shape} for {type_id}")
                size = len(item)
                if shape[0] == -1:
                    previous = dimensions.setdefault(axis, size)
                    if previous != size:
                        raise ValueError(f"Expected rectangular shape for {type_id}")
                elif size != shape[0]:
                    raise ValueError(f"Expected shape {descriptor.shape} for {type_id}")
                for child in item:
                    check(child, shape[1:], axis + 1)
            else:
                allowed = {
                    "float": (int, float),
                    "int": (int,),
                    "bool": (bool,),
                    "str": (str,),
                }[descriptor.dtype]
                if type(item) not in allowed:
                    raise ValueError(f"Expected {descriptor.dtype} for {type_id}")
                if type(item) is float and not isfinite(item):
                    raise ValueError(f"Non-finite value for {type_id}")

        check(value, descriptor.shape)
