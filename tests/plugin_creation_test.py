from pathlib import Path
import subprocess
import sys

import pytest

from nodedge import plugin_tools as tools
from nodedge.core.execution import ExecutionContext, CancellationToken
from nodedge.core.plugins import PluginSession, collect_components
from nodedge.sdk import Plugin


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


def test_function_becomes_block():
    plugin = Plugin("mechanics")

    @plugin.block(units={"mass": "kg"}, bounds={"mass": (0, None)}, output="force")
    def thrust(acceleration, mass=10.0):
        return acceleration * mass

    assert thrust(3) == 30
    session = PluginSession()
    registry = session.activate(plugin()).components
    descriptor, executor = registry.resolve("mechanics.thrust", "1")
    assert descriptor.parameters[0].unit == "kg"
    assert descriptor.ports[-1].allow_multiple
    ctx = ExecutionContext("test", CancellationToken())
    assert executor({"acceleration": 3}, {}, ctx) == {"force": 30}
    with pytest.raises(ValueError):
        executor({"acceleration": 3}, {"mass": -1}, ctx)
    with pytest.raises(ValueError):
        executor({"acceleration": True}, {}, ctx)
    session.close()


def test_widget_and_types():
    plugin = Plugin("test")

    @plugin.block
    def select(index: int, enabled=True, label="off") -> str:
        return str(index) if enabled else label

    @plugin.widget("string")
    def display(parent):
        return parent

    session = PluginSession()
    registry = session.activate(plugin()).components
    assert registry.widgets["test.display"] == (("string",), display)
    descriptor, _ = registry.resolve("test.select", "1")
    assert [port.type_id for port in descriptor.ports] == ["int", "str"]
    assert descriptor.configure({}) == {"enabled": True, "label": "off"}
    with pytest.raises(ValueError, match="Duplicate"):
        plugin.block(select)
    with pytest.raises(ValueError, match="two inputs"):
        plugin.block(lambda a, b, c: None)
    session.close()


def test_cli_and_scaffold(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert tools.cli(["create", "flight_tools"]) == 0
    source = Path("nodedge-flight-tools/nodedge_flight_tools.py")
    assert source.is_file()
    assert tools.cli(["check", str(source)]) == 0
    assert "flight_tools.gain" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        tools.create("flight_tools")
    with pytest.raises(ValueError):
        tools.create("../outside")
    with pytest.raises(ValueError):
        tools.create("core")
    source.write_text("x=3")
    with pytest.raises(SystemExit):
        tools.cli(["check", str(source)])
    assert "Define plugin" in capsys.readouterr().err


def test_gui_saved_file_and_change_detection(qtbot, home, monkeypatch):
    from PySide6.QtCore import Qt
    from nodedge.plugin_manager import PluginManager
    from nodedge.adapters.plugin_blocks import editor_blocks
    from nodedge.blocks.block_config import BLOCKS
    from nodedge.edge import Edge
    from nodedge.mdi_widget import MdiWidget

    path = tools.create("flight", home).resolve()
    dialog = PluginManager()
    qtbot.addWidget(dialog)
    dialog.file_row(str(path))
    item = dialog.list.item(dialog.list.count() - 1)
    assert item.checkState() == Qt.Unchecked
    item.setCheckState(Qt.Checked)
    monkeypatch.setattr(dialog, "confirm", lambda message: False)
    dialog.save()
    assert not tools.lock_path().exists()
    monkeypatch.setattr(dialog, "confirm", lambda message: True)
    dialog.save()
    session = PluginSession()
    assert tools.load_gui_plugins(session, [], []) == {}
    with editor_blocks(collect_components(session)) as errors:
        assert not errors
        window = MdiWidget()
        qtbot.addWidget(window)
        blocks = {cls.operationTitle: cls for cls in BLOCKS.values()}
        source = blocks["Source"](window.scene)
        gain = blocks["Gain"](window.scene)
        Edge(window.scene, source.outputSockets[0], gain.inputSockets[0])
        assert gain.eval() == 6
    session.close()
    marker = home / "imported"
    path.write_text(f"open({str(marker)!r},'w').close()")
    session = PluginSession()
    assert "changed" in tools.load_gui_plugins(session, [], [])[str(path)]
    assert not marker.exists()
    item.setCheckState(Qt.Unchecked)
    dialog.save()
    assert tools.read_lock()["files"] == {}
    session.close()


def test_distribution_pin(home, monkeypatch):
    from types import SimpleNamespace
    import importlib.metadata

    entry = SimpleNamespace(
        name="sample",
        dist=SimpleNamespace(name="dist", version="1"),
        value="example:plugin",
        load=lambda: pytest.fail("Unexpected import"),
    )
    monkeypatch.setattr(tools, "entry_points", lambda group: [entry])
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda group: [entry])
    tools.write_lock({"files": {}, "installed": tools.installed()})
    entry.dist.version = "2"
    assert "sample" in tools.load_gui_plugins(PluginSession(), [], [])
    monkeypatch.setattr(tools, "entry_points", lambda group: [entry, entry])
    assert tools.installed()["sample"] is None


def test_github():
    assert (
        tools.github_source("https://github.com/acme/demo@v1.0.0")
        == "git+https://github.com/acme/demo.git@v1.0.0"
    )
    for bad in ("user/repo", "--option", "a/b@v1#egg=else", "a/b@v1 x", "a/b@v1\n"):
        with pytest.raises(ValueError):
            tools.github_source(bad)


def test_cli_without_qt():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from nodedge.__main__ import main; sys.argv=['nodedge','plugin','--help'];\ntry: main()\nexcept SystemExit: pass\nassert 'PySide6' not in sys.modules",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_installer_runs_dependency_check(qtbot, home, monkeypatch):
    from nodedge import plugin_manager

    manager = plugin_manager.PluginManager()
    qtbot.addWidget(manager)
    monkeypatch.setattr(manager, "confirm", lambda message: True)
    monkeypatch.setattr(
        plugin_manager,
        "package_commands",
        lambda source: [
            [sys.executable, "-c", "print(10+2)"],
            [sys.executable, "-c", "print(50+7)"],
        ],
    )
    manager.install(str(home))
    qtbot.waitUntil(manager.list.isEnabled, timeout=5000)
    log = manager.log.toPlainText()
    assert "12" in log and "57" in log and "dependency check completed" in log
