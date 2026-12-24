# -*- coding: utf-8 -*-
import argparse
import logging
import os
import sys


def main() -> int:
    """
    Main function for Nodedge
    :return: `None`
    """
    if sys.argv[1:2] == ["plugin"]:
        from nodedge.plugin_tools import cli

        return cli(sys.argv[2:])
    os.environ["QT_API"] = "pyside6"
    logging.getLogger("canmatrix").setLevel(100)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--plugin-file",
        action="append",
        default=[],
        help="Execute a trusted Python plugin for this session",
    )
    parser.add_argument("--trust-plugin", action="append", default=[])
    args, qt_args = parser.parse_known_args()
    from nodedge.core.plugins import PluginSession, collect_components
    from nodedge.plugin_tools import load_gui_plugins
    from nodedge.adapters.plugin_blocks import editor_blocks

    session = PluginSession()
    errors = load_gui_plugins(session, args.trust_plugin, args.plugin_file)
    for name, message in errors.items():
        logging.warning("Plugin %s: %s", name, message)
    registry = collect_components(session)
    with editor_blocks(registry) as block_errors:
        for name, message in block_errors.items():
            logging.warning("Plugin %s: %s", name, message)
        try:
            return run_gui(
                [sys.argv[0], *qt_args], registry, {**errors, **block_errors}
            )
        finally:
            for name, error in session.close():
                logging.warning("Plugin cleanup %s: %s", name, error)


def run_gui(argv, registry=None, errors=None) -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from nodedge.logger import setupLogging
    from nodedge.nodedge_app_window import NodedgeAppWindow
    from nodedge.splash_screen import SplashScreen
    from nodedge.utils import dumpException

    app: QApplication = QApplication(argv)
    app.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.Floor)

    app.setApplicationName("Nodedge")
    splash = SplashScreen()
    splash.show()

    window = NodedgeAppWindow()
    if registry is not None:
        from nodedge.panel_designer import Designer

        def open_panel():
            dialog = Designer(registry, window)
            dialog.exec()
            dialog.deleteLater()

        window.mdiWindow.viewMenu.addAction("Panel Designer…", open_panel)

        def open_manager():
            from nodedge.plugin_manager import PluginManager

            dialog = PluginManager(errors, window)
            dialog.exec()
            dialog.deleteLater()

        window.mdiWindow.viewMenu.addAction("Plugin Manager…", open_manager)

        def open_studio():
            from nodedge.simulation_studio import Studio

            dialog = Studio(registry.simulation, window)
            dialog.exec()
            if dialog.dataset and window.datsWindow.openLog(dialog.dataset):
                window.datsWindow.plotCurves([dialog.signal.currentText()])
                window.mainWidget.setCurrentWidget(window.datsWindow)
            dialog.deleteLater()

        window.mdiWindow.viewMenu.addAction("Simulation Studio…", open_studio)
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
