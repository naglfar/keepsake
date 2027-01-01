"""Commands the user gave a global shortcut, such as a script of their own.

System Settings writes each to a desktop file (``net.local.<program>.desktop``) that is
marked as such; ``kglobalshortcutsrc`` only has its key. The folder is the one of all
applications, so only marked files are saved and restored, never an application."""

import os
import re
import shlex
import shutil
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile

FOLDERS = ("applications", "kglobalaccel")
"""Below ``$XDG_DATA_HOME``. The second one has those Plasma has taken over from KHotkeys."""
ACTIONS = "solid/actions"
"""Also there: what the user can do with a device that is plugged in, and with which program."""
MENUS = "kio/servicemenus"
"""And this: entries of the context menu for files, in the same form."""
ICONS = "plasma_icons"
"""And this: Plasma's own copies of the applications and links that the user has put on the desktop
or in a panel as an icon, with the name and picture given to them there."""
GROUP = ("Desktop Entry",)
MARK = "X-KDE-GlobalAccel-CommandShortcut"
MAX_SIZE = 256 * 1024
"""In bytes; real ones have a few hundred."""

VARIABLE = re.compile(r"^(?:~|\$HOME|\$\{HOME\})(?=/)")
SHELL = re.compile(
    r"\w+=.*|[^/]*[$`;|&<>(){}][^/]*|if|for|while|until|case|cd|export|\[\[?|!", re.DOTALL
)
"""A first word that is no program but for a shell, which KDE's launcher uses for such a line."""
INTERPRETERS = re.compile(r"(ba|da|z|fi|k)?sh|python[\d.]*|perl|ruby|node|php|lua[\d.]*")


@dataclass(frozen=True)
class Command:
    file: str
    """The name of its desktop file, which is also its name in ``kglobalshortcutsrc``."""
    name: str
    command: str
    """As the user has typed it."""

    def problem(self, coming: Collection[str] = ()) -> str | None:
        """Why it would not work on this system, as far as that can be told. ``coming``: files a
        restore brings."""
        try:
            words = shlex.split(self.command)
        except ValueError:
            return None
        if not words:
            return None
        words = [expanded(word, str(Path.home())) for word in words]
        program = words[0]
        if SHELL.fullmatch(program):
            return None
        if "/" in program:
            there = program in coming or os.access(program, os.X_OK)
        else:
            programs = {os.path.basename(c) for c in coming if Path(c).parent.name == "bin"}
            there = program in programs or bool(shutil.which(program))
        if not there:
            return i18n("its program {program} is missing", program=program)
        script = next((w for w in words[1:2] if w.startswith("/")), None)
        if script and INTERPRETERS.fullmatch(Path(program).name):
            if script in coming or os.path.exists(script):
                return None
            return i18n("its script {script} is missing", script=script)
        return None


def expanded(word: str, home: str) -> str:
    """``~/`` and ``$HOME/`` at the beginning, as a shell and KDE's launcher read them."""
    return VARIABLE.sub(lambda _: home.rstrip("/"), word)


def parse(file: str, document: KConfigFile) -> Command | None:
    """``document``: of the desktop file; None if it is not such a command."""
    if (document.get(GROUP, MARK) or "").strip().lower() not in ("true", "1", "yes", "on"):
        return None
    command = (document.get(GROUP, "Exec") or "").replace("%%", "%")
    return Command(file, document.get(GROUP, "Name") or command or file, command)


def is_action(file: str) -> bool:
    """Whether a file below ``$XDG_DATA_HOME`` is one with actions for a device or files, or an
    icon."""
    folders = (ACTIONS + "/", MENUS + "/", ICONS + "/")
    return file.startswith(folders) and file.endswith(".desktop")


def is_icon(file: str) -> bool:
    return is_action(file) and file.startswith(ICONS + "/")


def actions(file: str, document: KConfigFile) -> list[Command]:
    """What such a file runs: one command for each action, of which there usually is one. Of an icon
    only what a click runs: the actions of an application are for the same program."""
    found = []
    for group in [GROUP] if is_icon(file) else document.groups():
        if line := document.get(group, "Exec"):
            name = document.get(group, "Name") or document.get(GROUP, "Name") or line
            found.append(Command(file, name, line))
    return found


def read(path: Path) -> Command | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_SIZE:
            return None
        content = path.read_bytes()
    except OSError:
        return None
    return parse(path.name, KConfigFile.parse(content)) if MARK.encode() in content else None


def here(data_home: Path) -> dict[str, Command]:
    """The commands of this system by their path below ``data_home``."""
    found = {}
    for folder in FOLDERS:
        for path in sorted((data_home / folder).glob("*.desktop")):
            command = read(path)
            if command is not None:
                found[f"{folder}/{path.name}"] = command
    return found


def actions_place(file: str) -> str:
    """The same for an action in ``file``."""
    if file.startswith(MENUS + "/"):
        return i18nc("a command is used by an", "entry of the context menu")
    if is_icon(file):
        return i18nc("a command is used by an", "icon on the desktop or in a panel")
    return i18nc("a command is used by an", "action for a device")


def place() -> str:
    """Where such a command is used, in the list of what does not work here."""
    return i18nc("a command is used by a", "global shortcut")
