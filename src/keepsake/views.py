"""What the GUI's pages show, as plain data (dicts and lists) for QML.

Kept apart from the Qt bridge (gui/backend.py) so that it can be tested without Qt: QML
reads these by key, and a renamed or missing key shows up there only as "undefined".
"""

import math
import platform
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from keepsake import (
    added_files,
    autostart,
    backup_folder,
    bookmarks,
    commands,
    default_apps,
    defaults,
    designs,
    favorites,
    file_types,
    folder_view,
    fonts,
    home_files,
    input_methods,
    kxmlgui,
    labels,
    launchers,
    layout,
    manifest,
    operations,
    origin,
    own_apps,
    paths,
    places,
    plasma,
    power,
    search,
    shortcuts,
    small_names,
    suggestions,
    this_system,
    undo,
)
from keepsake import known as components
from keepsake import plan as planning
from keepsake.favorite_names import FavoriteNames
from keepsake.i18n import i18n, i18nc, mark
from keepsake.kconfig import KConfigFile
from keepsake.kconfig.escape import printable
from keepsake.named_files import Shown
from keepsake.notification_names import NotificationNames
from keepsake.paths import is_real_folder
from keepsake.shortcut_names import ShortcutNames
from keepsake.small_names import SmallNames


def categories() -> list[dict[str, Any]]:
    """The categories of this Plasma's manifest, for the sidebar before anything is read."""
    return [
        {
            "id": c.id,
            "title": c.name(),
            "description": c.about(),
            "section": c.section,
            "favorites": c.favorites,
        }
        for c in operations.load_manifest().categories
    ]


def title(category: str) -> str:
    titles = {c.id: c.name() for c in operations.load_manifest().categories}
    # Restores made with 1.0.0b1 are still listed with it.
    titles["session"] = i18n("Search, session and sound")
    return titles.get(category, category)


def setting_label(
    found: labels.Labels | None,
    sections: dict[str, str],
    category: str,
    file: str,
    group: str,
    key: str,
) -> labels.Label | None:
    """System Settings' name for a Plasma setting; shortcuts are named by their actions.
    Applications have their own dialogs, so a key means something else there: only the table
    names their settings."""
    if found is None or file == origin.SHORTCUTS:
        return None
    if sections.get(category) != "plasma":
        return found.listed(key, file, group)
    return found.get(key, file, group)


def _note(note: str, default: str | None) -> str:
    """The note of a setting, with the name of the default if it has one."""
    return origin.other_default(default) if default else note


def _heading(file: str, group: str, name: str | None) -> str:
    """Above the settings of a group; ``name``: of the effect or script they belong to."""
    place = f"{paths.short(paths.config_home() / file)}"
    if group:  # a file may have none
        place += f"  [{group}]"
    return f"{name}  ({place})" if name else place


FOLDERS = {
    **dict.fromkeys(commands.FOLDERS, mark("Commands with a global shortcut")),
    "aurorae": mark("Window decorations"),
    "color-schemes": mark("Color schemes"),
    "icons": mark("Icon and cursor themes"),
    **dict.fromkeys(fonts.FOLDERS, mark("Your own fonts")),
    fonts.RULES: mark("How fonts are drawn"),
    **dict.fromkeys(("themes", "~/.themes"), mark("GTK themes")),
    "konsole": mark("Profiles, color schemes and bookmarks"),
    "kwin/effects": mark("Desktop effects"),
    "kwin/scripts": mark("KWin scripts"),
    "kwin/decorations": mark("Window decorations"),
    "kwin/tabbox": mark("Task switchers"),
    "plasma/wallpapers": mark("Wallpaper plugins"),
    "plasma/layout-templates": mark("Templates for panels"),
    "ksysguard/sensorfaces": mark("Display styles for sensors"),
    "org.kde.syntax-highlighting": mark("Color themes and syntax highlighting"),
    "katexmltools": mark("Document types for XML"),
    "plasma/desktoptheme": mark("Plasma styles"),
    "plasma/look-and-feel": mark("Global themes"),
    "plasma/plasmoids": mark("Installed widgets"),
    commands.ACTIONS: mark("Actions for devices"),
    commands.ICONS: mark("Icons on the desktop and in panels"),
    places.FILE: mark("Places in the sidebar"),
    bookmarks.SHARED: mark("Bookmarks of Dolphin and the file dialog"),
    bookmarks.DOLPHIN: mark("Bookmarks of Dolphin"),
    "konqueror/bookmarks.xml": mark("Bookmarks of Konqueror"),
    bookmarks.KATE: mark("Bookmarks of the file browser in Kate"),
    "remoteview": mark("Network folders"),
    "ktexteditor_snippets": mark("Snippets"),
    "~/.config/kate": mark("External tools, language servers, formatting and debuggers"),
    "kate": mark("Sessions and keyboard macros"),
    **dict.fromkeys(("yakuake/skins", "yakuake/kns_skins"), mark("Skins for Yakuake")),
    "konqsidebartng": mark("Sidebar"),
    "krusader": mark("Your own actions and bookmarks"),
    "okteta": mark("Structures and view profiles of Okteta"),
    "tellico/entry-templates": mark("Templates for entries"),
    "tellico/report-templates": mark("Templates for reports"),
    "tellico/collection-templates": mark("Templates for collections"),
    "tellico/data-sources": mark("Data sources"),
    folder_view.FILE: mark("Display style for all folders"),
    commands.MENUS: mark("Your own entries in the context menu"),
    file_types.FOLDER: mark("Your own file types"),
    own_apps.APPS: mark("Your own commands and applications"),
    own_apps.MENUS: mark("Changes to the application menu"),
    own_apps.DIRECTORIES: mark("Folders of the application menu"),
    input_methods.FOLDER: mark("Fcitx 5: input methods and settings"),
    "~/.config/kdeconnect": mark("KDE Connect: settings and commands for each device"),
    "flatpak/overrides": mark("Permissions of Flatpak applications"),
    **dict.fromkeys(autostart.FOLDERS, mark("Autostart")),
    "plasma-systemmonitor": mark("Pages"),
    "wallpapers": mark("Wallpaper images"),
    "sounds": mark("Sounds and sound themes"),
    **dict.fromkeys((search.OLD_ENGINES, search.ENGINES), mark("Your own web search keywords")),
}
"""What is in the folders that the categories copy as a whole."""
KXMLGUI = mark("Customized shortcuts, menus and toolbars")
"""What is in those below ``kxmlgui5``, one or more for each application."""


def home_file(path: str, kind: home_files.Kind) -> dict[str, str]:
    """The same for a file that a setting names; ``path`` begins with ``~/``."""
    return {"about": path, "where": home_files.about(kind)}


def started(path: str, title_: str, about: str) -> dict[str, str]:
    """The same for a file that starts with the session."""
    return {"about": title_, "where": f"{about}\n{path}"}


def own_app_here(path: str) -> dict[str, str]:
    """The same for an application of the user's own, or for the menu."""
    place = paths.place(path, paths.data_home(), Path.home())
    document = None if path == own_apps.MENU else KConfigFile.read_or_empty(place)
    others = [d for d in paths.data_dirs() if d != paths.data_home()]
    replaces = own_apps.stands_in(place.name, others)
    return started(
        paths.short(place), own_apps.title(path, document), own_apps.about(path, replaces)
    )


def started_here(path: str) -> dict[str, str]:
    file = Path(path).expanduser()
    document = KConfigFile.read_or_empty(file) if autostart.is_entry(path) else None
    return started(path, autostart.title(path, document), autostart.about(path, document))


def copied_folder(path: str) -> dict[str, str]:
    """What a copied folder has (``about``; its path if that is not known) and where it is
    on this system (``where``)."""
    about = KXMLGUI if path.startswith("kxmlgui5/") else FOLDERS.get(path)
    return {
        "about": i18n(about) if about else path,
        "where": paths.short(paths.place(path, paths.data_home(), Path.home())),
    }


def name_shortcuts(view: dict[str, Any], data_dirs: list[Path]) -> None:
    """Name the global shortcuts in the plan. The commands of
    the backup go before those here."""
    own = commands.here(paths.data_home()).values()
    saved = [commands.Command(**c) for c in view["commands"]]
    names = ShortcutNames(data_dirs, [*own, *saved], shortcuts.read(paths.config_home()))
    for config in view["config"]:
        if config["file"] == origin.SHORTCUTS:
            for change in _changes(config):
                name, action = names.find(
                    tuple(change["group"]), change["key"], change["to"] or change["from"]
                )
                change["group_name"] = name or change.get("group_name")
                change["label"] = action or change.get("label")


def _special_names(data_dirs: list[Path], launchers: FavoriteNames) -> Callable[..., Shown]:
    """Names that System Settings makes up itself: of the applications and events with
    notifications, of the states and actions of the power management, of the web search
    keywords, and of the clipboard's actions. And those of the launchers' favorites and of
    the designs."""
    notifications = NotificationNames(data_dirs)
    keywords = search.KeywordNames(data_dirs)
    small = SmallNames()
    programs = default_apps.Names(data_dirs, launchers)
    design = designs.Names(designs.Files(data_dirs, paths.data_home(), Path.home()))

    def find(file: str, group: tuple[str, ...], key: str, value: str | None) -> Shown:
        if file == power.NEW:
            return power.shown(file, group, key, value)
        if file == search.ACTIONS:
            return search.shown(group, key, value)
        if file == search.KEYWORDS:
            return keywords.shown(key, value)
        if file == favorites.STATS:
            return launchers.order(group, key, value)
        if file in this_system.FILES:
            return this_system.shown(file, group, key, value)
        if file in small_names.FILES or (file == "kwinrc" and group[:1] == (small_names.TILES,)):
            return small.find(file, group, key, value)
        if file in small_names.PROGRAMS:
            return Shown(group=small_names.PROGRAMS[file])
        if found := programs.find(file, group, key, value):
            return found
        if name := design.find(file, group, key, value):
            return Shown(value=name)
        return notifications.find(file, group, key, value)

    return find


def name_special(
    view: dict[str, Any], data_dirs: list[Path], new_layout: KConfigFile | None = None
) -> None:
    """Add those names to the plan's changes. ``new_layout``: the one it restores, if any."""
    names = FavoriteNames(data_dirs, paths.config_home())
    find_here = find_new = _special_names(data_dirs, names)
    if new_layout is not None:
        launchers = FavoriteNames(data_dirs, paths.config_home(), new_layout)
        find_new = _special_names(data_dirs, launchers)
    for config in view["config"]:
        for change in _changes(config):
            place = (config["file"], tuple(change["group"]), change["key"])
            # What is not in the backup is of a launcher here; its number may be another's there.
            find = find_here if change["to"] is None else find_new
            shown, before = find(*place, change["to"]), find(*place, change["from"])
            change["group_name"] = shown.group or change.get("group_name")
            change["label"] = shown.key or change.get("label")
            change["last"] = shown.last
            if default := find(*place, change.get("default")).value:
                change["note"] = _note(change["note"], default)
            if shown.value and shown.value == before.value:
                continue  # two designs of the same name: what they are called tells them apart
            change["to_text"] = shown.value or change.get("to_text")
            change["from_text"] = before.value or change.get("from_text")
    if view.get("favorites") is not None:
        for link in (*view["favorites"]["add"], *view["favorites"]["remove"]):
            link["name"], link["file"] = names.app(link["resource"])
            link["installed"] = names.installed(link["resource"])


def label_plan(view: dict[str, Any], found: labels.Labels) -> None:
    """Add System Settings' names to the plan's changes and decisions."""
    sections = {c.id: c.section for c in operations.load_manifest().categories}
    for config in view["config"]:
        for change in _changes(config):
            change["group_name"] = found.group(config["file"], "][".join(change["group"]))
            label = setting_label(
                found,
                sections,
                config["category"],
                config["file"],
                "][".join(change["group"]),
                change["key"],
            )
            if label is not None:
                change["label"], change["where"] = label.text, label.where
                change["to_text"], change["from_text"] = (
                    label.value(change["to"]),
                    label.value(change["from"]),
                )
                change["note"] = _note(change["note"], label.value(change["default"]))
    for decision in view["decisions"]:
        # Explained by Keepsake itself, which is clearer.
        if "old_text" in decision and "new_text" in decision:
            continue
        label = setting_label(
            found,
            sections,
            decision["category"],
            decision["file"],
            decision["group"],
            decision["key"],
        )
        if label is not None:
            decision["label"], decision["where"] = label.text, label.where
            decision["old_text"] = label.value(decision["old_default"])
            decision["new_text"] = label.value(decision["new_default"])


def shown(view: Any) -> Any:
    """A view for QML with bytes that are not UTF-8 written as ``\\xNN``: Qt would drop
    them without a word, and a value would look other than it is."""
    if isinstance(view, str):
        return printable(view)
    if isinstance(view, dict):
        return {shown(k): shown(v) for k, v in view.items()}
    if isinstance(view, list | tuple):
        return [shown(v) for v in view]
    return view


def display(file: str, value: str) -> str:
    """The value of a setting as the pages show it, if its page in System Settings has no name
    for it. Shortcuts are stored as "active,default,name"; the active keys are what matters."""
    if file == origin.SHORTCUTS:
        parts = value.split(",", 2)
        if len(parts) == 3:
            return parts[0]
    return origin.on_or_off(value)


def classifier() -> origin.Classifier:
    """Origins of this system's values: its defaults, its kdeglobals, its color schemes."""
    path = paths.config_home() / origin.GLOBALS
    current = KConfigFile.read_or_empty(path)
    return origin.Classifier(
        defaults.to_json(defaults.load(paths.data_dirs())),
        current,
        origin.scheme_finder(paths.data_dirs()),
        components.defaults(components.installed()),
    )


def system_view(job: operations.SaveJob, classifier: origin.Classifier) -> dict[str, Any]:
    """This system at a glance, for the sidebar and the overview."""
    summary = operations.save_summary(job)
    loaded = operations.load_manifest()
    categories = []
    installed = launchers.desktop_ids(paths.data_dirs())
    for category in loaded.categories:
        content = summary["categories"].get(category.id, {"config": {}, "data": {}})
        app_shortcuts = len(
            kxmlgui.in_folders(
                paths.data_home(),
                [d.path for d in job.selection.data if d.category == category.id],
            )
        )
        origins: dict[str, int] = {}
        for c in job.selection.config:
            if c.category != category.id:
                continue
            for group in c.document.groups():
                for (key, locale), entry in c.document.entries(group).items():
                    if not entry.deleted:
                        kind = classifier.classify(c.file, group, key, locale, entry.value).origin
                        origins[kind] = origins.get(kind, 0) + 1
        keys = sum(origins.values())
        quiet = sum(origins.get(kind, 0) for kind in QUIET)
        size = sum(info["size"] for info in content["data"].values())
        size += sum(f.size for f in job.home_files if category.id in f.categories)
        own = len(job.favorites or [])
        categories.append(
            {
                "id": category.id,
                "title": category.name(),
                "description": category.about(),
                "keys": own if category.favorites else keys + app_shortcuts,
                # What its page lists, and what only "Show all settings" adds.
                "listed": own if category.favorites else keys + app_shortcuts - quiet,
                "quiet": 0 if category.favorites else quiet,
                "section": category.section,
                "favorites": category.favorites,
                "installed": not category.apps or any(a in installed for a in category.apps),
                "config_files": list(content["config"]),
                "files": sum(row["files"] > 0 for row in _additional_files(job, category.id)),
                "size": operations.size_text(size),
            }
        )
    screens = plasma.screens() or []
    activities = plasma.activities(paths.config_home())
    return {
        "plasma": job.detected,
        "categories": categories,
        "layout": next(
            (layout.size(c.document) for c in job.selection.config if c.file == layout.LAYOUT),
            None,
        ),
        "favorites": favorites.apps(job.favorites or []),
        "store": [
            {"name": i.name, "kind": i.kind, "version": i.version, "url": i.url, "web": i.web_url}
            for i in job.from_store
        ],
        # By category: the names of designs in use that a backup does not contain.
        "designs_outside": {
            category: list(
                dict.fromkeys(d.name for d in job.designs_outside if d.category == category)
            )
            for category in {d.category for d in job.designs_outside}
        },
        # What can be left out, by its sort (operations.FILE_SORTS).
        "home_files": _optional_files(job),
        "fonts": job.fonts,
        "added": added_rows(job.added),
        # What to add as well. The page leaves out what is added by now.
        "suggested": suggested_rows(loaded),
        "unreadable": [paths.short(p) for p in job.selection.unreadable],
        "screens": screen_rows(screens),
        "passwords": list(dict.fromkeys(c for c, _file in operations.passwords(job))),
        "activities": list((activities.get("ids") or {}).values()),
    }


def added_rows(added: list[added_files.Found]) -> list[dict[str, Any]]:
    """What the user has added on this system, or wants to."""
    return [
        {
            "path": file.shown,
            "folder": file.folder,
            "files": file.files,
            "bytes": file.size,
            "size": operations.size_text(file.size),
            "warning": added_files.warning(file.sort),
            "large": file.large,
            "asks": file.asks,
            "problem": file.problem,
            "note": added_files.not_installed(suggestions.missing_program(file.path)),
            "covered": len(file.covered),
            "unreadable": len(file.unreadable),
        }
        for file in added
    ]


def suggested_rows(loaded: manifest.Manifest) -> list[dict[str, Any]]:
    found = operations.suggested(loaded)
    rows = added_rows([file for _, file in found])
    return [row | {"reason": s.reason} for row, (s, _) in zip(rows, found, strict=True)]


def _optional_files(job: operations.SaveJob) -> list[dict[str, Any]]:
    found = []
    for name, sort in operations.FILE_SORTS.items():
        found += [
            {
                "sort": name,
                "categories": [d.category],
                "path": copied_folder(d.path)["where"],
                "bytes": d.size,
            }
            for d in job.selection.data
            if d.path in sort.folders and d.files
        ]
        found += [
            {"sort": name, "categories": list(f.categories), "path": f.shown, "bytes": f.size}
            for f in job.home_files
            if f.kind in sort.kinds
        ]
    return found


TURNED = {
    2: mark("rotated 90° to the left"),
    4: mark("upside down"),
    8: mark("rotated 90° to the right"),
    16: mark("mirrored"),
    32: mark("rotated 90° and mirrored"),
    64: mark("upside down and mirrored"),
    128: mark("rotated 270° and mirrored"),
}
"""How KScreen counts the rotation of a screen; 1 is none."""


def screen_rows(screens: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Each screen with its name and how it is set up, the primary one first.
    Backups of earlier versions have less of that, and one from elsewhere may have anything."""

    def number(value: Any) -> str:
        is_number = isinstance(value, int | float) and math.isfinite(value)
        return f"{round(value, 2):g}" if is_number else ""

    rows = []
    for index, screen in enumerate(screens):
        width, height, scale, rate, x, y = (
            number(screen.get(key)) for key in ("width", "height", "scale", "rate", "x", "y")
        )
        about = []
        if index == 0 and len(screens) > 1:
            about.append(i18n("primary screen"))
        if width and height:
            about.append(f"{width} × {height}")  # noqa: RUF001
        if rate:
            about.append(f"{round(float(rate))} Hz")
        if scale:
            about.append(i18n("scale {percent} %", percent=round(float(scale) * 100)))
        if x and y and len(screens) > 1:
            about.append(i18n("position {x}, {y}", x=x, y=y))
        if (turned := screen.get("rotation")) in TURNED:
            about.append(i18n(TURNED[turned]))
        if screen.get("hdr") is True:
            about.append("HDR")
        name, label = str(screen.get("name") or ""), str(screen.get("label") or "")
        rows.append(
            {
                "name": f"{label} ({name})" if label and name else label or name,
                "about": ", ".join(about),
            }
        )
    return rows


def plan_view(
    report: dict[str, Any],
    plan: planning.Plan,
    path: Path,
    names: labels.Labels | None,
    base: Path | None = None,
) -> dict[str, Any]:
    """The plan for the page: its JSON report (``plan_report``, or ``comparison_report``
    with the ``base`` backup's file) with System Settings' names, the backup's file, whether
    there is anything to restore, and ``by_category`` (see ``_by_category``)."""
    if base is not None:
        compared = report["base"]
        compared["file"] = base.name
        compared["when"] = operations.local_time(compared["created"])
        compared["plasma"] = compared["plasma"] or "unknown"
        compared["titles"] = [title(c) for c in compared["only_in"]]
    report["archive"]["when"] = operations.local_time(report["archive"]["created"])
    report["archive"]["screens"] = screen_rows(report["archive"].get("screens") or [])
    report["file"] = path.name
    report["path"] = str(path)
    report["empty"] = plan.is_empty()
    new_layout = next(
        (c.replacement for c in plan.config if c.file == layout.LAYOUT and c.replacement), None
    )
    report["layout"] = layout.size(new_layout) if new_layout else None
    for data in report["data"]:
        kind = data.get("kind")
        if data["title"]:
            data.update(started(copied_folder(data["path"])["where"], data["title"], data["about"]))
        else:
            data.update(home_file(data["path"], kind) if kind else copied_folder(data["path"]))
    for added in report["added"]:
        added["shown"] = "~/" + added["path"]
        added["warning"] = added_files.warning(added["sort"])
        added["note"] = added_files.not_installed(added["missing_program"])
    # What of the added files is not restored in any case. Others have a note of their own.
    report["added_skipped"] = [
        s for s in report["skipped"] if s["path"].startswith("~/") and not s["category"]
    ]
    if names is not None:
        label_plan(report, names)
    name_shortcuts(report, paths.data_dirs())
    name_special(report, paths.data_dirs(), new_layout)
    report["by_category"] = _by_category(report)
    return report


QUIET = ("default", "derived")
"""Origins of values the user did not set; their rows show only with "Show all settings"."""


def _row(
    section: str,
    key: str,
    value: str | None,
    origin_: str,
    note: str = "",
    *,
    raw: str = "",
    where: str = "",
    old: str | None = None,
    diff: bool = False,
    path: Path | None = None,
    folder: bool = False,
    colors: tuple[str, str] = ("", ""),
    search: tuple[str | None, ...] = (),
) -> dict[str, Any]:
    """One row of a category page. ``search`` is the text the search box finds it by, ``path``
    the file to open from the heading, which has it in its short form (``place``), or whose
    ``folder`` to open instead. ``colors``: those that ``value`` and ``old`` stand for."""
    return {
        "section": section,
        "key": key,
        "raw": raw or key,
        "where": where,
        "value": value,
        "old": old,
        "color": colors[0],
        "old_color": colors[1],
        "diff": diff,
        "origin": origin_,
        "note": note,
        "url": (path.parent if folder else path).as_uri() if path else "",
        "folder": folder,
        "place": paths.short(path) if path else "",
        "quiet": origin_ in QUIET,
        "search": " ".join(t for t in search if t).lower(),
    }


def _favorite_row(
    name: str, file: str, resource: str, installed: bool, value: str | None = None
) -> dict[str, Any]:
    """``value``: what a restore does with it; a favorite itself has none."""
    section = i18n("Favorites") if installed else i18n("Favorites whose application is missing")
    row = _row(section, name, value, "changed", raw=resource, search=(name, resource))
    return {**row, "file": file}


def _favorites_first(favorites_: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those that launchers show before those whose application is missing."""
    return sorted(favorites_, key=lambda row: row["section"] != i18n("Favorites"))


def _brief(file: str, value: str | None) -> str | None:
    return display(file, value) if value else value


def _color(file: str, group: tuple[str, ...], key: str, value: str | None) -> str:
    """The color a value stands for as QML reads it (``#aarrggbb``), "" for anything else.
    Three numbers alone could be anything, so the setting has to be known for a color: by
    its name, which says so in every program, or as one of a color scheme."""
    if not value or not (re.search("colou?r", key, re.I) or origin.is_color(file, group, key)):
        return ""
    value = value.strip()
    if re.fullmatch(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})", value):
        return f"#{value[1:].lower().rjust(8, 'f')}"
    if not re.fullmatch(r"[0-9]{1,3}(\s*,\s*[0-9]{1,3}){2,3}", value):
        return ""
    red, green, blue, *rest = map(int, value.split(","))
    alpha = rest[0] if rest else 255
    if max(red, green, blue, alpha) > 255:
        return ""
    return f"#{alpha:02x}{red:02x}{green:02x}{blue:02x}"


def _marked_last(rows: list[tuple[bool, dict[str, Any]]]) -> list[dict[str, Any]]:
    """The rows without their mark, those marked at the end. kdeglobals begins with over a
    hundred colors, which would hide the settings that mean something."""
    return [row for _marked, row in sorted(rows, key=lambda marked: marked[0])]


def _changes(config: dict[str, Any]) -> list[dict[str, Any]]:
    """The changes of a file in the plan, also those that only fit another system."""
    return [*config["changes"], *config.get("system_specific", ())]


def _by_category(view: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """What a restore changes, per category: the rows of its page, how many settings
    (``changes``) and files (``files``) change, and how many rows are ``quiet``. The rows
    with ``system_specific`` count only if the user wants those settings, so the page counts
    them; here is only how many there are. The same goes for ``folders``: the rows of settings
    that name a folder to be made first."""
    found: dict[str, dict[str, Any]] = {}

    def entry(category: str) -> dict[str, Any]:
        return found.setdefault(
            category,
            {
                "rows": [],
                "changes": 0,
                "files": 0,
                "quiet": 0,
                "system_specific": 0,
                "system_specific_files": 0,
                "folders": [],
            },
        )

    marked: dict[str, list[tuple[bool, dict[str, Any]]]] = {}
    for config in view["config"]:
        rows = marked.setdefault(config["category"], [])
        specific = {id(k) for k in config.get("system_specific", ())}
        changes = _changes(config)
        order = {g: n for n, g in enumerate(dict.fromkeys(tuple(k["group"]) for k in changes))}
        for k in sorted(changes, key=lambda k: order[tuple(k["group"])]):
            group = "][".join(k["group"])
            place = (config["file"], tuple(k["group"]), k["key"])
            key = k["key"] + (f"[{k['locale']}]" if k["locale"] else "")
            row = _row(
                _heading(config["file"], group, k.get("group_name")),
                k.get("label") or key,
                k.get("to_text") or _brief(config["file"], k["to"]),
                k["origin"],
                k["note"] or "",
                raw=key,
                where=k.get("where") or "",
                old=k.get("from_text") or _brief(config["file"], k["from"]),
                diff=True,
                colors=(_color(*place, k["to"]), _color(*place, k["from"])),
                search=(
                    key,
                    k.get("label"),
                    k["to"],
                    k["from"],
                    k.get("to_text"),
                    k.get("from_text"),
                    group,
                    k.get("group_name"),
                ),
            )
            if id(k) in specific:  # the user decides on them, so none is hidden
                row["system_specific"], row["quiet"] = True, False
            if k.get("folder"):  # the same
                row["folder_to_make"], row["quiet"] = k["folder"], False
            rows.append((origin.is_color(*place) or k.get("last", False), row))
    for category, rows in marked.items():
        entry(category)["rows"] += _marked_last(rows)
    if view["favorites"] is not None:
        favorites_ids = [c.id for c in operations.load_manifest().categories if c.favorites]
        for category in favorites_ids:
            rows = []
            for change, links in (
                (i18nc("a favorite is", "added"), "add"),
                (i18nc("a favorite is", "removed"), "remove"),
            ):
                found_here = [
                    _favorite_row(
                        link["name"], link["file"], link["resource"], link["installed"], change
                    )
                    for link in view["favorites"][links]
                ]
                rows += sorted(found_here, key=lambda row: row["key"].casefold())
            # Before the order of each launcher, which means less.
            entry(category)["rows"][:0] = _favorites_first(rows)
    for data in view["data"]:
        entry(data["category"])["files"] += (
            data["new"] + data["changed"] + (data.get("removed") or 0)
        )
        entry(data["category"])["system_specific_files"] += data["system_specific"]
    for item in found.values():
        fitting = [r for r in item["rows"] if not r.get("system_specific")]
        specific_rows = len(item["rows"]) - len(fitting)
        item["folders"] = [r for r in fitting if r.get("folder_to_make")]
        fitting = [r for r in fitting if not r.get("folder_to_make")]
        item["changes"] = len(fitting)
        item["quiet"] = sum(r["quiet"] for r in fitting)
        item["system_specific"] = specific_rows + item["system_specific_files"]
    return found


def _copied(path: str) -> dict[str, str]:
    if autostart.is_one(path):
        return started_here(path)
    return own_app_here(path) if own_apps.is_one(path) else copied_folder(path)


def _additional_files(job: operations.SaveJob, category: str) -> list[dict[str, Any]]:
    """What a backup copies as a whole: a row for each folder or single file, and for each
    file that is left out (with no ``files``). ``url``: to open it, if there is something."""
    copied: dict[str, tuple[int, int]] = {}
    own = operations.load_manifest().category(category).own_apps
    together = (*(() if own else commands.FOLDERS), file_types.FOLDER)
    for d in job.selection.data:
        if d.category == category:
            folder = d.path.rpartition("/")[0]  # some files are selected one by one
            place = folder if folder in together else d.path
            files, size = copied.get(place, (0, 0))
            copied[place] = (files + d.files, size + d.size)
    data = [
        {
            **_copied(place),
            "files": files,
            "size": operations.size_text(size),
            "url": paths.place(place, paths.data_home(), Path.home()).as_uri() if files else "",
        }
        for place, (files, size) in copied.items()
    ]
    data += [
        {
            **home_file(f.shown, f.kind),
            "files": 1,
            "size": operations.size_text(f.size),
            "url": Path(f.shown).expanduser().as_uri(),
        }
        for f in job.home_files
        if category in f.categories
    ]
    data += [
        {
            "about": f.shown,
            "where": i18n("Not saved: {reason}", reason=f.reason),
            "files": 0,
            "url": "",
        }
        for f in job.home_files_left_out
        if f.category == category
    ]
    return data


def system_entries(
    job: operations.SaveJob,
    classifier: origin.Classifier | None,
    names: labels.Labels | None,
    category: str,
) -> dict[str, Any]:
    """The settings of a category on this system: its rows (as ``_row``) and folders."""
    loaded = operations.load_manifest()
    sections = {c.id: c.section for c in loaded.categories}
    marked: list[tuple[bool, dict[str, Any]]] = []
    shortcut_names = ShortcutNames(
        paths.data_dirs(),
        commands.here(paths.data_home()).values(),
        shortcuts.read(paths.config_home()),
    )
    app_names = FavoriteNames(paths.data_dirs(), paths.config_home())
    special_names = _special_names(paths.data_dirs(), app_names)
    for item in job.selection.config:
        if item.category != category:
            continue
        path = paths.config_home() / item.file
        # KDE takes one with this group for a broken desktop file, and does not open it.
        folder = ("Desktop Entry",) in item.document.groups()
        for group in item.document.groups():
            group_name = names.group(item.file, "][".join(group)) if names else None
            for (key, locale), entry in item.document.entries(group).items():
                if entry.deleted:
                    continue
                verdict = (
                    classifier.classify(item.file, group, key, locale, entry.value)
                    if classifier
                    else origin.Verdict("unknown")
                )
                group_text = "][".join(group) or "(top)"
                name = key + (f"[{locale}]" if locale else "")
                value = display(item.file, entry.value)
                found = setting_label(
                    names, sections, item.category, item.file, "][".join(group), key
                )
                label = found.text if found is not None else None
                if item.file == origin.SHORTCUTS:
                    group_name, label = shortcut_names.find(group, key, entry.value)
                value_text = found.value(entry.value) if found is not None else None
                shown_as = special_names(item.file, group, key, entry.value)
                group_name = shown_as.group or group_name
                label, value_text = shown_as.key or label, shown_as.value or value_text
                default_text = special_names(item.file, group, key, verdict.default).value or (
                    found.value(verdict.default) if found else None
                )
                row = _row(
                    _heading(item.file, group_text, group_name),
                    label or name,
                    value_text or value,
                    verdict.origin,
                    _note(verdict.note, default_text),
                    raw=name,
                    where=found.where if found is not None else "",
                    path=path,
                    folder=folder,
                    colors=(_color(item.file, group, key, entry.value), ""),
                    search=(name, label, value, entry.value, value_text, group_text, group_name),
                )
                marked.append((origin.is_color(item.file, group, key) or shown_as.last, row))
    rows = _marked_last(marked)
    folders = [d.path for d in job.selection.data if d.category == category]
    for shortcut in kxmlgui.in_folders(paths.data_home(), folders):
        keys = shortcut.shortcut.replace(";", " /").strip(" /") or i18nc("no shortcut", "none")
        path = paths.data_home() / "kxmlgui5" / shortcut.file
        rows.append(
            _row(
                f"{paths.short(path)}  [Shortcuts]",
                shortcut.action,
                keys,
                "changed",
                i18n("shortcut in the application"),
                path=path,
                search=(shortcut.action, keys, "Shortcuts"),
            )
        )
    if any(c.favorites and c.id == category for c in loaded.categories):
        found_here = [
            _favorite_row(*app_names.app(app), app, app_names.installed(app))
            for app in favorites.apps(job.favorites or [])
        ]
        # Before the order of each launcher, which means less.
        rows[:0] = _favorites_first(sorted(found_here, key=lambda row: row["key"].casefold()))
    return shown({"rows": rows, "data": _additional_files(job, category)})


def undo_view(folder: Path) -> dict[str, Any]:
    """What undoing the restore (or layout change, or undo) backed up in ``folder`` would
    change, for the GUI."""
    plan = undo.plan_undo(folder, Path.home())
    return {**_undo_counts(plan), "files": _undo_files(plan)}


def _undo_files(plan: undo.UndoPlan) -> list[dict[str, Any]]:
    """The files behind the numbers, as rows of one list: headings and paths. A new folder
    with nothing else in it is one row, also for an icon theme with thousands of files."""
    rows = []
    for heading, found in (
        (i18n("To restore"), [target for _, target in plan.put_back]),
        (i18n("To remove"), plan.remove),
        (i18n("To keep (added since)"), plan.left),
        (
            i18n("Cannot be restored (folder is missing)"),
            plan.outside,
        ),
    ):
        if found:
            rows.append({"text": heading, "heading": True})
            rows += [
                {
                    "text": paths.short(path) + ("/" if is_real_folder(path) else ""),
                    "heading": False,
                }
                for path in found
            ]
    return rows


def _undo_counts(plan: undo.UndoPlan) -> dict[str, Any]:
    """An undo counted: the GUI shows numbers, the backup folder shows the files."""
    report = operations.undo_report(plan)
    about, brings_back = undo.about(plan.folder)
    changes = report["favorites"] or {"added": [], "removed": []}
    return {
        "folder": report["folder"],
        "kind": report["kind"],
        "when": operations.change_time(plan.folder),
        "brings_back": brings_back,
        "title": operations.change_title(about),
        "question": _undo_question(about, brings_back),
        "put_back": len(report["put_back"]),
        "remove": len(report["remove"]),
        "left": len(report["left"]),
        "favorites": len(changes["added"]) + len(changes["removed"]),
        "later": [operations.change_title(Path(p)) for p in report["later"]],
        "outside": report["outside"],
        "warnings": report["warnings"],
        "empty": report["empty"],
    }


def _undo_question(folder: Path, brings_back: bool) -> str:
    """Each a text of its own, as the words around the kind of change depend on it in many
    languages."""
    when = operations.change_time(folder)
    match operations.change_kind(folder), brings_back:
        case "undo", False:
            return i18n("Undo the undo of {when}?", when=when)
        case "undo", True:
            return i18n("Bring back the undo of {when}?", when=when)
        case "layout", False:
            return i18n("Undo the layout change of {when}?", when=when)
        case "layout", True:
            return i18n("Bring back the layout change of {when}?", when=when)
        case _, False:
            return i18n("Undo the restore of {when}?", when=when)
        case _:
            return i18n("Bring back the restore of {when}?", when=when)


def last_restore() -> dict[str, Any] | None:
    """The latest restore, layout change or undo here, for the overview: what undoing it
    would change. None when there's nothing to undo."""
    plan = undo.plan_latest_undo(paths.state_home(), Path.home())
    if plan is None:
        return None
    return {**_undo_counts(plan), "others": max(0, len(restores()) - 1)}


def restores() -> list[dict[str, Any]]:
    """The automatic backups to go back to, the latest first: one for each restore and layout
    change made here, but for those that stopped before they changed anything. For one that
    was undone it is the backup from before the undo, as the state before the change is what
    the user has now."""
    found = []
    changes = undo.changes_made(paths.state_home())
    changes.sort(key=lambda change: backup_folder.order(_before(change)), reverse=True)
    for change in changes:
        changed = len(backup_folder.copied(change.start))
        added = len(undo.created_paths(change.start))
        if changed or added or (change.start / "favorites.json").is_file():
            found.append(
                {
                    "folder": str(change.folder),
                    "title": _before_title(_before(change)),
                    "changed": changed,
                    "added": added,
                    "stopped": (change.start / "stopped.json").is_file(),
                    "undone": change.undone,
                    **_source(change.start),
                }
            )
    return found


def _before(change: undo.Change) -> Path:
    """The backup folder of what a row of ``restores()`` is from before: the change, or the
    undo that took it back."""
    return change.folder if change.undone else change.start


def _before_title(folder: Path) -> str:
    when = operations.change_time(folder)
    match operations.change_kind(folder):
        case "undo":
            return i18n("Before the undo of {when}", when=when)
        case "layout":
            return i18n("Before the layout change of {when}", when=when)
        case _:
            return i18n("Before the restore of {when}", when=when)


def _source(folder: Path) -> dict[str, Any]:
    """Which backup a restore was from and what of it was restored, in the sidebar's order."""
    source = backup_folder.source(folder)
    if source is None:
        return {"file": "", "saved": "", "areas": []}
    order = [c.id for c in operations.load_manifest().categories]
    known = [c for c in order if c in source.categories]
    areas = [title(c) for c in known + [c for c in source.categories if c not in order]]
    return {
        "file": source.file,
        "saved": operations.local_time(source.created),
        "areas": areas
        + ([i18n("KDE Store")] if source.store else [])
        + ([i18n("Added files")] if source.added else []),
    }


def libraries(information: list[str], qt: str, pyside: str) -> list[dict[str, str]]:
    """What Keepsake is made with, and where to find it. ``information`` is what Kirigami
    knows, such as "KDE Frameworks 6.33.0" among other things: Python has no other way to
    ask for that version."""
    known = (re.search(r"KDE Frameworks.*?(\d+(?:\.\d+)+)", text) for text in information)
    frameworks = next((found[1] for found in known if found), "")
    return [
        {"name": f"{name} {version}".strip(), "url": url}
        for name, version, url in (
            ("KDE Frameworks", frameworks, "https://develop.kde.org/products/frameworks/"),
            ("Kirigami Addons", "", "https://invent.kde.org/libraries/kirigami-addons"),
            ("Qt", qt, "https://www.qt.io/"),
            ("PySide", pyside, "https://doc.qt.io/qtforpython-6/"),
            ("Python", platform.python_version(), "https://www.python.org/"),
        )
    ]


def last_save() -> dict[str, Any] | None:
    """The last backup saved here, for the overview."""
    record = operations.last_save()
    if record is None:
        return None
    return {
        "path": record["path"],
        "name": Path(record["path"]).name,
        "folder": str(Path(record["path"]).parent),
        "when": operations.local_time(record["created"]),
        "size": operations.size_text(record["size"]),
    }
