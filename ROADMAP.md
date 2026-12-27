# Roadmap

No dates are committed. Each milestone closes only after its exit criteria are met.

| Milestone | Scope | Exit criteria |
|---|---|---|
| M0 Project Foundations | Docs, attribution, PDM, CI, account-free desktop | Clean checkout installs, builds and runs baseline tests; license inventory; no account controls |
| M1 Headless Core | Graph, types, persistence, dataflow | Headless graph executes without Qt; legacy fixtures migrate |
| M2 Plugin Ecosystem | SDK, descriptors, discovery | External example plugin loads and generates a component/editor |
| M2.1 Plugin-only blocks | Extract computational blocks into independently installed plugins | Empty host, basic plugin and selected stateless numerical capabilities verified headlessly and in the editor; exclusions documented |
| M3 Astro Workbench | Autonomous Astro runtime (mode B), bindings and orbit demo | Astro owns propagation, solver and clock. Reproduce an orbit in Studio and headless mode without native solvers |
| [M4 Panel Designer](docs/development/panel-designer.md) | Ordered layouts, widget plugins, validated bindings and live scalar plots | Saved custom panel controls a reference model and displays results |
| [M4.1 Plugin Manager and Developer SDK](docs/development/create-plugin.md) | Generate, test, install and enable plugins | A generated plugin runs in the editor and installs as an independent package with explicit trust |
| [M5 Simulation Runtime](docs/development/simulation-studio.md) | Simulation Studio, solver and dynamics plugins, lifecycle, telemetry and Dats | Reproduce an oscillator in a thread and a subprocess, verify cancellation and manifests, review remote risks |
| [M5.1 Pluggable Runtime Architecture](docs/development/autonomous-runtimes.md) | Runtime selection independent of backend | Run an autonomous plugin alone in Studio and CLI with its own timestamps, controls and configuration |
| M6 ECSS SMP Integration | Catalogue, assembly, schedule and Cadence 0.7 adapter (0.11.0) | Reference kernel scenario configured, executed and inspected; compliance scope documented |
| M6.1 Interactive SMP | Graphical assembly, Nodedge SMP host with Cadence 0.8 (0.12.0) | Inspect and edit inputs and cycle times while paused, step and resume without recreating the kernel |
| M7 Production Readiness | Packaging, quality, docs | Release artifacts, regression tests and documented supported platforms |

Dependencies: M0 → M1 → M2 → M2.1; M4 builds on M2.1; M4.1 extends M4; M5 builds on M4.1 using an oscillator independent of M3; M5.1 builds on M5 and provides the runtime boundary for M3 and M6; M7 follows validated integrations. See GitHub issues for work items.
