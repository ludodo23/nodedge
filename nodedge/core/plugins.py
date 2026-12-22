"""Versioned lifecycle for explicitly trusted, application-provided plugins.

Loading and discovery are separate concerns. Plugin code runs with the host's
permissions and must only be supplied by a trusted caller.
"""

from dataclasses import dataclass
import re
from typing import Callable

from .execution import ExecutorRegistry

API_VERSION = 1
_PLUGIN_ID = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")


@dataclass(frozen=True)
class PluginContext:
    """Resources made available to a plugin for its active lifetime."""

    executors: ExecutorRegistry


@dataclass(frozen=True)
class Plugin:
    """A factory-provided lifecycle contract, independent of discovery and Qt."""

    id: str
    api_version: int
    activate: Callable[[PluginContext], None]
    deactivate: Callable[[], None]

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _PLUGIN_ID.fullmatch(self.id):
            raise ValueError("Plugin ID must be a lowercase namespaced identifier")
        if type(self.api_version) is not int or self.api_version != API_VERSION:
            raise ValueError(f"Unsupported plugin API version: {self.api_version!r}")
        if not callable(self.activate) or not callable(self.deactivate):
            raise ValueError("Plugin lifecycle callbacks must be callable")


class PluginSession:
    """Activate trusted plugins and release them in reverse activation order.

    Each plugin receives a private executor registry. An activation failure
    discards that registry and invokes deactivation to release partial resources.
    """

    def __init__(self) -> None:
        self._active: dict[str, tuple[Plugin, PluginContext]] = {}
        self._closed = False

    @property
    def active_ids(self) -> tuple[str, ...]:
        return tuple(self._active)

    def activate(self, plugin: Plugin) -> PluginContext:
        if self._closed:
            raise RuntimeError("Plugin session is closed")
        if not isinstance(plugin, Plugin):
            raise TypeError("Expected a Plugin contract")
        if plugin.id in self._active:
            raise ValueError(f"Plugin already active: {plugin.id}")
        context = PluginContext(ExecutorRegistry())
        try:
            plugin.activate(context)
        except Exception as activation_error:
            try:
                plugin.deactivate()
            except Exception as cleanup_error:
                raise activation_error from cleanup_error
            raise
        self._active[plugin.id] = (plugin, context)
        return context

    def close(self) -> tuple[tuple[str, Exception], ...]:
        """Close once, reporting cleanup errors while still closing every plugin."""
        if self._closed:
            return ()
        self._closed = True
        errors = []
        for plugin, _ in reversed(tuple(self._active.values())):
            try:
                plugin.deactivate()
            except Exception as exc:
                errors.append((plugin.id, exc))
        self._active.clear()
        return tuple(errors)
