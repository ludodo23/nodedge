"""Scalar and vector NumPy components, explicitly registered through the plugin SDK."""

import json

import numpy as np

from nodedge.core.components import ComponentDescriptor, Parameter, Port
from nodedge.core.graph import PortDirection
from nodedge.core.plugins import API_VERSION, Plugin
from nodedge.core.types import TypeDescriptor

# Frozen allowlist. Project data never selects a Python attribute or import.
UNARY = (
    "absolute",
    "reciprocal",
    "positive",
    "negative",
    "sqrt",
    "square",
    "sign",
    "exp",
    "log",
    "log2",
    "log10",
    "sin",
    "cos",
    "tan",
    "arcsin",
    "arccos",
    "arctan",
    "deg2rad",
    "rad2deg",
    "sinh",
    "cosh",
    "tanh",
    "arcsinh",
    "arccosh",
    "arctanh",
    "around",
    "rint",
    "ceil",
    "trunc",
)
BINARY = (
    "mod",
    "power",
    "floor_divide",
    "maximum",
    "minimum",
    "arctan2",
    "hypot",
    "less",
    "less_equal",
    "equal",
    "not_equal",
    "greater",
    "greater_equal",
    "isclose",
)
PREDICATES = frozenset(
    ("less", "less_equal", "equal", "not_equal", "greater", "greater_equal", "isclose")
)


def _executor(function, names, predicate):
    def execute(inputs, parameters, context):
        context.cancellation.check()
        values = [inputs[name] for name in names]
        if any(
            type(value) not in (int, float) or not np.isfinite(value)
            for value in values
        ):
            raise ValueError("Expected finite, unitless scalar inputs")
        with np.errstate(all="raise"):
            value = function(*values)
        context.cancellation.check()
        if np.ndim(value) != 0 or not np.isfinite(value):
            raise ValueError("Expected a finite scalar result")
        return {"result": bool(value) if predicate else float(value)}

    return execute


VECTOR = TypeDescriptor("numerics.vector", kind="array", shape=(-1,))
BOOL_VECTOR = TypeDescriptor(
    "numerics.bool_vector", kind="array", dtype="bool", shape=(-1,)
)


def _vector(value):
    if not isinstance(value, (list, tuple)) or any(
        type(item) not in (int, float) or not np.isfinite(item) for item in value
    ):
        raise ValueError("Expected a finite unitless numeric vector")
    return np.asarray(value, dtype=float)


def _vector_constant(inputs, parameters, context):
    context.cancellation.check()
    try:
        values = json.loads(parameters["values"])
    except (ValueError, TypeError) as exc:
        raise ValueError("Expected a JSON array of finite numbers") from exc
    return {"result": _vector(values).tolist()}


def _vector_executor(function, names, predicate):
    def execute(inputs, parameters, context):
        context.cancellation.check()
        values = [_vector(inputs[name]) for name in names]
        if len(values) == 2 and values[0].shape != values[1].shape:
            raise ValueError(
                "Vector shapes must match; implicit broadcasting is disabled"
            )
        with np.errstate(all="raise"):
            result = function(*values)
        context.cancellation.check()
        if result.ndim != 1 or not np.isfinite(result).all():
            raise ValueError("Expected a finite vector result")
        return {"result": result.astype(bool if predicate else float).tolist()}

    return execute


def activate(context):
    context.components.register_type(VECTOR)
    context.components.register_type(BOOL_VECTOR)
    vector_constant = ComponentDescriptor(
        "numerics.vector_constant",
        "1",
        "Vector Constant",
        (Port("result", PortDirection.OUTPUT, VECTOR.id, True),),
        (Parameter("values", "string", "[1.0, 2.0]"),),
        documentation="A JSON array of finite, unitless scalar values.",
    )
    context.components.register(vector_constant, _vector_constant)
    for name in (*UNARY, *BINARY):
        names = ("value",) if name in UNARY else ("left", "right")
        predicate = name in PREDICATES
        ports = tuple(Port(part, PortDirection.INPUT) for part in names) + (
            Port(
                "result", PortDirection.OUTPUT, "bool" if predicate else "float", True
            ),
        )
        descriptor = ComponentDescriptor(
            f"numerics.{name}",
            "1",
            name.replace("_", " ").title(),
            ports,
            documentation=f"Apply NumPy {name} to finite unitless scalar inputs.",
        )
        context.components.register(
            descriptor, _executor(getattr(np, name), names, predicate)
        )
        vector_ports = tuple(
            Port(part, PortDirection.INPUT, VECTOR.id) for part in names
        ) + (
            Port(
                "result",
                PortDirection.OUTPUT,
                BOOL_VECTOR.id if predicate else VECTOR.id,
                True,
            ),
        )
        vector_descriptor = ComponentDescriptor(
            f"numerics.vector_{name}",
            "1",
            f"Vector {name.replace('_', ' ').title()}",
            vector_ports,
            documentation=f"Apply NumPy {name} elementwise to equally shaped unitless vectors.",
        )
        context.components.register(
            vector_descriptor, _vector_executor(getattr(np, name), names, predicate)
        )


def plugin():
    return Plugin("numerics.components", API_VERSION, activate, lambda: None)
