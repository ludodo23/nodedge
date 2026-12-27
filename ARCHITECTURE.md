# Target architecture

Status: target design, with an initial [headless graph core and legacy scene bridge](docs/development/headless-core.md) implemented for M1. Editor ownership and execution migration remain pending. See [ADRs](docs/adr/README.md).

## Layers
```mermaid
flowchart TD
 GUI[Four Qt workspaces] --> APP[Application services]
 APP --> CORE[Headless domain and contracts]
 APP --> RUN[Runtime adapters]
 RUN --> CORE
 RUN --> ASTRO[Astro Python bindings]
 RUN --> SMP[External SMP kernel]
 APP --> DATA[Dataset and result adapters]
 PLUG[Plugin registry] --> CORE
 APP --> PLUG
```

Core must not import Qt, native libraries, concrete adapters or computational blocks. All computational blocks and executors are provided by plugins, including the basic-block distribution. The host starts with no computational blocks installed. Application services coordinate commands, validation, persistence and runs. GUI renders domain state and submits commands. Runtime adapters implement core contracts. Plugins contribute descriptors, types, executors, widgets and adapters; GUI contributions remain optional.

## Migration
Existing Node creates graphics objects and registers them with Scene; Block mixes evaluation, dirty state and GUI feedback. Extract GraphModel, NodeInstance, PortInstance, Connection and stable IDs first; keep compatibility adapters for Node/Block and existing serialization. Establish regression fixtures before changes. Separate SceneSimulator and SceneCoder from Qt incrementally. Preserve Dats. No existing user projects depend on the old scene format, so migration is not required for the plugin-only transition.

## Contracts
- ComponentDescriptor: namespaced stable ID, version, parameters, ports, capabilities, documentation.
- Instance: descriptor reference, stable ID and configuration; runtime state separate.
- TypeDescriptor: scalar/array/record, shape, unit/dimension, optional frame and epoch; explicit conversion, no silent frame changes.
- Graph validation: direction, cardinality, type compatibility, cycles per execution mode.
- Runtime: configure, initialize, start, pause/resume where supported, stop, status, command, subscribe, collect results; capability negotiation, cancellation and structured errors.
- Data binding: stable endpoint paths, read-only by default, explicit writable commands, validation, rate limiting; no arbitrary evaluation of untrusted project data.
- Plugin discovery: importlib.metadata entry points nodedge.plugins, API version checks, isolated error reporting. Installed plugins are trusted code; never auto-install from project files.

## Execution
Reactive dataflow uses dependency ordering and invalidation. Workflow uses explicit run plans and cancellation. The selected runtime owns simulation time, state evolution and scheduling. The backend determines where that runtime runs. Only the native runtime selects a host solver plugin. See [autonomous providers](docs/development/autonomous-runtimes.md). UI refresh is decoupled from simulation time. In-process, subprocess and remote deployment are separate concerns. Remote is deferred until local contracts stabilize.

## Native integration
Astro mode B delegates propagation, integration and the clock to Astro through nodedge-runtime-astro. Use a separate Python binding package using pybind11/scikit-build-core (proposed), Conan 2/CMake for C++; explicit ownership, units, exceptions and GIL handling. Nodedge plugin depends on bindings, not vice versa. Audit Astro build before implementation.
SMP: import catalogue metadata and model assembly/configuration; external kernel owns scheduling, time and lifecycle. Map links/events/fields explicitly rather than treating all as dataflow. Use versioned IPC, bounded telemetry and capability checks. Validate against applicable ECSS specifications and reference kernel before compliance claims.

## Persistence and results
Proposed project directory: project.yaml, graphs/, panels/, scenarios/, smp/, datasets/, results/, plugins.lock. Version schemas; separate functional model from graphical layout; atomic saves and migration tests. Store run manifest (versions, configuration, seed, solver, inputs), logs and typed signals with time/units/frame metadata. Evaluate HDF5/Parquet for large results. Reuse Dats.

## Development
PDM, pyproject.toml and committed pdm.lock; retain existing installation until migration passes. Python 3.12+ proposed pending dependency audit. Ruff, Mypy, pytest/pytest-qt, CI and documentation. Native build managed separately. Test domain without Qt, GUI with Qt, plugin contracts and end-to-end reference scenarios. No big-bang rewrite.

M6 implements [ADR-0023](docs/adr/README.md#adr-0023--share-smp-documents-and-isolate-kernel-adapters). Studio delegates project editing to the selected provider. The Cadence adapter selects native modules, implements batch CSV telemetry and supplies the kernel factory. The shared Nodedge SMP host owns interactive IPC and session cleanup. See the [SMP profile](docs/development/smp.md).
