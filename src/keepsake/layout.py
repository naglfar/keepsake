"""Fitting a saved panel layout onto the current machine.

Plasma stores desktops and panels as numbered containments in
``plasma-org.kde.plasma.desktop-appletsrc``. Each top-level containment refers to a screen
by position (``lastScreen``, in Plasma's priority order) and, for desktops, to an
activity by id (``activityId``). Panel geometry lives in ``plasmashellrc`` under
``[PlasmaViews][Panel <id>]``. In Plasma 6 the system tray is a containment nested inside
its panel's applet, so it follows the panel without extra work.

Two things are adjusted here:

- Activity ids are random per installation. The Plasma shell deletes a desktop whose activity
  does not exist, so old ids are mapped onto the current ones. Activities without a match here
  are made, with their old id; backups of earlier versions do not have what that takes.
- Containments on a screen this machine does not have are kept (Plasma shows them once
  such a screen is connected, and they can be moved with "Manage Desktops and Panels") or
  dropped. Moving them to another screen is left to the user on purpose.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from keepsake.i18n import i18n, i18np
from keepsake.kconfig import GroupPath, KConfigFile

LAYOUT = "plasma-org.kde.plasma.desktop-appletsrc"
SHELL = "plasmashellrc"
STATS = "kactivitymanagerd-statsrc"
ACTIVITIES = "kactivitymanagerdrc"
ACTIVITY_NAMES = ("activities",)
ACTIVITY_POWER = ("powerdevilrc", "powermanagementprofilesrc")
"""Files with settings of the power management for each activity."""

MissingScreens = Literal["keep", "drop"]


About = Literal[
    "activity",
    "screen",
    "screens unknown",
    "migrations",
    "unreadable",
    "copied",
    "absent",
    "folder",
]
ALWAYS = ("migrations", "unreadable")
"""Notes that are not about the layout, so they matter without it, too."""
INCOMPLETE = ("unreadable", "absent", "folder")
"""Notes on what is not restored, else "already matches" would be wrong. ``folder``: unless the
user wants the missing folder to be made."""


@dataclass(frozen=True)
class Note:
    """Something to know about a restore, mostly about the layout, said to the user as it is."""

    text: str
    about: About
    warning: bool = False
    """Something the user must act on, not only a remark."""
    category: str = ""
    """If it is only about one category, and not said without it."""


@dataclass
class System:
    """What the current machine has; ``screens`` is None when it cannot be determined."""

    screens: list[dict] | None
    activities: dict[str, Any] = field(default_factory=lambda: {"ids": {}, "current": None})


@dataclass
class Containment:
    id: str
    plugin: str | None
    screen: int | None
    location: str | None

    @property
    def kind(self) -> str:
        """``desktop``, ``panel``, or ``system tray``: Plasma 5 keeps the inside of a system
        tray widget next to the panels, at the same edge as its panel."""
        if self.plugin == "org.kde.plasma.private.systemtray":
            return "system tray"
        return "panel" if self.location not in (None, "0") else "desktop"


def number(text: str | None) -> int | None:
    """A number as Plasma writes it; None for anything else, which a damaged file may have."""
    return int(text) if text and re.fullmatch(r"-?[0-9]{1,9}", text) else None


def containments(document: KConfigFile) -> list[Containment]:
    """The top-level containments: desktops, panels, and Plasma 5's system trays."""
    found = []
    for group in document.groups():
        if len(group) == 2 and group[0] == "Containments":
            screen = document.get(group, "lastScreen")
            found.append(
                Containment(
                    id=group[1],
                    plugin=document.get(group, "plugin"),
                    screen=number(screen),
                    location=document.get(group, "location"),
                )
            )
    return found


def widgets(document: KConfigFile) -> dict[str, str]:
    """The plugin of each widget by its number, also of those in a system tray."""
    return {
        group[3]: document.get(group, "plugin") or ""
        for group in document.groups()
        if len(group) == 4 and (group[0], group[2]) == ("Containments", "Applets")
    }


def size(document: KConfigFile) -> dict[str, int]:
    """How many ``panels`` and ``widgets`` a layout has; the inside of a system tray is one
    widget with it."""
    found = containments(document)
    outer = {c.id for c in found if c.kind != "system tray"}
    return {
        "panels": sum(c.kind == "panel" for c in found),
        "widgets": sum(
            len(group) == 4
            and (group[0], group[2]) == ("Containments", "Applets")
            and group[1] in outer
            for group in document.groups()
        ),
    }


def adjust(
    documents: dict[str, KConfigFile],
    meta: dict[str, Any],
    system: System,
    missing_screens: MissingScreens,
) -> list[Note]:
    """Adjust the saved layout documents in place; returns notes for the user."""
    stats = documents.get(STATS)
    if stats is not None:
        mapping = activity_map(meta.get("activities") or {}, system.activities)
        documents[STATS] = _rename_activity_groups(stats, mapping)
    for file in ACTIVITY_POWER:
        if file in documents:
            mapping = activity_map(meta.get("activities") or {}, system.activities)
            documents[file] = _rename_power_groups(documents[file], mapping)
    old, new = meta.get("activities") or {}, system.activities
    mapping = activity_map(old, new)
    if (saved := documents.get(ACTIVITIES)) is not None:
        documents[ACTIVITIES] = saved = _rename_activities(saved, mapping)
        # As they will be, once they are restored.
        names = {key: e.value or "" for (key, _), e in saved.entries(ACTIVITY_NAMES).items()}
        new = {**new, "ids": {**(new.get("ids") or {}), **names}}
    layout = documents.get(LAYOUT)
    if layout is None:
        return []
    notes = _map_activities(layout, old, new, mapping)
    notes += screen_notes(meta.get("screens") or [], system.screens)
    notes += _missing_screens(layout, documents.get(SHELL), meta, system, missing_screens)
    return notes


def activity_map(old: dict[str, Any], new: dict[str, Any]) -> dict[str, str]:
    """Old activity id → current id, matched by id, then name, then "the only one", then the
    current activity of each side. No two get the same one, or their desktops would be put
    together."""
    old_ids: dict[str, str] = old.get("ids") or {}
    new_ids: dict[str, str] = new.get("ids") or {}
    if not new_ids:
        return {}
    mapping: dict[str, str] = {}
    by_name: dict[str, list[str]] = {}
    for new_id, name in new_ids.items():
        by_name.setdefault(name, []).append(new_id)
    taken = {i for i in old_ids if i in new_ids}
    # Of two with the same name, the current one goes first.
    for old_id in sorted(old_ids, key=lambda i: i != old.get("current")):
        found = by_name.get(old_ids[old_id], [])
        if old_id not in new_ids and len(found) == 1 and found[0] not in taken:
            mapping[old_id] = found[0]
            taken.add(found[0])
    unmapped = [i for i in old_ids if i not in new_ids and i not in mapping]
    if len(unmapped) == 1 and len(old_ids) == 1 and len(new_ids) == 1:
        mapping[unmapped[0]] = next(iter(new_ids))
    elif old.get("current") in unmapped and new.get("current") in new_ids.keys() - taken:
        mapping[old["current"]] = new["current"]
    return mapping


def _map_activities(
    layout: KConfigFile, old: dict[str, Any], new: dict[str, Any], mapping: dict[str, str]
) -> list[Note]:
    new_ids = new.get("ids") or {}
    notes = []
    unknown: set[str] = set()
    for group in layout.groups():
        value = layout.get(group, "activityId")
        if not value:
            continue
        if value in mapping:
            layout.set(group, "activityId", mapping[value])
        elif new_ids and value not in new_ids:
            unknown.add(value)
    for old_id, new_id in mapping.items():
        name = (old.get("ids") or {}).get(old_id, old_id)
        if name == new_ids[new_id]:
            continue  # every system has other ids, which say nothing to the user
        text = i18n(
            "activity “{name}”: desktops moved to this system's “{new}”",
            name=name,
            new=new_ids[new_id],
        )
        notes.append(Note(text, "activity"))
    for value in sorted(unknown):
        name = (old.get("ids") or {}).get(value, value)
        text = i18n(
            "activity “{name}” does not exist here, so the Plasma shell removes its desktops",
            name=name,
        )
        notes.append(Note(text, "activity", warning=True))
    if not new_ids:
        text = i18n("no activities known on this system yet. Log in once before restoring")
        notes.append(Note(text, "activity", warning=True))
    return notes


def _rename_activities(document: KConfigFile, mapping: dict[str, str]) -> KConfigFile:
    """``<old activity id>=Name`` → ``<new activity id>=Name``, and so for icon and description."""
    if not mapping:
        return document
    renamed = KConfigFile()
    for group in document.groups():
        for (key, locale), entry in document.entries(group).items():
            if not entry.deleted:
                renamed.set(
                    group, mapping.get(key, key), entry.value or "", locale, expand=entry.expand
                )
    return renamed


def _rename_activity_groups(document: KConfigFile, mapping: dict[str, str]) -> KConfigFile:
    """``[Favorites-<client>-<old activity id>]`` → ``[…-<new activity id>]``."""
    if not mapping:
        return document

    def renamed(group: GroupPath) -> GroupPath:
        name = group[0] if group else ""
        for old, new in mapping.items():
            if name.endswith("-" + old):
                name = name.removesuffix(old) + new
        return (name, *group[1:]) if group else group

    return _with_groups(document, renamed)


def _rename_power_groups(document: KConfigFile, mapping: dict[str, str]) -> KConfigFile:
    """``[Activities][<old activity id>]`` → ``[Activities][<new activity id>]``."""

    def renamed(group: GroupPath) -> GroupPath:
        if len(group) > 1 and group[0] == "Activities":
            return (group[0], mapping.get(group[1], group[1]), *group[2:])
        return group

    return _with_groups(document, renamed) if mapping else document


def _with_groups(document: KConfigFile, rename: Callable[[GroupPath], GroupPath]) -> KConfigFile:
    renamed = KConfigFile()
    for group in document.groups():
        target = rename(group)
        for (key, locale), entry in document.entries(group).items():
            if not entry.deleted:
                renamed.set(target, key, entry.value, locale, expand=entry.expand)
    return renamed


def screen_notes(old: list[dict], new: list[dict] | None) -> list[Note]:
    """Explain how saved screens line up with this machine's, and warn when a monitor
    model now sits at another position: desktops and panels follow the position (the order
    in Display Settings), not the monitor."""
    if not new or not old:
        return []
    notes = []
    for index in range(min(len(old), len(new))):
        before, now = old[index], new[index]
        if before.get("name") != now.get("name") or before.get("model") != now.get("model"):
            notes.append(
                Note(
                    i18n(
                        "screen {number}: {before} -> {now}",
                        number=index,
                        before=_describe(before),
                        now=_describe(now),
                    ),
                    "screen",
                )
            )

    def unique(screens: list[dict]) -> dict[str, int]:
        models = [s.get("model") for s in screens]
        return {m: i for i, m in enumerate(models) if m and models.count(m) == 1}

    old_models, new_models = unique(old), unique(new)
    for model, was in sorted(old_models.items(), key=lambda item: item[1]):
        now_at = new_models.get(model)
        if now_at is None or now_at == was:
            continue
        name = old[was].get("label") or model
        text = (
            i18n(
                "{name} was the primary screen and is screen {now} here. To move its desktop and "
                "panels back to it, change the screen order in Display Settings",
                name=name,
                now=now_at,
            )
            if was == 0
            else i18n(
                "{name} is screen {now} here instead of {before}. To move its desktop and panels "
                "back to it, change the screen order in Display Settings",
                name=name,
                before=was,
                now=now_at,
            )
        )
        notes.append(Note(text, "screen"))
    return notes


def _describe(screen: dict) -> str:
    label = screen.get("label") or screen.get("model")
    return f"{screen.get('name')} ({label})" if label else str(screen.get("name"))


def _missing_screens(
    layout: KConfigFile,
    shell: KConfigFile | None,
    meta: dict[str, Any],
    system: System,
    policy: MissingScreens,
) -> list[Note]:
    if system.screens is None:
        text = i18n("the screens of this system are unknown, so all desktops and panels are kept")
        return [Note(text, "screens unknown")]
    count = len(system.screens)
    old_screens = meta.get("screens") or []
    lost = [c for c in containments(layout) if c.screen is not None and c.screen >= count]
    notes = []
    for containment in lost:
        screen = containment.screen
        where = str(screen)
        if screen is not None and screen < len(old_screens):
            where += f" ({old_screens[screen].get('name')})"
        if containment.kind == "system tray":  # goes with its panel
            if policy == "drop":
                _drop(layout, shell, containment.id)
            continue
        what = (
            i18n("panel #{id} on screen {screen}", id=containment.id, screen=where)
            if containment.kind == "panel"
            else i18n("desktop #{id} on screen {screen}", id=containment.id, screen=where)
        )
        if policy == "drop":
            _drop(layout, shell, containment.id)
            text = i18np(
                "{what}: dropped, this system has {n} screen",
                "{what}: dropped, this system has {n} screens",
                count,
                what=what,
            )
            notes.append(Note(text, "screen"))
        else:
            text = i18n(
                "{what}: kept for when that screen is connected. Use “Manage Desktops and "
                "Panels” to move it",
                what=what,
            )
            notes.append(Note(text, "screen"))
    return notes


def _drop(layout: KConfigFile, shell: KConfigFile | None, containment: str) -> None:
    layout.remove_group(("Containments", containment))
    if shell is not None:
        shell.remove_group(("PlasmaViews", f"Panel {containment}"))


def describe(
    document: KConfigFile,
    screens: list[dict] | None,
    activities: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Desktops and panels with their widgets, for ``keepsake layout show`` and a GUI."""
    names = (activities or {}).get("ids") or {}
    result = []
    for item in containments(document):
        if item.kind == "system tray":  # part of the widget that shows it
            continue
        group = ("Containments", item.id)
        widgets = []
        for child in document.groups():
            if len(child) == 4 and child[:3] == (*group, "Applets"):
                widgets.append({"id": child[3], "plugin": document.get(child, "plugin")})
        order = document.get((*group, "General"), "AppletOrder")
        if order:
            rank = {number: index for index, number in enumerate(order.split(";"))}
            widgets.sort(key=lambda w: rank.get(w["id"], len(rank)))
        screen = item.screen
        known = screens is not None and screen is not None and 0 <= screen < len(screens)
        entry: dict[str, Any] = {
            "id": item.id,
            "kind": item.kind,
            "plugin": item.plugin,
            "screen": screen,
            "screen_name": _describe(screens[screen]) if known and screens else None,
            "screen_present": None if screens is None else known,
            "widgets": widgets,
        }
        if item.kind == "panel":
            entry["edge"] = {"3": "top", "4": "bottom", "5": "left", "6": "right"}.get(
                item.location or "", item.location
            )
        else:
            activity = document.get(group, "activityId")
            entry["activity"] = names.get(activity, activity) if activity else None
            entry["wallpaper"] = document.get(
                (*group, "Wallpaper", "org.kde.image", "General"), "Image"
            )
        result.append(entry)
    result.sort(key=lambda e: (e["screen"] if e["screen"] is not None else 999, e["kind"]))
    return result
