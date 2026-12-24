"""Names of the shortcuts that start applications and commands.

``kglobalshortcutsrc`` only has the name of a desktop file and of an action in it, such as
``[services][org.kde.dolphin.desktop] _launch``. The desktop file has the names to show."""

from collections.abc import Iterable
from pathlib import Path

from keepsake.commands import Command
from keepsake.i18n import i18nc, languages
from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.launchers import desktop_ids

LAUNCH = "_launch"


class ShortcutNames:
    def __init__(self, data_dirs: list[Path], commands: Iterable[Command]) -> None:
        """``commands``: the user's own; of two with the same file the last one counts."""
        # Those in kglobalaccel are of parts of the desktop that are no applications as well.
        self._files = {
            path.name: path
            for folder in reversed(data_dirs)
            for path in (folder / "kglobalaccel").glob("*.desktop")
        } | desktop_ids(data_dirs)
        self._commands = {c.file: c for c in commands}
        self._read: dict[str, KConfigFile] = {}
        self._languages = languages()

    def find(self, group: GroupPath, key: str) -> tuple[str | None, str | None]:
        """The names of the application or command and of what the shortcut does; None for
        what is not known. ``group``: Plasma 5 has it at the top, 6 in "services"."""
        file = group[-1] if group else ""
        if not file.endswith(".desktop") or group[:-1] not in ((), ("services",)):
            return None, None
        if file in self._commands:
            command = self._commands[file]
            return command.name, command.command if key == LAUNCH else None
        name = self._name(file, "Desktop Entry")
        if key == LAUNCH:
            return name, i18nc("what a shortcut does with an application", "Launch")
        return name, self._name(file, f"Desktop Action {key}")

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
