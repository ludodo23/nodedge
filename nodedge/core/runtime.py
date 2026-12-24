"""One worker per run. A bounded live stream is independent of the disk record."""

from collections import deque
from dataclasses import asdict, replace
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

    def initialize(self, config: RunConfig) -> None: ...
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
    return {
        "python": platform.python_version(),
        "packages": packages,
        "solvers": {k: v.version for k, v in registry.solvers.items()},
        "blocks": {k: v.descriptor.version for k, v in registry.blocks.items()},
    }


def write_manifest(folder, data):
    temporary = folder / "manifest.tmp"
    temporary.write_text(json.dumps(data, allow_nan=False, indent=2), encoding="utf-8")
    temporary.replace(folder / "manifest.json")


def replay(registry, path, strict=True):
    """Yield the deterministic numerical sequence without running a wall clock."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data["protocol"] != PROTOCOL or data["status"] != "completed":
        raise ValueError("Expected a complete v1 run")
    config = RunConfig(**data["config"])
    selected = registry.select(config)
    if strict and versions(selected) != data["versions"]:
        raise ValueError("Runtime or plugin version mismatch")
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
        model = Model(registry, config)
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
        self.history: deque[tuple[float, dict[str, float]]] = deque(maxlen=512)
        self.error = ""
        self.pending = False

    def initialize(self, config):
        if self.status != "idle":
            raise ValueError("Reset before initializing")
        # Freeze the caller's JSON, including parameters and topology.
        config = replace(
            config, project=json.loads(json.dumps(config.project, allow_nan=False))
        )
        selected = self.registry.select(config)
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
        if self.pending or action not in COMMANDS.get(self.status, set()):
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
                "error",
                "status",
            }:
                self.status, self.error = "failed", "Invalid worker protocol"
                self.cancel.set()
                break
            if kind == "preview":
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
        self.status = "idle"
        self.pending = False
        self.error = ""
