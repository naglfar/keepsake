"""What the GUI's pages show, as plain data (dicts and lists) for QML.

Kept apart from the Qt bridge (gui/backend.py) so that it can be tested without Qt: QML
reads these by key, and a renamed or missing key shows up there only as "undefined".
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from keepsake import (
    archive,
    defaults,
    favourites,
    kxmlgui,
    labels,
    launchers,
    operations,
    origin,
    paths,
    plasma,
)
from keepsake import compare as comparing
from keepsake import known as components
from keepsake import plan as planning
from keepsake.kconfig import KConfigFile
from keepsake.kconfig.escape import printable


def categories() -> list[dict[str, Any]]:
    """The categories of this Plasma's manifest, for the sidebar before anything is read."""
    return [
        {"id": c.id, "title": c.title, "description": c.description, "section": c.section}
        for c in operations.load_manifest().categories
    ]


def base(path: Path, source: archive.Archive, found: comparing.Comparison) -> dict[str, Any]:
    """The backup compared with, for a plan view's ``base``."""
    return {
        "file": path.name,
        "created": source.meta.get("created") or "",
        "plasma": source.meta.get("plasma") or "unknown",
        "onlyIn": [title(c) for c in found.only_in_base],
        "store": [i.name for i in found.store_only_in_base],
    }


def title(category: str) -> str:
    titles = {c.id: c.title for c in operations.load_manifest().categories}
    return titles.get(category, category)


def setting_label(
    found: labels.Labels | None, sections: dict[str, str], category: str, file: str, key: str
) -> labels.Label | None:
    """System Settings' name for a Plasma setting; applications have their own dialogs,
    and shortcuts are named by their actions."""
    if found is None or sections.get(category) != "plasma" or file == origin.SHORTCUTS:
        return None
    return found.get(key)


def label_plan(view: dict[str, Any], found: labels.Labels) -> None:
    """Add System Settings' names to the plan's changes and decisions."""
    sections = {c.id: c.section for c in operations.load_manifest().categories}
    for config in view["config"]:
        for change in config["changes"]:
            label = setting_label(
                found, sections, config["category"], config["file"], change["key"]
            )
            if label is not None:
                change["label"], change["where"] = label.text, label.where
                change["toText"], change["fromText"] = (
                    label.value(change["to"]),
                    label.value(change["from"]),
                )
    for decision in view["decisions"]:
        label = setting_label(
            found, sections, decision["category"], decision["file"], decision["key"]
        )
        if label is not None:
            decision["label"], decision["where"] = label.text, label.where
            decision["oldText"] = label.value(decision["old_default"])
            decision["newText"] = label.value(decision["new_default"])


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
    """Shortcuts are stored as "active,default,name"; the active keys are what matters."""
    if file == origin.SHORTCUTS:
        parts = value.split(",", 2)
        if len(parts) == 3:
            return parts[0]
    return value


def classifier() -> origin.Classifier:
    """Origins of this system's values: its defaults, its kdeglobals, its colour schemes."""
    path = paths.config_home() / origin.GLOBALS
    current = KConfigFile.read(path) if path.is_file() else None
    every_default = defaults.load(paths.data_dirs())
    known = {
        file: {
            group: {key: {"value": d.value, "type": d.type} for key, d in keys.items() if d}
            for group, keys in groups.items()
        }
        for file, groups in every_default.items()
    }
    return origin.Classifier(
        known,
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
        files = sum(info["files"] for info in content["data"].values())
        size = sum(info["size"] for info in content["data"].values())
        count = len(job.favourites or []) if category.favourites else keys + app_shortcuts
        categories.append(
            {
                "id": category.id,
                "title": category.title,
                "description": category.description,
                "keys": count,
                "changed": len(job.favourites or [])
                if category.favourites
                else origins.get("changed", 0) + app_shortcuts,
                "unknown": 0 if category.favourites else origins.get("unknown", 0),
                "section": category.section,
                "installed": not category.apps or any(a in installed for a in category.apps),
                "configFiles": list(content["config"]),
                "files": files,
                "size": size_text(size),
            }
        )
    screens = plasma.screens() or []
    activities = plasma.activities(paths.config_home())
    return {
        "plasma": job.detected,
        "categories": categories,
        "favourites": favourites.apps(job.favourites or []),
        "store": [
            {"name": i.name, "kind": i.kind, "version": i.version, "url": i.url, "web": i.web_url}
            for i in job.from_store
        ],
        "screens": [s.get("label") or s.get("name") for s in screens],
        "activities": list((activities.get("ids") or {}).values()),
    }


def size_text(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


def plan_view(
    plan: planning.Plan, source: archive.Archive, detected: str | None, path: Path
) -> dict[str, Any]:
    """The plan for the page: the JSON report, the backup's file and whether there is
    anything to restore."""
    report = operations.plan_report(plan, source, detected)
    report["file"] = path.name
    report["path"] = str(path)
    report["empty"] = plan.is_empty()
    return report


def system_entries(
    job: operations.SaveJob,
    classifier: origin.Classifier | None,
    names: labels.Labels | None,
    category: str,
) -> dict[str, Any]:
    """The settings of a category on this system: one row per key, and its folders."""
    sections = {c.id: c.section for c in operations.load_manifest().categories}
    keys = []
    for item in job.selection.config:
        if item.category != category:
            continue
        for group in item.document.groups():
            for (key, locale), entry in item.document.entries(group).items():
                if entry.deleted:
                    continue
                verdict = (
                    classifier.classify(item.file, group, key, locale, entry.value)
                    if classifier
                    else origin.Verdict("unknown")
                )
                row = {
                    "file": item.file,
                    "group": "][".join(group) or "(top)",
                    "key": key + (f"[{locale}]" if locale else ""),
                    "value": display(item.file, entry.value),
                    "origin": verdict.origin,
                    "note": verdict.note,
                }
                found = setting_label(names, sections, item.category, item.file, key)
                if found is not None:
                    row["label"], row["where"] = found.text, found.where
                    row["valueText"] = found.value(entry.value)
                keys.append(row)
    folders = [d.path for d in job.selection.data if d.category == category]
    for shortcut in kxmlgui.in_folders(paths.data_home(), folders):
        keys.append(
            {
                "file": shortcut.file,
                "group": "Shortcuts",
                "key": shortcut.action,
                "value": shortcut.shortcut.replace(";", " /").strip(" /") or "none",
                "origin": "changed",
                "note": "shortcut in the application",
            }
        )
    data = [
        {"path": d.path, "files": d.files, "size": size_text(d.size)}
        for d in job.selection.data
        if d.category == category
    ]
    return shown({"keys": keys, "data": data})


def last_save() -> dict[str, Any] | None:
    """The last backup saved here, for the overview."""
    record = operations.last_save()
    if record is None:
        return None
    created = datetime.fromisoformat(record["created"]).astimezone()
    return {
        "path": record["path"],
        "name": Path(record["path"]).name,
        "folder": str(Path(record["path"]).parent),
        "when": created.strftime("%Y-%m-%d %H:%M"),
        "size": size_text(record["size"]),
    }
