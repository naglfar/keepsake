"""Names of launcher favorites, to show them.

A favorite is a link to a desktop file, ``applications:org.kde.kate.desktop``, which has the
application's name. ``kactivitymanagerd-statsrc`` holds the order each launcher shows them in,
as a list of such links in ``[Favorites-<applet>.favorites.instance-<number>-<activity>]``."""

import re
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote, urlparse

from keepsake import plasma
from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import GroupPath
from keepsake.launchers import desktop_ids
from keepsake.named_files import NamedFiles, Shown

ORDER = re.compile(r"Favorites-.+\.instance-(?P<number>\d+)-(?P<activity>.+)")


class FavoriteNames:
    def __init__(self, data_dirs: list[Path], config_home: Path) -> None:
        self._data_dirs = data_dirs
        self._config_home = config_home

    @cached_property
    def _applications(self) -> NamedFiles:
        return NamedFiles(desktop_ids(self._data_dirs))

    @cached_property
    def _activities(self) -> dict[str, str]:
        return plasma.activities(self._config_home)["ids"]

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
        if activity == "global":
            launcher = i18n("Application launcher #{number}, all activities", number=number)
        elif activity in self._activities:
            launcher = i18n(
                "Application launcher #{number}, activity {activity}",
                number=number,
                activity=self._activities[activity],
            )
        else:
            launcher = i18n("Application launcher #{number}, another activity", number=number)
        apps = ", ".join(self.app(item)[0] for item in (value or "").split(",") if item)
        return Shown(launcher, i18nc("a setting of a launcher: of its favorites", "Order"), apps)
