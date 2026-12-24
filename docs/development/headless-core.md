> **M2.1 update** The host no longer registers computational executors. The built-in reference graph was moved to the test suite. Install the [basic plugin](../../plugins/nodedge-basic/README.md) and pass `--trust-plugin nodedge_basic` to execute its reference project. Legacy scene migration preserves data but does not restore removed built-in operations.

# Headless core — M1

`nodedge.core` uses only the standard library: graph identity, scientific types,
validation, versioned persistence, legacy migration and two execution modes.

## Reference commands

```text
pdm run python -m nodedge.core run plugins/nodedge-basic/examples/addition.project.json --mode dataflow --trust-plugin nodedge_basic
pdm run python -m nodedge.core run plugins/nodedge-basic/examples/addition.project.json --mode workflow --trust-plugin nodedge_basic
pdm run python -S -m nodedge.core migrate examples/calculator/calculator.json calculator.project.json
```

Both reference modes compute 2 + 3 = 5 without Qt using the explicitly trusted plugin. The CLI registers no built-in computational executors; project files never import executors.

## Identity and scientific types

Node/port/connection instance IDs are opaque UUID4 strings by default; descriptor
IDs identify component definitions independently. Edits and serialization retain
IDs. New editor objects also use UUIDs; old numeric IDs remain readable and
clipboard copies receive fresh IDs. Disconnect before modifying connected ports.

`TypeDescriptor` supports scalar, array and record types with dtype,
unit, physical dimension, optional frame and epoch. `TypeRegistry` registers
metadata and trusted conversion functions. Connections require matching concrete
metadata; `any` permits dynamic values. Runtime values are checked at concrete
ports. Arrays use nested lists/tuples, records dictionaries, and floats accept
finite Python int/float values (excluding bool). Array dimensions of `-1` allow a variable length while retaining rectangular shape. A dimension of `0` means exactly zero elements.

Use `register_conversion(source, target, function)` and `convert(value, source,
target)` inside an explicit conversion executor. Links never convert implicitly.
Dimension changes are rejected; frame/epoch transformations require registered
code. Conversion callables are application code and are not serialized.

`validate_graph(graph, types, mode)` returns diagnostics with code, message,
entity ID and severity. Structural validation permits cycles for storage;
`dataflow` and `workflow` reject cycles. Direction, duplicate links, cardinality,
unknown types and incompatible scientific metadata produce diagnostics.

## Persistence and migration

`save_project(Project(graph, layout={}, metadata={}, types=registry), path)` and
`load_project(path)` use the `nodedge.project` JSON envelope, schema version 1.
The envelope versions graph, types, layout and metadata together, in separate
sections. Configuration must use JSON values. Unknown versions, duplicate keys,
broken endpoints and nonfinite numbers are rejected. Saving validates before
writing, flushes/fsyncs a temporary sibling file and atomically replaces the
original; failures clean up the temporary file. The parent directory must exist.
A project-directory format is deferred until panels/datasets require it.

`migrate_legacy(scene_dict)` returns a project and migration diagnostics without
Qt. IDs receive deterministic legacy node/port/edge prefixes. Reversed links are
normalized, unfinished links diagnosed and broken complete links rejected.
Layout preserves positions, comments and edge styles. Parameters/content and
original node records/simulator settings are retained, including opaque
expressions. Expressions are never evaluated. Inherited socket colors become
opaque `any` types with a warning. Legacy operation codes require trusted
executors and scientific annotations before typed execution. The four inherited
calculator, discrete, gravitational-force and quadcopter examples are regression
fixtures; migration does not promise execution of every inherited operation.

The existing `graph_from_scene(scene)` bridge remains a one-way functional
snapshot requiring Qt. The editor, history, code generator and time-driven
simulator retain their compatibility paths. M1 provides independent execution
APIs; further GUI integration and runtime adapters are later work.

## Execution APIs

`ExecutorRegistry.register(descriptor_id, executor)` registers trusted code.
An executor receives `(inputs, parameters, context)` and returns a mapping of
exactly its declared output descriptor names. Inputs use port descriptor names;
run outputs use port instance IDs. Copies isolate parameters, inputs and caches.

`ReactiveDataflow(graph, registry, types).evaluate()` orders dependencies and
caches pure executors. `set_parameters(node_id, parameters)` updates configuration;
in-place JSON edits and rewiring are also detected on evaluation. Changed nodes
and descendants recompute; unchanged branches are reused. Dirty/removed outputs
are discarded before execution. External state changes require `invalidate()`
or `invalidate(node_id)`. Reactive executors must be pure.

`run_workflow(graph, RunPlan(node_ids, output_port_ids), registry, types)` runs
an explicit dependency-closed ordered subset. `RunPlan.for_graph(graph)` builds
a whole-graph plan. Plans validate before side effects; every invocation executes
every step and stops at the first failure. There are no implicit retries or loops.

Both return `RunResult` with completed/failed/cancelled status, outputs, executed
node IDs and structured errors (node, exception type, message). Setup errors
raise ValueError/GraphValidationError; executor errors are recorded. Pass a
`CancellationToken` and call `cancel()` to request cooperative cancellation.
Long-running executors should poll `context.cancellation.check()`. Outputs commit
only after the cancellation check. Cancellation does not roll back side effects.
Engines run synchronously with single-owner graph access; deployment is M5.

## Verification

Run `pdm run test`, `pdm run lint`, `pdm run typecheck`, `pdm build` and
`pdm run python tools/check_package_notices.py`. Tests cover Qt-free imports and
CLI execution, metadata conversions, validation, atomic failure, legacy examples,
cache invalidation, rewiring, cancellation, errors and editor identity restores.
