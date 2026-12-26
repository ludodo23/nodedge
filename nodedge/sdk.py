"""Small, Qt-free authoring API on top of the versioned plugin contract."""

from functools import partial
import inspect
from typing import get_type_hints

from .core.components import ComponentDescriptor, Parameter, Port
from .core.graph import PortDirection
from .core.plugins import API_VERSION, Plugin as Contract
from .core.types import TypeRegistry

_KINDS = {float: "number", int: "integer", bool: "boolean", str: "string"}


class Plugin:
    """Collect scalar functions. The instance itself is the entry-point factory."""

    def __init__(self, namespace):
        self.namespace = namespace
        self._blocks = {}
        self._widgets = {}
        self._runtimes = {}
        self._types = TypeRegistry()

    def block(
        self,
        fn=None,
        *,
        title=None,
        version="1",
        output="result",
        units=None,
        bounds=None,
    ):
        if fn is None:
            return partial(
                self.block,
                title=title,
                version=version,
                output=output,
                units=units,
                bounds=bounds,
            )
        if (
            inspect.iscoroutinefunction(fn)
            or inspect.isgeneratorfunction(fn)
            or inspect.isasyncgenfunction(fn)
        ):
            raise ValueError("A block must be a synchronous scalar function")
        hints = get_type_hints(fn)
        ports = []
        parameters = []
        units = dict(units or {})
        bounds = dict(bounds or {})
        for name, arg in inspect.signature(fn).parameters.items():
            if arg.kind not in (arg.POSITIONAL_OR_KEYWORD, arg.KEYWORD_ONLY):
                raise ValueError(
                    f"{name}: use named arguments without *args or **kwargs"
                )
            required = arg.default is arg.empty
            kind = hints.get(name, float if required else type(arg.default))
            if kind not in _KINDS:
                raise ValueError(f"{name}: expected float, int, bool or str")
            if required:
                ports.append(Port(name, PortDirection.INPUT, kind.__name__))
            else:
                minimum, maximum = bounds.pop(name, (None, None))
                parameters.append(
                    Parameter(
                        name,
                        _KINDS[kind],
                        arg.default,
                        minimum,
                        maximum,
                        units.pop(name, None),
                    )
                )
        if units or bounds:
            raise ValueError("Units and bounds require parameters with defaults")
        if len(ports) > 2:
            raise ValueError(
                "The editor supports up to two inputs. Give other parameters defaults."
            )
        result = hints.get("return", float)
        if result not in _KINDS:
            raise ValueError("Return a float, int, bool or str")
        ports.append(Port(output, PortDirection.OUTPUT, result.__name__, True))
        descriptor = ComponentDescriptor(
            f"{self.namespace}.{fn.__name__}",
            version,
            title or fn.__name__.replace("_", " ").title(),
            tuple(ports),
            tuple(parameters),
            documentation=inspect.getdoc(fn) or "",
        )
        if descriptor.id in self._blocks:
            raise ValueError(f"Duplicate block {descriptor.id}")

        def execute(inputs, params, context):
            context.cancellation.check()
            for port in ports[:-1]:
                self._types.validate_value(port.type_id, inputs[port.name])
            value = fn(**inputs, **descriptor.configure(params))
            self._types.validate_value(result.__name__, value)
            return {output: value}

        self._blocks[descriptor.id] = (descriptor, execute)
        return fn

    def widget(self, *kinds):
        def register(factory):
            name = f"{self.namespace}.{factory.__name__}"
            if name in self._widgets:
                raise ValueError(f"Duplicate widget {name}")
            self._widgets[name] = (kinds, factory)
            return factory

        return register

    def runtime(
        self,
        name,
        *,
        title,
        version,
        backends=("thread",),
        controls=(),
        reproducible=False,
        editor=None,
        live=None,
    ):
        """Expose a factory for a runtime that supplies its own time and signals."""
        from .core.providers import Provider

        def register(factory):
            key = f"{self.namespace}.{name}"
            if key in self._runtimes:
                raise ValueError(f"Duplicate runtime {key}")
            self._runtimes[key] = Provider(
                key,
                version,
                title,
                factory,
                tuple(backends),
                frozenset(controls),
                reproducible,
                editor,
                live,
            )
            return factory

        return register

    def __call__(self):
        def activate(context):
            if not self._blocks and not self._widgets and not self._runtimes:
                raise ValueError(
                    "Add a @plugin.block, @plugin.widget or @plugin.runtime"
                )
            for provider in self._runtimes.values():
                context.components.simulation.runtime(provider)
            for descriptor, executor in self._blocks.values():
                context.components.register(descriptor, executor)
            for name, (kinds, factory) in self._widgets.items():
                context.components.register_widget(name, kinds, factory)

        return Contract(f"{self.namespace}.plugin", API_VERSION, activate, lambda: None)
