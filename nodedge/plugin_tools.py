"""Scaffold, inspect and explicitly load local plugins without importing Qt."""

import argparse
import hashlib
from importlib.metadata import entry_points
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from .core.plugins import PluginSession, discover_plugins


def create(name, parent=Path(".")):
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name) or name in {
        "core",
        "nodedge",
        "numpy",
        "legacy",
        "panel",
    }:
        raise ValueError("Use a lowercase namespace such as mechanics or flight_tools")
    module = f"nodedge_{name}"
    root = parent / ("nodedge-" + name.replace("_", "-"))
    root.mkdir()
    source = root / f"{module}.py"
    source.write_text(
        f'''from nodedge.sdk import Plugin

plugin = Plugin("{name}")


@plugin.block
def source(value=3.0):
    return value


@plugin.block
def gain(value: float, factor=2.0) -> float:
    """Multiply an input by an editable factor."""
    return value * factor


if __name__ == "__main__":
    assert gain(source()) == 6.0
    print("Gain test passed")
''',
        encoding="utf-8",
    )
    (root / "pyproject.toml").write_text(
        f'''[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "{root.name}"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["nodedge>=0.8.0"]

[project.entry-points."nodedge.plugins"]
{module} = "{module}:plugin"

[tool.setuptools]
py-modules = ["{module}"]
''',
        encoding="utf-8",
    )
    instructions = f"python {source.name}\nnodedge plugin check {source.name}\nnodedge --plugin-file {source.name}\n"
    (root / "README.md").write_text(
        f"# {root.name}\n\nRun in the Nodedge environment from this directory.\n\n```sh\n{instructions}```\n",
        encoding="utf-8",
    )
    return source


def activate_file(session, path, digest=None):
    path = Path(path).resolve()
    if path.suffix != ".py":
        raise ValueError("Select a Python plugin (.py)")
    source = path.read_bytes()
    actual = hashlib.sha256(source).hexdigest()
    if digest is not None and actual != digest:
        raise ValueError("Source changed. Review and enable the file again.")
    # Execute exactly the reviewed bytes, independent of bytecode caches.
    name = f"_nodedge_local_{actual}"
    spec = spec_from_file_location(name, path)
    if spec is None:
        raise ValueError(f"Cannot load {path}")
    module = module_from_spec(spec)
    sys.modules[name] = module
    try:
        exec(compile(source, str(path), "exec"), module.__dict__)
        if not callable(getattr(module, "plugin", None)):
            raise ValueError("Define plugin = Plugin('my_namespace') in the file")
        return session.activate(module.plugin())
    finally:
        sys.modules.pop(name, None)


def cli(argv):
    parser = argparse.ArgumentParser(prog="nodedge plugin")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("create").add_argument("name")
    commands.add_parser(
        "check", help="Execute and validate a trusted local plugin"
    ).add_argument("file")
    args = parser.parse_args(argv)
    try:
        if args.action == "create":
            source = create(args.name)
            print(
                f"Created {source}\nnodedge plugin check {source}\nnodedge --plugin-file {source}"
            )
        else:
            session = PluginSession()
            try:
                registry = activate_file(session, args.file).components
                for descriptor, _ in registry.components:
                    print(
                        descriptor.id,
                        "inputs:",
                        [p.name for p in descriptor.ports[:-1]],
                        "parameters:",
                        descriptor.configure({}),
                    )
                for provider in registry.simulation.providers.values():
                    print(provider.id, "runtime", provider.version, provider.backends)
                for name in registry.widgets:
                    print(name, "widget")
            finally:
                session.close()
    except Exception as exc:
        parser.exit(1, f"{type(exc).__name__}: {exc}\n")
    return 0


def lock_path():
    key = hashlib.sha256(sys.prefix.encode()).hexdigest()[:16]
    return Path.home() / ".nodedge" / key / "plugins.lock"


def installed():
    catalogue: dict[str, list[str] | None] = {}
    for ep in entry_points(group="nodedge.plugins"):
        if ep.name in catalogue or ep.dist is None:
            catalogue[ep.name] = None
        else:
            catalogue[ep.name] = [ep.dist.name, ep.dist.version, ep.value]
    return catalogue


def read_lock():
    path = lock_path()
    if not path.exists():
        return {"installed": {}, "files": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or set(data) != {"installed", "files"}
        or not all(isinstance(v, dict) for v in data.values())
        or not all(
            isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v)
            for v in data["files"].values()
        )
    ):
        raise ValueError("Invalid local plugin lock")
    return data


def write_lock(data):
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf-8"
    ) as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(f.name, path)


def load_gui_plugins(session, explicit, files):
    errors = {}
    try:
        lock = read_lock()
    except (OSError, ValueError) as exc:
        errors["plugins.lock"] = str(exc)
        lock = {"installed": {}, "files": {}}
    trusted = set(explicit)
    catalogue = installed() if lock["installed"] else {}
    for name, pin in lock["installed"].items():
        if name in trusted:
            continue
        if catalogue.get(name) and catalogue[name] == pin:
            trusted.add(name)
        else:
            errors[name] = (
                "Missing, ambiguous or changed version. Review in Plugin Manager."
            )
    errors.update(discover_plugins(session, trusted))
    paths = {**lock["files"], **{str(Path(f).resolve()): None for f in files}}
    for path, digest in paths.items():
        try:
            activate_file(session, path, digest)
        except Exception as exc:
            errors[path] = str(exc)
    return errors


def github_source(spec):
    """Accept an owner/repository and a tag or commit, never arbitrary pip flags."""
    spec = spec.removeprefix("https://github.com/")
    if not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9-]*/[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9][a-zA-Z0-9_.-]*",
        spec,
    ):
        raise ValueError("Expected owner/repository@tag or owner/repository@commit")
    repo, ref = spec.split("@")
    return f"git+https://github.com/{repo.removesuffix('.git')}.git@{ref}"


def package_commands(source):
    """Use only the current virtual environment and keep its existing dependencies."""
    from importlib.util import find_spec
    from shutil import which

    if sys.prefix == sys.base_prefix or getattr(sys, "frozen", False):
        raise ValueError(
            "Run Nodedge in a Python virtual environment to install packages."
        )
    if find_spec("pip"):
        prefix = [
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
        ]
        return [prefix + ["install", "--no-deps", source], prefix + ["check"]]
    uv = which("uv")
    if uv:
        prefix = [uv, "--no-config", "pip"]
        target = ["--python", sys.executable]
        return [
            prefix + ["install", *target, "--no-deps", source],
            prefix + ["check", *target],
        ]
    raise ValueError("Install pip in this environment or put uv on PATH.")
