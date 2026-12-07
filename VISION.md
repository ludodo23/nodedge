# Vision

Nodedge is an independent Engineering & Simulation Workbench: a generic graphical front end for scientific libraries and simulation kernels, not an aerospace-only tool.

## Workspaces
- Model Designer: compose typed components, validate connections and configure parameters.
- Panel Designer: create reusable custom GUIs with controls, plots and explicit data bindings.
- Simulation Studio: configure scenarios, run, pause, stop and inspect execution.
- Data Analyzer: build on Dats for offline and live signal exploration, comparison and export.

## Execution semantics
1. Reactive dataflow: recompute affected pure nodes on input changes; reject unsupported cycles.
2. Workflow/batch: explicit runs with ordered dependencies, cancellation and recorded outputs.
3. Simulation: continuous/discrete or event-driven time evolution; the selected kernel owns time and scheduling.

Interactive panels can control any mode through explicit commands. Deployment (in-process, isolated process, remote) is orthogonal to execution semantics.

## Goals and non-goals
Python-first, C++-powered, headless-first, plugin-first, model-driven, reproducible and Git-friendly. Astro is the first reference integration; ECSS SMP is a later integration. Do not reimplement scientific algorithms or an SMP kernel in the GUI. No real-time or standards compliance claims until validated.

Success: configure an Astro propagation, run it without Qt, visualize the same results in a custom panel and Dats, save and reproduce the scenario.
