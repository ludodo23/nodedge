"""One worker per run. A bounded live stream is independent of the disk record."""

from collections import deque
from dataclasses import asdict
from importlib.metadata import version, PackageNotFoundError
import json
import multiprocessing as mp
from pathlib import Path
import platform
from queue import Empty, Queue
import threading
import time
from uuid import uuid4
from typing import Callable, Protocol, runtime_checkable

from .simulation import Model, RunConfig
from .providers import ExternalConfig, channels, checked_samples

PROTOCOL = 1
TERMINAL = {"completed", "stopped", "failed"}
COMMANDS = {
    "ready": {"start", "step"},
    "running": {"pause"},
    "paused": {"resume", "step", "change"},
}


@runtime_checkable
class RuntimeAdapter(Protocol):
    """Client contract. Commands are acknowledged asynchronously by poll()."""

    capabilities: frozenset[str]
    status: str
    pending: bool
    error: str
    history: deque[tuple[float, dict[str, float]]]

    def initialize(self, config: RunConfig | ExternalConfig) -> None: ...
    def command(self, action: str, *args) -> None: ...
    def poll(self) -> str: ...
    def reset(self) -> None: ...
    def close(self, timeout: float = 2) -> None: ...


def versions(registry):
    packages = {}
    for name in ("nodedge", "numpy", "scipy"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = "source"
    result = {
        "python": platform.python_version(),
        "packages": packages,
        "solvers": {k: v.version for k, v in registry.solvers.items()},
        "blocks": {k: v.descriptor.version for k, v in registry.blocks.items()},
    }

    if registry.providers:
        result["runtimes"] = {k: p.version for k, p in registry.providers.items()}
    return result


def write_manifest(folder, data):
    temporary = folder / "manifest.tmp"
    temporary.write_text(json.dumps(data, allow_nan=False, indent=2), encoding="utf-8")
    temporary.replace(folder / "manifest.json")


def replay(registry, path, strict=True):
    """Yield the deterministic numerical sequence without running a wall clock."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data["protocol"] != PROTOCOL or data["status"] != "completed":
        raise ValueError("Expected a complete v1 run")
    config = (ExternalConfig if "runtime" in data["config"] else RunConfig)(
        **data["config"]
    )
    selected = registry.select(config)
    if strict and versions(selected) != data["versions"]:
        raise ValueError("Runtime or plugin version mismatch")
    if isinstance(config, ExternalConfig):
        provider = selected.provider(config.runtime)
        if not provider.reproducible:
            raise ValueError("This runtime does not support replay")
        engine = provider.create(config.configuration)
        try:
            if channels(engine) != data["units"]:
                raise ValueError("Runtime channel mismatch")
            if hasattr(engine, "control"):
                engine.control("start")
            yield from checked_samples(engine, data["units"], threading.Event())
        finally:
            engine.close()
        return
    model = Model(selected, config)
    yield model.time, model.sample()
    changes = iter(data["changes"])
    event = next(changes, None)
    for i in range(config.steps):
        while event and event[0] == i:
            model.change(*event[1:])
            event = next(changes, None)
        sample = model.step()
        yield model.time, sample
    if event:
        raise ValueError("Invalid change schedule")


def _autonomous(provider, config, folder, commands, cancel, emit, log):
    """Pump provider-owned samples. Only the provider advances simulated time."""
    engine = provider.create(config.configuration)
    count = 0
    last: tuple[float, dict[str, float]] | None = None
    status = "ready"
    try:
        units = channels(engine)
        log.update(units=units, status="incomplete")
        write_manifest(folder, log)
        emit("channels", units, True)
        samples = checked_samples(engine, units, cancel)
        with (folder / "samples.jsonl").open("x", encoding="utf-8") as stream:

            def transition(state):
                nonlocal status
                status = state
                log["events"].append([count, state])
                emit("status", state, True)

            transition("ready")
            while not cancel.is_set():
                try:
                    protocol, action, args = commands.get(
                        timeout=0 if status == "running" else 0.05
                    )
                except Empty:
                    if status != "running":
                        continue
                    action = "advance"
                else:
                    if (
                        protocol != PROTOCOL
                        or args
                        or action not in provider.capabilities
                        or action not in COMMANDS[status]
                    ):
                        raise ValueError(f"Invalid runtime command {action}")
                    if hasattr(engine, "control"):
                        engine.control(action)
                    if action == "pause":
                        if last is not None:
                            emit("sample", last, True)
                        transition("paused")
                        continue
                    if action in ("start", "resume"):
                        transition("running")
                        continue
                try:
                    row = next(samples)
                except StopIteration:
                    if not count and not cancel.is_set():
                        raise ValueError("Runtime completed without telemetry")
                    break
                last = row
                count += 1
                stream.write(json.dumps(row, allow_nan=False) + "\n")
                if action == "step":
                    emit("sample", row, True)
                    transition("paused")
                else:
                    emit("preview", (row,))
            if last is not None:
                emit("sample", last, True)
            status = "stopped" if cancel.is_set() else "completed"
            if status == "stopped" and hasattr(engine, "control"):
                engine.control("stop")
    finally:
        engine.close()
    log.update(status=status, samples_recorded=count)
    log["events"].append([count, status])
    write_manifest(folder, log)
    emit("status", status, True)


def _worker(registry, config, folder, backend, commands, events, cancel, slots):
    model = None
    status = "initializing"
    log = {
        "protocol": PROTOCOL,
        "backend": backend,
        "config": asdict(config),
        "changes": [],
        "events": [],
    }

    def emit(kind, payload, essential=False):
        packet = (PROTOCOL, kind, payload)
        if essential:
            events.put(packet, timeout=2)
        elif slots.acquire(False):
            # Leave room for command acknowledgements and the final sample.
            events.put_nowait((PROTOCOL, "preview", payload))

    def transition(state):
        nonlocal status
        status = state
        log["events"].append([model.index, state])
        emit("status", state, True)

    try:
        log["versions"] = versions(registry)
        if isinstance(config, ExternalConfig):
            _autonomous(
                registry.provider(config.runtime),
                config,
                folder,
                commands,
                cancel,
                emit,
                log,
            )
            return
        model = Model(registry, config)
        emit("channels", model.units, True)
        log.update(units=model.units, status="incomplete")
        write_manifest(folder, log)
        with (folder / "samples.jsonl").open("x", encoding="utf-8") as stream:
            # Batch an evenly spaced overview of accelerated runs. Never drop
            # recorded rows, single steps or the final timestamp.
            stride = 1 if config.realtime else (config.steps + 510) // 511
            batch: list[tuple[float, dict[str, float]]] = []
            flushed = time.monotonic()

            def flush_preview():
                nonlocal flushed
                if batch:
                    emit("preview", tuple(batch))
                    batch.clear()
                    flushed = time.monotonic()

            def record(sample, last=False):
                row = (model.time, sample)
                stream.write(json.dumps(row, allow_nan=False) + "\n")
                if last:
                    flush_preview()
                    emit("sample", row, True)
                elif model.index % stride == 0:
                    batch.append(row)
                    if len(batch) >= 16 or time.monotonic() - flushed >= 0.04:
                        flush_preview()

            record(model.sample(), True)
            transition("ready")
            deadline = time.monotonic()
            while not cancel.is_set():
                running = status == "running"
                wait = (
                    max(0, deadline - time.monotonic())
                    if running and config.realtime
                    else 0
                )
                timeout = min(wait, 0.05) if running else 0.05
                try:
                    protocol, action, args = commands.get(timeout=timeout)
                except Empty:
                    if not running or wait > 0:
                        continue
                    action = "advance"
                else:
                    if protocol != PROTOCOL or action not in COMMANDS[status]:
                        raise ValueError(f"Invalid command {action} in {status}")
                    if action == "change":
                        model.change(*args)
                        log["changes"].append([model.index, *args])
                        transition("paused")
                        continue
                    if action == "pause":
                        flush_preview()
                        emit("sample", (model.time, model.sample()), True)
                        transition("paused")
                        continue
                    if action in ("start", "resume"):
                        transition("running")
                        deadline = time.monotonic() + config.dt
                        continue
                sample = model.step()
                final = model.index == config.steps
                record(sample, final or action == "step")
                if final:
                    status = "completed"
                    break
                if action == "step":
                    transition("paused")
                deadline += config.dt
            else:
                status = "stopped"
                flush_preview()
                emit("sample", (model.time, model.sample()), True)
        log.update(status=status, steps_recorded=model.index)
        log["events"].append([model.index, status])
        write_manifest(folder, log)
        emit("status", status, True)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        log.update(status="failed", error=error)
        try:
            write_manifest(folder, log)
        finally:
            emit("error", error, True)


class Runtime:
    """Nonblocking controller shared by the GUI and headless clients."""

    capabilities = frozenset(
        {
            "initialize",
            "start",
            "pause",
            "resume",
            "step",
            "stop",
            "reset",
            "change",
            "telemetry",
        }
    )

    def __init__(self, registry, root, backend="thread"):
        if backend not in ("thread", "process"):
            raise ValueError("Unknown backend")
        self.registry = registry
        self.root = Path(root)
        self.backend = backend
        self.status = "idle"
        self.worker = None
        self.units: dict[str, str] = {}
        self.history: deque[tuple[float, dict[str, float]]] = deque(maxlen=512)
        self.error = ""
        self.pending = False

    def initialize(self, config):
        if self.status != "idle":
            raise ValueError("Reset before initializing")
        # Freeze the caller's JSON, including parameters and topology.
        config = type(config)(**json.loads(json.dumps(asdict(config), allow_nan=False)))
        selected = self.registry.select(config)
        if isinstance(config, ExternalConfig):
            provider = selected.provider(config.runtime)
            if self.backend not in provider.backends:
                raise ValueError(
                    f"{provider.id} does not support backend {self.backend}"
                )
            self.capabilities = provider.capabilities
        else:
            self.capabilities = Runtime.capabilities
        self.folder = self.root / uuid4().hex
        self.folder.mkdir(parents=True)
        queue: Callable
        event: Callable
        worker: Callable
        if self.backend == "process":
            ctx = mp.get_context("spawn")
            queue, event, worker = ctx.Queue, ctx.Event, ctx.Process
        else:
            queue, event, worker = Queue, threading.Event, threading.Thread
        self.commands = queue(4)
        self.events = queue(64)
        self.cancel = event()
        self.slots = (
            ctx.Semaphore if self.backend == "process" else threading.Semaphore
        )(56)
        self.status = "initializing"
        args = (
            selected,
            config,
            self.folder,
            self.backend,
            self.commands,
            self.events,
            self.cancel,
            self.slots,
        )
        self.worker = worker(target=_worker, args=args, daemon=True)
        try:
            self.worker.start()
        except Exception as exc:
            self.status = "failed"
            self.error = str(exc)
            self.worker = None
            raise

    def command(self, action, *args):
        if action == "stop" and self.status in {
            "initializing",
            "ready",
            "running",
            "paused",
        }:
            self.cancel.set()
            self.stop_deadline = time.monotonic() + 2
            self.status = "stopping"
            self.pending = False
            return
        if (
            action not in self.capabilities
            or self.pending
            or action not in COMMANDS.get(self.status, set())
        ):
            raise ValueError(f"Cannot {action} while {self.status}")
        if (action == "change" and len(args) != 3) or (action != "change" and args):
            raise ValueError("Invalid command arguments")
        self.commands.put_nowait((PROTOCOL, action, args))
        self.pending = True

    def poll(self):
        if not self.worker or self.status in TERMINAL:
            return self.status
        if (
            self.status == "stopping"
            and self.backend == "process"
            and time.monotonic() > self.stop_deadline
            and self.worker.is_alive()
        ):
            self.worker.terminate()
            self.status, self.error = "failed", "Worker did not acknowledge stop"
            return self.status
        exited = not self.worker.is_alive()
        for _ in range(64):
            try:
                protocol, kind, payload = self.events.get_nowait()
            except Empty:
                break
            if protocol != PROTOCOL or kind not in {
                "sample",
                "preview",
                "channels",
                "error",
                "status",
            }:
                self.status, self.error = "failed", "Invalid worker protocol"
                self.cancel.set()
                break
            if kind == "channels":
                self.units = payload
            elif kind == "preview":
                self.slots.release()
                self.history.extend(payload)
            elif kind == "sample":
                if self.history and self.history[-1][0] == payload[0]:
                    self.history.pop()
                self.history.append(payload)
            elif kind == "error":
                self.status, self.error = "failed", payload
                self.pending = False
            elif self.status != "stopping" or payload in TERMINAL:
                self.status = payload
                self.pending = False
        if exited and self.status not in TERMINAL:
            self.status, self.error = "failed", "Worker exited unexpectedly"
            self.pending = False
        return self.status

    def close(self, timeout=2):
        if not self.worker:
            return
        self.cancel.set()
        deadline = time.monotonic() + timeout
        while self.worker.is_alive() and time.monotonic() < deadline:
            self.poll()
            self.worker.join(0.01)
        if self.worker.is_alive():
            if self.backend == "thread":
                raise TimeoutError("Plugin has not returned from its current step")
            self.worker.terminate()
            self.worker.join(1)
            if self.worker.is_alive():
                self.worker.kill()
                self.worker.join()
            self.status, self.error = "failed", "Worker terminated"
        self.poll()
        if self.backend == "process":
            self.commands.close()
            self.events.close()
            self.worker.close()
        self.worker = None

    def reset(self):
        self.close()
        self.history.clear()
        self.units.clear()
        self.status = "idle"
        self.pending = False
        self.error = ""
