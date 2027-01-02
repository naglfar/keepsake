#!/usr/bin/env python3
"""Make testing in virtual machines easier (docs/reviews-and-tests.md): set up what is to be
saved, and check what has come back. On this computer, put all that is needed into a folder that the
virtual machines share:

    $ python3 tools/vm_test.py pack ~/shared/keepsake-test

In the first VM:

    $ python3 vm_test.py prepare     # change all sorts of settings
    Then create a backup using Keepsake

In the second VM:

    $ python3 vm_test.py start       # change other settings, to make sure they are getting replaced
    Restore the Backup from the first VM

    $ python3 vm_test.py check       # after the restore, and again after a new login
    $ python3 vm_test.py check --undone # after undo

Saving, restoring and undoing is done with the AppImage, this script only sets up and compares.

``prepare`` and ``start`` change the settings of whoever runs them, so all but ``pack`` refuses to
run outside of a virtual machine; there is no option to get around that. Settings are written and
read by KDE's own programs, not by Keepsake's code. Only the standard library is used, as Kubuntu's
live system has nothing else.
"""

import argparse
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TextIO
from xml.dom import expatbuilder, minidom
from xml.parsers.expat import ExpatError

HERE = Path(__file__).resolve().parent
BUILT = HERE.parent / "dist"
"""Where the AppImage is."""
BACKUP = "*.keepsake.tar.gz"
IMAGE = "Keepsake-*.AppImage"
LOG = "log.txt"
"""In the folder below: all that this script has said."""
WORK = "keepsake-test"
"""The folder in the home folder with the program and the backup."""
RAN = "script-ran"
"""There, made by the script below."""

Kind = Literal["everywhere", "here", "stays"]
"""``everywhere``: restored on another system. ``here``: only if it is asked for, so
both are right, and ``check`` says which.
``stays``: cannot be used on the new system, so what is there stays."""


@dataclass(frozen=True)
class Setting:
    what: str
    file: str
    groups: tuple[str, ...]
    key: str
    old: str
    new: str
    """What ``start`` sets on the new system."""
    kind: Kind = "everywhere"


@dataclass(frozen=True)
class File:
    what: str
    path: str
    """Below the home folder."""
    text: str
    """With ``{home}`` for the home folder, which is another one on the new system."""
    kind: Kind = "everywhere"
    mode: int = 0o644
    mark: str = ""
    """What has to be in it, if its program writes it anew in a form of its own."""


VIEW = ".local/share/dolphin/view_properties/global/.directory"
"""Dolphin moves what is in it into an attribute of the folder."""
VIEW_ATTRIBUTE = "user.kde.fm.viewproperties#1"
VIEW_HERE = "[Dolphin]\nSortRole=type\nVersion=4\nZoomLevel=3\n"
"""What ``start`` sets: icons, by their kind."""
SHARED_VIEW = ("dolphinrc", "General", "GlobalViewProps", "true")
"""One view for all folders, set on both: else Dolphin would not read that file here."""
TRASH = "{home}/.local/share/Trash"
SETTINGS = (
    Setting("Focus policy", "kwinrc", ("Windows",), "FocusPolicy", "FocusFollowsMouse",
            "FocusUnderMouse"),
    Setting("Color scheme", "kdeglobals", ("General",), "ColorScheme", "KeepsakeTest",
            "BreezeDark"),
    Setting("Window decoration", "auroraerc", ("KeepsakeTest",), "ButtonSize", "2", "4"),
    Setting("Animation speed", "kdeglobals", ("KDE",), "AnimationDurationFactor", "0.5", "2"),
    Setting("Unit for file sizes", "kdeglobals", ("Locale",), "BinaryUnitDialect", "2", "1"),
    Setting("File dialog", "kdeglobals", ("KFileDialog Settings",), "Show hidden files", "true",
            "false"),
    Setting("Key repeat", "kcminputrc", ("Keyboard",), "RepeatDelay", "350", "800"),
    Setting("Clipboard", "klipperrc", ("General",), "MaxClipItems", "37", "11"),
    Setting("Screen lock", "kscreenlockerrc", ("Daemon",), "Timeout", "17", "33"),
    Setting("Notifications", "plasmanotifyrc", ("Notifications",), "PopupTimeout", "7777", "3333"),
    Setting("KRunner", "krunnerrc", ("General",), "FreeFloating", "true", "false"),
    Setting("Dolphin", "dolphinrc", ("General",), "ShowFullPath", "true", "false"),
    Setting("Field in the information panel", "baloofileinformationrc", ("Show",),
            "kfileitem#owner", "true", "false"),
    Setting("Question before the trash", "kiorc", ("Confirmations",), "ConfirmTrash", "true",
            "false"),
    Setting("Opening a script", "kiorc", ("Executable scripts",), "behaviourOnLaunch", "execute",
            "open", "here"),
    Setting("Pages of the System Monitor", "systemmonitorrc", ("General",), "startPage",
            "keepsake-test.page", "history.page"),
    Setting("Yakuake", "yakuakerc", ("Window",), "Height", "73", "41"),
    Setting("Screen for Yakuake", "yakuakerc", ("Window",), "Screen", "2", "1", "here"),
    Setting("KCalc", "kcalcrc", ("General",), "CalculatorMode", "science", "statistics"),
    Setting("Elisa", "elisarc", ("PlayerSettings",), "ShowSystemTrayIcon", "true", "false"),
    Setting("Filelight", "filelightrc", ("filelight_part",), "showSmallFiles", "true", "false"),
    Setting("Changed settings in System Settings", "systemsettingsrc",
            ("systemsettings_sidebar_mode",), "HighlightNonDefaultSettings", "true", "false"),
    Setting("Color theme in Kate", "katerc", ("KTextEditor Renderer",), "Color Theme",
            "Keepsake test", "Breeze Light"),
    Setting("Color theme in Kate, by hand", "katerc", ("KTextEditor Renderer",),
            "Auto Color Theme Selection", "false", "true"),
    Setting("Trash", "ktrashrc", (TRASH,), "Days", "23", "5"),
    Setting("Free space", "freespacenotifierrc", ("General",), "minimumSpace", "1234", "77"),
    Setting("GTK theme", "gtk-3.0/settings.ini", ("Settings",), "gtk-theme-name", "Adwaita",
            "Breeze"),
    Setting("Default application", "mimeapps.list", ("Default Applications",), "text/plain",
            "keepsake-test.sh.desktop", "org.kde.konsole.desktop"),
    Setting("KWallet", "kwalletrc", ("Wallet",), "Idle Timeout", "23", "5", "here"),
    Setting("Proxy exceptions", "kioslaverc", ("Proxy Settings",), "NoProxyFor",
            "old.example.com", "new.example.com", "here"),
    Setting("Language that is missing", "plasma-localerc", ("Formats",), "LC_TIME", "xx_XX.UTF-8",
            "C.UTF-8", "stays"),
)  # fmt: skip

ENTRY = "[Desktop Entry]\nType=Application\n"
SCRIPT = "scripts/keepsake-test.sh"
BESIDE = ".local/share/kio/servicemenus/keepsake-test.sh"
ICON = ".local/share/plasma_icons/keepsake-test.desktop"
PICTURE = "Pictures/keepsake-test.svg"
FONTS = """<?xml version="1.0"?>
<fontconfig>
 <match target="font"><edit mode="assign" name="hintstyle"><const>hintslight</const></edit></match>
{pixels}</fontconfig>
"""
PIXELS = (
    ' <match target="font"><edit mode="assign" name="rgba"><const>vbgr</const></edit></match>\n'
)
THEME = json.dumps(
    {
        "metadata": {"name": "Keepsake test", "revision": 1},
        "text-styles": {
            name: {"text-color": "#f0f0f0", "selected-text-color": "#ffffff"}
            for name in ("Normal", "Keyword", "String", "Comment", "Function", "Variable")
        },
        "editor-colors": {
            "BackgroundColor": "#502050",
            "CurrentLine": "#603060",
            "IconBorder": "#401040",
            "LineNumbers": "#f0f0f0",
            "TextSelection": "#8040a0",
        },
    }
)
"""A dark purple one, to be seen at once."""


def _xbel(*entries: str) -> str:
    begin = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xbel>\n<xbel>\n'
    return begin + "".join(entries) + "</xbel>\n"


def _mark(title: str, path: str, hidden: bool = False) -> str:
    """A place or bookmark, each to a folder of its own: by that Keepsake tells them apart."""
    notes = '<info><metadata owner="http://www.kde.org"><IsHidden>true</IsHidden></metadata></info>'
    return (
        f' <bookmark href="file://{{home}}/{path}"><title>{title}</title>'
        f"{notes if hidden else ''}</bookmark>\n"
    )


def _folder(title: str, *entries: str) -> str:
    return f"<folder><title>{title}</title>{''.join(entries)}</folder>\n"


PLACES = ".local/share/user-places.xbel"
SHARED_MARKS = ".local/share/kfile/bookmarks.xml"
"""The bookmarks of the file dialog. Dolphin only reads its own, if this file is missing."""
DOLPHINS_MARKS = ".local/share/dolphin/bookmarks.xml"
OLD_MARKS = {
    PLACES: _xbel(_mark("Keepsake first", "scripts"), _mark("Keepsake second", "Papers", True)),
    SHARED_MARKS: _xbel(
        _folder("Keepsake folder", _mark("Keepsake one", "a"), _mark("Keepsake two", "b")),
        _mark("Keepsake last", "c"),
    ),
}
NEW_MARKS = {
    PLACES: _xbel(_mark("Keepsake second", "Papers"), _mark("Keepsake only here", WORK)),
    DOLPHINS_MARKS: _xbel(_folder("Keepsake folder", _mark("Keepsake only here", "d"))),
}
RESTORED_MARKS = {
    PLACES: ["Keepsake first", "Keepsake second (hidden)", "Keepsake only here"],
    SHARED_MARKS: [
        ["Keepsake folder", "Keepsake one", "Keepsake two", "Keepsake only here"],
        "Keepsake last",
    ],
}
UNDONE_MARKS = {
    PLACES: ["Keepsake second", "Keepsake only here"],
    SHARED_MARKS: [],
    DOLPHINS_MARKS: [["Keepsake folder", "Keepsake only here"]],
}
NAMES_OF_MARKS = {
    PLACES: "Places in Dolphin",
    SHARED_MARKS: "Bookmarks in Dolphin",
    DOLPHINS_MARKS: "Dolphin's own bookmarks",
}

FILES = (
    File("Script", SCRIPT, f'#!/bin/sh\ntouch "$HOME/{WORK}/{RAN}"\n', mode=0o755),
    File("Window rule", ".config/kwinrulesrc",
         "[General]\ncount=1\nrules=keepsake-test\n\n[keepsake-test]\n"
         "Description=Keepsake test\nskippager=true\nskippagerrule=2\nwmclass=konsole\n"
         "wmclasscomplete=false\nwmclassmatch=2\n", mark="Description=Keepsake test"),
    File("Script in a hidden folder", ".config/keepsake-test/hidden.sh", "#!/bin/sh\necho hidden\n",
         "here", 0o755),
    File("Action for a device", ".local/share/solid/actions/keepsake-test.desktop",
         "[Desktop Action open]\nExec={home}/.config/keepsake-test/hidden.sh\nName=Keepsake\n\n"
         "[Desktop Entry]\nActions=open;\nType=Service\nX-KDE-Solid-Predicate=StorageVolume.ignored"
         " == false\n"),
    File("Entry of the context menu", ".local/share/kio/servicemenus/keepsake-test.desktop",
         "[Desktop Action test]\nExec={home}/" + SCRIPT + " %F\nName=Keepsake test\n\n"
         "[Desktop Action beside]\nExec={home}/" + BESIDE + " %F\nName=Keepsake test, beside\n\n"
         "[Desktop Entry]\nActions=test;beside;\nMimeType=text/plain;\nType=Service\n",
         mode=0o755),
    File("Script beside that entry", BESIDE, f'#!/bin/sh\ntouch "$HOME/{WORK}/{RAN}"\n',
         mode=0o755),
    File("Display style in Dolphin", VIEW,
         "[Dolphin]\nSortRole=size\nVersion=4\nViewMode=1\n", mark="SortRole=size"),
    File("Color theme of Kate", ".local/share/org.kde.syntax-highlighting/themes/keepsake.theme",
         THEME),
    File("Snippets of Kate", ".local/share/ktexteditor_snippets/data/keepsake-test.xml",
         '<snippets name="Keepsake test" filetypes="" authors="" license="" namespace="">\n'
         " <script></script>\n <item>\n  <match>keepsake</match>\n"
         "  <fillin>Keepsake test</fillin>\n </item>\n</snippets>\n"),
    File("External tool of Kate", ".config/kate/externaltools/keepsake-test.ini",
         "[General]\nactionName=externaltool_keepsake_test\narguments=Keepsake\n"
         "category=Keepsake\nexecutable=echo\nname=keepsake-test\n"),
    File("Network folder", ".local/share/remoteview/keepsake-test.desktop",
         "[Desktop Entry]\nIcon=folder-remote\nName=Keepsake test\nType=Link\n"
         "URL=sftp://keepsake.example/\n"),
    File("Icon in the panel", ICON,
         ENTRY + "Name=Keepsake test\nIcon={home}/" + PICTURE + "\nExec={home}/" + SCRIPT + "\n",
         mode=0o755),
    File("Picture of that icon", PICTURE,
         '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
         '<circle cx="32" cy="32" r="30" fill="#c81e5a"/></svg>\n'),
    File("Task switcher", ".local/share/kwin/tabbox/keepsake_test/metadata.json",
         '{"KPackageStructure": "KWin/WindowSwitcher", "KPlugin": {"Id": "keepsake_test"}}\n'),
    File("Page of the System Monitor", ".local/share/plasma-systemmonitor/keepsake-test.page",
         "[page]\nTitle=Keepsake test\nicon=face-smile\nversion=1\n"),
    File("Autostart", ".config/autostart/keepsake-test.desktop",
         ENTRY + "Name=Keepsake test\nExec={home}/" + SCRIPT + "\n", "here"),
    File('Command from "Open With"', ".local/share/applications/keepsake-test.sh.desktop",
         ENTRY + "Exec={home}/" + SCRIPT + " %f\nName=keepsake-test.sh\nNoDisplay=true\n"
         "MimeType=text/plain;\n"),
    File("Konsole, changed in the menu editor",
         ".local/share/applications/org.kde.konsole.desktop",
         ENTRY + "Exec=konsole\nName=Keepsake Konsole\nIcon=utilities-terminal\n"
         "TerminalOptions=\nX-KDE-SubstituteUID=false\nX-KDE-Username=\n", "here"),
    File("Color scheme file", ".local/share/color-schemes/KeepsakeTest.colors",
         "[General]\nColorScheme=KeepsakeTest\nName=Keepsake Test\n\n"
         "[Colors:Window]\nBackgroundNormal=60,20,60\nForegroundNormal=240,240,240\n\n"
         "[Colors:View]\nBackgroundNormal=40,10,40\nForegroundNormal=240,240,240\n"),
    File("File type", ".local/share/mime/packages/application-x-keepsake-test.xml",
         '<?xml version="1.0"?>\n'
         '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
         ' <mime-type type="application/x-keepsake-test"><glob pattern="*.keepsaketest"/>'
         "</mime-type>\n</mime-info>\n"),
    File("Flatpak permission", ".local/share/flatpak/overrides/org.example.KeepsakeTest",
         "[Context]\nfilesystems={home}/scripts;\n"),
    File("KDE Connect", ".config/kdeconnect/keepsake_test/kdeconnect_runcommand/config",
         '[General]\ncommands="@ByteArray({\\"_1\\":{\\"command\\":\\"{home}/scripts/a\\"}})"\n'),
    File("Fcitx 5", ".config/fcitx5/profile",
         "[Groups/0]\nName=KeepsakeTest\nDefault Layout=us\nDefaultIM=keyboard-de\n\n"
         "[Groups/0/Items/0]\nName=keyboard-us\nLayout=\n\n"
         "[Groups/0/Items/1]\nName=keyboard-de\nLayout=\n\n[GroupOrder]\n0=KeepsakeTest\n",
         mark="Name=KeepsakeTest"),
)  # fmt: skip

WORDS = 'ignore_de_DE=6\\" nail, Müsli'
SPELLING = ".config/KDE/Sonnet.conf"
RULES = ".config/fontconfig/fonts.conf"
FOLDERS = ".config/user-dirs.dirs"
DOCUMENTS = 'XDG_DOCUMENTS_DIR="$HOME/Papers/Current"'
FONT = ".local/share/fonts/keepsake-test.ttf"
COLOR = "200,30,90"
"""Of the desktop in the second activity."""
ACTIVITY = "Work"
WIDGET = "org.kde.plasma.analogclock"
ICON_WIDGET = "org.kde.plasma.icon"
SHORTCUT = ("kwin", "Expose", "KWin", "Toggle Present Windows")
WRITTEN = 15
"""Seconds until Plasma has surely written its files: the shell takes 10 (``corona.cpp``)."""
KEY = 0x10000000 + 0x04000000 + 0x01000036
"""Meta+Ctrl+F7, as Qt counts keys. Meta+F8 did not work in Plasma 5.27: it seems to be taken."""
ACTIVITIES = (
    "org.kde.ActivityManager",
    "/ActivityManager/Activities",
    "org.kde.ActivityManager.Activities",
)
FCITX = ("org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1")

NOTES = ".config/keepsake-notes"
"""A folder that the user adds to the backup, of a program that Keepsake does not know."""
NOTES_FILES = {
    "notes.conf": "color=blue\nfolder={home}/scripts\n",
    "sub folder/deep.json": '{"deep": true}\n',
}
NOTES_LINK = ("current", "notes.conf")
NOTES_HERE = {"notes.conf": "color=red\n", "mine.conf": "only on the new system\n"}
"""What ``start`` puts into the same folder: one file is different, one is only there."""
KEYS = ".ssh/keepsake-test.conf"
"""Another one that is added. All in this folder is only restored if it is asked for by name."""
KEYS_TEXT = "Host keepsake-test\n  Port 2222\n"
SUGGESTED = ".config/keepsake-suggestedrc"
"""Named like a script for KWin, so Keepsake should suggest to add it. It is not added."""
KWIN_SCRIPT = ".local/share/kwin/scripts/keepsake_suggested/metadata.json"

BY_HAND = """
By hand, in System Settings, as only then the files are those that Plasma writes:
  - a command of your own with a global shortcut
  - an action for the clipboard, in the settings of its widget
  - another sound for one notification, and a favorite in the launcher
  - KDE Connect with a real phone, if it is to be tested
"""


LOOK = """
To look at:
  - panel, colors, fonts and windows; and that Keepsake's window works
  - Dolphin: a list, the largest file first. In the sidebar "Keepsake first" is at the top
  - the icon in the panel: a red circle called "Keepsake test"
  - the context menu of a text file: "Keepsake test", which starts without a question
  - Kate: dark purple. System Monitor: starts with the page "Keepsake test"
"""
LOOK_UNDONE = """
To look at: panel, colors, fonts and windows; Dolphin has large icons again, by their kind.
"""


class Both:
    """Prints to the terminal and into a file, and goes on without the terminal: its window may be
    closed, or in another activity."""

    def __init__(self, terminal: TextIO, file: Path) -> None:
        self._terminal, self._file = terminal, file

    def write(self, text: str) -> int:
        with contextlib.suppress(OSError):
            self._terminal.write(text)
            self._terminal.flush()
        with self._file.open("a") as file:
            file.write(text)
        return len(text)

    def flush(self) -> None:
        pass


# -- running programs -----------------------------------------------------------------------


def run(*command: str, timeout: float = 60) -> str | None:
    """What a program prints; None if it is missing or fails."""
    if shutil.which(command[0]) is None:
        return None
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def virtual_machine() -> str | None:
    """Which kind of virtual machine this is; None if it is a real computer, or not known."""
    kind = (run("systemd-detect-virt", "--vm") or "").strip()
    return kind if kind not in ("", "none") else None


def kde_tool(name: str) -> str:
    found = next((name + n for n in ("6", "5") if shutil.which(name + n)), None)
    if found is None:
        raise SystemExit(f"{name}6 and {name}5 are missing: is this a Plasma system?")
    return found


def _place(setting: Setting) -> list[str]:
    groups = [g.replace("{home}", str(Path.home())) for g in setting.groups]
    path = str(Path.home() / ".config" / setting.file)
    return ["--file", path, *(a for g in groups for a in ("--group", g)), "--key", setting.key]


def write_setting(setting: Setting, value: str) -> None:
    (Path.home() / ".config" / setting.file).parent.mkdir(parents=True, exist_ok=True)
    if run(kde_tool("kwriteconfig"), *_place(setting), value) is None:
        print(f"  could not write: {setting.what}")


def read_setting(setting: Setting) -> str:
    return (run(kde_tool("kreadconfig"), *_place(setting)) or "").rstrip("\n")


def bus(target: tuple[str, str, str], method: str, *arguments: str) -> object:
    """The first result of a method on the session bus; None if it fails, or gives none. No service
    is started for it."""
    options = ("--user", "--json=short", "--auto-start=no")
    said = run("busctl", *options, "call", *target, method, *arguments)
    try:
        return json.loads(said or "")["data"][0]
    except (ValueError, LookupError, TypeError):
        return None


def shell(script: str) -> str | None:
    """What a script prints that the Plasma shell runs."""
    target = ("org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell")
    said = bus(target, "evaluateScript", "s", script)
    return said.strip() if isinstance(said, str) else None


def activities() -> dict[str, str]:
    """Id → name of those the running service knows."""
    ids = bus(ACTIVITIES, "ListActivities")
    if not isinstance(ids, list):
        return {}
    return {i: str(bus(ACTIVITIES, "ActivityName", "s", i)) for i in ids}


# -- pack -------------------------------------------------------------------------------------


def newest(folder: Path, pattern: str) -> Path | None:
    return max(folder.glob(pattern), key=lambda p: p.stat().st_mtime, default=None)


def pack(target: Path, anyway: bool) -> int:
    """Copy this script and the newest AppImage."""
    source, image = HERE.parent / "src/keepsake", newest(BUILT, IMAGE)
    if image is None or not source.is_dir():
        print("Only from Keepsake's repository, with an AppImage in dist (docs/appimage.md).")
        return 1
    changed = max(p.stat().st_mtime for p in source.rglob("*") if p.suffix != ".pyc")
    if image.stat().st_mtime < changed and not anyway:
        print(f"{image.name} is older than the code. Build a new one, or use --anyway.")
        return 1
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(image, target)
    shutil.copy2(Path(__file__), target / "vm_test.py")
    print(f"In {target}. There, in the old virtual machine: python3 vm_test.py prepare")
    return 0


# -- both systems -------------------------------------------------------------------------------


def install() -> Path:
    """Put the AppImage into the home folder, under both of its names, as the shared folder may be
    gone after a new login. Returns the command to run it."""
    work = Path.home() / WORK
    work.mkdir(exist_ok=True)
    if work != HERE:
        shutil.copy2(Path(__file__), work / "vm_test.py")
        for found in (newest(HERE, IMAGE), newest(HERE, BACKUP)):
            if found is not None:
                shutil.copy2(found, work)
    image = newest(work, IMAGE)
    if image is None:
        raise SystemExit("There is no AppImage next to this script: use pack.")
    image.chmod(0o755)
    for name in ("keepsake", "keepsake-gui"):
        (work / name).unlink(missing_ok=True)
        (work / name).symlink_to(image)
    said = run(str(work / "keepsake"), "--version")
    print(f"{image.name}: {said.strip() if said else 'does not run here'}")
    return work / "keepsake"


def write_file(path: str, text: str, mode: int = 0o644) -> None:
    place = Path.home() / path
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_text(text.replace("{home}", str(Path.home())))
    place.chmod(mode)


def set_documents(line: str) -> None:
    """Which folder is "Documents"."""
    path = Path.home() / FOLDERS
    lines = path.read_text().splitlines() if path.is_file() else []
    lines = [entry for entry in lines if not entry.startswith("XDG_DOCUMENTS_DIR=")]
    write_file(FOLDERS, "\n".join([*lines, line]) + "\n")


def agreed(question: str, yes: bool) -> bool:
    if yes:
        return True
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes", "j", "ja")
    except EOFError:
        return False


# -- prepare ------------------------------------------------------------------------------------


def prepare() -> int:
    home = Path.home()
    keepsake = install()
    print("Settings and files…")
    for file in FILES:
        write_file(file.path, file.text, file.mode)
    for path, text in OLD_MARKS.items():
        write_file(path, text)
    _share_view()
    run("plasma-apply-colorscheme", "KeepsakeTest")  # before its name is set: then it does nothing
    for setting in SETTINGS:
        write_setting(setting, setting.old)
    write_file(SPELLING, f"[General]\ncheckUppercase=false\n{WORDS}\nskipRunTogether=false\n")
    write_file(RULES, FONTS.replace("{pixels}", PIXELS))
    (home / "Papers/Current").mkdir(parents=True, exist_ok=True)
    set_documents(DOCUMENTS)
    font = next(iter(sorted(Path("/usr/share/fonts").rglob("*.ttf"))), None)
    if font is not None:
        (home / FONT).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(font, home / FONT)
    for problem in _add_files(keepsake):
        print(f"  not done: {problem}")
    print("The running session…")
    for problem in _change_session():
        print(f"  not done: {problem}")
    print(f"Waiting {WRITTEN} seconds until Plasma has written that…")
    time.sleep(WRITTEN)
    print(BY_HAND)
    print(
        f"After your last change to a panel or widget, wait {WRITTEN} seconds: Plasma collects such"
    )
    print("changes for 10 seconds before it writes them. Then save into the shared folder, next to")
    print(f"this script, in the window ({keepsake}-gui) or with:")
    print(f"  {keepsake} save {HERE / 'old'}")
    print(f"If you change to the activity “{ACTIVITY}” before (Meta+Tab), it also tests that the")
    print("current one is missing on the new system. This window stays in the other activity.")
    print("In the new virtual machine: python3 vm_test.py start")
    return 0


def _add_files(keepsake: Path) -> Iterator[str]:
    """Files of programs that Keepsake does not know; says what did not work."""
    for name, text in NOTES_FILES.items():
        write_file(f"{NOTES}/{name}", text, 0o600)
    name, target = NOTES_LINK
    link = Path.home() / NOTES / name
    link.unlink(missing_ok=True)
    link.symlink_to(target)
    write_file(KEYS, KEYS_TEXT, 0o600)
    script = {"KPlugin": {"Id": "keepsake_suggested", "Name": "Keepsake test"}}
    write_file(KWIN_SCRIPT, json.dumps({**script, "KPackageStructure": "KWin/Script"}))
    write_file(SUGGESTED, "[General]\nsuggested=true\n")
    for path in (NOTES, KEYS):
        if path not in _listed("files"):
            run(str(keepsake), "files", "add", "--yes", str(Path.home() / path))
        if path not in _listed("files"):
            yield f"{path} on the list of files that are added"
    if SUGGESTED not in _listed("suggested"):
        yield f"{SUGGESTED} among the suggestions"


def _listed(which: str) -> list[str]:
    """The paths that Keepsake has on its list (``files``), or suggests to add
    (``suggested``)."""
    said = run(str(Path.home() / WORK / "keepsake"), "files", "list", "--json")
    try:
        return [entry["path"] for entry in json.loads(said or "")[which]]
    except (ValueError, LookupError, TypeError):
        return []


def _change_session() -> Iterator[str]:
    """What the running Plasma has to do itself; says what did not work."""
    if bus(ACTIVITIES, "ListActivities") is None:
        yield "a second activity, as the service does not answer"
    elif ACTIVITY not in activities().values():
        new = bus(ACTIVITIES, "AddActivity", "s", ACTIVITY)
        bus(ACTIVITIES, "SetCurrentActivity", "s", str(new))
        time.sleep(3)  # the shell makes its desktop
    current = next((i for i, name in activities().items() if name == ACTIVITY), None)
    if current is not None:
        shell(
            f'for (const d of desktopsForActivity("{current}")) {{'
            ' d.wallpaperPlugin = "org.kde.color";'
            ' d.currentConfigGroup = ["Wallpaper", "org.kde.color", "General"];'
            f' d.writeConfig("Color", "{COLOR}") }}'
        )
        # Back again: the terminal is in the other one, and would seem to be gone.
        other = next((i for i, name in activities().items() if name != ACTIVITY), current)
        bus(ACTIVITIES, "SetCurrentActivity", "s", other)
    if shell('const p = panels()[0]; p.location = "left"; print(p.location)') != "left":
        yield "the panel to the left edge"
    if WIDGET not in _widgets():
        shell(f'panels()[0].addWidget("{WIDGET}")')
        if WIDGET not in _widgets():
            yield "a clock in the panel"
    icon = str(Path.home() / ICON)
    if not _has_icon():
        shell(
            f'const w = panels()[0].addWidget("{ICON_WIDGET}");'
            # The address last: without the file, Plasma makes a copy of it for the icon.
            f' w.writeConfig("localPath", "{icon}");'
            f' w.writeConfig("url", "file://{icon}"); w.reloadConfig()'
        )
        if not _has_icon():
            yield "an icon in the panel"
    names = ("4", *SHORTCUT, "1", "4", str(KEY), "0", "0", "0")
    target = ("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel")
    bus(target, "setForeignShortcutKeys", "asa(ai)", *names)
    if not _has_shortcut():
        yield "the shortcut Meta+Ctrl+F7 for Present Windows"


def _widgets() -> list[str]:
    said = shell("print(panels().map(p => p.widgets().map(w => w.type).join(' ')).join(' '))")
    return (said or "").split()


def _has_icon() -> bool:
    """Whether a panel has the icon of this script, also with a copy of its file ("… (1)")."""
    icon = Path.home() / ICON
    files = [Path(line) for line in _icons()]
    return any(f.parent == icon.parent and f.name.startswith(icon.stem) for f in files)


def _icons() -> list[str]:
    """The files of the icons in panels."""
    said = shell(
        "for (const p of panels()) for (const w of p.widgets())"
        f' if (w.type == "{ICON_WIDGET}") print(w.readConfig("localPath") + "\\n")'
    )
    return [line.strip() for line in (said or "").splitlines()]


def _has_shortcut() -> bool:
    target = ("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel")
    return str(KEY) in json.dumps(bus(target, "shortcutKeys", "as", "4", *SHORTCUT))


# -- start ----------------------------------------------------------------------------------------


def start() -> int:
    home = Path.home()
    keepsake = install()
    backup = newest(home / WORK, BACKUP)
    if backup is None:
        print("There is no backup next to this script: make one in the old system first.")
        return 1
    for setting in SETTINGS:
        write_setting(setting, setting.new)
    write_file(SPELLING, "[General]\ncheckUppercase=true\nignore_de_DE=KWin\n")
    for name, text in NOTES_HERE.items():
        write_file(f"{NOTES}/{name}", text)
    (home / SHARED_MARKS).unlink(missing_ok=True)
    for path, text in NEW_MARKS.items():
        write_file(path, text)
    _share_view()
    _set_view(VIEW_HERE)
    _print_called_missing()
    print("Other settings are set. Now:")
    print("  1. Log out and in, and take a snapshot of the machine to return to.")
    print("  2. Restore, in the window or with:")
    print(f"       {keepsake} restore --create-folders {backup}")
    print(f"  3. python3 {home / WORK}/vm_test.py check")
    print(
        "     It opens Dolphin for a moment, and then moves its display style to another place, as"
    )
    print("     Dolphin does when you change it: only so does the undo have to find it there.")
    print("  4. Log out and in, and check again.")
    print(f"  5. {keepsake} undo, and check --undone, also after a new login.")
    print("What is only restored if you turn it on is right either way: check says whether it was")
    print("restored or left out, to compare with your switches.")
    return 0


def _share_view() -> None:
    file, group, key, value = SHARED_VIEW
    write_setting(Setting("One view for all folders", file, (group,), key, value, value), value)


def _set_view(text: str) -> None:
    """Dolphin's view for all folders, where the newer versions keep it, if the disk can do that."""
    path = Path.home() / VIEW
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.setxattr(path.parent, VIEW_ATTRIBUTE, text.encode())
        path.unlink(missing_ok=True)
    except OSError:
        path.write_text(text)


def _print_called_missing() -> None:
    """Scripts that Keepsake calls missing, although they are in the backup."""
    plan = _preview()
    if plan is None:
        print("Keepsake's preview of the restore did not work.")
        return
    for app in plan["missing_apps"]:
        if any(Path(script).name in app["reason"] for script in (SCRIPT, BESIDE)):
            print(f"  WRONG  Keepsake says of {app['app']}: {app['reason']}")


# -- check ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Found:
    what: str
    right: bool | None
    """None if it cannot be told here."""
    detail: str = ""


def check(undone: bool) -> int:
    found = [*check_files(undone), *check_session(undone), *check_programs(undone)]
    for item in found:
        mark = "ok   " if item.right else "WRONG" if item.right is False else "?    "
        print(f"  {mark}  {item.what}" + (f": {item.detail}" if item.detail else ""))
    wrong = sum(item.right is False for item in found)
    unknown = sum(item.right is None for item in found)
    print(f"\n{len(found) - wrong - unknown} right, {wrong} wrong, {unknown} not known")
    if not undone:
        print("Does what was restored or left out fit your switches?")
        _print_left()
    print(LOOK_UNDONE if undone else LOOK)
    return 1 if wrong else 0


def chosen(what: str, restored: bool, left_out: bool, undone: bool, detail: str = "") -> Found:
    """For what is only restored if the user turns it on: right either way, but not in between."""
    if undone or restored == left_out:
        return Found(what, left_out and not restored, "" if left_out else detail or "in between")
    return Found(what, True, "restored" if restored else "left out")


def check_files(undone: bool) -> Iterator[Found]:
    home = Path.home()
    for setting in SETTINGS:
        value = read_setting(setting).rstrip(";")
        if setting.kind == "here":
            old, new = value == setting.old, value == setting.new
            yield chosen(setting.what, old, new, undone, repr(value))
            continue
        expected = setting.old if setting.kind == "everywhere" and not undone else setting.new
        right = value == expected
        yield Found(setting.what, right, "" if right else f"{value!r} instead of {expected!r}")
    for file in FILES:
        there, problem = (home / file.path).is_file(), _problem(file)
        if file.mark:  # without it, it is what the program has written by itself
            there = file.mark in _text(home / file.path)
        if file.kind == "here":
            yield chosen(file.what, problem is None, not there, undone, problem or "still there")
        elif undone:
            yield Found(file.what, not there, "still there" if there else "")
        else:
            yield Found(file.what, problem is None, problem or "")
    text = _text(home / SPELLING)
    words, later = (WORDS, "skipRunTogether=false") if not undone else ("ignore_de_DE=KWin", "")
    yield Found("Words to ignore", words in text.splitlines() and later in text)
    text = _text(home / RULES)
    yield Found("How fonts are drawn", ("hintslight" in text) != undone)
    yield chosen("Subpixel order", "vbgr" in text, "vbgr" not in text, undone)
    yield Found("Font", (home / FONT).is_file() != undone)
    named, made = DOCUMENTS in _text(home / FOLDERS), (home / "Papers/Current").is_dir()
    detail = f"set: {named}, folder there: {made}"
    yield chosen("Missing folder", named and made, not (named or made), undone, detail)
    yield from _check_added(undone)
    for path, expected in (UNDONE_MARKS if undone else RESTORED_MARKS).items():
        now = _titles(home / path)
        yield Found(NAMES_OF_MARKS[path], now == expected, "" if now == expected else str(now))
    if undone:
        yield Found("Display style from before", "SortRole=type" in _text(home / VIEW))


def _titles(path: Path) -> list:
    """Of the places or bookmarks of this script, in their order; a folder as a list that begins
    with its own. KDE adds others between them."""
    try:
        # KDE adds its prefixes without declaring them, as the files of this script do not.
        root = expatbuilder.parseString(path.read_bytes(), namespaces=False).documentElement
    except (OSError, ExpatError, ValueError):
        return []

    def of(node: minidom.Element) -> list:
        found = []
        for entry in node.childNodes:
            if entry.nodeName not in ("bookmark", "folder"):
                continue
            title = "".join(
                part.data
                for name in entry.childNodes
                if name.nodeName == "title"
                for part in name.childNodes
            )
            if not title.startswith("Keepsake"):
                continue
            if entry.nodeName == "folder":
                found.append([title, *of(entry)])
            else:
                hidden = "<IsHidden>true</IsHidden>" in entry.toxml()
                found.append(title + " (hidden)" * hidden)
        return found

    return of(root)


def _check_added(undone: bool) -> Iterator[Found]:
    """What the user had added to the backup: whole or not at all, and on the list here only if
    it was restored."""
    folder, listed = Path.home() / NOTES, _listed("files")
    name, target = NOTES_LINK
    # The home folder of the old system is not replaced, so what it was is not known here.
    first = _text(folder / "notes.conf").splitlines()[:1]
    others = [folder / n for n in NOTES_FILES if n not in NOTES_HERE] + [folder / name]
    there = [os.path.lexists(p) for p in others]
    right = {
        "notes.conf": first == ["color=blue"],
        "its permissions": _mode(folder / "notes.conf") == 0o600,
        "the file in a folder": _text(others[0]) == NOTES_FILES["sub folder/deep.json"],
        "the link": others[-1].is_symlink() and os.readlink(others[-1]) == target,
        "the list": NOTES in listed,
    }
    as_before = _text(folder / "notes.conf") == NOTES_HERE["notes.conf"]
    left_out = as_before and not any(there) and NOTES not in listed
    detail = "not as in the backup: " + ", ".join(k for k, ok in right.items() if not ok)
    yield chosen("Added folder", all(right.values()), left_out, undone, detail)
    here = _text(folder / "mine.conf") == NOTES_HERE["mine.conf"]
    yield Found("File that is only here, in the added folder", here)
    place = Path.home() / KEYS
    restored = _text(place) == KEYS_TEXT and _mode(place) == 0o600 and KEYS in listed
    gone = not place.exists() and KEYS not in listed
    yield chosen("Added file in ~/.ssh", restored, gone, undone)


def _mode(path: Path) -> int:
    try:
        return path.stat().st_mode & 0o777
    except OSError:
        return 0


def _problem(file: File) -> str | None:
    """What is wrong with a file; None if it is as it was in the old system."""
    path = Path.home() / file.path
    if not path.is_file() and not (file.path == VIEW and _text(path)):
        return "missing"
    if file.mark:
        return None if file.mark in _text(path) else "another content"
    if _text(path) != file.text.replace("{home}", str(Path.home())):
        return "another content"
    if file.mode & 0o100 and not os.access(path, os.X_OK):
        return "cannot be run"
    return None


def _text(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        pass
    if path == Path.home() / VIEW:
        with contextlib.suppress(OSError):
            return os.getxattr(path.parent, VIEW_ATTRIBUTE).decode(errors="replace")
    return ""


def check_session(undone: bool) -> Iterator[Found]:
    """What the running Plasma says, as it may know something else than its files."""
    running = shell("print('yes')")
    yield Found("The Plasma shell runs", running == "yes")
    names = activities()
    if not names:
        yield Found("Activities", None, "the service does not answer")
    else:
        there = ACTIVITY in names.values()
        yield Found("Activities", there != undone and len(names) == (1 if undone else 2),
                    ", ".join(names.values()))  # fmt: skip
    if running == "yes":
        edge = shell("print(panels()[0].location)")
        yield Found("Edge of the panel", (edge == "left") != undone, str(edge))
        yield Found("Clock in the panel", (WIDGET in _widgets()) != undone)
        yield Found("Icon in the panel", _has_icon() != undone)
    work = next((i for i, name in names.items() if name == ACTIVITY), None)
    if work is not None and not undone:
        color = shell(
            f'const d = desktopsForActivity("{work}")[0];'
            ' d.currentConfigGroup = ["Wallpaper", "org.kde.color", "General"];'
            ' print(d.wallpaperPlugin + " " + d.readConfig("Color"))'
        )
        yield Found("Desktop of the second activity", color == f"org.kde.color {COLOR}", str(color))
    yield Found("Shortcut Meta+Ctrl+F7", _has_shortcut() != undone)
    groups = bus(FCITX, "InputMethodGroups")
    if groups is None:
        yield Found("Fcitx takes over the input methods", None, "Fcitx 5 does not run")
    else:
        there = "KeepsakeTest" in json.dumps(groups)
        yield Found("Fcitx takes over the input methods", there != undone)
    opens = (run("xdg-mime", "query", "default", "text/plain") or "").strip()
    yield Found("Text files open with it", (opens == "keepsake-test.sh.desktop") != undone, opens)


def check_programs(undone: bool) -> Iterator[Found]:
    """What only shows once a program does something with it."""
    applies = _rule_applies()
    what = "Window rule for Konsole applies"
    if applies is None:
        yield Found(what, None, "no window of Konsole, or KWin does not tell")
    elif undone and applies:
        yield Found(what, None, "still, which is right until Konsole is opened again")
    else:
        yield Found(what, applies != undone)
    if not undone:
        ran = Path.home() / WORK / RAN
        ran.unlink(missing_ok=True)
        program = next((p for p in ("kioclient", "kioclient5") if shutil.which(p)), "")
        if not program or not open_for(5, program, "exec", str(Path.home() / ICON)):
            yield Found("The icon starts its script", None, "kioclient is missing")
        else:
            yield Found("The icon starts its script", ran.exists())
    if not open_for(8, "dolphin", "--new-window", str(Path.home())):
        yield Found("Display style once Dolphin was open", None, "Dolphin is missing")
        return
    file = Path.home() / VIEW
    place = "in the file" if file.is_file() else "in the attribute"
    wanted = "SortRole=type" if undone else "SortRole=size"
    right = wanted in _text(file)
    if right and not undone and file.is_file():
        # Dolphin only does that once the style is changed there.
        _set_view(_text(file))
        if not file.is_file():
            place = "in the file, now in the attribute"
    yield Found("Display style once Dolphin was open", right, place)


def open_for(seconds: float, *command: str) -> bool:
    """Start a program and end it after that time, if it still runs; whether it could be started."""
    if shutil.which(command[0]) is None:
        return False
    quiet = subprocess.DEVNULL
    try:
        started = subprocess.Popen(command, stdin=quiet, stdout=quiet, stderr=quiet)
    except OSError:
        return False
    time.sleep(seconds)
    started.terminate()
    with contextlib.suppress(subprocess.TimeoutExpired):
        started.wait(10)
    return True


def _rule_applies() -> bool | None:
    """Whether KWin leaves the windows of Konsole out of the pager, as the rule says, which is in
    nobody's way; None if it has none."""
    kwin = "org.kde.KWin"
    found = bus((kwin, "/WindowsRunner", "org.kde.krunner1"), "Match", "s", "konsole")
    states = []
    for id_ in dict.fromkeys(re.findall(r"\{[0-9a-f-]{36}\}", json.dumps(found))):
        window = bus((kwin, "/KWin", kwin), "getWindowInfo", "s", id_)
        with contextlib.suppress(LookupError, TypeError):
            if "konsole" in window["resourceClass"]["data"]:
                states.append(window["skipPager"]["data"])
    return all(states) if states else None


def _preview() -> dict | None:
    """What a restore would do now."""
    work = Path.home() / WORK
    backup = newest(work, BACKUP)
    said = run(str(work / "keepsake"), "restore", "-n", "--json", str(backup)) if backup else None
    try:
        return json.loads(said or "")
    except ValueError:
        return None


def _print_left() -> None:
    """What Keepsake itself would still change: also what the session has changed back."""
    plan = _preview()
    if plan is None:
        print("Keepsake's own comparison did not work.")
        return
    left: dict[str, int] = {}
    for config in plan["config"]:
        for change in config["changes"]:
            place = f"{config['file']} [{change['group'][0] if change['group'] else ''}]"
            if len(change["group"]) > 1 and change["group"][0] == "Containments":
                place += f"[{change['group'][1]}]"
            left[place] = left.get(place, 0) + 1
    left |= {d["path"]: d["new"] + d["changed"] for d in plan["data"] if d["new"] or d["changed"]}
    print(f"\nWhat Keepsake would change again, as the session has written it since: {len(left)}")
    for place, count in left.items():
        print(f"  {place}: {count}")
    print("To be expected: Containments, as Plasma 6 moves the system tray of Plasma 5 into its")
    print("panel, and Colors, as Plasma applies the color scheme again at login.")


# -- command line ---------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("::")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    packed = commands.add_parser("pack", help="put all that is needed into a folder")
    packed.add_argument("folder", type=Path)
    packed.add_argument("--anyway", action="store_true", help="also an AppImage of older code")
    for name, about in (
        ("prepare", "in the old system: change settings of many kinds"),
        ("start", "in the new system: set other settings"),
    ):
        commands.add_parser(name, help=about).add_argument(
            "--yes", action="store_true", help="do not ask"
        )
    checked = commands.add_parser("check", help="in the new system: compare with what was set")
    checked.add_argument("--undone", action="store_true", help="after an undo")
    args = parser.parse_args(arguments)

    if args.command == "pack":
        return pack(args.folder.expanduser().absolute(), args.anyway)
    machine = virtual_machine()
    if machine is None:
        print("This is not a virtual machine. It would change your settings, so it stops here.")
        return 2
    question = f"Change the settings of {Path.home()} in this {machine} machine?"
    if args.command != "check" and not agreed(question, args.yes):
        return 1
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # finish also if the terminal is closed
    log = Path.home() / WORK / LOG
    log.parent.mkdir(exist_ok=True)
    with contextlib.redirect_stdout(Both(sys.stdout, log)):
        print(f"\n== {args.command}, {time.strftime('%H:%M')} (also in {log})")
        if args.command == "check":
            return check(args.undone)
        return prepare() if args.command == "prepare" else start()


if __name__ == "__main__":
    sys.exit(main())
