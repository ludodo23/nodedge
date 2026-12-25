"""Versioned lifecycle for explicitly trusted, application-provided plugins.

Loading and discovery are separate concerns. Plugin code runs with the host's
permissions and must only be supplied by a trusted caller.
"""

from dataclasses import dataclass
import re
from typing import Callable

from .execution import ExecutorRegistry
from .components import ComponentRegistry

API_VERSION = 1
_PLUGIN_ID = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")


@dataclass(frozen=True)
class PluginContext:
    """Resources made available to a plugin for its active lifetime."""

    executors: ExecutorRegistry
    components: ComponentRegistry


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
        context = PluginContext(ExecutorRegistry(), ComponentRegistry())
        try:
            plugin.activate(context)
            for _, active in self._active.values():
                active.components.simulation.check(context.components.simulation)
                if active.components.widgets.keys() & context.components.widgets.keys():
                    raise ValueError("Duplicate plugin widget IDs")
            known = {
                descriptor.id
                for _, active in self._active.values()
                for descriptor, _ in active.components.components
            }
            duplicate = known.intersection(
                descriptor.id for descriptor, _ in context.components.components
            )
            known_types = {
                descriptor.id
                for _, active in self._active.values()
                for descriptor in active.components.types
            }
            duplicate_types = known_types.intersection(
                descriptor.id for descriptor in context.components.types
            )
            if duplicate_types:
                raise ValueError(
                    f"Duplicate plugin type IDs: {sorted(duplicate_types)}"
                )
            if duplicate:
                raise ValueError(f"Duplicate component IDs: {sorted(duplicate)}")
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


def discover_plugins(session: PluginSession, trusted: set[str]):
    """Load only explicitly trusted entry-point names; isolate per-plugin errors."""
    from importlib.metadata import entry_points

    candidates = entry_points(group="nodedge.plugins")
    errors = {}
    for name in sorted(trusted):
        matches = [item for item in candidates if item.name == name]
        if len(matches) != 1:
            errors[name] = "Entry point is missing or ambiguous"
            continue
        try:
            plugin = matches[0].load()()
            session.activate(plugin)
        except Exception as exc:
            errors[name] = f"{type(exc).__name__}: {exc}"
    return errors


def collect_components(session: PluginSession):
    """Collect active contributions without allowing partial or duplicate IDs."""
    registry = ComponentRegistry()
    for _, context in session._active.values():
        registry.simulation.merge(context.components.simulation)
        for name, (kinds, factory) in context.components.widgets.items():
            registry.register_widget(name, kinds, factory)
        for descriptor in context.components.types:
            registry.register_type(descriptor)
        for descriptor, executor in context.components.components:
            registry.register(descriptor, executor)
    return registry
