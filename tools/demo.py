#!/usr/bin/env python3
"""Keepsake's window with made-up settings: to try it out and to take pictures of it.

    tools/demo.py                          open the window
    tools/demo.py --shots                  save pictures of all views in build/demo/
    tools/demo.py --shots system backup    only these views

The settings, a backup and an earlier restore are made in a temporary folder, which is the
home folder of the demo. Saving, restoring and undoing work, but only there: the Plasma shell,
KWin and every other program are replaced by stand-ins. What comes from this system is only
read: icons, the names of settings and their defaults.

Needs PySide6 and Kirigami from the distribution, as the window itself, so it runs with the
system's Python.
"""

import argparse
import dataclasses
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

VERSIONS = {
    "older": ("5.27.12", "6.8.4"),
    "same": ("6.8.4", "6.8.4"),
    "newer": ("6.8.4", "5.27.12"),
}
"""``--backup`` → the Plasma of the backup and of the demo's system."""

ACTIVITY = "11111111-2222-3333-4444-555555555555"
LAYOUT = "plasma-org.kde.plasma.desktop-appletsrc"
SCREENS = [
    {"name": "DP-1", "width": 2560, "height": 1440, "scale": 1.0, "label": "Example 27"},
]

# -- the settings -------------------------------------------------------------------------

BEFORE = {  # on the system the backup is from
    ".config/kdeglobals": """
[General]
ColorScheme=BreezeDark
AccentColor=233,100,58
font=Noto Sans,11,-1,5,400,0,0,0,0,0,0,0,0,0,0,1

[Icons]
Theme=Tela

[KDE]
AnimationDurationFactor=0.5
LookAndFeelPackage=org.kde.breezedark.desktop
""",
    ".config/plasmarc": "[Theme]\nname=example-glass\n",
    ".config/kcminputrc": """
[Keyboard]
NumLock=0
RepeatDelay=300

[Mouse]
cursorTheme=Breeze_Light
""",
    ".config/kwinrc": """
[Desktops]
Number=4
Rows=2

[Effect-overview]
BorderActivate=7

[Plugins]
wobblywindowsEnabled=true
cubeEnabled=true

[Windows]
FocusPolicy=FocusFollowsMouse
Placement=Centered
RollOverDesktops=true
""",
    ".config/kglobalshortcutsrc": """
[kwin]
Overview=Meta+Tab,Meta+W,Toggle Overview
Window Maximize=Meta+Up,Meta+PgUp,Maximize Window
_k_friendly_name=KWin

[services][org.kde.konsole.desktop]
_launch=Meta+Return
""",
    f".config/{LAYOUT}": f"""
[Containments][1]
activityId={ACTIVITY}
lastScreen=0
location=0
plugin=org.kde.plasma.folder
wallpaperplugin=org.kde.image

[Containments][1][Applets][3]
plugin=org.kde.plasma.weather

[Containments][2]
formfactor=2
lastScreen=0
location=4
plugin=org.kde.panel

[Containments][2][Applets][4]
plugin=org.kde.plasma.kickoff

[Containments][2][Applets][5]
plugin=org.kde.plasma.icontasks

[Containments][2][Applets][5][Configuration][General]
launchers=applications:org.kde.dolphin.desktop,applications:com.example.Editor.desktop

[Containments][2][Applets][6]
plugin=org.kde.plasma.digitalclock

[Containments][2][Applets][6][Configuration][Appearance]
showSeconds=Always

[Containments][2][General]
AppletOrder=4;5;6

[Containments][7]
lastScreen=1
location=3
plugin=org.kde.panel
""",
    ".config/dolphinrc": "[DetailsMode]\nPreviewSize=32\n\n[General]\nShowFullPath=true\n",
    ".config/konsolerc": "[Desktop Entry]\nDefaultProfile=Example.profile\n",
    ".config/katerc": "[KTextEditor View]\nIcon Bar=true\nScroll Bar MiniMap=false\n",
    ".local/share/konsole/Example.profile": "[General]\nName=Example\n",
    ".local/share/color-schemes/Evening.colors": "[General]\nName=Evening\n",
    ".local/share/icons/Tela/index.theme": "[Icon Theme]\nName=Tela\n",
    ".local/share/kwin/scripts/tiles/metadata.json": '{"KPlugin": {"Id": "tiles"}}',
}
HERE = {  # on the demo's system
    ".config/kdeglobals": """
[General]
ColorScheme=BreezeLight

[KDE]
AnimationDurationFactor=0.7
LookAndFeelPackage=org.kde.breeze.desktop
""",
    ".config/kwinrc": """
[Desktops]
Number=2
Rows=1

[Effect-blur]
BlurStrength=8

[NightColor]
Active=true

[Plugins]
magiclampEnabled=true
squashEnabled=false

[TabBox]
HighlightWindows=false

[Windows]
BorderSnapZone=20
CenterSnapZone=15
FocusPolicy=FocusFollowsMouse
Placement=Smart
""",
    ".config/kcminputrc": "[Keyboard]\nRepeatDelay=400\nRepeatRate=35\n",
    ".config/konsolerc": "[KonsoleWindow]\nRememberWindowSize=false\n",
    ".config/kglobalshortcutsrc": """
[kwin]
Overview=Meta+W,Meta+W,Toggle Overview
Window Close=Alt+F4\\tMeta+Q,Alt+F4,Close Window
Window Maximize=Meta+PgUp,Meta+PgUp,Maximize Window
_k_friendly_name=KWin
""",
    f".config/{LAYOUT}": f"""
[Containments][1]
activityId={ACTIVITY}
lastScreen=0
location=0
plugin=org.kde.plasma.folder

[Containments][2]
lastScreen=0
location=4
plugin=org.kde.panel

[Containments][2][Applets][4]
plugin=org.kde.plasma.kickoff
""",
    ".config/dolphinrc": "[General]\nShowFullPath=false\n",
    ".config/katerc": "[KTextEditor View]\nIcon Bar=true\n",
}
BOTH = {
    ".config/kactivitymanagerdrc": (
        f"[activities]\n{ACTIVITY}=Default\n\n[main]\ncurrentActivity={ACTIVITY}\n"
    ),
}
STORE = {
    "icons": [("Tela icon theme", "1279924", "2026-10-01", ".local/share/icons/Tela/*")],
    "kwinscripts": [("Tiles", "1000001", "1.4", ".local/share/kwin/scripts/tiles/*")],
}
FAVORITES_BEFORE = ("org.kde.dolphin", "org.kde.kate", "org.kde.konsole", "com.example.Editor")
FAVORITES_HERE = ("org.kde.dolphin", "systemsettings")
OLD_DEFAULTS = {
    ("kdeglobals", "KDE", "SingleClick"): "true",
    ("kwinrc", "Windows", "ElectricBorderDelay"): "150",
    ("kwinrc", "MouseBindings", "CommandAll1"): "Move",
}
"""Defaults the backup's system had, where this one has others."""


def write_home(home: Path, files: dict[str, str], favorites: tuple[str, ...]) -> None:
    for name, content in {**BOTH, **files}.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip("\n"))
    database = home / ".local/share/kactivitymanagerd/resources/database"
    database.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE ResourceLink "
            "(usedActivity TEXT, initiatingAgent TEXT, targettedResource TEXT)"
        )
        connection.executemany(
            "INSERT INTO ResourceLink VALUES (':global', ?, ?)",
            [
                ("org.kde.plasma.favorites.applications", f"applications:{app}.desktop")
                for app in favorites
            ],
        )
    connection.close()


def write_store(home: Path) -> None:
    folder = home / ".local/share/knewstuff3"
    folder.mkdir(parents=True)
    for name, entries in STORE.items():
        stuff = "".join(
            f"<stuff><name>{title}</name><providerid>api.kde-look.org</providerid><id>{id_}</id>"
            f"<version>{version}</version><installedfile>{home}/{files}</installedfile></stuff>"
            for title, id_, version, files in entries
        )
        text = f"<hotnewstuffregistry>{stuff}</hotnewstuffregistry>"
        (folder / f"{name}.knsregistry").write_text(text)


# -- the environment ----------------------------------------------------------------------


def use(home: Path) -> None:
    """Make a folder the home folder, for Keepsake and for Qt."""
    os.environ.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local/share"),
        XDG_STATE_HOME=str(home / ".local/state"),
        XDG_CACHE_HOME=str(home / ".cache"),
        XDG_CONFIG_DIRS="/etc/xdg",  # without what the distribution or a global theme adds
    )


def stand_ins(here: str) -> None:
    """Replace everything that starts a program or talks to the session."""
    from keepsake import favorites, migrations, plasma, session, store

    def refuse(*command: Any, **_options: Any) -> None:
        raise OSError(f"the demo starts no programs: {command}")

    subprocess.run = subprocess.Popen = refuse  # whatever is forgotten below

    def change(sql: str) -> Callable[[favorites.Link], bool]:
        def run(link: favorites.Link) -> bool:
            path = favorites.database(Path(os.environ["XDG_DATA_HOME"]))
            with sqlite3.connect(path) as connection:
                connection.execute(sql, (link.activity, link.agent, link.resource))
            connection.close()
            return True

        return run

    columns = ("usedActivity", "initiatingAgent", "targettedResource")
    favorites.link = change(f"INSERT INTO ResourceLink ({','.join(columns)}) VALUES (?,?,?)")
    favorites.unlink = change(
        "DELETE FROM ResourceLink WHERE " + " AND ".join(f"{c}=?" for c in columns)
    )
    plasma.version = lambda: here
    plasma.screens = lambda: SCREENS
    plasma.input_devices = lambda: None
    session.plasmashell = lambda: None
    session.reconfigure_kwin = lambda: True
    session.notify = lambda *_: True
    session.call = lambda *_: True
    session.query = lambda *_: None
    migrations.binary = lambda: None
    store.run_installer = lambda _command: True
    store.open_in_discover = lambda item: print(f"would show {item.name} in Discover") or True


@contextmanager
def old_system(version: str) -> Iterator[None]:
    """While the backup is made: its Plasma, its defaults and a second screen."""
    from keepsake import defaults, plasma

    before = plasma.version, plasma.screens, defaults.load

    def load(folders: list[Path]) -> defaults.Index:
        index = before[2](folders)
        for (file, group, key), value in OLD_DEFAULTS.items():
            default = index.get(file, {}).get(group, {}).get(key)
            if default is not None:
                index[file][group][key] = dataclasses.replace(default, value=value)
        return index

    plasma.version = lambda: version
    plasma.screens = lambda: [*SCREENS, {**SCREENS[0], "name": "HDMI-1", "label": "Example TV"}]
    defaults.load = load
    try:
        yield
    finally:
        plasma.version, plasma.screens, defaults.load = before


def prepare(folder: Path, backup: str, *, dark: bool) -> tuple[Path, Path, Path]:
    """Make the demo's home the active one; it, a backup of an old system and one of now."""
    from keepsake import apply, archive, operations, paths

    saved_with, here = VERSIONS[backup]
    old, home = folder / "old", folder / "home"
    write_home(old, BEFORE, FAVORITES_BEFORE)
    write_store(old)
    write_home(home, HERE, FAVORITES_HERE)
    stand_ins(here)

    use(old)
    from_old = home / f"old-computer{archive.SUFFIX}"
    with old_system(saved_with):
        operations.write_save(operations.prepare_save(), from_old)

    use(home)
    # An earlier restore, to be undone: its settings are those of the demo already but for one.
    (home / ".config/dolphinrc").write_text("[General]\nShowFullPath=true\n")
    earlier = home / f"earlier{archive.SUFFIX}"
    operations.write_save(operations.prepare_save(["dolphin"]), earlier)
    (home / ".config/dolphinrc").write_text(HERE[".config/dolphinrc"])
    with archive.Archive(earlier) as source:
        plan, _here = operations.compute_plan(source)
        for decision in plan.decisions:
            decision.choice = "keep"
        apply.execute(plan, source, paths.state_home(), data_home=paths.data_home())
    earlier.unlink()

    today = operations.archive_path(home / "this-computer")
    operations.write_save(operations.prepare_save(), today)
    if dark:
        scheme = next(
            (
                p
                for d in paths.data_dirs()
                if (p := d / "color-schemes/BreezeDark.colors").is_file()
            ),
            None,
        )
        if scheme is not None:  # what KDE's applications take their colors from
            settings = home / ".config/kdeglobals"
            chosen = HERE[".config/kdeglobals"].replace("BreezeLight", "BreezeDark")
            settings.write_text(scheme.read_text() + "\n" + chosen)
    return home, from_old, today


# -- the pictures -------------------------------------------------------------------------

DECIDE = "for (const d of openDecisions) choose(d.index, 'keep')"
VIEWS: dict[str, tuple[str, ...]] = {
    "system": ("show('general')",),
    "category": ("show('window-management')",),
    "store": ("show('store')",),
    "save": ("show('general')", "saveDialog.open()"),
    "restores": ("saveDialog.close()", "show('restores')"),
    "undo": ("askUndo('{restore}')",),
    "backup": ("undoConfirm.close()", "openBackup('{old}')"),
    "decisions": ("show('appearance')",),
    "changes": ("show('window-management')",),
    "backup-store": ("show('store')",),
    "confirm": (
        "show('general')",
        "for (const d of openDecisions) choose(d.index, 'keep')",
        "confirm.open()",
    ),
    "compare": ("confirm.close()", "compareWith('{today}')"),
    "result": ("stopComparing()", DECIDE, "confirm.open()", "confirm.accept()"),
}
"""Name → what to run in Main.qml to get there from the view before it."""


class Photographer:
    """Goes through all views in order and saves those that are wanted."""

    SETTLE = 450
    """Milliseconds for a page to be laid out and its animations to end."""

    def __init__(self, folder: Path, wanted: list[str], files: dict[str, Path]) -> None:
        self.folder, self.wanted, self.files = folder, wanted, files
        self.steps = self._steps()
        self.backend: Any = None
        self.failed: list[str] = []

    def _steps(self) -> Iterator[None]:
        """Each ``yield`` waits until the window has settled."""
        left = set(self.wanted)
        for name, commands in VIEWS.items():
            for command in commands:
                for key, path in self.files.items():
                    command = command.replace("{" + key + "}", str(path))
                self._run(command)
                yield
            if name in left:
                target = self.folder / f"{name}.png"
                self.window.grabWindow().save(str(target))
                print(target)
                left.remove(name)
            if not left:
                return

    def _run(self, command: str) -> None:
        from PySide6.QtQml import QQmlEngine, QQmlExpression

        context = QQmlEngine.contextForObject(self.window)
        expression = QQmlExpression(context, self.window, command)
        expression.evaluate()
        if expression.hasError():
            self.failed.append(expression.error().toString())

    def start(self) -> None:
        from PySide6.QtGui import QGuiApplication

        self.window = next(w for w in QGuiApplication.topLevelWindows() if w.objectName() == "main")
        self._next()

    def _next(self) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        def go_on() -> None:
            if self.backend.busy:
                QTimer.singleShot(50, go_on)
                return
            try:
                next(self.steps)
            except StopIteration:
                QApplication.quit()
            else:
                self._next()

        QTimer.singleShot(self.SETTLE, go_on)


def hide_folder(home: Path) -> None:
    """Show the demo's home folder in the pictures as that of a user."""
    from keepsake import views

    def shown(found: Any) -> Any:
        if isinstance(found, dict):
            return {key: shown(value) for key, value in found.items()}
        if isinstance(found, list):
            return [shown(value) for value in found]
        return found.replace(str(home), "/home/alex") if isinstance(found, str) else found

    last_save, last_restore, to_qml = views.last_save, views.last_restore, views.shown
    views.last_save = lambda: shown(last_save())
    views.last_restore = lambda: shown(last_restore())
    views.shown = lambda view: shown(to_qml(view))


def show(photographer: Photographer | None, size: tuple[int, int]) -> int:
    """Run the window as ``keepsake-gui`` does."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from keepsake import gui
    from keepsake.gui import backend

    class Backend(backend.Backend):
        def __init__(self, *arguments: Any) -> None:
            super().__init__(*arguments)
            if photographer is not None:
                photographer.backend = self

    def begin() -> None:
        window = next(w for w in QGuiApplication.topLevelWindows() if w.isVisible())
        window.setObjectName("main")
        window.resize(*size)
        if photographer is not None:
            photographer.start()

    execute = QApplication.exec

    def run(*_: Any) -> int:
        QTimer.singleShot(0, begin)
        return execute()

    backend.Backend, QApplication.exec = Backend, run
    code = gui.main()
    if photographer is not None and photographer.failed:
        print("\n".join(photographer.failed), file=sys.stderr)
        return 1
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("views", nargs="*", help=f"with --shots: {', '.join(VIEWS)} (default: all)")
    parser.add_argument(
        "--shots", action="store_true", help="save pictures instead of opening the window"
    )
    parser.add_argument(
        "--output",
        type=Path,
        metavar="FOLDER",
        default=ROOT / "build/demo",
        help="for the pictures (default: build/demo)",
    )
    parser.add_argument(
        "--backup",
        choices=VERSIONS,
        default="older",
        help="which Plasma the backup is from, compared with the demo's",
    )
    parser.add_argument("--dark", action="store_true", help="with Breeze Dark's colors")
    parser.add_argument("--language", metavar="LANG", help="such as de (pictures: en)")
    parser.add_argument("--size", default="1000x760", metavar="WxH", help="of the window")
    parser.add_argument("--scale", default="2", help="of the pictures (default: 2, as on HiDPI)")
    arguments = parser.parse_args()
    if arguments.views and not arguments.shots:
        parser.error("views are for --shots")
    if unknown := [v for v in arguments.views if v not in VIEWS]:
        parser.error(f"no such view: {', '.join(unknown)}")
    width, _, height = arguments.size.partition("x")

    if arguments.shots:
        arguments.output.mkdir(parents=True, exist_ok=True)
        os.environ.update(
            QT_QPA_PLATFORM="offscreen",
            QT_QUICK_BACKEND="software",
            QT_SCALE_FACTOR=arguments.scale,
            DBUS_SESSION_BUS_ADDRESS="disabled:",
        )
    if arguments.shots or arguments.language:
        os.environ["LANGUAGE"] = arguments.language or "en"

    folder = Path(tempfile.mkdtemp(prefix="keepsake-demo-"))
    try:
        home, old, today = prepare(folder, arguments.backup, dark=arguments.dark)
        photographer = None
        if arguments.shots:
            (restore,) = (home / ".local/state/keepsake/backups").iterdir()
            files = {"old": old, "today": today, "restore": restore}
            hide_folder(home)
            photographer = Photographer(
                arguments.output.resolve(), arguments.views or list(VIEWS), files
            )
        else:
            print(f"The demo's home folder, deleted when the window is closed: {home}")
            print(f"A backup to open: {old}")
        return show(photographer, (int(width), int(height)))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
