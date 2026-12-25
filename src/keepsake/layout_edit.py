"""Taking single panels and widgets from a saved layout into the current one.

Plasma numbers containments and applets with one counter for the whole layout, and an
applet may hold applets itself (the system tray does). Copying therefore renumbers the
whole subtree, and rewrites the places that refer to applet numbers: ``AppletOrder`` of a
panel and the ``Applet-<id>`` entries of a desktop's ``ItemGeometries*`` keys.

Placement on a desktop needs no care here: Plasma's ``AppletsLayout`` moves every widget
to the nearest free spot when it lays them out, so a copied widget never covers another.
"""

import re
from dataclasses import dataclass

from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.layout import Containment, containments, number

EDGES = {"top": "3", "bottom": "4", "left": "5", "right": "6"}
EDGE_NAMES = {value: name for name, value in EDGES.items()}


def edge_name(edge: str) -> str:
    """An edge of ``EDGES`` in the user's language; the options keep the English names."""
    names = {
        "top": i18nc("an edge of the screen", "top"),
        "bottom": i18nc("an edge of the screen", "bottom"),
        "left": i18nc("an edge of the screen", "left"),
        "right": i18nc("an edge of the screen", "right"),
    }
    return names.get(edge, edge)


class LayoutEditError(ValueError):
    """The requested change is not possible; the message says why."""


@dataclass
class Edit:
    layout: KConfigFile
    shell: KConfigFile
    summary: str


def restore_panel(
    saved_layout: KConfigFile,
    saved_shell: KConfigFile,
    layout: KConfigFile,
    shell: KConfigFile,
    panel: str,
    screen: int,
    edge: str | None,
    screen_count: int | None,
) -> Edit:
    source = _containment(saved_layout, panel)
    if source.kind != "panel":
        raise LayoutEditError(
            i18n("#{id} is not a panel. Use --widget for the widgets on it", id=panel)
        )
    if screen_count is not None and screen >= screen_count:
        raise LayoutEditError(
            i18n(
                "this system has no screen {screen} (it has {count})",
                screen=screen,
                count=screen_count,
            )
        )
    location = EDGES[edge] if edge else source.location
    for other in containments(layout):
        if other.kind == "panel" and other.screen == screen and other.location == location:
            where = edge_name(EDGE_NAMES.get(location or "", location or ""))
            raise LayoutEditError(
                i18nc(
                    "an edge such as top",
                    "screen {screen} already has a panel at this edge: {edge} (#{id}). Choose "
                    "another --edge",
                    screen=screen,
                    edge=where,
                    id=other.id,
                )
            )

    numbers = _Numbers(layout)
    new = numbers.next()
    _copy(saved_layout, ("Containments", panel), layout, ("Containments", new), numbers)
    trays = _bring_trays(saved_layout, layout, ("Containments", new), numbers)
    for group in layout.groups():
        if group[:1] != ("Containments",) or group[1:2] not in {(i,) for i in (new, *trays)}:
            continue
        if layout.get(group, "lastScreen") is not None:
            layout.set(group, "lastScreen", str(screen))
        if layout.get(group, "location") == source.location:
            layout.set(group, "location", location or "4")

    _copy(saved_shell, ("PlasmaViews", f"Panel {panel}"), shell, ("PlasmaViews", f"Panel {new}"))
    summary = i18nc(
        "an edge such as top",
        "panel #{id} as #{new} on screen {screen}, edge: {edge}",
        id=panel,
        new=new,
        screen=screen,
        edge=edge_name(EDGE_NAMES.get(location or "", location or "")),
    )
    return Edit(layout, shell, summary)


def restore_widget(
    saved_layout: KConfigFile,
    layout: KConfigFile,
    shell: KConfigFile,
    widget: str,
    *,
    to_panel: str | None = None,
    to_desktop: int | None = None,
    activity: str | None = None,
) -> Edit:
    holder, path = _find_widget(saved_layout, widget)
    if to_panel is not None:
        target = _containment(layout, to_panel)
        if target.kind != "panel":
            raise LayoutEditError(i18n("#{id} is not a panel", id=to_panel))
    elif to_desktop is not None:
        target = _desktop(layout, to_desktop, activity)
    else:
        raise LayoutEditError(i18n("say where the widget goes: --to-panel or --to-desktop"))

    numbers = _Numbers(layout)
    new = numbers.next()
    copied = ("Containments", target.id, "Applets", new)
    _copy(saved_layout, path, layout, copied, numbers)
    for tray in _bring_trays(saved_layout, layout, copied, numbers):
        for key, value in (("lastScreen", target.screen), ("location", target.location)):
            if value is not None:
                layout.set(("Containments", tray), key, str(value))
    plugin = saved_layout.get(path, "plugin") or "widget"

    if target.kind == "panel":
        general = ("Containments", target.id, "General")
        order = layout.get(general, "AppletOrder")
        if order is not None:
            layout.set(general, "AppletOrder", ";".join([*filter(None, order.split(";")), new]))
        summary = i18n(
            "{widget} #{id} as #{new} to the end of panel #{panel}",
            widget=plugin,
            id=widget,
            new=new,
            panel=target.id,
        )
    else:
        _copy_geometry(saved_layout, holder, widget, layout, target.id, new)
        summary = i18n(
            "{widget} #{id} as #{new} to the desktop of screen {screen}",
            widget=plugin,
            id=widget,
            new=new,
            screen=to_desktop,
        )
    return Edit(layout, shell, summary)


# -- helpers ------------------------------------------------------------------------------


class _Numbers:
    """Plasma's id counter: one sequence for containments and applets alike."""

    def __init__(self, layout: KConfigFile) -> None:
        used = [0]
        for group in layout.groups():
            for index, part in enumerate(group):
                if index and group[index - 1] in ("Containments", "Applets"):
                    used.append(number(part) or 0)
        self._last = max(used)

    def next(self) -> str:
        self._last += 1
        return str(self._last)


def _containment(layout: KConfigFile, containment: str) -> Containment:
    for item in containments(layout):
        if item.id == containment:
            return item
    raise LayoutEditError(i18n("there is no desktop or panel #{id}", id=containment))


def _desktop(layout: KConfigFile, screen: int, activity: str | None) -> Containment:
    desktops = [c for c in containments(layout) if c.kind == "desktop" and c.screen == screen]
    if activity:
        mine = [c for c in desktops if layout.get(("Containments", c.id), "activityId") == activity]
        desktops = mine or desktops
    if not desktops:
        raise LayoutEditError(
            i18n("there is no desktop on screen {screen}. Log in once first", screen=screen)
        )
    return desktops[0]


def _find_widget(layout: KConfigFile, widget: str) -> tuple[str, GroupPath]:
    for group in layout.groups():
        if len(group) == 4 and group[0] == "Containments" and group[2:] == ("Applets", widget):
            return group[1], group
    for group in layout.groups():
        if group[-2:] == ("Applets", widget):
            raise LayoutEditError(
                i18n(
                    "widget #{id} sits inside another widget (such as the system tray). Restore "
                    "the panel instead",
                    id=widget,
                )
            )
    raise LayoutEditError(i18n("there is no widget #{id}", id=widget))


def _copy(
    source: KConfigFile,
    prefix: GroupPath,
    target: KConfigFile,
    new_prefix: GroupPath,
    numbers: _Numbers | None = None,
) -> None:
    """Copy a group and its subgroups, giving nested applets new numbers."""
    renamed: dict[str, str] = {}
    groups = [g for g in source.groups() if g[: len(prefix)] == prefix]
    if not groups:
        return

    def rename(group: GroupPath) -> GroupPath:
        rest = list(group[len(prefix) :])
        for index in range(1, len(rest)):
            if rest[index - 1] == "Applets" and number(rest[index]) is not None and numbers:
                if rest[index] not in renamed:
                    renamed[rest[index]] = numbers.next()
                rest[index] = renamed[rest[index]]
        return (*new_prefix, *rest)

    plan = [(group, rename(group)) for group in groups]
    for group, new_group in plan:
        for (key, locale), entry in source.entries(group).items():
            if entry.deleted or entry.value is None:
                continue
            value = entry.value
            if key == "AppletOrder" and renamed:
                value = ";".join(renamed.get(part, part) for part in value.split(";"))
            target.set(new_group, key, value, locale, expand=entry.expand)


def _bring_trays(
    source: KConfigFile, target: KConfigFile, prefix: GroupPath, numbers: _Numbers
) -> list[str]:
    """Plasma 5 keeps the inside of a system tray in a containment of its own, which the
    widget names by number. Copy those of the widgets just copied to ``prefix`` as well, and
    name them by their new number; returns these. With the old one, Plasma 6 would take over
    whatever has that number here, a panel say, and delete it."""
    brought = []
    for group in target.groups():
        if group[: len(prefix)] != prefix or group[-1] != "Configuration":
            continue
        old = target.get(group, TRAY)
        if old is None:
            continue
        if any(c.id == old and c.kind == "system tray" for c in containments(source)):
            new = numbers.next()
            _copy(source, ("Containments", old), target, ("Containments", new), numbers)
            target.set(group, TRAY, new)
            brought.append(new)
        else:  # nothing to bring: Plasma makes a new one
            target.remove(group, TRAY)
    return brought


TRAY = "SystrayContainmentId"

_GEOMETRY = re.compile(r"Applet-(\d+):([^;]*);")


def _copy_geometry(
    source: KConfigFile, holder: str, widget: str, target: KConfigFile, desktop: str, new: str
) -> None:
    """Carry the widget's saved positions over, per resolution; Plasma moves it to the
    nearest free spot if that place is taken."""
    from_group, to_group = ("Containments", holder), ("Containments", desktop)
    for (key, locale), entry in source.entries(from_group).items():
        if not key.startswith("ItemGeometries") or locale or not entry.value:
            continue
        for match in _GEOMETRY.finditer(entry.value):
            if match.group(1) != widget:
                continue
            current = target.get(to_group, key) or ""
            target.set(to_group, key, f"{current}Applet-{new}:{match.group(2)};")
