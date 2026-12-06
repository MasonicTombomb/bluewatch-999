"""Bluewatch: 999 — UK emergency services dispatch simulator."""

from __future__ import annotations

import sys


def main() -> int:
    """Entry point registered as the ``bluewtach-999`` console script."""
    from PyQt6.QtWidgets import QApplication

    from .app.application import Application
    from .app.ui_settings import UiSettings
    from .ui.dispatch_console import DispatchConsole
    from .ui.theme import ThemeManager

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Bluewatch: 999")
    qt_app.setOrganizationName("Bluewatch")

    from .ui.qt_bus import install as install_qt_deliverer

    install_qt_deliverer()

    app = Application.bootstrap()

    ui_settings = UiSettings()
    theme_manager = ThemeManager(
        event_bus=app.event_bus, config=app.config, zoom=ui_settings.zoom()
    )
    theme_manager.set_theme(ui_settings.theme())
    app.ui_settings = ui_settings
    app.theme_manager = theme_manager

    console = DispatchConsole(app=app)
    console.show()

    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
