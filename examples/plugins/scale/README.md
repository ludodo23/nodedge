# Scale example plugin

This standalone example contributes a scalar Scale block through the Nodedge plugin API. It is installed and explicitly trusted independently of the Nodedge host and the basic-block plugin. See the [plugin lifecycle guide](../../../docs/development/plugin-lifecycle.md) for a complete example.

Version 1.1 requires Nodedge 0.7.0 and adds a read-only LCD to the [Panel Designer](../../../docs/development/panel-designer.md). Its Qt factory loads only when the panel renders.
