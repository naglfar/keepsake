"""Names of launcher favorites, to show them.

A favorite is a link to a desktop file, ``applications:org.kde.kate.desktop``, which has the
application's name. ``kactivitymanagerd-statsrc`` holds the order each launcher shows them in,
as a list of such links in ``[Favorites-<applet>.favorites.instance-<number>-<activity>]``.
The number is that of the widget in the layout. ``<applet>`` does not tell which one it is, as
other launchers use the one of Kickoff. Plasma keeps the order of launchers that were removed,
and favorites whose application was, but shows neither."""

import re
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote, urlparse

from keepsake import designs, plasma
from keepsake.i18n import i18n, i18nc, mark
from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.launchers import desktop_ids
from keepsake.layout import LAYOUT, widgets
from keepsake.named_files import NamedFiles, Shown

ORDER = re.compile(r"Favorites-.+\.instance-(?P<number>\d+)-(?P<activity>.+)")

BUILT_IN = {
    "org.kde.plasma.kickoff": mark("Application Launcher"),
    "org.kde.plasma.kicker": mark("Application Menu"),
}
"""Plasma's launchers that may be programs, with no file for their name."""


class FavoriteNames:
    def __init__(
        self, data_dirs: list[Path], config_home: Path, layout: KConfigFile | None = None
    ) -> None:
        """``layout``: the one the launchers are in, if not that of this system."""
        self._data_dirs = data_dirs
        self._config_home = config_home
        self._layout = layout

    @cached_property
    def _ids(self) -> dict[str, Path]:
        return desktop_ids(self._data_dirs)

    @cached_property
    def _applications(self) -> NamedFiles:
        return NamedFiles(self._ids)

    @cached_property
    def _activities(self) -> dict[str, str]:
        return plasma.activities(self._config_home)["ids"]

    @cached_property
    def _widgets(self) -> dict[str, str]:
        if self._layout is None:
            self._layout = KConfigFile.read_or_empty(self._config_home / LAYOUT)
        return widgets(self._layout)

    def installed(self, resource: str) -> bool:
        """Whether launchers show a favorite: they leave out those that are not there."""
        if resource.startswith("preferred:"):  # such as the browser, whichever it is
            return True
        if resource.startswith("file:"):
            return Path(unquote(urlparse(resource).path)).exists()
        return resource.removeprefix("applications:") in self._ids

    def app(self, resource: str) -> tuple[str, str]:
        """What to show for a favorite, and its file if that says more."""
        if resource.startswith("file:"):
            path = unquote(urlparse(resource).path)
            files = NamedFiles({path: Path(path)} if path.endswith(".desktop") else {})
            return files.name(path, "Desktop Entry") or Path(path).name, path
        file = resource.removeprefix("applications:")
        name = self._applications.name(file, "Desktop Entry")
        return (name, file) if name else (file, "")

    def order(self, group: GroupPath, key: str, value: str | None) -> Shown:
        """Of an entry of ``kactivitymanagerd-statsrc``."""
        place = ORDER.fullmatch(group[0]) if len(group) == 1 else None
        if place is None or key != "ordering":
            return Shown()
        number, activity = place["number"], place["activity"]
        launcher, used = self._launcher(number)
        if activity == "global":
            heading = i18n("{launcher}, all activities", launcher=launcher)
        elif activity in self._activities:
            heading = i18n(
                "{launcher}, activity {activity}",
                launcher=launcher,
                activity=self._activities[activity],
            )
        else:
            heading = i18n("{launcher}, another activity", launcher=launcher)
        apps = ", ".join(self.app(item)[0] for item in (value or "").split(",") if item)
        order = i18nc("a setting of a launcher: of its favorites", "Order")
        return Shown(heading, order, apps, last=not used)

    def _launcher(self, number: str) -> tuple[str, bool]:
        """What to call the launcher with this number, and whether the layout has it."""
        if self._widgets and number not in self._widgets:
            return i18n("Application launcher #{number} (not in use)", number=number), False
        plugin = self._widgets.get(number, "")
        folders = (d / "plasma/plasmoids" / plugin for d in self._data_dirs) if plugin else ()
        name = next(filter(None, map(designs.name_in, folders)), None)
        if not name:
            name = i18n(BUILT_IN[plugin]) if plugin in BUILT_IN else plugin
        return f"{name or i18n('Application Launcher')} #{number}", True
