"""Independent basic scalar components for Nodedge."""

import math
import operator

from nodedge.core.components import ComponentDescriptor, Parameter, Port
from nodedge.core.graph import PortDirection
from nodedge.core.plugins import API_VERSION, Plugin

IN = PortDirection.INPUT
OUT = PortDirection.OUTPUT

CONSTANT = ComponentDescriptor(
    "basic.constant",
    "1",
    "Constant",
    (Port("value", OUT, allow_multiple=True),),
    (Parameter("value", "number", 0.0),),
    documentation="A finite scalar configured by the user.",
)


def constant(inputs, parameters, context):
    context.cancellation.check()
    value = parameters["value"]
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite scalar constant")
    return {"value": float(value)}


def binary(operation):
    def execute(inputs, parameters, context):
        context.cancellation.check()
        left, right = inputs["left"], inputs["right"]
        if any(
            type(value) not in (int, float) or not math.isfinite(value)
            for value in (left, right)
        ):
            raise ValueError("Expected finite scalar inputs")
        result = operation(left, right)
        if not math.isfinite(result):
            raise ValueError("Expected a finite scalar result")
        return {"result": result}

    return execute


def activation(context):
    context.components.register(CONSTANT, constant)
    for name, title, function in (
        ("add", "Add", operator.add),
        ("subtract", "Subtract", operator.sub),
        ("multiply", "Multiply", operator.mul),
        ("divide", "Divide", operator.truediv),
    ):
        descriptor = ComponentDescriptor(
            f"basic.{name}",
            "1",
            title,
            (
                Port("left", IN),
                Port("right", IN),
                Port("result", OUT, allow_multiple=True),
            ),
            documentation=f"Apply {name} to two scalar inputs.",
        )
        context.components.register(descriptor, binary(function))


def plugin():
    return Plugin("basic.components", API_VERSION, activation, lambda: None)
