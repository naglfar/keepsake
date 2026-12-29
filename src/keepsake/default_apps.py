"""Which application opens which files and links (``mimeapps.list``), also for the browser, the
mail program and the like. The file is shared by all desktops, and has desktop file ids.

An application that is missing here is restored all the same: nobody uses such an entry until it
is installed, and then it counts at once. Until then the one that is the default here stays."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Collection
from pathlib import Path

from keepsake.favorite_names import FavoriteNames
from keepsake.i18n import i18n, i18nc, languages, mark
from keepsake.kconfig import KConfigFile
from keepsake.named_files import Shown

FILE = "mimeapps.list"
DEFAULTS, ADDED, REMOVED = "Default Applications", "Added Associations", "Removed Associations"
GROUPS = {
    DEFAULTS: mark("Default applications"),
    ADDED: mark("Applications to open with"),
    REMOVED: mark("Applications not to open with"),
}
TERMINAL, BROWSER = "TerminalService", "BrowserApplication"
"""In ``kdeglobals [General]``."""
LINK = "x-scheme-handler/"
TYPE = re.compile(r"[a-zA-Z0-9][\w.+-]*/[a-zA-Z0-9][\w.+-]*")


def apps(value: str | None) -> list[str]:
    return [app.strip() for app in (value or "").split(";") if app.strip()]


def keep_working(saved: KConfigFile, current: KConfigFile, installed: Collection[str]) -> None:
    """Where the backup only names applications that are missing here, put those of this system
    behind them."""
    for name in (DEFAULTS, ADDED):
        group = (name,)
        for (key, locale), entry in list(saved.entries(group).items()):
            wanted, before = apps(entry.value), current.get(group, key, locale)
            if wanted and not any(app in installed for app in wanted):
                wanted += [a for a in apps(before) if a in installed]
            if before is not None and wanted == apps(before):
                saved.set(group, key, before, locale)  # only written in another way
            elif wanted != apps(entry.value):
                saved.set(group, key, ";".join(wanted) + ";", locale)


def place() -> str:
    """Where an application is used, in the list of what does not work here."""
    return i18nc("an application is used by the", "default applications")


class Names:
    def __init__(self, data_dirs: list[Path], launchers: FavoriteNames) -> None:
        self._data_dirs = data_dirs
        self._launchers = launchers

    def find(self, file: str, group: tuple[str, ...], key: str, value: str | None) -> Shown | None:
        """None for other settings."""
        if file == FILE and len(group) == 1 and group[0] in GROUPS:
            # The other lists mostly repeat what the first one has.
            return Shown(
                i18n(GROUPS[group[0]]), self._type(key), self._apps(value), group[0] != DEFAULTS
            )
        if file == "kdeglobals" and group == ("General",) and key in (TERMINAL, BROWSER):
            return Shown(value=self._apps(value))
        return None

    def _apps(self, value: str | None) -> str | None:
        return ", ".join(self._launchers.app(app)[0] for app in apps(value)) or None

    def _type(self, name: str) -> str | None:
        """What a type of file is called, in the user's language."""
        if name.startswith(LINK):
            return i18n("Links with “{scheme}:”", scheme=name.removeprefix(LINK))
        if not TYPE.fullmatch(name):  # from a backup
            return None
        for folder in self._data_dirs:
            try:
                root = ET.parse(folder / "mime" / f"{name}.xml").getroot()
            except (OSError, ET.ParseError):
                continue
            found = {
                c.get("{http://www.w3.org/XML/1998/namespace}lang", ""): c.text
                for c in root
                if c.tag.rpartition("}")[2] == "comment"
            }
            wanted = [x for lang in languages() for x in (lang, lang.split("_")[0])]
            return next((found[x] for x in (*wanted, "") if found.get(x)), None)
        return None
