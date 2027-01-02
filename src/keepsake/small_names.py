"""Names for small settings that no table can have: of background services, of the words that
spell checking ignores, of the language of single applications, of activities, of entries in
the context menu, and of the tiles for windows."""

import json
import re
from pathlib import Path

from keepsake import commands, kcm_sources, paths
from keepsake.i18n import i18n, i18nc, i18np, languages, mark
from keepsake.kconfig import by_qt
from keepsake.named_files import NamedFiles, Shown, files_in
from keepsake.this_system import TRASH

SERVICES, SPELLING = "kded5rc", "KDE/Sonnet.conf"
SERVICE, IGNORED = "Module-", "ignore_"
ACTIVITIES = "kactivitymanagerdrc"
MENUS = "kservicemenurc"
FIELDS = "baloofileinformationrc"
LANGUAGES = "klanguageoverridesrc"
FILES = (SERVICES, SPELLING, ACTIVITIES, TRASH, MENUS, FIELDS, LANGUAGES)
PROGRAMS = {
    "elisarc": "Elisa",
    "filelightrc": "Filelight",
    "kcalcrc": "KCalc",
    "kolourpaintrc": "KolourPaint",
    "krenamerc": "KRename",
    "ksystemlogrc": "KSystemLog",
    "oktetarc": "Okteta",
    "oktetastructuresrc": "Okteta",
    "yakuakerc": "Yakuake",
}
"""The programs that share the page "Other applications", by their files."""
ACTIVITY = {
    "activities": mark("Name of an activity"),
    "activities-icons": mark("Icon of an activity"),
    "activities-descriptions": mark("Description of an activity"),
}
"""By group; the keys are the ids of the activities."""
TILES = "Tiling"
EMPTY = "@Invalid()"
"""An empty list in a file of Qt's."""
BYTES = re.compile(r"@ByteArray\((.*)\)")
"""A text in a file of Qt's."""


class SmallNames:
    def __init__(self, root: Path = Path("/")) -> None:
        self._root = root
        self._services: dict[str, str | None] = {}
        self._entries: dict[str, str] | None = None

    def find(self, file: str, group: tuple[str, ...], key: str, value: str | None) -> Shown:
        if file == SERVICES and group and group[0].startswith(SERVICE):
            return Shown(group=self._service(group[0].removeprefix(SERVICE)))
        if file == SPELLING:
            language = key.removeprefix(IGNORED) if key.startswith(IGNORED) else ""
            return Shown(
                key=i18n("Words to ignore ({language})", language=language) if language else None,
                value=i18nc("a list is", "empty") if value == EMPTY else _words(value),
            )
        if file == TRASH and group:
            if group[0].endswith("/.local/share/Trash"):
                return Shown(group=i18n("Trash"))
            return Shown(group=i18n("Trash in {folder}", folder=group[0].partition("/.Trash")[0]))
        if file == ACTIVITIES and len(group) == 1 and group[0] in ACTIVITY:
            return Shown(i18n("Activities"), i18n(ACTIVITY[group[0]]))
        if file == MENUS:
            return Shown(i18n("Entries shown in the context menu"), self._entry(key))
        if file == FIELDS:
            return Shown(i18n("Fields in the information panel"))
        if file == LANGUAGES:
            code = BYTES.fullmatch(_words(value) or value or "")
            return Shown(i18n("Language of single applications"), value=code[1] if code else None)
        if group[:1] == (TILES,):
            return Shown(i18n("Tiles for windows"), value=_tiles(value) if key == "tiles" else None)
        return Shown()

    def _entry(self, action: str) -> str | None:
        """What an entry of the context menu is called; None if it is not here, or a plugin's."""
        if self._entries is None:
            files = files_in(commands.MENUS, "*.desktop", paths.data_dirs())
            names = NamedFiles(files)
            self._entries = {
                name: title
                for file in files
                for name in names.groups(file, "Desktop Action ")
                if (title := names.name(file, f"Desktop Action {name}"))
            }
        return self._entries.get(action)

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


def _words(value: str | None) -> str | None:
    """A value of Qt's in plain text; None if it already is."""
    text = ", ".join(by_qt.items(value or ""))
    return text if text != value else None


def _tiles(value: str | None) -> str | None:
    """How many tiles there are for windows; None if that cannot be read."""

    def count(tile: object) -> int:
        inner = tile.get("tiles") if isinstance(tile, dict) else None
        return sum(map(count, inner)) if isinstance(inner, list) and inner else 1

    try:
        found = count(json.loads(value or ""))
    except (ValueError, RecursionError):
        return None
    return i18np("{n} tile", "{n} tiles", found)
