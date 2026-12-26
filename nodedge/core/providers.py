"""Contracts for autonomous time sources. No native solver or project dependency."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable, Iterator, Protocol
from math import isfinite


class Engine(Protocol):
    units: dict[str, str]

    def samples(self, cancel) -> Iterator[tuple[float, dict[str, float]]]: ...
    def close(self) -> None: ...


@dataclass(frozen=True)
class Provider:
    id: str
    version: str
    title: str
    create: Callable[[dict], Engine]
    backends: tuple[str, ...] = ("thread",)
    controls: frozenset[str] = frozenset()
    reproducible: bool = False
    editor: Callable | None = None
    live: Callable | None = None

    def __post_init__(self):
        if self.live is not None and not callable(self.live):
            raise ValueError("Invalid live session factory")
        if self.editor is not None and not callable(self.editor):
            raise ValueError("Invalid runtime editor")
        if not all(
            isinstance(s, str) and s.strip()
            for s in (self.id, self.title, self.version)
        ) or not callable(self.create):
            raise ValueError("Invalid runtime identity or factory")
        if (
            not isinstance(self.backends, tuple)
            or not self.backends
            or len(set(self.backends)) != len(self.backends)
            or set(self.backends) - {"thread", "process"}
        ):
            raise ValueError("Unsupported runtime backend")
        if (
            not isinstance(self.controls, frozenset)
            or self.controls - {"pause", "resume", "step"}
            or (("pause" in self.controls) != ("resume" in self.controls))
            or ("step" in self.controls and "resume" not in self.controls)
        ):
            raise ValueError(
                "Pause and resume must be paired and available for stepping"
            )
        if type(self.reproducible) is not bool:
            raise ValueError("Expected a boolean replay capability")

    @property
    def capabilities(self):
        return self.controls | {"start", "initialize", "stop", "reset", "telemetry"}


@dataclass(frozen=True)
class ExternalConfig:
    runtime: str
    configuration: dict

    def __post_init__(self):
        if not isinstance(self.runtime, str) or not isinstance(
            self.configuration, dict
        ):
            raise ValueError("Expected a runtime ID and a JSON object")
        json.dumps(self.configuration, allow_nan=False)

    @classmethod
    def read(cls, runtime, path):
        def unique(pairs):
            obj = dict(pairs)
            if len(obj) != len(pairs):
                raise ValueError("Duplicate configuration key")
            return obj

        return cls(
            runtime,
            json.loads(
                Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique
            ),
        )


def channels(engine):
    units = engine.units
    if (
        not isinstance(units, dict)
        or not units
        or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str)
            for k, v in units.items()
        )
    ):
        raise ValueError("Runtime must declare named channels and units")
    return units.copy()


def checked_samples(engine, units, cancel):
    """Validate timestamps supplied by the engine without resampling or pacing."""
    previous: float | None = None
    for stamp, values in engine.samples(cancel):
        if cancel.is_set():
            return
        if (
            type(stamp) not in (int, float)
            or not isfinite(stamp)
            or (previous is not None and stamp <= previous)
        ):
            raise ValueError("Runtime times must be finite and strictly increasing")
        if (
            not isinstance(values, dict)
            or values.keys() != units.keys()
            or not all(type(v) in (float, int) and isfinite(v) for v in values.values())
        ):
            raise ValueError("Invalid runtime channels or values")
        previous = stamp
        yield stamp, values.copy()
