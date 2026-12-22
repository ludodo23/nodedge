# Plugin lifecycle contract

API version 1 provides a namespaced plugin ID, an activation callback and a deactivation callback in `nodedge.core.plugins`. The host explicitly supplies trusted Python code. A project file does not import a plugin. Discovery, compatibility reporting and application integration are separate M2 work items.

A `PluginSession` owns activation order. `activate` creates a private `ExecutorRegistry`, passes it in `PluginContext` and returns that context on success. A duplicate ID and unsupported API version are rejected. If activation raises, the session discards the context and calls deactivation to release partial resources. Implement deactivation so it can safely clean up a partially initialized plugin.

`close` attempts deactivation in reverse activation order, collects `(plugin_id, exception)` pairs, clears the session and can safely be called again. A closed session cannot activate more plugins. Callers must inspect cleanup errors. Registered executors run with the host's privileges. This contract does not sandbox untrusted code or interrupt blocking native calls.
