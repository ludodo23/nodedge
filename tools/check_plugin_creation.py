"""Run inside the disposable wheel CI environment after generating a plugin."""

from pathlib import Path
import time
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from nodedge.plugin_manager import PluginManager
from nodedge.plugin_tools import load_gui_plugins
from nodedge.core.plugins import PluginSession, collect_components


def main():
    app = QApplication([])
    root = Path("nodedge-smoke").resolve()
    assert (root / "nodedge_smoke.py").is_file()
    with patch("nodedge.plugin_tools.lock_path", return_value=root / "plugins.lock"):
        manager = PluginManager()
        with patch.object(manager, "confirm", return_value=True):
            manager.install(str(root))
            deadline = time.monotonic() + 120
            while not manager.list.isEnabled() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.02)
            log = manager.log.toPlainText()
            assert "dependency check completed" in log, log
            assert any(
                manager.list.item(i).text().startswith("nodedge_smoke ")
                for i in range(manager.list.count())
            ), log
            assert not manager.selection()["installed"]
        session = PluginSession()
        assert not load_gui_plugins(session, ["nodedge_smoke"], [])
        assert len(collect_components(session).components) == 2
        session.close()
        manager.close()


if __name__ == "__main__":
    main()
