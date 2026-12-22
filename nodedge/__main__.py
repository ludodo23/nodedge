# -*- coding: utf-8 -*-
import argparse
import logging
import os
import sys

from PySide6.QtCore import Qt

_logger_canmatrix = logging.getLogger("canmatrix")
_logger_canmatrix.setLevel(100)

from PySide6.QtWidgets import QApplication

from nodedge.logger import setupLogging
from nodedge.nodedge_app_window import NodedgeAppWindow
from nodedge.splash_screen import SplashScreen
from nodedge.utils import dumpException

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))  # noqa: E402
os.environ["QT_API"] = "pyside6"
# os.environ["QT_FONT_DPI"] = "96"  # FIX Problem for High DPI and Scale above 100%


def main() -> int:
    """
    Main function for Nodedge
    :return: `None`
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--trust-plugin", action="append", default=[])
    args, qt_args = parser.parse_known_args()
    from nodedge.core.plugins import PluginSession, collect_components, discover_plugins
    from nodedge.adapters.plugin_blocks import editor_blocks

    session = PluginSession()
    errors = discover_plugins(session, set(args.trust_plugin))
    for name, message in errors.items():
        logging.warning("Plugin %s: %s", name, message)
    with editor_blocks(collect_components(session)) as block_errors:
        for name, message in block_errors.items():
            logging.warning("Plugin %s: %s", name, message)
        try:
            return run_gui([sys.argv[0], *qt_args])
        finally:
            for name, error in session.close():
                logging.warning("Plugin cleanup %s: %s", name, error)


def run_gui(argv) -> int:
    app: QApplication = QApplication(argv)
    app.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.Floor)

    app.setApplicationName("Nodedge")
    splash = SplashScreen()
    splash.show()

    window = NodedgeAppWindow()
    setupLogging()

    # window = MdiWindow()
    # splash.closeSignal.connect(window.show)
    window.showMaximized()
    splash.close()

    try:
        return app.exec()
    except Exception as e:
        dumpException(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
