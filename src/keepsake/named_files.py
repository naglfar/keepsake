"""Files that have names to show in several languages: desktop files, and the ``.notifyrc``
files in which programs describe their notifications."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from keepsake.i18n import languages
from keepsake.kconfig import KConfigFile


@dataclass(frozen=True)
class Shown:
    """What to show for a setting; None where nothing better is known."""

    group: str | None = None
    key: str | None = None
    value: str | None = None
    last: bool = False
    """Means less than the other settings, and goes below them."""


def files_in(folder: str, pattern: str, data_dirs: list[Path]) -> dict[str, Path]:
    """The files in ``folder`` of the data directories by name; earlier ones go first."""
    return {
        path.name: path
        for data_dir in reversed(data_dirs)
        for path in (data_dir / folder).glob(pattern)
    }


class NamedFiles:
    """Reads each file once, when a name in it is asked for."""

    def __init__(self, files: Mapping[str, Path]) -> None:
        self._files = files
        self._read: dict[str, KConfigFile] = {}
        self._languages = languages()

    def name(self, file: str, group: str) -> str | None:
        """``Name`` in a group of the file, in the user's language if it has that."""
        if file not in self._files:
            return None
        document = self._document(file)
        for language in self._languages:
            for locale in (language, language.split("_")[0]):
                if name := document.get((group,), "Name", locale):
                    return name
        return document.get((group,), "Name") or None

    def groups(self, file: str, prefix: str) -> list[str]:
        """What follows ``prefix`` in the names of the groups that begin with it."""
        groups = (g[0] for g in self._document(file).groups() if len(g) == 1)
        return [g.removeprefix(prefix) for g in groups if g.startswith(prefix)]

    def _document(self, file: str) -> KConfigFile:
        if file not in self._read:
            self._read[file] = _document(self._files[file])
        return self._read[file]


def _document(path: Path) -> KConfigFile:
    try:
        return KConfigFile.read(path)
    except OSError:
        return KConfigFile()
