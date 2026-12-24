"""Scalar dynamics and reproducible feedback examples for Simulation Studio."""

from dataclasses import replace
from nodedge.core.components import ComponentDescriptor, Parameter, Port
from nodedge.core.graph import Connection
from nodedge.core.persistence import Project
from nodedge.core.plugins import Plugin, API_VERSION
from nodedge.core.simulation import Dynamic


def initial(params, rng):
    return params["initial"]


def integrate(t, inputs, state, params):
    return inputs["rate"]


def filter_step(t, inputs, state, params):
    return params["pole"] * state + params["gain"] * inputs["signal"]


def acceleration(t, inputs, state, p):
    return (
        p["force"]
        - p["spring"] * inputs["position"]
        - p["damping"] * inputs["velocity"]
    ) / p["mass"]


def constant(t, inputs, state, p):
    return p["value"]


def block(name, inputs, parameters, mode, evaluate, unit=""):
    ports = tuple(Port(key, "input") for key in inputs) + (
        Port("out", "output", allow_multiple=True),
    )
    descriptor = ComponentDescriptor(
        "dynamics." + name,
        "0.1.0",
        name.title(),
        ports,
        parameters,
        capabilities=("simulation",),
    )
    return Dynamic(
        descriptor, mode, evaluate, None if mode == "algebraic" else initial, unit
    )


INITIAL = Parameter("initial", "number", 0.0)
INTEGRATOR = block("integrator", ("rate",), (INITIAL,), "continuous", integrate)
TRANSFER = block(
    "transfer",
    ("signal",),
    (INITIAL, Parameter("gain", "number", 0.5), Parameter("pole", "number", 0.5)),
    "discrete",
    filter_step,
)
FORCE = block(
    "acceleration",
    ("position", "velocity"),
    (
        Parameter("mass", "number", 1.0, 1e-12, unit="kg"),
        Parameter("damping", "number", 0.4, 0, unit="N s/m"),
        Parameter("spring", "number", 4.0, 0, unit="N/m"),
        Parameter("force", "number", 0.0, unit="N"),
    ),
    "algebraic",
    acceleration,
    "m/s²",
)
CONSTANT = block(
    "constant", (), (Parameter("value", "number", 1.0),), "algebraic", constant
)


def add(project, key, block, **params):
    node = block.descriptor.instantiate(**params)
    ports = tuple(replace(p, id=f"{key}.{p.descriptor_id}") for p in node.ports)
    project.graph.add_node(replace(node, id=key, title=key.title(), ports=ports))


def wire(project, source, target):
    project.graph.add_connection(Connection(source + ".out", target, "link." + target))


def oscillator():
    project = Project()
    add(project, "position", INTEGRATOR, initial=1.0)
    add(project, "velocity", INTEGRATOR)
    add(project, "acceleration", FORCE)
    wire(project, "velocity", "position.rate")
    wire(project, "acceleration", "velocity.rate")
    wire(project, "position", "acceleration.position")
    wire(project, "velocity", "acceleration.velocity")
    project.metadata["signal_units"] = {"position": "m", "velocity": "m/s"}
    return project


def discrete():
    project = Project()
    add(project, "source", CONSTANT)
    add(project, "filtered", TRANSFER)
    wire(project, "source", "filtered.signal")
    return project


def activate(context):
    registry = context.components.simulation
    for component in (INTEGRATOR, TRANSFER, FORCE, CONSTANT):
        registry.block(component)
    registry.example("dynamics.mass_spring_damper", oscillator)
    registry.example("dynamics.discrete_transfer", discrete)


def plugin():
    return Plugin("dynamics.components", API_VERSION, activate, lambda: None)
