# Plugin-only transition

ADR-0020 makes Nodedge responsible for graph editing, validation, execution orchestration and interfaces. Computational blocks and executors belong to separately installable plugins. An empty host registers no computational blocks and does not discover or execute plugin code unless explicitly trusted.

## First increment

The `nodedge-basic` distribution contributes scalar constants, addition, subtraction, multiplication and division through the public SDK. Its reference project and installation instructions are in [the plugin guide](../../plugins/nodedge-basic/README.md). The editor and headless workflow use the same component descriptors and executors. Plugin blocks carry a version marker. A missing or incompatible plugin prevents the graphical model from being opened and reports the component without clearing the current scene.

The development version is 0.6.0 because the transition removes the built-in computational API and changes the headless CLI to require a project. No release or tag is implied by that version declaration. The basic plugin requires Nodedge 0.6.0 or later. These changes are breaking for previous models and callers. The maintainer confirmed that no user projects depend on the old format.

## Remaining work

The former stateless NumPy functions are available as finite, unitless scalar and one-dimensional vector components in the separate `nodedge-numerics` plugin. Multidimensional arrays and physical-unit arithmetic are not included in this initial extraction. Stateful simulation components, including integration and discrete transfer functions, depend on runtime work and are tracked in [#82](https://github.com/ludodo23/nodedge/issues/82). The legacy arbitrary Python block and historical model files are not included in the new basic plugin. Python code generation for plugin components is unavailable and reports an error instead of generating an empty program. The M2.1 numerical extraction covers the selected scalar and vector capabilities described in [#81](https://github.com/ludodo23/nodedge/issues/81).

There is no automatic project migration. Old example models remain in the repository as historical material and cannot execute their removed block codes. Third-party notices and upstream attribution are retained.
