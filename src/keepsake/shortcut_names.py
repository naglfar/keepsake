"""Names of global shortcuts, to show them.

``kglobalshortcutsrc`` has those of running programs with their keys, in the language of the
session that wrote it: ``[kwin] Overview=Meta+W,Meta+W,Toggle Overview``. Of applications
and commands to start, it only has the name of a desktop file and of an action in it, such as
``[services][org.kde.dolphin.desktop] _launch``. The desktop file has their names."""

from collections.abc import Iterable
from pathlib import Path

from keepsake.commands import Command
from keepsake.i18n import i18nc, languages
from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.launchers import desktop_ids
from keepsake.origin import shortcut_fields

LAUNCH = "_launch"
PROGRAM = "_k_friendly_name"


class ShortcutNames:
    def __init__(
        self, data_dirs: list[Path], commands: Iterable[Command], here: KConfigFile
    ) -> None:
        """``commands``: the user's own; of two with the same file the last one counts.
        ``here``: this system's shortcuts, whose names are in the user's language, while a
        backup may be from a session in another one."""
        self._here = here
        # Those in kglobalaccel are of parts of the desktop that are no applications as well.
        self._files = {
            path.name: path
            for folder in reversed(data_dirs)
            for path in (folder / "kglobalaccel").glob("*.desktop")
        } | desktop_ids(data_dirs)
        self._commands = {c.file: c for c in commands}
        self._read: dict[str, KConfigFile] = {}
        self._languages = languages()

    def find(
        self, group: GroupPath, key: str, value: str | None = None
    ) -> tuple[str | None, str | None]:
        """The names of the program, application or command and of what the shortcut does;
        None for what is not known. ``value``: of the entry, for its name if this system does
        not have it."""
        file = group[-1] if group else ""
        if len(group) == 1 and not file.endswith(".desktop"):
            return self._here.get(group, PROGRAM) or None, self._told(group, key, value)
        # Plasma 5 has desktop files at the top, 6 in "services".
        if not file.endswith(".desktop") or group[:-1] not in ((), ("services",)):
            return None, None
        if file in self._commands:
            command = self._commands[file]
            return command.name, command.command if key == LAUNCH else None
        name = self._name(file, "Desktop Entry")
        if key == LAUNCH:
            return name, i18nc("what a shortcut does with an application", "Launch")
        return name, self._name(file, f"Desktop Action {key}")

    def _told(self, group: GroupPath, key: str, value: str | None) -> str | None:
        if key == PROGRAM:
            return None
        for entry in (self._here.get(group, key), value):
            fields = shortcut_fields(entry)
            if len(fields) == 3 and fields[2]:
                return fields[2].replace("\\,", ",")
        return None

    def _name(self, file: str, group: str) -> str | None:
        if file not in self._files:
            return None
        if file not in self._read:
            self._read[file] = _document(self._files[file])
        document = self._read[file]
        for language in self._languages:
            for locale in (language, language.split("_")[0]):
                if name := document.get((group,), "Name", locale):
                    return name
        return document.get((group,), "Name") or None


def _document(path: Path) -> KConfigFile:
    try:
        return KConfigFile.read(path)
    except OSError:
        return KConfigFile()
