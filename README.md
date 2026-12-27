# Nodedge — Engineering & Simulation Workbench

[![License: CeCILL-C](https://img.shields.io/badge/license-CeCILL--C-blue.svg)](LICENSE.en)

An independent fork evolving Nodedge into a generic, extensible engineering environment for scientific libraries, custom graphical interfaces and simulation kernels.

## Target workspaces

| Workspace | Purpose |
|---|---|
| Model Designer | Visual composition of typed engineering models |
| [Panel Designer](docs/development/panel-designer.md) | Create and run project panels with validated controls and live plots |
| [Simulation Studio](docs/development/simulation-studio.md) | Run, step and replay simulations with plugin solvers and Dats |
| Data Analyzer | Explore, compare and export results, building on Dats |

Target execution modes: reactive dataflow, explicit workflow/batch execution, and time-driven or event-driven simulation. Interactive panels are clients of these runtimes.

Simulation Studio supports [autonomous runtime plugins](docs/development/autonomous-runtimes.md) without a native solver. The planned [Astro](https://github.com/ludodo23/astro) adapter will use mode B, with Astro owning propagation and time. [SMP projects and Cadence](docs/development/smp.md) use the same runtime interface. Use [interactive control with Cadence 0.8](docs/development/smp.md#interactive-session-m61). Open the SMP editor from Simulation Studio or run `nodedge-smp`.

## Create a plugin

Choose **View → Plugin Manager → Create plugin…** in the model editor or run `nodedge plugin create mechanics`. Follow the [one-file plugin guide](docs/development/create-plugin.md) to turn Python functions into blocks.

## Status and development

Nodedge provides a graph editor, execution orchestration and Dats analysis. Computational blocks are supplied by separately installed, explicitly trusted plugins. Dependencies and packaging use PDM with a committed lockfile. CI runs regression tests on Windows and Ubuntu with Python 3.11/3.12 and validates built distributions. See the [development workflow](docs/development/pdm.md) and [contribution guide](CONTRIBUTING.rst).

- [Vision](VISION.md)
- [Architecture](ARCHITECTURE.md)
- [Roadmap](ROADMAP.md)
- [Architecture decisions](docs/adr/README.md)
- [Issues](https://github.com/ludodo23/nodedge/issues)

## Current installation and examples

Install Python 3.11 and PDM 2.29.8 first; see the [platform setup instructions](docs/development/pdm.md).

```text
git clone https://github.com/ludodo23/nodedge.git
cd nodedge
pdm use -f 3.11
pdm lock --check
pdm sync -G test -G dev
pdm run python -m ensurepip --upgrade
pdm run python -m pip install --no-deps ./plugins/nodedge-basic
pdm run python -m nodedge --trust-plugin nodedge_basic
```

See the [basic plugin guide](plugins/nodedge-basic/README.md) for a runnable model and the separate [numerics plugin](plugins/nodedge-numerics/README.md) for scientific functions. The inherited example models use the old block format and are not executable without their former blocks. No compatibility is promised for that format. The upstream PyPI package is not a release of this independent fork.

## Acknowledgements and license

Based on [Nodedge](https://github.com/nodedge/nodedge), copyright (c) 2020 Nodedge. We acknowledge its original authors and contributors. The original MIT license and copyright notices are preserved; see [LICENSES/MIT.txt](LICENSES/MIT.txt) and [NOTICE.md](NOTICE.md). The independently maintained derivative is distributed under [CeCILL-C 1.0](LICENSE.en), subject to existing third-party rights. Official texts: [French](LICENSE.fr) and [English](LICENSE.en). This fork follows its own roadmap.

## Plugins

The [plugin lifecycle and SDK guide](docs/development/plugin-lifecycle.md) explains trusted discovery, component descriptors, generated blocks and the standalone Scale example.

M2.1 makes all computational blocks independently installable plugins. See the [transition and remaining work](docs/development/plugin-only-transition.md), [ADR-0020](docs/adr/README.md#adr-0020--all-computational-blocks-are-plugins) and the [roadmap](ROADMAP.md).
