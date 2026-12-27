"""Small, offline 2025 SMP document profile. No Qt or kernel bindings."""

from dataclasses import dataclass, field
import re
from xml.etree import ElementTree as ET

BASE = "http://www.ecss.nl/smp/2025/Smdl/"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
XLINK = "http://www.w3.org/1999/xlink"
MAX_NS = 2**63 - 1


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z][A-Za-z0-9_]*", value):
        raise ValueError(f"Invalid SMP name {value!r}")
    return value


@dataclass(frozen=True)
class Member:
    kind: str
    type_ref: str
    input: bool
    output: bool
    unit: str


@dataclass
class Component:
    name: str
    kind: str
    uuid: str
    members: dict[str, Member] = field(default_factory=dict)


def catalogue(xml):
    if (
        not isinstance(xml, str)
        or len(xml) > 2_000_000
        or "<!DOCTYPE" in xml
        or "<!ENTITY" in xml
        or "\x00" in xml
    ):
        raise ValueError("Oversized catalogue or unsupported XML declaration")
    root = ET.fromstring(xml)
    if root.tag != f"{{{BASE}Catalogue}}Catalogue":
        raise ValueError("Expected SMP 2025 Catalogue")
    types, warnings, ids = {}, [], set()
    for node in root.iter():
        key = node.get("Id")
        if key is not None:
            if key in ids:
                raise ValueError(f"Duplicate Id {key}")
            ids.add(key)

    def visit(parent, depth=0):
        if depth > 32:
            raise ValueError("Excessive catalogue nesting")
        for node in parent:
            kind = node.get(f"{{{XSI}}}type", "").split(":")[-1]
            if node.tag == "Namespace":
                visit(node, depth + 1)
            elif node.tag == "Type" and kind in ("Model", "Service"):
                name = identifier(node.get("Name"))
                if name in types:
                    raise ValueError(f"Ambiguous component {name}")
                component = types[name] = Component(name, kind, node.get("Uuid", ""))
                for item in node:
                    if item.tag not in (
                        "Field",
                        "EntryPoint",
                        "EventSource",
                        "EventSink",
                        "Reference",
                        "Container",
                    ):
                        warnings.append(f"{name}: unsupported {item.tag}")
                        continue
                    key = identifier(item.get("Name"))
                    if key in component.members:
                        raise ValueError(f"Duplicate member {name}.{key}")
                    ref = next(
                        (
                            x.get(f"{{{XLINK}}}href", "")
                            for x in item
                            if x.tag
                            in ("Type", "Interface", "EventType", "DefaultComponent")
                        ),
                        "",
                    )
                    for child in item:
                        if child.tag not in (
                            "Type",
                            "Interface",
                            "EventType",
                            "DefaultComponent",
                        ):
                            warnings.append(f"{name}.{key}: unsupported {child.tag}")
                    flags = [item.get(k, "false") for k in ("Input", "Output")]
                    if set(flags) - {"true", "false", "0", "1"}:
                        raise ValueError("Invalid boolean")
                    component.members[key] = Member(
                        item.tag,
                        ref,
                        *(v in ("true", "1") for v in flags),
                        item.get("Unit", ""),
                    )
            else:
                warnings.append(f"Unsupported {node.tag} {kind}")

    visit(root)
    if not types:
        raise ValueError("No supported model or service")
    return types, warnings


def duration(ns):
    return f"PT{ns // 10**9}.{ns % 10**9:09d}S"


def document(prefix, kind):
    return ET.Element(
        f"{prefix}:{kind}",
        {f"xmlns:{prefix}": BASE + kind, "xmlns:xsi": XSI, "Id": kind, "Name": kind},
    )


def documents(project):
    """Validate a project and produce launcher inputs in dependency order."""
    for key, width in (("instances", 3), ("links", 2), ("schedule", 4)):
        rows = project.get(key)
        if not isinstance(rows, list) or any(
            not isinstance(row, list) or len(row) != width for row in rows
        ):
            raise ValueError(f"Expected {width} columns in {key}")
    types, _ = catalogue(project["catalogue"])
    result = {}
    instances = {}
    for name, model, origin in project["instances"]:
        identifier(name)
        if (
            name in instances
            or model not in types
            or origin not in ("factory", "existing")
        ):
            raise ValueError(f"Invalid instance {name} ({model})")
        instances[name] = types[model]
        if origin == "factory":
            if types[model].kind != "Model":
                raise ValueError("Services must already exist")
            root = document("a", "Assembly")
            ET.SubElement(root, "Model", Name=name, Implementation=model)
            result[f"model{len(result)}.smpasb"] = root

    def member(path, kind):
        owner, _, name = path.partition(".")
        item = instances[owner].members.get(name) if owner in instances else None
        if not item or item.kind not in kind.split("|"):
            raise ValueError(f"Unknown {kind} {path}")
        return item

    links = document("l", "LinkBase")
    targets = set()
    for source, target in project["links"]:
        a = member(source, "Field|EventSource")
        b = member(target, "Field|EventSink")
        link_type = check_link(a, b)
        if target in targets:
            raise ValueError(f"Repeated target {target}")
        targets.add(target)
        owner, name = source.split(".")
        component = ET.SubElement(links, "Component", Path="/" + owner)
        link = ET.SubElement(component, "Link", {"xsi:type": link_type})
        ET.SubElement(link, "OwnerPath").text = name
        ET.SubElement(link, "ClientPath").text = "/" + target
    if targets:
        result["connections.smplnk"] = links
    schedule = document("s", "Schedule")
    schedule.set("xmlns:xlink", XLINK)
    for i, (path, start, cycle, repeat) in enumerate(project["schedule"]):
        member(path, "EntryPoint")
        if (
            any(
                type(n) is not int or not 0 <= n <= MAX_NS
                for n in (start, cycle, repeat)
            )
            or (repeat and not cycle)
            or start + cycle * repeat > MAX_NS
        ):
            raise ValueError(f"Invalid schedule for {path}")
        task = ET.SubElement(schedule, "Task", Id=f"T{i}", Name=f"T{i}")
        activity = ET.SubElement(
            task, "Activity", {"xsi:type": "s:Trigger"}, Id=f"A{i}", Name=f"A{i}"
        )
        ET.SubElement(activity, "EntryPoint").text = "/" + path
        event = ET.SubElement(
            schedule,
            "Event",
            {"xsi:type": "s:SimulationEvent"},
            Id=f"E{i}",
            Name=f"E{i}",
            SimulationTime=duration(start),
            CycleTime=duration(cycle),
            RepeatCount=str(repeat),
        )
        ET.SubElement(event, "Task", {"xlink:href": f"#T{i}"})
    if project["schedule"]:
        result["events.smpsed"] = schedule
    if (
        not project["fields"]
        or not isinstance(project["fields"], dict)
        or len(project["fields"]) > 256
    ):
        raise ValueError("Select 1–256 fields")
    for path, unit in project["fields"].items():
        if (
            not re.fullmatch(r"/[A-Za-z]\w*/[A-Za-z]\w*", path)
            or member(path[1:].replace("/", "."), "Field").unit != unit
        ):
            raise ValueError(f"Invalid channel or unit {path}")
    if (
        not isinstance(project["modules"], list)
        or not project["modules"]
        or len(set(project["modules"])) != len(project["modules"])
    ):
        raise ValueError("Expected unique module names")
    for name in project["modules"]:
        identifier(name)
    return {
        name: ET.tostring(root, encoding="unicode") for name, root in result.items()
    }


def interval(text):
    """Convert a positive frequency or duration to whole nanoseconds."""
    from decimal import Decimal

    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(hz|ns|ms|s)?", text.strip(), re.I)
    if not match or not Decimal(match[1]):
        raise ValueError("Use a positive value in Hz, s, ms or ns")
    value = Decimal(match[1])
    unit = (match[2] or "ns").lower()
    result = (
        Decimal(10**9) / value
        if unit == "hz"
        else value * {"s": 10**9, "ms": 10**6, "ns": 1}[unit]
    )
    if not 1 <= result <= MAX_NS:
        raise ValueError("Interval outside nanosecond range")
    return round(result)


def check_link(a, b):
    if a.type_ref != b.type_ref:
        raise ValueError("Incompatible types")
    if a.kind == "EventSource" and b.kind == "EventSink":
        return "l:EventLink"
    if (
        a.kind == b.kind == "Field"
        and a.output
        and b.input
        and a.type_ref
        and a.unit == b.unit
    ):
        return "l:FieldLink"
    raise ValueError("Incompatible port directions, kinds or units")
