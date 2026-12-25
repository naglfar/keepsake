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
        from PySide6.QtCore import QStandardPaths, QUrl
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

    from keepsake import APP_ID, i18n
    from keepsake.gui import translation
    from keepsake.gui.backend import Backend

    i18n.start()

    # A QApplication, not a QGuiApplication, as in KDE's own Kirigami applications: the KDE
    # platform theme only offers its file dialog to one (KdePlatformTheme::
    # usePlatformNativeDialog), and the desktop style draws with QStyle.
    arguments = list(sys.argv)
    own_theme = bool(os.environ.get("APPIMAGE")) and not os.environ.get("QT_QPA_PLATFORMTHEME")
    if own_theme:
        # The AppImage has no plasma-integration (it needs KIO and much of Plasma), so Qt
        # would show its own file dialog; through the portal, it is the system's. Given as
        # an argument, as a variable would reach the programs Keepsake starts.
        arguments += ["-platformtheme", "xdgdesktopportal"]
    app = QApplication(arguments)
    _translate_qt(app)
    if not os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        QQuickStyle.setStyle("org.kde.desktop")
    app.setApplicationName("keepsake")
    app.setApplicationDisplayName("Keepsake")
    app.setOrganizationDomain("amilias.org")
    # The desktop file ties the window to its entry (on Wayland, the taskbar finds name
    # and icon only this way). Without one installed, as when run from a checkout, the
    # portal refuses the app id ("App info not found"), so it is only set when there is.
    if QStandardPaths.locate(QStandardPaths.ApplicationsLocation, f"{APP_ID}.desktop"):
        app.setDesktopFileName(APP_ID)
    QIcon.setFallbackThemeName("breeze")
    # An icon theme that has one of the same name replaces Keepsake's own; installed,
    # Keepsake's own comes from hicolor, the theme every other one falls back to.
    app.setWindowIcon(QIcon.fromTheme(APP_ID) if QIcon.hasThemeIcon(APP_ID) else _icon())
    if own_theme:
        from keepsake.gui import fonts

        app.setFont(fonts.general())
        backend = Backend(fonts.small())
    else:
        backend = Backend()
    _quit_on_signals(app, backend)
    if own_theme:
        _follow_colors(app)
    engine = QQmlApplicationEngine()
    translation.install(engine)
    engine.rootContext().setContextProperty("backend", backend)
    # Loaded from a file: Kirigami does not load into QML given as data without a URL.
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("qml") / "Main.qml")))
    if not engine.rootObjects():
        return 1
    return app.exec()


def _follow_colors(app) -> None:
    """Take over new colors while the window is open, after a restore or when they are
    changed in System Settings. plasma-integration does this for other applications; the
    AppImage has none. The Breeze style reads the colors again on the same signal, but
    nothing draws with them until this event."""
    from PySide6.QtCore import SLOT, QCoreApplication, QEvent, QObject, QTimer, Slot
    from PySide6.QtDBus import QDBusConnection

    class Listener(QObject):
        @Slot(int, int)
        def changed(self, kind: int, _argument: int) -> None:
            if kind == 0:  # KHintsSettings::PaletteChanged
                # The Breeze style gets this signal too and has to read the new colors
                # before the window is redrawn. Qt does not say which of the two is told
                # first, so give the style a moment.
                QTimer.singleShot(50, self.redraw)

        def redraw(self) -> None:
            QCoreApplication.sendEvent(app, QEvent(QEvent.Type.ApplicationPaletteChange))

    QDBusConnection.sessionBus().connect(
        "",
        "/KGlobalSettings",
        "org.kde.KGlobalSettings",
        "notifyChange",
        Listener(app),  # lives as long as the application
        SLOT("changed(int,int)"),
    )


def _translate_qt(app) -> None:
    """Qt's own texts, such as those of the buttons "Save" and "Cancel", in the user's
    language. In a Plasma session its platform theme does it, which the AppImage lacks."""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    translator = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
    if translator.load(QLocale.system(), "qtbase", "_", folder):
        app.installTranslator(translator)


def _quit_on_signals(app, backend) -> None:
    """Ctrl+C in the terminal, a plain kill or the terminal closing quit Keepsake, but
    not in the middle of a restore or a save: then it quits once the Plasma shell runs again
    or the backup is written."""
    from PySide6.QtCore import QTimer

    from keepsake import running

    asked: list[int] = []

    def quit_requested(number: int, _frame: object) -> None:
        if backend.must_finish:
            if not asked:
                print("keepsake-gui: quitting once the files are written", file=sys.stderr)
            asked.append(number)
        else:
            app.quit()

    for number in running.QUIT_SIGNALS:
        signal.signal(number, quit_requested)
    backend.busyChanged.connect(lambda: app.quit() if asked and not backend.busy else None)
    # Python runs signal handlers only when it gets control; the Qt event loop alone would
    # hold them until the next event.
    timer = QTimer(app)
    timer.timeout.connect(lambda: None)
    timer.start(250)


def _icon():
    """The application icon when none is installed: a keepsake box holding Plasma
    desktops. Small sizes have their own simpler drawings, as Breeze icons do; Qt does
    not pick an SVG by size, so every size is drawn here."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer

    folder = Path(__file__).with_name("icons")
    icon = QIcon()
    for size in (16, 22, 32, 48, 64, 128, 256):
        name = {16: "keepsake-16.svg", 22: "keepsake-22.svg"}.get(size, "keepsake.svg")
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        QSvgRenderer(str(folder / name)).render(painter)
        painter.end()
        icon.addPixmap(pixmap)
    return icon
