# Simulation Studio

Select the runtime independently from its execution backend. This guide covers the native runtime. For an external engine without numerical plugins, follow the [autonomous provider guide](autonomous-runtimes.md).

## Try a damped oscillator

Install Nodedge 0.9.0. In the model editor, open **View → Plugin Manager**. Install Dynamics and Solvers before checking both entries and saving the selection. The shortcuts require the fork's v0.9.0 tag. For a development checkout use **Install folder** on [nodedge-dynamics](../../plugins/nodedge-dynamics) and [nodedge-solvers](../../plugins/nodedge-solvers) instead. Restart Nodedge.

1. Open **View → Simulation Studio** and select **Dynamics · Mass Spring Damper**. Choose **solvers.rk4**, a 0.01 s step and 1,000 steps. The initial position is 1 m and velocity is zero.
2. Select **Step** for one interval. Inspect position, velocity and acceleration using the selector above the plot. **Resume** advances the clock. **Pause** allows changes to algebraic parameters such as acceleration.mass. Click **Apply parameter** before resuming. Changes affect subsequent steps.
3. For an unchanged run, position at 10 seconds is approximately 0.079116 m. Compare against Euler using **Reset** and a smaller step. Reset clears the worker and its states while keeping configured parameters. Select the example again to restore defaults.
4. **Stop** finalizes a partial recording. **Open in Dats** exports the selected run to MF4, loads all channels with their units and plots the selected signal. All runs use unique directories under `~/.nodedge/runs`. Large runs consume disk space even when the preview skips samples.

**Real-time pacing** targets the wall clock on a best-effort basis. Uncheck it for accelerated execution. The kernel uses an integer step index times the configured interval in both modes. Initial conditions are sampled at zero. Wall-clock delays never alter the numerical step.

**Open project** and **Save project as** use versioned projects containing simulation descriptors. For custom topologies use the graph API as in the oscillator factory. The legacy scene editor and M4 workflow panels cannot schedule state feedback. Studio uses a separate simulation project. Solver, clock and runtime settings are captured in the run manifest.

## Headless execution and verification

In a virtual environment with the host and both plugins installed, run the following command and copy the path it prints into the second command.

```sh
python -m nodedge.core simulate --backend process --example dynamics.mass_spring_damper --solver solvers.rk4 --dt 0.01 --steps 1000 --seed 0 --trust-plugin nodedge_dynamics --trust-plugin nodedge_solvers
python -m nodedge.core replay runs/<run-id>/manifest.json --trust-plugin nodedge_dynamics --trust-plugin nodedge_solvers
```

Alternatively use `--project path.json`, `--backend thread`, or `--example dynamics.discrete_transfer`. The latter implements y[k+1] = pole × y[k] + gain × u[k]. With a unit input and defaults the first four values are 0, 0.5, 0.75 and 0.875. The discrete update runs once per sampling interval.

The v1 manifest records the graph and inputs, step, count, seed, pacing, backend, Python and numerical package versions, solver and component versions, lifecycle events, parameter changes and outcome. The initial manifest is marked incomplete until finalization. Each line in `samples.jsonl` contains simulation time and the scalar output of each node keyed by stable instance ID. Replay requires a completed run, verifies versions and compares every sample exactly. For reproducibility use the same host build, plugins and numerical platform. Version strings alone cannot guarantee identical plugin code. Only explicitly trusted, installed plugins can supply callbacks.

## Extension contract

A plugin registers contributions in `context.components.simulation` during activation. Numeric algorithms live in separately installed packages. A solver receives a callable for the coupled derivatives, the current time, an immutable state tuple and a step size. It returns one finite value per continuous state in the same order. For example, a midpoint method can be registered inside an existing plugin.

```python
from nodedge.core.simulation import Solver

def midpoint(rhs, t, y, h):
    first = rhs(t, y)
    half = tuple(v + h * d / 2 for v, d in zip(y, first, strict=True))
    slope = rhs(t + h / 2, half)
    return tuple(v + h * d for v, d in zip(y, slope, strict=True))

def activate(context):
    context.components.simulation.solver(Solver("demo.midpoint", "1.0.0", midpoint))
```

A Dynamic contribution wraps a simulation-only ComponentDescriptor. Its evaluate callback accepts time, named float inputs, the current scalar state or None, and validated parameters. Algebraic callbacks compute a signal, continuous callbacks compute a derivative and discrete callbacks compute the next state. Stateful initialization receives parameters and the run's seeded random generator. Evaluations should be pure because integrators can request multiple stages. Feedback must cross stored state. All transitions use the same previous state, with discrete values held across solver stages. Inputs must be connected and single-source. One float output per node is supported. Unit labels describe results and do not trigger dimensional conversions.

The reference oscillator uses acceleration = (force − spring × position − damping × velocity) / mass. Its two integrators form a coupled state vector. The host contains no oscillator, integrator or solver implementation. Arbitrary-order transfer functions, legacy block migration, event scheduling and hard real-time guarantees are outside this increment.

## Backend and telemetry contract

RuntimeAdapter exposes capabilities, initialize, command, poll, reset and close. A ready worker accepts start or step. Running accepts pause, and paused accepts resume, step or a validated algebraic parameter change. Stop is cooperative at step boundaries. Poll for acknowledgement before issuing another command. The worker starts from a frozen JSON project snapshot. Thread mode requires cooperative plugins. Process mode uses spawn and requires importable module-level callbacks. Use installed packages for that mode. Stalled subprocesses can be terminated. Isolation protects the UI from a worker crash but grants the worker the same OS permissions.

Protocol v1 carries command and event tuples between trusted local endpoints. The command queue holds four packets, the event queue 64. Up to 56 preview packets of at most 16 samples can be outstanding, leaving capacity for acknowledgements and final samples. The display polls every 50 ms, keeping 512 samples. Accelerated runs sample the preview across the configured duration. Full resolution is written independently to disk. MF4 conversion processes chunks of 8,192 rows off the GUI thread. Dats loads the exported file for analysis.

For the deployment boundary see the [remote execution review](remote-execution.md).
