# Panel Designer

## Run the reference model

Follow the [basic plugin installation](../../plugins/nodedge-basic/README.md) in the same environment as Nodedge 0.7.0. Run `pdm run python -m nodedge --trust-plugin nodedge_basic`. Enter the model editor, choose **View → Panel Designer… → Open project…** and select [addition.panel.json](../../plugins/nodedge-basic/examples/addition.panel.json).

1. Choose **Run panel**. The first result is 5.
2. Change the first operand from 2 to 8 and press Enter. The sum becomes 11. The graph shows successive completed results.
3. Choose **Back to design**, select a row, change its label and choose **Apply**. Use **Move up** or **Move down** to reorder the rows. To create another display, select a binding, choose **Value**, enter a label and choose **Add**.
4. Choose **Save project as…** and reopen the saved copy. Its new labels, order and parameter values persist. Plot history starts fresh.

The designer opens an independent versioned project file. It does not edit the current legacy scene. Opening another file or closing the dialog discards unsaved edits. A project without a panel opens with an empty list. **Run panel** executes the entire workflow once. Each changed parameter requests another run. Enable **Repeat workflow** only for models safe to execute repeatedly, including any external side effects.

## Document and binding contract

Project metadata contains an optional `panel` object with integer `version` 1 and a `rows` array in display order. Each row has a stable unique `id`, a plain-text `label`, a widget `kind`, a binding `path` and an optional boolean `writable` defaulting to false. Project saves use atomic replacement. Bindings use percent-encoded instance IDs and descriptor parameter names.

- `nodes/<node-id>/parameters/<name>` selects a validated number, integer, boolean or string. Only `panel.control` with explicit write access may issue commands. Each parameter accepts one control. Numeric limits and units come from the component descriptor. Values use the declared unit without conversion.
- `nodes/<node-id>/outputs/<port-id>` selects a scalar output. Use `panel.plot` for numeric output history or `panel.value` for scalar output and parameter readouts.

Only trusted components with workflow support are accepted. Missing widgets, schema mismatches, invalid bindings and duplicate identifiers prevent opening the panel. The runtime samples at most ten times per second, keeps 256 samples per plot and runs one workflow at a time on a worker thread. Intervening edits are coalesced. Stop and close wait for cooperative cancellation. This is an in-process workflow client. It provides no process isolation or simulation clock.

## Contribute a read-only widget

In a trusted plugin activation callback, call `context.components.register_widget("example.lcd", ("number", "integer"), create_lcd)`. The factory receives a Qt parent and returns a QWidget with a fast `setValue(value)` method on the GUI thread. Import Qt inside the factory so headless activation still works. Other supported kinds are `boolean` and `string`. The `panel.` namespace is reserved. Documents cannot supply Python imports or plugin trust.

See the [Scale example](../../examples/plugins/scale/example_scale.py). Install it alongside the basic plugin and append `--trust-plugin example_scale` to the launch command. Choose **example.lcd** and bind it to the sum.
