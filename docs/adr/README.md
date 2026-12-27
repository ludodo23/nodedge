# Architecture Decision Records

Accepted = direction explicitly endorsed; Proposed = implementation choice for review. Each record captures decision and trade-offs; supersede rather than silently rewrite.

## ADR-0001 — Evolution of the fork

**Status:** Accepted

**Decision and context:** Preserve upstream history and incrementally extract reusable components rather than rewrite.

**Alternatives and consequences:** A rewrite would simplify boundaries but lose working features; regression fixtures are mandatory.

## ADR-0002 — Python and Qt

**Status:** Proposed

**Decision and context:** Retain Python and PySide6 for application and GUI; keep native computation outside GUI.

**Alternatives and consequences:** Avoids a C++ GUI rewrite; audit supported Python and Qt versions.

## ADR-0003 — PDM

**Status:** Accepted

**Decision and context:** Use PDM, pyproject.toml and committed lockfile; migrate packaging and CI together.

**Alternatives and consequences:** Compared with pip requirements, reproducibility improves; validate resources and entry points.

## ADR-0004 — Modular architecture

**Status:** Proposed

**Decision and context:** Use domain, application, GUI and adapter layers with inward dependencies.

**Alternatives and consequences:** Avoids tightly coupled monolith; requires explicit contracts.

## ADR-0005 — Headless core

**Status:** Proposed

**Decision and context:** Extract graph and execution contracts from Qt Node/Block/Scene.

**Alternatives and consequences:** Enables CLI and tests; preserve legacy adapters.

## ADR-0006 — Plugins

**Status:** Proposed

**Decision and context:** Use versioned entry points and registries; no hard-coded Astro dependency.

**Alternatives and consequences:** Avoids monolithic registry; trusted code and compatibility checks required.

## ADR-0007 — Four workspaces

**Status:** Accepted

**Decision and context:** Model Designer, Panel Designer, Simulation Studio and Data Analyzer.

**Alternatives and consequences:** Shared project and services rather than four independent applications.

## ADR-0008 — Three execution modes

**Status:** Accepted

**Decision and context:** Reactive dataflow, explicit workflow/batch and time/event-driven simulation.

**Alternatives and consequences:** Exact semantics are proposed; separate scheduling from deployment and interactive panels.

## ADR-0009 — Native interoperability

**Status:** Proposed

**Decision and context:** Separate Astro bindings using pybind11/scikit-build-core and Conan/CMake.

**Alternatives and consequences:** Prefer bindings over rewriting algorithms; test ownership, GIL and ABI.

## ADR-0010 — Scientific types

**Status:** Proposed

**Decision and context:** Use extensible types with units, shape, frame and epoch metadata.

**Alternatives and consequences:** Explicit conversions instead of implicit coercion; validation required.

## ADR-0011 — Declarative components

**Status:** Proposed

**Decision and context:** Versioned descriptors define ports, parameters and capabilities independently of instances.

**Alternatives and consequences:** Generate forms and blocks; migration required when descriptors change.

## ADR-0012 — Data binding

**Status:** Proposed

**Decision and context:** Use stable endpoint paths and explicit validated commands; read-only by default.

**Alternatives and consequences:** Avoid direct widget coupling and arbitrary expressions.

## ADR-0013 — Runtime adapters

**Status:** Accepted for local execution in M5

**Decision and context:** Separate execution contracts from in-process, subprocess and remote deployment.

**Alternatives and consequences:** Kernel owns clock; remote deferred until local contracts stabilize.

## ADR-0014 — ECSS SMP

**Status:** Accepted

**Decision and context:** Target external SMP kernels via catalogue/configuration and runtime adapters.

**Alternatives and consequences:** No kernel rewrite; concrete protocol and compliance scope remain proposed.

## ADR-0015 — Project persistence

**Status:** Proposed

**Decision and context:** Versioned project directory, functional graph separate from layout, atomic saves.

**Alternatives and consequences:** Git-friendly diffs; migrate legacy formats.

## ADR-0016 — Reproducibility

**Status:** Proposed

**Decision and context:** Record versions, inputs, configuration, seed and solver in run manifests.

**Alternatives and consequences:** Results may be large; external storage and tolerances need validation.

## ADR-0017 — Quality

**Status:** Proposed

**Decision and context:** Ruff, Mypy, pytest, pytest-qt and CI; baseline before refactor.

**Alternatives and consequences:** Incremental enforcement avoids blocking migration.

## ADR-0018 — License and attribution

**Status:** Proposed

**Decision and context:** Retain MIT and original notices; add NOTICE and audit third-party assets.

**Alternatives and consequences:** No relicensing without owner decision; upstream rights remain intact.

## ADR-0019 — Adopt CeCILL-C

**Status:** Accepted (supersedes the license choice in ADR-0018; attribution requirements remain).

**Decision:** Adopt CeCILL-C 1.0 (SPDX CECILL-C) for the independently maintained derivative and contributions within the maintainer's rights. Distribute the French and English texts at LICENSE.fr and LICENSE.en (SPDX license-list-data v2.4 and current English text respectively). Preserve the original MIT grant and copyright verbatim in LICENSES/MIT.txt. Third-party terms remain unchanged.

**Alternatives:** CeCILL 2.1 has stronger copyleft; CeCILL-B is permissive. CeCILL-C balances protection of modifications to the covered component with independently licensed extensions. Plugin or IPC boundaries alone do not determine legal independence.

**Consequences:** Verify rights for contributions, exact license texts and distribution notices; unresolved asset and native dependency obligations remain release gates (#4, #60). See https://spdx.org/licenses/CECILL-C.html and https://www.cecill.info/licences/Licence_CeCILL-C_V1-fr.html.

## ADR-0020 — All computational blocks are plugins

**Status:** Accepted

**Decision and context:** Nodedge owns graph composition, typed connections, persistence, execution orchestration and user interfaces. Every computational block and its executor, including basic arithmetic and constants, is supplied through the public plugin API. The host can start without computational plugins. A separately installable basic-block plugin supplies the first reference components. Loading requires explicit trust and project files never cause code installation or imports.

**Consequences:** Remove the direct registration of inherited computational blocks and production reference executors. Treat the inherited block-specific source and code generator as legacy work to remove or extract. Users confirmed that no projects depend on the old format, so no migration is required. Keep applicable upstream and third-party notices when moving code. M2.1 validates headless and graphical execution through the same plugin contract before the dependent milestones continue.

## ADR-0021 — Numerical solvers and dynamics are plugin contributions

**Status** Accepted for M5.

A trusted simulation registry supplies solver methods, dynamic block descriptors and reference project factories. For the native runtime the host owns the clock, validated scheduling, lifecycle, transport and recording. Store coupled state per run, outside the graph and Qt. Keep the existing DAG execution rules unchanged. Use thread and spawned-process adapters locally. The [remote execution review](../development/remote-execution.md) defers network deployment. The [oscillator](../development/simulation-studio.md) validates these contracts independently of Astro.

## ADR-0022 — Astro mode B and runtime ownership

**Status** Accepted for M5.1.

The selected runtime owns the simulated clock, scheduling, physical state and integration. The execution backend selects placement. Native graph simulations continue to use an explicit solver contribution. Autonomous providers publish timestamps, telemetry and supported commands. Their Studio and CLI paths have no dependency on nodedge-solvers or nodedge-dynamics.

For M3, use Astro mode B exclusively. The planned nodedge-runtime-astro adapter delegates propagation to the bound Astro engine. If a standalone propagator is unavailable, the integration remains pending. Substituting Nodedge time steps or a host solver would change the scientific contract. For M6 the SMP simulator retains its scheduler and time keeper. The host can request lifecycle transitions and observe results. No second clock or scheduler is introduced.

M5.1 validates the boundary with an independent recorded timeline provider. Real Astro bindings, orbital metadata, precision tests and XSMP services remain separate milestones.

## ADR-0023 — Share SMP documents and isolate kernel adapters

**Status** Accepted for M6.

Use a separate nodedge-smp distribution for catalogue descriptors, validation, document generation and the optional Qt editor. A runtime can supply a lazy configuration editor to Studio. The host passes a parent and a project path and receives a saved path or cancellation. Headless loading stays independent of Qt.

Cadence is the first reference implementation. The nodedge-runtime-cadence plugin starts its Level 2 launcher in a separate process. Cadence owns scheduling, time, component lifecycle and execution. Native libraries remain an operator trust decision outside project files. Each future adapter must demonstrate its own document coverage, loading rules, control semantics and telemetry against a pinned kernel. See the [profile and reference test](../development/smp.md).

## ADR-0024 — Interactive sessions use explicit provider capabilities

**Status** Accepted for M6.1.

The nodedge-runtime-smp package owns the live Qt client, native host and private IPC protocol. A kernel adapter constructs ISimulatorL2 and selects trusted modules. The common host uses only public SMP interfaces. It advances one simulation instant with Run and a scheduled Hold(false) callback. It retains identifiers for its own periodic events. Kernel-private events cannot be enumerated through IScheduler. The batch adapter retains the 0.7 recording contract. See [interactive semantics](../development/smp.md#interactive-session-m61).
