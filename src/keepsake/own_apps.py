"""Applications the user has made or changed: commands typed into "Open With", and what the menu
editor writes, with its order of the menu.

They are desktop files in the folder where programs put theirs as well, so only those count that
KDE has written for the user, or that stand in for one of the system."""

import re
import shlex
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from keepsake import commands
from keepsake.commands import GROUP
from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile

APPS = "applications"
MENUS = "~/.config/menus"
MENU = f"{MENUS}/applications-kmenuedit.menu"
"""What the user has moved, hidden or deleted; the menu of the system reads it in."""
DIRECTORIES = "desktop-directories"
"""Names and icons of the folders in it."""
FOLDERS = (APPS, MENUS, DIRECTORIES)

BY_EDITOR = {"TerminalOptions", "X-KDE-SubstituteUID", "X-KDE-Username"}
"""The menu editor always writes all of these."""
OPEN_WITH = {"Type", "Name", "Exec", "NoDisplay"}
"""All that "Open With" writes, but for the next ones."""
OPEN_WITH_TOO = {"MimeType", "Terminal", "TerminalOptions"}
DIRECTORY = re.compile(r"<Directory>\s*([^<>/]+\.directory)\s*</Directory>")


def is_app(path: str) -> bool:
    """Whether a path is that of an application, with its folder."""
    folder, _, name = path.rpartition("/")
    return folder == APPS and name.endswith(".desktop") and not name.startswith(".")


def is_menu(path: str) -> bool:
    folder, _, name = path.rpartition("/")
    return path == MENU or (folder == DIRECTORIES and name.endswith(".directory"))


def is_one(path: str) -> bool:
    return is_app(path) or is_menu(path)


def is_own(document: KConfigFile) -> bool:
    """Whether KDE has written the desktop file for the user."""
    if document.get(GROUP, "Type") != "Application":
        return False
    keys = {key for key, _ in document.entries(GROUP)}
    if keys >= BY_EDITOR:
        return True
    if not OPEN_WITH <= keys <= OPEN_WITH | OPEN_WITH_TOO or document.groups() != [GROUP]:
        return False
    # The name is the command as it was typed; one that a program has written has its own.
    program, name = _program(document), (document.get(GROUP, "Name") or "").split()
    return document.get(GROUP, "NoDisplay") == "true" and bool(name) and name[0] == program


def _program(document: KConfigFile) -> str:
    try:
        words = shlex.split(document.get(GROUP, "Exec") or "")
    except ValueError:
        return ""
    return PurePosixPath(words[0]).name if words else ""


def stands_in(name: str, system_dirs: Iterable[Path]) -> bool:
    """Whether the system has an application of that name, which one of the user's replaces."""
    return any((folder / APPS / name).is_file() for folder in system_dirs)


def here(data_home: Path, home: Path, data_dirs: Iterable[Path]) -> list[str]:
    """Those of this system, as paths like in the manifest."""
    system = [d for d in data_dirs if d != data_home]
    found = []
    for path in sorted((data_home / APPS).glob("*.desktop")):
        content = _read(path)
        if content is None or path.is_symlink() or path.name.startswith("."):
            continue
        document = KConfigFile.parse(content)
        if commands.parse(path.name, document) is not None:
            continue  # belongs to its shortcut
        if is_own(document) or (
            stands_in(path.name, system)
            and all(_read(d / APPS / path.name) != content for d in system)
        ):
            found.append(f"{APPS}/{path.name}")
    menu = _read(home / MENU[2:])
    if menu is not None:
        found.append(MENU)
        names = dict.fromkeys(DIRECTORY.findall(menu.decode("utf-8", "replace")))
        found += [f"{DIRECTORIES}/{n}" for n in names if (data_home / DIRECTORIES / n).is_file()]
    return found


def _read(path: Path) -> bytes | None:
    try:
        if path.is_file() and path.stat().st_size <= commands.MAX_SIZE:
            return path.read_bytes()
    except OSError:
        pass
    return None


def command(document: KConfigFile, name: str) -> commands.Command:
    line = (document.get(GROUP, "Exec") or "").replace("%%", "%")
    return commands.Command(name, document.get(GROUP, "Name") or name, line)


def title(path: str, document: KConfigFile | None) -> str:
    if path == MENU:
        return i18n("Application menu")
    name = PurePosixPath(path).name
    return (document.get(GROUP, "Name") if document is not None else None) or name


def about(path: str, replaces: bool) -> str:
    """What it is, for the user. ``replaces``: whether it stands in for one of the system."""
    if path == MENU:
        return i18n("What you moved, hid or deleted in the menu editor")
    if not is_app(path):
        return i18n("Folder of the application menu")
    if replaces:
        return i18n("Changed by you, replaces the application of this system")
    return i18n("Your own application")


def place() -> str:
    """Where such a command is used, in the list of what does not work here."""
    return i18nc("a command is used by", "one of your own applications")
