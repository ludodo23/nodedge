# Autonomous runtime plugins

The runtime determines which engine advances time and produces results. The backend places it in a worker thread or a spawned process. The host UI polls telemetry independently. An engine can run with only its own plugin and dependencies installed.

## Try a standalone runtime

Use Nodedge 0.10.0 and **View → Plugin Manager → Install folder** to install [examples/plugins/timeline](../../examples/plugins/timeline). Enable nodedge_runtime_timeline, save and restart. You can leave both native numerical plugins uninstalled.

1. In **View → Simulation Studio**, choose **Recorded timeline**. When no native engine is configured it is selected automatically.
2. Browse to [timeline.json](../../examples/plugins/timeline/timeline.json). Pick a backend and press **Step**. The first timestamp is 2 seconds.
3. Press **Resume**. The last timestamp is 7.75 seconds. Open the recorded signal in Dats to inspect all five irregularly spaced samples.

From a terminal, run the following commands in the repository root with the host and example installed. Replace the manifest path with the one printed by the first command.

```sh
python -m nodedge.core simulate --runtime demo.timeline --configuration examples/plugins/timeline/timeline.json --backend process --trust-plugin nodedge_runtime_timeline
python -m nodedge.core replay runs/<run-id>/manifest.json --trust-plugin nodedge_runtime_timeline
```

The native CLI remains the default. Autonomous providers receive their own JSON object. The CLI rejects native solver, step count, step duration and seed flags in this mode. Studio hides the corresponding controls. Configuration files never grant plugin trust. Manifests include the full configuration, so keep secrets out of it.

## Implement a provider

Register an importable class or factory with `@plugin.runtime` as shown in the [working example](../../examples/plugins/timeline/nodedge_runtime_timeline.py). The resulting ID combines the plugin namespace and registration name. A provider declares its version, title, allowed backends and optional controls. The default supports thread execution with start, stop and reset. Opt into pause and resume together. Step is optional and advances to the next emitted sample. A stepped stream reports completion when the next request reaches its end.

The factory runs in the selected backend and receives a private copy of the JSON configuration. Return an engine with the following interface.

- `units` maps each fixed channel name to a unit string. Use an empty string for a dimensionless signal.
- `samples(cancel)` yields pairs containing simulated seconds and a dictionary of finite scalar values matching the channel names. Times must increase strictly. They may start away from zero and need no uniform interval. The engine defines the sampling schedule. Poll the cancellation event even while waiting for an external engine.
- An optional `control(action)` handles start, pause, resume, step and cooperative stop. The worker suspends iteration while paused. An independently running engine must implement its own pause and resume before advertising them. A provider that can block indefinitely should use process mode.
- `close()` releases resources after completion, cancellation or failure. Forced process termination cannot guarantee plugin cleanup.

Replay is opt-in. Set `reproducible=True` only if a fresh start reproduces the same samples independently of UI pacing and pause commands. Version and channel checks precede comparison. The preview is bounded and may skip samples. Recording preserves the original timestamps and all accepted values.

## Scientific integrations

Astro uses mode B. Its future adapter must bind an autonomous propagator with its own numerical integration, time and events. M3 tracks the binding audit, frame and epoch metadata, trajectory visualization and numerical reference checks. The demo reads recorded data and makes no orbital predictions.

The future SMP adapter must respect kernel-owned scheduling and lifecycle services. Only expose commands supported by the actual simulator. The M5.1 exchange format covers scalar signals and JSON configuration. Native SMP configuration parsing, catalogues, services and conformance testing belong to M6.
