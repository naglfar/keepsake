"""Names for the small settings of the category "Other" that no table can have: of background
services, and of the words that spell checking ignores."""

from pathlib import Path

from keepsake import kcm_sources
from keepsake.i18n import i18n, i18nc, languages
from keepsake.named_files import Shown

SERVICES, SPELLING = "kded5rc", "KDE/Sonnet.conf"
SERVICE, IGNORED = "Module-", "ignore_"
EMPTY = "@Invalid()"
"""An empty list in a file of Qt's."""


class SmallNames:
    def __init__(self, root: Path = Path("/")) -> None:
        self._root = root
        self._services: dict[str, str | None] = {}

    def find(self, file: str, group: tuple[str, ...], key: str, value: str | None) -> Shown:
        if file == SERVICES and group and group[0].startswith(SERVICE):
            return Shown(group=self._service(group[0].removeprefix(SERVICE)))
        if file == SPELLING:
            language = key.removeprefix(IGNORED) if key.startswith(IGNORED) else ""
            return Shown(
                key=i18n("Words to ignore ({language})", language=language) if language else None,
                value=i18nc("a list is", "empty") if value == EMPTY else None,
            )
        return Shown()

    def _service(self, name: str) -> str | None:
        """What the service calls itself, in the user's language; None if it is not here."""
        if name not in self._services:
            self._services[name] = None
            if "/" not in name:  # from a backup
                for folder in kcm_sources.plugin_folders(self._root):
                    plugin = folder / "kf6/kded" / f"{name}.so"
                    if plugin.is_file():
                        names = kcm_sources.names(kcm_sources.plugin_metadata(plugin))
                        wanted = [x for lang in languages() for x in (lang, lang.split("_")[0])]
                        found = (names[x] for x in (*wanted, "") if x in names)
                        self._services[name] = next(found, None)
                        break
        return self._services[name]
