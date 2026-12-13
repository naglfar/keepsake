"""Keepsake's graphical interface: Kirigami pages on top of the same core as the CLI.

Needs PySide6 built against the system's Qt (the distribution's package, not the one from
PyPI, which brings its own Qt that the system's Kirigami cannot be loaded into), plus
Kirigami and Kirigami Addons.
"""

import os
import signal
import sys
from pathlib import Path


def main() -> int:
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QIcon
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print(
            "keepsake-gui needs PySide6 from your distribution (python-pyside6, "
            "python3-pyside6), plus Kirigami and Kirigami Addons.",
            file=sys.stderr,
        )
        return 1

    from keepsake.gui.backend import Backend

    # A QApplication, not a QGuiApplication, as in KDE's own Kirigami applications: the KDE
    # platform theme only offers its file dialog to one (KdePlatformTheme::
    # usePlatformNativeDialog), and the desktop style draws with QStyle.
    app = QApplication(sys.argv)
    if not os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        QQuickStyle.setStyle("org.kde.desktop")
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
