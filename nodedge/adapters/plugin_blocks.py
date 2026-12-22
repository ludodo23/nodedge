"""Generate compatible legacy Qt blocks for explicitly trusted components."""

from contextlib import contextmanager
from zlib import crc32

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
    "string": SocketType.String,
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


def block_class(descriptor, executor):
    inputs = [p for p in descriptor.ports if p.direction == PortDirection.INPUT]
    outputs = [p for p in descriptor.ports if p.direction == PortDirection.OUTPUT]
    if (
        "reactive" not in descriptor.capabilities
        or len(inputs) > 2
        or len(outputs) != 1
    ):
        raise ValueError(f"{descriptor.id}: editor requires reactive scalar ports")
    if any(p.type_id not in SOCKETS for p in descriptor.ports):
        raise ValueError(f"{descriptor.id}: unsupported graphical port type")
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
        inputSocketTypes = [SOCKETS[p.type_id] for p in inputs]
        outputSocketTypes = [SOCKETS[p.type_id] for p in outputs]

        def __init__(self, scene):
            super().__init__(scene)
            self.params = [ValidatedParam(p) for p in descriptor.parameters]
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
            return result[outputs[0].name]

        def serialize(self):
            data = super().serialize()
            data["component"] = {"id": descriptor.id, "version": descriptor.version}
            return data

        def deserialize(self, data, *args, **kwargs):
            if data.get("component") != {
                "id": descriptor.id,
                "version": descriptor.version,
            }:
                raise ValueError("Incompatible plugin version")
            values = descriptor.configure(
                {k: p["value"] for k, p in data["params"].items()}
            )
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
                block = block_class(descriptor, executor)
                associateOperationCodeWithBlock(block.operationCode, block)
                added.append(block.operationCode)
            except Exception as exc:
                errors[descriptor.id] = str(exc)
        yield errors
    finally:
        for code in added:
            del BLOCKS[code]
