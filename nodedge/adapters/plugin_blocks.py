"""Generate compatible legacy Qt blocks for explicitly trusted components."""

from contextlib import contextmanager
from zlib import crc32

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from nodedge.blocks.block import Block
from nodedge.blocks.block_config import BLOCKS, associateOperationCodeWithBlock
from nodedge.blocks.block_param import BlockParam, BlockParamType
from nodedge.core.execution import CancellationToken, ExecutionContext
from nodedge.core.graph import PortDirection
from nodedge.socket_type import SocketType

PARAMETERS = {
    "number": BlockParamType.Float,
    "integer": BlockParamType.Int,
    "boolean": BlockParamType.Bool,
    "string": BlockParamType.ShortText,
}
SOCKETS = {
    "number": SocketType.Number,
    "float": SocketType.Float,
    "integer": SocketType.Integer,
    "boolean": SocketType.Boolean,
    "bool": SocketType.Boolean,
    "int": SocketType.Integer,
    "string": SocketType.String,
    "str": SocketType.String,
}


class ValidatedParam(BlockParam):
    def __init__(self, spec):
        self.spec = spec
        value = float(spec.default) if spec.kind == "number" else spec.default
        super().__init__(
            spec.name, value, PARAMETERS[spec.kind], spec.minimum, spec.maximum
        )
        self.unit = spec.unit

    @BlockParam.value.setter
    def value(self, value):
        self.spec.validate(value)
        BlockParam.value.fset(self, value)


def block_class(descriptor, executor, declared_types=()):
    inputs = [p for p in descriptor.ports if p.direction == PortDirection.INPUT]
    outputs = [p for p in descriptor.ports if p.direction == PortDirection.OUTPUT]
    if (
        "reactive" not in descriptor.capabilities
        or len(inputs) > 2
        or len(outputs) != 1
    ):
        raise ValueError(f"{descriptor.id}: editor requires reactive scalar ports")
    socket_types = dict(SOCKETS)
    for spec in declared_types:
        if (
            spec.kind == "array"
            and len(spec.shape) == 1
            and spec.unit is None
            and spec.dimension is None
            and spec.frame is None
            and spec.epoch is None
        ):
            socket_types[spec.id] = SocketType.Array
    if any(p.type_id not in socket_types for p in descriptor.ports):
        raise ValueError(f"{descriptor.id}: unsupported graphical port type")
    if any(port.allow_multiple for port in inputs):
        raise ValueError(
            f"{descriptor.id}: graphical inputs cannot accept multiple links"
        )
    for parameter in descriptor.parameters:
        if parameter.kind == "integer":
            values = (parameter.default, parameter.minimum, parameter.maximum)
            if any(
                value is not None
                and (type(value) is not int or not -(2**31) <= value < 2**31)
                for value in values
            ):
                raise ValueError(f"{descriptor.id}: integer parameter exceeds Qt range")
        if parameter.kind == "number":
            values = (parameter.default, parameter.minimum, parameter.maximum)
            if any(value is not None and abs(value) > 1e100 for value in values):
                raise ValueError(f"{descriptor.id}: numeric parameter exceeds Qt range")
    key = f"{descriptor.id}@{descriptor.version}".encode()

    class PluginBlock(Block):
        operationCode = 0x40000000 | (crc32(key) & 0x3FFFFFFF)
        operationTitle = descriptor.title
        libraryTitle = descriptor.id.split(".")[0]
        plugin_key = (descriptor.id, descriptor.version)
        plugin_descriptor = descriptor
        inputSocketTypes = [socket_types[p.type_id] for p in inputs]
        outputSocketTypes = [socket_types[p.type_id] for p in outputs]

        def __init__(self, scene):
            super().__init__(scene)
            for socket, port in zip(self.inputSockets, inputs):
                socket.allowMultiEdges = port.allow_multiple
            for socket, port in zip(self.outputSockets, outputs):
                socket.allowMultiEdges = port.allow_multiple
            self.params = [ValidatedParam(p) for p in descriptor.parameters]
            self.result_label = QLabel("—", self.graphicsNode.content)
            self.result_label.setTextFormat(Qt.PlainText)
            self.result_label.setToolTip("Last computed output, truncated for display")
            self.graphicsNode.content.hLayout.addWidget(self.result_label)
            self.graphicsNode.setToolTip(descriptor.documentation)

        def evalImplementation(self):
            params = descriptor.configure({p.name: p.value for p in self.params})
            values = {
                port.name: self.inputNodeAt(i).eval() for i, port in enumerate(inputs)
            }
            result = executor(
                values, params, ExecutionContext(str(self.id), CancellationToken())
            )
            if not isinstance(result, dict) or set(result) != {outputs[0].name}:
                raise ValueError("Plugin returned incompatible outputs")
            value = result[outputs[0].name]
            text = str(value)
            self.result_label.setText(text if len(text) <= 160 else text[:157] + "...")
            return value

        def serialize(self):
            data = super().serialize()
            data["component"] = {"id": descriptor.id, "version": descriptor.version}
            return data

        @classmethod
        def validate_serialized(cls, data):
            if data.get("component") != {
                "id": descriptor.id,
                "version": descriptor.version,
            }:
                raise ValueError("Incompatible plugin version")
            for key, ports in (("inputSockets", inputs), ("outputSockets", outputs)):
                sockets = data.get(key)
                if not isinstance(sockets, list) or len(sockets) != len(ports):
                    raise ValueError("Incompatible plugin socket count")
                for index, (socket, port) in enumerate(zip(sockets, ports)):
                    if (
                        not isinstance(socket, dict)
                        or socket.get("index") != index
                        or socket.get("socketType") != socket_types[port.type_id].value
                        or socket.get("allowMultiEdges") is not port.allow_multiple
                    ):
                        raise ValueError("Incompatible plugin socket schema")
            params = data.get("params")
            if not isinstance(params, dict) or set(params) != {
                p.name for p in descriptor.parameters
            }:
                raise ValueError("Incompatible plugin parameter schema")
            try:
                return descriptor.configure(
                    {key: value["value"] for key, value in params.items()}
                )
            except (KeyError, TypeError) as exc:
                raise ValueError("Invalid plugin parameter data") from exc

        def deserialize(self, data, *args, **kwargs):
            values = self.validate_serialized(data)
            for param in self.params:
                value = values[param.name]
                param.value = (
                    float(value) if param.paramType == BlockParamType.Float else value
                )
            return super().deserialize({**data, "params": {}}, *args, **kwargs)

    return PluginBlock


@contextmanager
def editor_blocks(registry):
    added = []
    errors = {}
    try:
        for descriptor, executor in registry.components:
            try:
                block = block_class(descriptor, executor, registry.types)
                associateOperationCodeWithBlock(block.operationCode, block)
                added.append(block.operationCode)
            except Exception as exc:
                errors[descriptor.id] = str(exc)
        yield errors
    finally:
        for code in added:
            del BLOCKS[code]
