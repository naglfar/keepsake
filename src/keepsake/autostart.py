"""What starts by itself with the session: programs and scripts at login, scripts before it, and
scripts at logout, as on the page "Autostart" of System Settings.

These run without anybody asking for it, so they are system-specific: from a backup of another
system they are only restored if the user wants it. Only files directly in the folders count, as
for Plasma. System Settings makes a link for a script that runs at logout; what it leads to is
saved, and restored as a file."""

import os
import shutil
from collections.abc import Collection
from pathlib import Path, PurePosixPath

from keepsake.commands import GROUP, Command
from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile

LOGIN = "~/.config/autostart"
BEFORE = "~/.config/plasma-workspace/env"
LOGOUT = "~/.config/plasma-workspace/shutdown"
FOLDERS = {LOGIN: ".desktop", BEFORE: ".sh", LOGOUT: ""}
"""Each with the ending that a file needs to be run."""
MAX_SIZE = 1024 * 1024
"""In bytes; real ones have a few hundred."""


def is_one(path: str) -> bool:
    """Whether a file, with ``~/`` in front, is one that starts by itself."""
    folder, _, name = path.rpartition("/")
    return folder in FOLDERS and not name.startswith(".") and name.endswith(FOLDERS[folder])


def is_entry(path: str) -> bool:
    """Whether it is a desktop file, which names what to start."""
    return is_one(path) and path.startswith(LOGIN + "/")


def here(home: Path) -> list[str]:
    """Those of this system."""
    found = []
    for folder in FOLDERS:
        try:
            names = sorted(os.listdir(home / folder[2:]))
        except OSError:
            continue
        for name in names:
            path, file = f"{folder}/{name}", home / folder[2:] / name
            if is_one(path) and file.is_file() and file.stat().st_size <= MAX_SIZE:
                found.append(path)
    return found


def is_off(document: KConfigFile) -> bool:
    """Whether the user has switched it off, also one of the system."""
    return (document.get(GROUP, "Hidden") or "").strip().lower() in ("true", "1", "yes", "on")


def command(path: str, document: KConfigFile) -> Command:
    file = PurePosixPath(path).name
    line = (document.get(GROUP, "Exec") or "").replace("%%", "%")
    return Command(file, document.get(GROUP, "Name") or file, line)


def problem(path: str, document: KConfigFile, coming: Collection[str]) -> str | None:
    """Why it would not start here; None if it would, or is not meant to."""
    if is_off(document):
        return None
    wanted = (document.get(GROUP, "TryExec") or "").strip()
    if wanted and wanted not in coming and not shutil.which(wanted):
        return i18n("its program {program} is missing", program=wanted)
    return command(path, document).problem(coming)


def title(path: str, document: KConfigFile | None) -> str:
    """What to call it: the name of the program, or the file of a script."""
    if document is None:
        return PurePosixPath(path).name
    return command(path, document).name


def about(path: str, document: KConfigFile | None) -> str:
    """When it runs, for the user."""
    if document is not None and is_off(document):
        return i18n("Switched off, does not start")
    if path.startswith(LOGIN + "/"):
        return i18n("Starts at login")
    if path.startswith(BEFORE + "/"):
        return i18n("Runs before the session starts")
    return i18n("Runs at logout")


def place() -> str:
    """Where such a program is used, in the list of what does not work here."""
    return i18nc("a program is used by the", "autostart")
