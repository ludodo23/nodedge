"""Small pure reference executors, registered by application code, never by files."""

from nodedge.core.execution import ExecutorRegistry
from nodedge.core.graph import Connection, GraphModel, NodeInstance, PortDirection, PortInstance


def reference_executors() -> ExecutorRegistry:
    registry = ExecutorRegistry()
    registry.register(
        "core.constant", lambda inputs, params, ctx: {"value": params["value"]}
    )
    registry.register(
        "core.add",
        lambda inputs, params, ctx: {"sum": inputs["left"] + inputs["right"]},
    )
    return registry


def reference_graph() -> GraphModel:
    graph = GraphModel()
    for node in (
        NodeInstance(
            "core.constant",
            id="a",
            parameters={"value": 2.0},
            ports=(
                PortInstance(
                    "value", PortDirection.OUTPUT, id="a.value", type_id="float"
                ),
            ),
        ),
        NodeInstance(
            "core.constant",
            id="b",
            parameters={"value": 3.0},
            ports=(
                PortInstance(
                    "value", PortDirection.OUTPUT, id="b.value", type_id="float"
                ),
            ),
        ),
        NodeInstance(
            "core.add",
            id="sum",
            ports=(
                PortInstance(
                    "left", PortDirection.INPUT, id="sum.left", type_id="float"
                ),
                PortInstance(
                    "right", PortDirection.INPUT, id="sum.right", type_id="float"
                ),
                PortInstance(
                    "sum", PortDirection.OUTPUT, id="sum.value", type_id="float"
                ),
            ),
        ),
    ):
        graph.add_node(node)
    graph.add_connection(Connection("a.value", "sum.left", id="a-sum"))
    graph.add_connection(Connection("b.value", "sum.right", id="b-sum"))
    return graph
