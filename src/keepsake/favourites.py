"""Favourites of Kickoff, Kicker and other launchers.

Since Plasma 6 they are not in the layout file. The favourites themselves are resource
links in kactivitymanagerd's database (``$XDG_DATA_HOME/kactivitymanagerd/resources/
database``, table ``ResourceLink``), shared by all launchers through the agent
``org.kde.plasma.favorites.applications``, globally (``:global``) or per activity. Each
launcher keeps only its order, in ``kactivitymanagerd-statsrc`` under
``[Favorites-<client>-<activity or global>]`` (see ``KAStatsFavoritesModel`` in
plasma-workspace); that file is a normal config file of the panels category.

The database is only ever read here. Changes go through kactivitymanagerd's own DBus
interface, ``org.kde.ActivityManager.ResourcesLinking``, as KAStats does.
"""

import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from keepsake import session

AGENT_PREFIX = "org.kde.plasma.favorites."
GLOBAL = ":global"
STATS = "kactivitymanagerd-statsrc"
SERVICE = "org.kde.ActivityManager"
OBJECT = "/ActivityManager/Resources/Linking"
INTERFACE = "org.kde.ActivityManager.ResourcesLinking"


@dataclass(frozen=True, order=True)
class Link:
    agent: str
    resource: str
    activity: str = GLOBAL

    def to_json(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Link":
        return cls(str(data["agent"]), str(data["resource"]), str(data.get("activity", GLOBAL)))


def database(data_home: Path) -> Path:
    return data_home / "kactivitymanagerd" / "resources" / "database"


def read(data_home: Path) -> list[Link] | None:
    """The favourite links on this system; None if there is no database to read."""
    path = database(data_home)
    if not path.is_file():
        return None
    try:
        connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            rows = connection.execute(
                "SELECT initiatingAgent, targettedResource, usedActivity FROM ResourceLink "
                "WHERE initiatingAgent LIKE ? ESCAPE '\\'",
                (AGENT_PREFIX.replace("_", "\\_") + "%",),
            ).fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    return sorted(Link(str(a), str(r), str(u or GLOBAL)) for a, r, u in rows)


def map_activities(links: list[Link], mapping: dict[str, str]) -> list[Link]:
    return sorted({Link(x.agent, x.resource, mapping.get(x.activity, x.activity)) for x in links})


def apps(links: list[Link]) -> list[str]:
    """Desktop file ids of the application favourites, in the form the layout uses."""
    found = []
    for link in links:
        if link.agent == AGENT_PREFIX + "applications":
            resource = link.resource
            if not resource.startswith(("applications:", "file:", "preferred:")):
                resource = "applications:" + resource
            found.append(resource)
    return list(dict.fromkeys(found))


def link(item: Link) -> bool:
    return _call("LinkResourceToActivity", item)


def unlink(item: Link) -> bool:
    return _call("UnlinkResourceFromActivity", item)


def _call(method: str, item: Link) -> bool:
    return session.call(
        SERVICE, OBJECT, INTERFACE, method, "sss", item.agent, item.resource, item.activity
    )
