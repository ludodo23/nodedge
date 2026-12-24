# Plugin lifecycle contract

API version 1 provides a namespaced plugin ID, an activation callback and a deactivation callback in `nodedge.core.plugins`. The host explicitly supplies trusted Python code. A project file does not import a plugin. Discovery, compatibility reporting and application integration are separate M2 work items.

A `PluginSession` owns activation order. `activate` creates a private `ExecutorRegistry`, passes it in `PluginContext` and returns that context on success. A duplicate ID and unsupported API version are rejected. If activation raises, the session discards the context and calls deactivation to release partial resources. Implement deactivation so it can safely clean up a partially initialized plugin.

`close` attempts deactivation in reverse activation order, collects `(plugin_id, exception)` pairs, clears the session and can safely be called again. A closed session cannot activate more plugins. Callers must inspect cleanup errors. Registered executors run with the host's privileges. This contract does not sandbox untrusted code or interrupt blocking native calls.

## Install and run the Scale example

The example is a separate Python distribution with an `nodedge.plugins` entry point. Install the host and example into a disposable environment. Use the fork's own built wheel.

```bash
pdm build
python -m pip install --no-deps dist/*.whl
python -m pip install --no-deps plugins/nodedge-basic
python -m pip install --no-deps examples/plugins/scale
QT_QPA_PLATFORM=offscreen QT_API=pyside6 python -I tools/check_plugin_install.py
python -m nodedge --trust-plugin nodedge_basic --trust-plugin example_scale
```

In the editor create a Basic → Constant block and an Example → Scale block, connect them, set the constant to 4 and factor to 3.5. The result is 14. The example uses finite scalar parameters with bounds. The inspector generates controls from their declared types and limits. Plugin output ports and unsupported graphical metadata are checked before block registration. Plugin block files retain the component ID and exact version and must be opened with the same trusted plugin installed. The inherited editor supports up to two scalar inputs and one scalar output for this adapter. Each graphical input accepts one link. Output fan-out must be declared with `allow_multiple=True`.

For headless use, `ComponentDescriptor.instantiate` creates M1 graph nodes with stable instance IDs and a version marker in their parameters. Save using `nodedge.core.persistence.save_project`, then run `python -m nodedge.core run project.json --mode workflow --trust-plugin example_scale`. Reactive execution is available with `--mode dataflow` for plugins declaring the capability. Inputs and outputs are keyed by port descriptor ID. Versions and port schemas must match the installed descriptor. A registry currently permits one installed version of a component ID per session because the M1 executor registry is keyed by ID. Conflicting versions are rejected.

Discovery scans the `nodedge.plugins` entry-point group but executes only explicitly named trusted entries. Missing, ambiguous, failed and incompatible entries produce diagnostics without loading unrelated plugins. Activations use private contribution registries. IDs must be namespaced and cannot use the `core`, `nodedge`, `legacy` or `numpy` namespaces. Plugins are Python code running with the user's permissions. Only enable extensions from trusted sources. Plugin discovery never installs software or imports a module specified by a project file.

A plugin factory returns `Plugin(id, API_VERSION, activate, deactivate)`. `activate(context)` registers `(ComponentDescriptor, executor)` with `context.components`. An executor accepts `(inputs, parameters, execution_context)` and returns a mapping of output port names to values. It can cooperatively check cancellation through `execution_context.cancellation.check()`. Declare reactive capability only for pure operations. `deactivate()` releases resources and may be called after a partial activation. See `examples/plugins/scale/example_scale.py` for the full standalone implementation.


## Plugin-defined types

A trusted plugin may call `context.components.register_type(TypeDescriptor(...))` during activation. Type IDs use the same namespacing rules as components. Duplicate type IDs are rejected, and activation cleans up on failure. `collect_components(session).types` returns the declared descriptors. Add them to a project's `TypeRegistry` before saving any node that refers to them. On execution the CLI checks the saved descriptors against the installed plugin and rejects an incompatible definition. A shape dimension of `-1` means variable length while remaining rectangular. Zero still denotes an exactly empty dimension. Units, dimensions, frames and epochs are part of compatibility checks. No implicit conversions are performed.

The editor maps declared one-dimensional unitless array types to array sockets. Richer scientific metadata remains headless-only for this adapter. See the [numerics plugin](../../plugins/nodedge-numerics/README.md) for a working scalar and vector example.
