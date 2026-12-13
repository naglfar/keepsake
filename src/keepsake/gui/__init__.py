"""Keepsake's graphical interface: Kirigami pages on top of the same core as the CLI.

Needs PySide6 built against the system's Qt (the distribution's package, not the one from
PyPI, which brings its own Qt that the system's Kirigami cannot be loaded into), plus
Kirigami and Kirigami Addons.
"""

import signal
import sys
from pathlib import Path


def main() -> int:
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QGuiApplication, QIcon
        from PySide6.QtQml import QQmlApplicationEngine
    except ImportError:
        print(
            "keepsake-gui needs PySide6 from your distribution (python-pyside6, "
            "python3-pyside6), plus Kirigami and Kirigami Addons.",
            file=sys.stderr,
        )
        return 1

    from keepsake.gui.backend import Backend

    app = QGuiApplication(sys.argv)
    app.setApplicationName("keepsake")
    app.setApplicationDisplayName("Keepsake")
    app.setOrganizationDomain("naglfar.de")
    # No setDesktopFileName() yet: without an installed desktop file, the portal refuses
    # the app id ("App info not found"). Comes with the desktop file.
    QIcon.setFallbackThemeName("breeze")
    app.setWindowIcon(QIcon.fromTheme("document-save-all"))
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C in the terminal quits

    backend = Backend()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    # Loaded from a file: Kirigami does not load into QML given as data without a URL.
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("qml") / "Main.qml")))
    if not engine.rootObjects():
        return 1
    return app.exec()
