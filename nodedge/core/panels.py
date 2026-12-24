"""Panel schema, binding resolution and validated workflow commands. No GUI imports."""

from dataclasses import asdict, dataclass, replace
from urllib.parse import quote
from uuid import uuid4

from .components import Parameter
from .execution import ExecutorRegistry, RunPlan, run_workflow
from .graph import PortDirection
from .persistence import graph_from_dict, graph_to_dict, save_project

KINDS = {"float": "number", "int": "integer", "bool": "boolean", "str": "string"}


@dataclass(frozen=True)
class Widget:
    kind: str
    label: str
    path: str
    writable: bool = False
    id: str = ""

    @classmethod
    def create(cls, kind, label, path, writable=False):
        return cls(kind, label, path, writable, str(uuid4()))

    def __post_init__(self):
        if (
            not all(
                isinstance(s, str) and s.strip()
                for s in (self.id, self.kind, self.label, self.path)
            )
            or type(self.writable) is not bool
        ):
            raise ValueError("Invalid panel widget")


@dataclass(frozen=True)
class Panel:
    """The tuple defines layout from top to bottom."""

    rows: tuple[Widget, ...] = ()

    def __post_init__(self):
        if (
            not isinstance(self.rows, tuple)
            or not all(isinstance(w, Widget) for w in self.rows)
            or len({w.id for w in self.rows}) != len(self.rows)
        ):
            raise ValueError("Invalid or duplicate panel rows")

    def document(self):
        return {"version": 1, "rows": [asdict(w) for w in self.rows]}

    @classmethod
    def read(cls, project):
        if "panel" not in project.metadata:
            return cls()
        data = project.metadata["panel"]
        if (
            not isinstance(data, dict)
            or set(data) != {"version", "rows"}
            or type(data["version"]) is not int
            or data["version"] != 1
            or not isinstance(data["rows"], list)
        ):
            raise ValueError("Invalid or unsupported panel document")
        try:
            return cls(tuple(Widget(**row) for row in data["rows"]))
        except TypeError as exc:
            raise ValueError("Invalid panel row") from exc


@dataclass(frozen=True)
class Binding:
    node_id: str
    name: str
    kind: str
    unit: str | None
    parameter: Parameter | None = None
    port_id: str | None = None


class PanelModel:
    def __init__(self, project, registry):
        self.project = project
        self.widgets = registry.widgets
        self.bindings: dict[str, Binding] = {}
        self.executors = ExecutorRegistry()
        graph = project.graph
        for node in graph.nodes.values():
            descriptor, _ = registry.resolve(
                node.descriptor_id, node.parameters.get("__component_version__")
            )
            descriptor.validate_node(node)
            if "workflow" not in descriptor.capabilities:
                raise ValueError(f"Workflow unavailable for {descriptor.id}")
            prefix = "nodes/" + quote(node.id, safe="")
            for param in descriptor.parameters:
                self.bindings[f"{prefix}/parameters/{param.name}"] = Binding(
                    node.id, param.name, param.kind, param.unit, param
                )
            for port in node.ports:
                t = project.types.get(port.type_id)
                if port.type_id not in KINDS and t not in registry.types:
                    raise ValueError(f"Unverified plugin type {port.type_id}")
                if port.direction == PortDirection.OUTPUT and t.kind == "scalar":
                    self.bindings[f"{prefix}/outputs/{quote(port.id, safe='')}"] = (
                        Binding(
                            node.id,
                            port.descriptor_id,
                            KINDS[t.dtype],
                            t.unit,
                            port_id=port.id,
                        )
                    )
        used = {n.descriptor_id for n in graph.nodes.values()}
        for descriptor, executor in registry.components:
            if descriptor.id in used:

                def checked(inputs, params, context, d=descriptor, fn=executor):
                    values = dict(params)
                    values.pop("__component_version__")
                    return fn(inputs, d.configure(values), context)

                self.executors.register(descriptor.id, checked)
        self.configure(Panel.read(project))

    def configure(self, panel):
        controls = {}
        for w in panel.rows:
            binding = self.bindings.get(w.path)
            if binding is None:
                raise ValueError(f"Unknown binding {w.path}")
            if w.kind == "panel.control":
                if not binding.parameter or not w.writable or w.path in controls:
                    raise ValueError("Controls require a unique writable parameter")
                controls[w.path] = w.id
            elif w.writable:
                raise ValueError("Only parameter controls can write")
            elif w.kind == "panel.plot":
                if binding.kind not in ("number", "integer") or not binding.port_id:
                    raise ValueError("Plots require numeric outputs")
            elif w.kind != "panel.value":
                if (
                    w.kind not in self.widgets
                    or binding.kind not in self.widgets[w.kind][0]
                ):
                    raise ValueError(f"Unavailable or incompatible widget {w.kind}")
        self.panel = panel

    def save(self, path):
        save_project(
            replace(
                self.project,
                metadata={**self.project.metadata, "panel": self.panel.document()},
            ),
            path,
        )

    def value(self, path, outputs):
        b = self.bindings[path]
        if b.parameter:
            return self.project.graph.nodes[b.node_id].parameters.get(
                b.name, b.parameter.default
            )
        return outputs[b.port_id]

    def command(self, widget_id, value):
        widget = next((w for w in self.panel.rows if w.id == widget_id), None)
        if not widget or not widget.writable:
            raise ValueError("Read-only or unknown control")
        b = self.bindings[widget.path]
        if b.parameter is None:
            raise ValueError("Expected a parameter")
        # Publish a new graph only on edits. A running workflow keeps its snapshot.
        validated = b.parameter.validate(value)
        graph = graph_from_dict(graph_to_dict(self.project.graph))
        node = graph.nodes[b.node_id]
        graph.replace_node(
            replace(
                node,
                parameters={**node.parameters, b.name: validated},
            )
        )

        self.project = replace(self.project, graph=graph)

    def run(self, cancellation=None):
        graph = self.project.graph
        return run_workflow(
            graph,
            RunPlan.for_graph(graph),
            self.executors,
            self.project.types,
            cancellation,
        )
