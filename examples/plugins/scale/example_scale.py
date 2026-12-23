"""External Scale plugin for API version 1."""

from nodedge.core.components import ComponentDescriptor, Parameter, Port
from nodedge.core.graph import PortDirection
from nodedge.core.plugins import API_VERSION, Plugin

DESCRIPTOR = ComponentDescriptor(
    "example.scale",
    "1",
    "Scale",
    (Port("value", PortDirection.INPUT), Port("scaled", PortDirection.OUTPUT)),
    (Parameter("factor", "number", 2.0, -1000, 1000),),
    documentation="Multiply a scalar by a dimensionless scale factor.",
)


def scale(inputs, params, context):
    context.cancellation.check()
    return {"scaled": inputs["value"] * params["factor"]}


def activate(context):
    context.components.register(DESCRIPTOR, scale)


def plugin():
    return Plugin("example.scale_plugin", API_VERSION, activate, lambda: None)
