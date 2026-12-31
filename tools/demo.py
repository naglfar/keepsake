#!/usr/bin/env python3
"""Keepsake's window with made-up settings: to try it out and to take pictures of it.

    tools/demo.py                          open the window
    tools/demo.py --dark                   with dark colors (Breeze Dark)
    tools/demo.py --shots                  save pictures of all views in build/demo/
    tools/demo.py --shots system backup    only these views

The options can be combined; --help lists the others, such as --language and --size.

The settings, a backup and some earlier restores are made in a temporary folder, which is the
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
from datetime import UTC, datetime, timedelta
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
    {
        "name": "DP-1",
        "width": 2560,
        "height": 1440,
        "scale": 1.0,
        "label": "Example 27",
        "x": 0,
        "y": 0,
        "rate": 59.95,
        "rotation": 1,
    },
]

# -- the settings -------------------------------------------------------------------------

BEFORE = {  # on the system the backup is from
    ".config/keepsake/files.json": """
{"files": [".config/inputactions", ".config/launcher-notes", ".ssh/config"]}
""",
    ".config/inputactions/config.yaml": "mouse:\n  gestures:\n    - type: swipe\n",
    ".config/launcher-notes/notes.json": '{"notes": ["Water the plants"]}\n',
    ".ssh/config": "Host backup\n  User alex\n",
    ".config/kdeglobals": """
[General]
ColorScheme=BreezeDark
AccentColor=233,100,58
font=Noto Sans,11,-1,5,400,0,0,0,0,0,0,0,0,0,0,1
fixed=Fira Code,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1

[Icons]
Theme=Tela

[Locale]
BinaryUnitDialect=2

[KDE]
AnimationDurationFactor=0.5
LookAndFeelPackage=org.kde.breezedark.desktop
""",
    ".config/plasmarc": "[Theme]\nname=example-glass\n",
    ".config/mimeapps.list": """
[Default Applications]
application/pdf=org.kde.okular.desktop;
text/plain=com.example.Editor.desktop;
x-scheme-handler/https=firefox.desktop;
""",
    ".config/autostart/com.example.Sync.desktop": """
[Desktop Entry]
Exec=example-sync --quiet
Name=Example Sync
Type=Application
""",
    ".config/autostart/light.desktop": """
[Desktop Entry]
Exec=python3 {home}/scripts/light.py on
Name=Light on
Type=Application
""",
    ".local/share/mime/packages/text-x-example.xml": """
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="text/x-example"><glob pattern="*.example"/></mime-type>
</mime-info>
""",
    # Typed into "Open With".
    ".local/share/applications/light.py.desktop": """
[Desktop Entry]
Exec={home}/scripts/light.py %u
Name=light.py
NoDisplay=true
Type=Application
""",
    # The order of the red, green and blue parts of a pixel only fits the old screen.
    ".config/fontconfig/fonts.conf": """<?xml version="1.0"?>
<fontconfig>
 <match target="font"><edit mode="assign" name="hintstyle"><const>hintslight</const></edit></match>
 <match target="font"><edit mode="assign" name="rgba"><const>vbgr</const></edit></match>
</fontconfig>
""",
    # Changed in the menu editor; the system here has it as well.
    ".local/share/applications/org.kde.konsole.desktop": """
[Desktop Entry]
Exec=/opt/old/bin/konsole
Name=My Konsole
TerminalOptions=
Type=Application
X-KDE-SubstituteUID=false
X-KDE-Username=
""",
    ".config/kdeconnect/0123456789abcdef/kdeconnect_share/config": """
[General]
incoming_path={home}/scripts
""",
    ".local/share/flatpak/overrides/com.example.Editor": "[Context]\nfilesystems=~/scripts;\n",
    ".config/fcitx5/profile": "[Groups/0]\nName=Default\nDefault Layout=de\n",
    ".config/ktrashrc": """
[{home}/.local/share/Trash]
Days=30
LimitReachedAction=1
UseTimeLimit=true
""",
    ".config/freespacenotifierrc": "[General]\nminimumSpace=2000\n",
    ".config/plasma-localerc": """
[Formats]
LANG=en_US.UTF-8
LC_TIME=C.UTF-8
LC_PAPER=xx_XX.UTF-8
""",
    # One folder that is there, one that can be made, and one on a disk that is not mounted.
    ".config/user-dirs.dirs": """
XDG_DOCUMENTS_DIR="$HOME/Papers/Current"
XDG_MUSIC_DIR="$HOME/scripts"
XDG_VIDEOS_DIR="/media/example/Videos"
""",
    ".config/kwalletrc": "[Wallet]\nClose When Idle=true\nIdle Timeout=5\n",
    ".config/kioslaverc": """
[Proxy Settings]
ProxyType=1
httpProxy=http://proxy.example.com 8080
""",
    ".config/kded_device_automounterrc": """
[Devices][/org/freedesktop/UDisks2/block_devices/sdb1]
ForceLoginAutomount=true

[General]
AutomountOnLogin=true
""",
    ".config/kcminputrc": """
[Keyboard]
NumLock=0
RepeatDelay=300

[Libinput][1386][890][Example Drawing Tablet Pen]
LeftHanded=true
OutputName=HDMI-1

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

[services][net.local.python3.desktop]
_launch=Meta+L

[services][org.kde.konsole.desktop]
_launch=Meta+Return
""",
    ".local/share/applications/net.local.python3.desktop": """
[Desktop Entry]
Exec=python3 {home}/scripts/light.py on
Name=Light on
Type=Application
X-KDE-GlobalAccel-CommandShortcut=true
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
    ".config/powermanagementprofilesrc": """
[AC][DPMSControl]
idleTime=900
lockBeforeTurnOff=0

[AC][HandleButtonEvents]
lidAction=1
powerButtonAction=16

[Battery][BrightnessControl]
value=40

[Battery][HandleButtonEvents]
lidAction=1
powerButtonAction=16

[Battery][RunScript]
idleTime=300000
scriptCommand={home}/bin/sync --all
scriptPhase=2
""",
    # Named like a program that every system has: only restored on request.
    "bin/sync": "#!/bin/sh\necho 'my own sync'\n",
    ".config/kscreenlockerrc": """
[Daemon]
Timeout=10

[Greeter][Wallpaper][org.kde.image][General]
Image=file://{home}/Pictures/mountains.jpg
""",
    "Pictures/mountains.jpg": "a picture\n",
    "scripts/light.py": "print('on')\n",
    ".config/example/play.sh": '#!/bin/sh\nmpv "$1"\n',  # in a hidden folder
    ".config/krunnerrc": """
[General]
HistoryEnabled=false

[Plugins]
calculatorEnabled=true
""",
    ".config/klipperrc": """
[General]
IgnoreImages=false
MaxClipItems=50
""",
    ".config/plasmashellrc": """
[General]
Number of Actions=1

[Action_0]
Automatic=true
Description=Links
Number of commands=1
Regexp=^https?://

[Action_0/Command_0]
Commandline={home}/.config/example/play.sh %s
Description=Play
Enabled=true
Output=0
""",
    ".config/ksmserverrc": "[General]\nloginMode=emptySession\n",
    ".config/plasmaparc": "[General]\nRaiseMaximumVolume=true\nVolumeStep=2\n",
    ".config/plasmanotifyrc": """
[Applications][org.kde.kate]
ShowInHistory=false

[DoNotDisturb]
WhenScreensMirrored=false

[Notifications]
PopupPosition=TopRight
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
    ".config/keepsake/files.json": """
{"files": [".config/inputactions", ".config/launcher-notes"]}
""",
    ".config/inputactions/config.yaml": "mouse:\n  gestures:\n    - type: swipe\n",
    ".config/launcher-notes/notes.json": '{"notes": ["Call the dentist", "Buy bread"]}\n',
    ".config/input-remapper-2/config.json": '{"version": "2.0.1", "autoload": {}}\n',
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

[services][net.local.notify-send.desktop]
_launch=Meta+B
""",
    ".local/share/applications/net.local.notify-send.desktop": """
[Desktop Entry]
Exec=notify-send "Time for a break"
Name=Break
Type=Application
X-KDE-GlobalAccel-CommandShortcut=true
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
    ".config/plasmanotifyrc": """
[Applications][org.kde.dolphin]
Seen=true
ShowPopups=false

[Notifications]
PopupPosition=BottomRight
PopupTimeout=8000
""",
    ".config/powerdevilrc": """
[AC][SuspendAndShutdown]
AutoSuspendAction=0
PowerButtonAction=8

[BatteryManagement]
BatteryLowLevel=15
""",
    ".config/kscreenlockerrc": """
[Daemon]
LockGrace=30
Timeout=5

[Greeter][Wallpaper][org.kde.image][General]
Image=file://{home}/Pictures/lake.jpg
""",
    "Pictures/lake.jpg": "a picture\n",
    "scripts/light.py": "print('changed')\n",
    ".config/krunnerrc": """
[General]
FreeFloating=true

[Plugins]
krunner_dictionaryEnabled=false

[Plugins][Favorites]
plugins=krunner_services,calculator
""",
    ".config/klipperrc": "[General]\nMaxClipItems=30\n",
    ".config/ksmserverrc": "[General]\nconfirmLogout=false\n",
    ".config/plasmaparc": "[General]\nVolumeStep=10\n",
    ".config/powerdevil.notifyrc": "[Event/lowbattery]\nAction=Popup|Sound\n",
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


@dataclasses.dataclass(frozen=True)
class EarlierRestore:
    """A restore made before the demo starts. It takes the files from ``before`` to
    ``after``."""

    backup: str
    """The name of the backup it is from, made some days before it."""
    ago: timedelta
    before: dict[str, str]
    after: dict[str, str]
    categories: tuple[str, ...]
    undone: bool = False


EARLIER_RESTORES = [  # the oldest first
    EarlierRestore(
        "old-laptop",
        timedelta(days=23, hours=3),
        before={
            ".config/kwinrc": "[Desktops]\nNumber=1\n",
            ".config/konsolerc": "[KonsoleWindow]\nRememberWindowSize=true\n",
        },
        after={name: HERE[name] for name in (".config/kwinrc", ".config/konsolerc")},
        categories=("window-management", "konsole"),
    ),
    EarlierRestore(
        "work-computer",
        timedelta(days=9, hours=5),
        before={".config/katerc": HERE[".config/katerc"]},
        after={".config/katerc": "[KTextEditor View]\nIcon Bar=false\nLine Numbers=false\n"},
        categories=("kate",),
        undone=True,
    ),
    EarlierRestore(
        "before-the-update",
        timedelta(days=1, hours=2),
        before={".config/dolphinrc": HERE[".config/dolphinrc"]},
        after={".config/dolphinrc": "[General]\nShowFullPath=true\n"},
        categories=("dolphin",),
    ),
]


def write_home(home: Path, files: dict[str, str], favorites: tuple[str, ...]) -> None:
    for name, content in {**BOTH, **files}.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip("\n").replace("{home}", str(home)))
        if content.startswith("#!"):
            path.chmod(0o755)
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
    from keepsake import (
        favorites,
        fonts,
        migrations,
        plasma,
        running,
        session,
        shortcuts,
        store,
        suggestions,
    )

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

    def set_shortcuts(changed: dict, result: running.Result, *_: Any) -> None:
        """As a session does that knows all applications: they apply right away."""
        result.shortcuts = "set" if changed else ""

    shortcuts.hand_over = set_shortcuts
    shortcuts.put_back = lambda before, after, result, data_home: set_shortcuts(
        shortcuts.changes(before, after), result, data_home
    )
    plasma.version = lambda: here
    plasma.screens = lambda: SCREENS
    plasma.input_devices = lambda: None
    session.plasmashell = lambda: None
    fonts.installed = lambda: {"noto sans": [], "hack": []}
    session.reconfigure_kwin = lambda: True
    session.reread = lambda _files: None
    session.restart_activities = lambda _ids: True  # would end the real one
    session.update_file_types = lambda _data_home: True
    session.notify = lambda *_: True
    session.call = lambda *_: True
    session.query = lambda *_: None
    migrations.binary = lambda: None
    suggestions.is_installed = lambda _known: True
    store.run_installer = lambda _command: True
    store.open_in_discover = lambda item: print(f"would show {item.name} in Discover") or True


@contextmanager
def old_system(version: str) -> Iterator[None]:
    """While the backup is made: its Plasma, its defaults and a second screen."""
    from keepsake import defaults, host, plasma

    before = plasma.version, plasma.screens, defaults.load, host.identity

    def load(folders: list[Path]) -> defaults.Index:
        index = before[2](folders)
        for (file, group, key), value in OLD_DEFAULTS.items():
            default = index.get(file, {}).get(group, {}).get(key)
            if default is not None:
                index[file][group][key] = dataclasses.replace(default, value=value)
        return index

    plasma.version = lambda: version
    plasma.screens = lambda: [
        *SCREENS,
        {**SCREENS[0], "name": "HDMI-1", "label": "Example TV", "x": 2560, "scale": 1.5},
    ]
    defaults.load = load
    host.identity = lambda: "old"
    try:
        yield
    finally:
        plasma.version, plasma.screens, defaults.load, host.identity = before


@contextmanager
def at(time: datetime) -> Iterator[None]:
    """While a restore or an undo is made: the time its backup folder is named by."""
    from keepsake import backup_folder

    before = backup_folder.named_now
    name = time.strftime("%Y%m%d-%H%M%S")
    backup_folder.named_now = lambda state_home: before(state_home).with_name(name)
    try:
        yield
    finally:
        backup_folder.named_now = before


def restore_earlier(home: Path, earlier: EarlierRestore) -> None:
    """Make a restore as if it had been made some time ago, and undo it if it was undone."""
    from keepsake import apply, archive, operations, paths, undo

    def write(files: dict[str, str]) -> None:
        for name, content in files.items():
            (home / name).write_text(content.lstrip("\n"))

    when = datetime.now() - earlier.ago
    saved = home.parent / f"{earlier.backup}{archive.SUFFIX}"
    write(earlier.after)
    operations.write_save(operations.prepare_save(list(earlier.categories)), saved)
    write(earlier.before)
    with archive.Archive(saved) as source, at(when):
        made = when - timedelta(days=4, hours=2, minutes=35)
        source.meta["created"] = made.astimezone(UTC).isoformat(timespec="seconds")
        plan, _here = operations.compute_plan(source)
        for decision in plan.decisions:
            decision.choice = "keep"
        result = apply.execute(plan, source, paths.state_home(), data_home=paths.data_home())
    saved.unlink()
    if earlier.undone:
        with at(when + timedelta(minutes=20)):
            undo.undo(
                undo.plan_undo(result.backup, home), paths.state_home(), data_home=paths.data_home()
            )


def prepare(folder: Path, backup: str, *, dark: bool) -> tuple[Path, Path, Path]:
    """Make the demo's home the active one; it, a backup of an old system and one of now."""
    from keepsake import archive, operations, paths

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
    for earlier in EARLIER_RESTORES:
        restore_earlier(home, earlier)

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
            # Not its name, which Plasma does not write there either: it would be a setting.
            lines = scheme.read_text().splitlines()
            colors = "\n".join(x for x in lines if not x.startswith(("Name=", "Name[")))
            settings.write_text(colors + "\n" + chosen)
    return home, from_old, today


# -- the pictures -------------------------------------------------------------------------

DECIDE = "for (const d of openDecisions) choose(d.index, 'keep')"
VIEWS: dict[str, tuple[str, ...]] = {
    "system": ("show('general')",),
    "category": ("show('window-management')",),
    "store": ("show('store')",),
    "added": ("show('added')",),
    "save": ("show('general')", "saveDialog.open()"),
    "restores": ("saveDialog.close()", "show('restores')"),
    "undo": ("askUndo('{restore}')",),
    "undo-files": ("undoFiles.expanded = true",),
    "backup": ("undoConfirm.close()", "openBackup('{old}')"),
    "decisions": ("show('appearance')",),
    "changes": ("show('window-management')",),
    "backup-store": ("show('store')",),
    "backup-added": ("show('added')",),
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
                self._redraw()
                self.window.grabWindow().save(str(target))
                print(target)
                left.remove(name)
            if not left:
                return

    def _redraw(self) -> None:
        """Have the next picture drawn from scratch. Qt's software renderer only draws what
        has changed, and can leave remains of a page on top of a dialog or the sidebar."""
        from PySide6.QtCore import QCoreApplication

        width = self.window.width()
        for changed in (width + 1, width):  # only a new size makes it draw everything
            self.window.setWidth(changed)
            QCoreApplication.processEvents()
            self.window.grabWindow()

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
            restore = max((home / ".local/state/keepsake/backups").iterdir())  # the latest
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
