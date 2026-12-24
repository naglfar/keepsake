"""Commands the user gave a global shortcut, such as a script of their own.

System Settings writes each to a desktop file (``net.local.<program>.desktop``) that is
marked as such; ``kglobalshortcutsrc`` only has its key. The folder is the one of all
applications, so only marked files are saved and restored, never an application."""

import os
import re
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path

from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import GroupPath, KConfigFile

FOLDERS = ("applications", "kglobalaccel")
"""Below ``$XDG_DATA_HOME``. The second one has those Plasma has taken over from KHotkeys."""
GROUP = ("Desktop Entry",)
MARK = "X-KDE-GlobalAccel-CommandShortcut"
MAX_SIZE = 256 * 1024
"""In bytes; real ones have a few hundred."""

INTERPRETERS = re.compile(r"(ba|da|z|fi|k)?sh|python[\d.]*|perl|ruby|node|php|lua[\d.]*")


@dataclass(frozen=True)
class Command:
    file: str
    """The name of its desktop file, which is also its name in ``kglobalshortcutsrc``."""
    name: str
    command: str
    """As the user has typed it."""

    @property
    def problem(self) -> str | None:
        """Why it would not work on this system, as far as that can be told."""
        try:
            words = shlex.split(self.command)
        except ValueError:
            return None
        if not words:
            return None
        program = words[0]
        if not (os.access(program, os.X_OK) if "/" in program else shutil.which(program)):
            return i18n("its program {program} is missing", program=program)
        script = next((w for w in words[1:2] if w.startswith("/")), None)
        if script and INTERPRETERS.fullmatch(Path(program).name) and not os.path.exists(script):
            return i18n("its script {script} is missing", script=script)
        return None


def parse(file: str, document: KConfigFile) -> Command | None:
    """``document``: of the desktop file; None if it is not such a command."""
    if (document.get(GROUP, MARK) or "").strip().lower() not in ("true", "1", "yes", "on"):
        return None
    command = (document.get(GROUP, "Exec") or "").replace("%%", "%")
    return Command(file, document.get(GROUP, "Name") or command or file, command)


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


def of_shortcut(group: GroupPath, commands: dict[str, Command]) -> Command | None:
    """The command whose key a group of ``kglobalshortcutsrc`` has. ``commands``: by file.
    Plasma 5 has the groups of applications at the top, 6 in "services"."""
    return commands.get(group[-1]) if group and len(group) <= 2 else None


def place() -> str:
    """Where such a command is used, in the list of what does not work here."""
    return i18nc("a command is used by a", "global shortcut")
