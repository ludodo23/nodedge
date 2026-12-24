from dataclasses import replace
import subprocess
import sys

import pytest

from nodedge.core import (
    CancellationToken,
    Connection,
    ExecutorRegistry,
    GraphValidationError,
    NodeInstance,
    PortDirection,
    PortInstance,
    ReactiveDataflow,
    RunPlan,
    TypeDescriptor,
    TypeRegistry,
    run_workflow,
    validate_graph,
)
from tests.reference_fixtures import reference_executors, reference_graph


def test_reactive_invalidation_is_transitive_and_skips_unaffected_branch():
    graph = reference_graph()
    engine = ReactiveDataflow(graph, reference_executors())
    assert engine.evaluate().outputs["sum.value"] == 5
    assert engine.evaluate().executed == []
    engine.set_parameters("a", {"value": 10.0})
    result = engine.evaluate()
    assert result.executed == ["a", "sum"]
    assert result.outputs["sum.value"] == 13
    graph.nodes["b"].parameters["value"] = 7  # detect application-owned edits too
    assert engine.evaluate().outputs["sum.value"] == 17
    engine.invalidate("a")
    assert engine.evaluate().executed == ["a", "sum"]
    engine.invalidate()
    assert len(engine.evaluate().executed) == 3


def test_rewiring_invalidates_cached_target_and_removal_clears_old_outputs():
    graph = reference_graph()
    graph.remove_connection("a-sum")
    graph.replace_node(
        replace(
            graph.nodes["a"],
            ports=(replace(graph.ports["a.value"], allow_multiple=True),),
        )
    )
    graph.add_connection(Connection("a.value", "sum.left", id="a-sum"))
    engine = ReactiveDataflow(graph, reference_executors())
    engine.evaluate()
    graph.remove_connection("b-sum")
    graph.add_connection(Connection("a.value", "sum.right"))
    assert engine.evaluate().outputs["sum.value"] == 4
    graph.remove_node("sum")
    assert set(engine.evaluate().outputs) == {"a.value", "b.value"}


def test_cache_isolation_and_failed_recompute_never_returns_stale_downstream():
    graph = reference_graph()
    engine = ReactiveDataflow(graph, reference_executors())
    result = engine.evaluate()
    result.outputs["sum.value"] = -1
    assert engine.evaluate().outputs["sum.value"] == 5
    engine.set_parameters("a", {"value": "bad"})
    result = engine.evaluate()
    assert result.status == "failed"
    assert result.errors[0].node_id == "a"
    assert "sum.value" not in result.outputs
    engine.set_parameters("a", {"value": 1})
    assert engine.evaluate().outputs["sum.value"] == 4


def test_workflow_explicit_order_outputs_and_repeat_execution():
    graph, registry = reference_graph(), reference_executors()
    plan = RunPlan(("b", "a", "sum"), ("sum.value",))
    for _ in range(2):
        result = run_workflow(graph, plan, registry)
        assert result.status == "completed"
        assert result.executed == ["b", "a", "sum"]
        assert result.outputs == {"sum.value": 5}


@pytest.mark.parametrize(
    "plan",
    [
        RunPlan(("sum",)),
        RunPlan(("missing",)),
        RunPlan(("a", "a")),
        RunPlan(("a",), ("sum.value",)),
        RunPlan(("a",), ("sum.left",)),
    ],
)
def test_invalid_workflow_plan_fails_before_executors_run(plan):
    registry = ExecutorRegistry()
    called = []
    registry.register("core.constant", lambda *args: called.append(1))
    registry.register("core.add", lambda *args: called.append(1))
    with pytest.raises(ValueError):
        run_workflow(reference_graph(), plan, registry)
    assert called == []


@pytest.mark.parametrize("reactive", [True, False])
def test_cancellation_before_and_during_execution(reactive):
    graph, token = reference_graph(), CancellationToken()
    registry = ExecutorRegistry()

    def constant(inputs, params, ctx):
        assert ctx.node_id == "a"
        ctx.cancellation.cancel()
        return {"value": params["value"]}

    registry.register("core.constant", constant)
    registry.register("core.add", lambda *args: pytest.fail("must stop"))
    engine = ReactiveDataflow(graph, registry)

    def run():
        return (
            engine.evaluate(token)
            if reactive
            else run_workflow(
                graph, RunPlan.for_graph(graph), registry, cancellation=token
            )
        )

    result = run()
    assert result.status == "cancelled"
    assert result.executed == []
    assert result.outputs == {}
    assert run().status == "cancelled"  # pre-cancelled run


@pytest.mark.parametrize("reactive", [True, False])
def test_errors_are_recorded_and_execution_stops(reactive):
    graph, registry = reference_graph(), ExecutorRegistry()

    def broken(*args):
        raise RuntimeError("reference failure")

    registry.register("core.constant", broken)
    registry.register("core.add", broken)
    result = (
        ReactiveDataflow(graph, registry).evaluate()
        if reactive
        else run_workflow(graph, RunPlan.for_graph(graph), registry)
    )
    assert result.status == "failed"
    assert result.errors[0].message == "reference failure"
    assert result.errors[0].exception_type == "RuntimeError"
    assert result.outputs == {}


def test_validation_cardinality_types_unknown_and_duplicate_links():
    graph = reference_graph()
    graph.add_connection(Connection("a.value", "sum.right"))
    codes = {d.code for d in validate_graph(graph)}
    assert "cardinality" in codes
    graph.add_connection(Connection("a.value", "sum.left"))
    assert "duplicate-link" in {d.code for d in validate_graph(graph)}
    graph = reference_graph()
    graph.remove_connection("a-sum")
    graph.replace_node(
        replace(
            graph.nodes["a"], ports=(replace(graph.ports["a.value"], type_id="str"),)
        )
    )
    graph.add_connection(Connection("a.value", "sum.left"))
    assert "incompatible-type" in {d.code for d in validate_graph(graph)}
    graph.remove_connection("b-sum")
    graph.replace_node(
        replace(
            graph.nodes["b"],
            ports=(replace(graph.ports["b.value"], type_id="missing"),),
        )
    )
    assert "unknown-type" in {d.code for d in validate_graph(graph)}


def test_cycles_can_be_stored_but_not_executed_in_either_mode():
    graph = reference_graph()
    graph.remove_connection("a-sum")
    graph.add_connection(Connection("sum.value", "sum.left"))
    assert validate_graph(graph, mode="structural") == ()
    for mode in ("dataflow", "workflow"):
        assert "cycle" in {d.code for d in validate_graph(graph, mode=mode)}
    with pytest.raises(GraphValidationError, match="Cycle"):
        ReactiveDataflow(graph, reference_executors()).evaluate()
    with pytest.raises(GraphValidationError, match="Cycle"):
        run_workflow(graph, RunPlan(("a", "b", "sum")), reference_executors())


def test_multi_input_preserves_connection_order_and_checks_each_value():
    graph = reference_graph()
    graph.remove_node("sum")
    target = NodeInstance(
        "collect",
        id="collect",
        ports=(
            PortInstance(
                "items",
                PortDirection.INPUT,
                id="items",
                type_id="float",
                allow_multiple=True,
            ),
            PortInstance("value", PortDirection.OUTPUT, id="total", type_id="float"),
        ),
    )
    graph.add_node(target)
    graph.add_connection(Connection("b.value", "items"))
    graph.add_connection(Connection("a.value", "items"))
    registry = reference_executors()

    def collect(inputs, params, ctx):
        assert inputs["items"] == [3, 2]
        return {"value": sum(inputs["items"])}

    registry.register("collect", collect)
    assert ReactiveDataflow(graph, registry).evaluate().outputs["total"] == 5


def test_explicit_conversion_executor_is_required_for_unit_change():
    types = TypeRegistry()
    types.register(TypeDescriptor("km", unit="km", dimension="length"))
    types.register(TypeDescriptor("m", unit="m", dimension="length"))
    types.register_conversion("km", "m", lambda x: x * 1000)
    graph = reference_graph()
    graph.remove_node("sum")
    graph.remove_node("b")
    graph.replace_node(
        replace(
            graph.nodes["a"], ports=(replace(graph.ports["a.value"], type_id="km"),)
        )
    )
    graph.add_node(
        NodeInstance(
            "conversion",
            id="convert",
            ports=(
                PortInstance("source", "input", id="source", type_id="km"),
                PortInstance("target", "output", id="target", type_id="m"),
            ),
        )
    )
    graph.add_connection(Connection("a.value", "source"))
    registry = reference_executors()
    registry.register(
        "conversion", lambda i, p, c: {"target": types.convert(i["source"], "km", "m")}
    )
    assert ReactiveDataflow(graph, registry, types).evaluate().outputs["target"] == 2000


@pytest.mark.parametrize("mode", ["dataflow", "workflow"])
def test_cli_without_plugin_reports_missing_executor(mode, tmp_path):
    from nodedge.core.persistence import Project, save_project

    project = tmp_path / "project.json"
    save_project(Project(reference_graph()), project)
    result = subprocess.run(
        [
            sys.executable,
            "-S",
            "-m",
            "nodedge.core",
            "run",
            str(project),
            "--mode",
            mode,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "No executor registered" in result.stderr
