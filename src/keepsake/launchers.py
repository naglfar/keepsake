"""Applications that the restored layout points to but this system does not have.

Task manager launchers (``launchers=``), Quicklaunch (``launcherUrls=``) and icon widgets
(``url=``) name applications by desktop file id (``applications:org.kde.kate.desktop``) or
by path (``file:///…/foo.desktop``). On a fresh install some of them are missing and show
as broken entries; the restore plan lists them, it installs nothing.
"""

import os
import shlex
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile
from keepsake.layout import containments

KEYS = ("launchers", "launcherUrls", "url")


@dataclass
class MissingApp:
    app: str
    """The desktop file id, or the path of a ``.desktop`` file."""
    places: list[str] = field(default_factory=list)
    """Where it is used, such as ``taskmanager on panel #26``."""
    reason: str = ""
    """Why it would not work here."""
    favorite: bool = False
    """Also, or only, a launcher favorite; that place is then the last one."""
    command: str = ""
    """For the command of a shortcut: its category. It does not depend on the layout."""
    system_specific: bool = False
    """What uses it is only restored if the user wants that, see ``Plan.take_system_specific``."""


def desktop_ids(data_dirs: list[Path]) -> dict[str, Path]:
    """All desktop file ids of this system and the file that wins for each
    (``applications/kde/foo.desktop`` has the id ``kde-foo.desktop``, as the desktop entry
    specification says; earlier data directories take precedence)."""
    ids: dict[str, Path] = {}
    for folder in data_dirs:
        root = folder / "applications"
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.desktop")):
            ids.setdefault(path.relative_to(root).as_posix().replace("/", "-"), path)
    return ids


def missing(
    document: KConfigFile, data_dirs: list[Path], *, favorites: list[str] = ()
) -> list[MissingApp]:
    """Launchers of the layout, and launcher favorites, whose application is not
    installed here."""
    installed = desktop_ids(data_dirs)
    kinds = {c.id: c.kind for c in containments(document)}
    found: dict[str, MissingApp] = {}
    for group in document.groups():
        if len(group) < 6 or group[0] != "Containments" or group[2] != "Applets":
            continue
        if group[4:6] != ("Configuration", "General"):
            continue
        plugin = document.get(group[:4], "plugin") or "widget"
        place = _place(plugin.rsplit(".", 1)[-1], kinds.get(group[1], "panel"), group[1])
        for key in KEYS:
            for app in _apps(document.get(group, key) or ""):
                reason = problem(app, installed)
                if reason is None:
                    continue
                entry = found.setdefault(app, MissingApp(app, reason=reason))
                if place not in entry.places:
                    entry.places.append(place)
    for app in _apps(",".join(favorites)):
        reason = problem(app, installed)
        if reason is not None:
            entry = found.setdefault(app, MissingApp(app, reason=reason))
            entry.places.append(i18nc("a launcher is in the", "favorites"))
            entry.favorite = True
    return list(found.values())


def _place(widget: str, kind: str, number: str) -> str:
    """Where a launcher is; ``kind``: of the containment, as ``layout.Containment`` says."""
    if kind == "desktop":
        return i18n("{widget} on desktop #{number}", widget=widget, number=number)
    if kind == "system tray":
        return i18n("{widget} on system tray #{number}", widget=widget, number=number)
    return i18n("{widget} on panel #{number}", widget=widget, number=number)


def _apps(value: str) -> list[str]:
    apps = []
    for item in value.split(","):
        # Launchers bound to activities are written as "[id1,id2]\nURL".
        item = item.rsplit("\n", 1)[-1].strip()
        if item.startswith("applications:"):
            apps.append(item.removeprefix("applications:"))
        elif item.startswith("file://") and item.endswith(".desktop"):
            apps.append(unquote(urlparse(item).path))
        elif item.endswith(".desktop") and "/" not in item and ":" not in item:
            apps.append(item)
    return apps


def problem(app: str, installed: dict[str, Path]) -> str | None:
    """Why the launcher would not work here, or None if it would."""
    path = Path(app) if app.startswith("/") else installed.get(app)
    if path is None or not path.is_file():
        similar = _similar(app, installed)
        return (
            i18n("not installed, but {apps} looks like the same app", apps=", ".join(similar))
            if similar
            else i18nc("an application is", "not installed")
        )
    program = _program(path)
    if program and not (os.access(program, os.X_OK) if "/" in program else shutil.which(program)):
        return i18n("its program {program} is missing", program=program)
    return None


def _similar(app: str, installed: dict[str, Path]) -> list[str]:
    """Installed ids with the same last name part: ``firefox.desktop`` is installed as
    ``org.mozilla.firefox.desktop`` from Flathub, ``org.kde.kate.desktop`` may be
    ``kate.desktop`` elsewhere."""
    name = Path(app).name.removesuffix(".desktop").rsplit(".", 1)[-1].lower()
    if not name:
        return []
    return sorted(
        other
        for other in installed
        if other != app and other.removesuffix(".desktop").rsplit(".", 1)[-1].lower() == name
    )


def _program(path: Path) -> str | None:
    """``TryExec``, or the first word of ``Exec``, of a desktop file."""
    try:
        document = KConfigFile.read(path)
    except OSError:
        return None
    group = ("Desktop Entry",)
    if try_exec := (document.get(group, "TryExec") or "").strip():
        return try_exec
    try:
        words = shlex.split(document.get(group, "Exec") or "")
    except ValueError:
        return None
    return words[0] if words else None
