"""What the commands do, apart from talking to the user: shared by the CLI and the GUI."""

import contextlib
import json
import os
from collections.abc import Collection, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from keepsake import (
    added_files,
    apply,
    archive,
    autostart,
    commands,
    defaults,
    designs,
    favorites,
    fonts,
    home_files,
    host,
    known,
    layout,
    layout_edit,
    manifest,
    migrations,
    paths,
    plasma,
    running,
    store,
    suggestions,
    system_files,
    this_system,
    undo,
)
from keepsake import compare as comparing
from keepsake import plan as planning
from keepsake.favorites import Link
from keepsake.home_files import HomeFile, LeftOut
from keepsake.i18n import i18n
from keepsake.kconfig import KConfigFile
from keepsake.selection import Selection, Skipped, select


def size_text(size: int) -> str:
    """A file size as people read it: ``512 B``, ``1.5 KiB``, ``3.2 MiB``."""
    value = float(size)
    for unit in ("B", "KiB", "MiB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


def manifest_version(override: int | None, detected: str | None) -> int:
    return override or plasma.major(detected) or manifest.DEFAULT_PLASMA


def load_manifest(override: int | None = None) -> manifest.Manifest:
    return manifest.load_builtin(manifest_version(override, plasma.version()))


# -- save -------------------------------------------------------------------------------


@dataclass(frozen=True)
class FileSort:
    """Files that a save can leave out."""

    folders: tuple[str, ...] = ()
    """The user's own, as the manifest has them."""
    kinds: tuple[home_files.Kind, ...] = ()
    """Those that settings name."""


FILE_SORTS = {
    "fonts": FileSort(folders=fonts.FOLDERS),
    "scripts": FileSort(kinds=("command",)),
    "sounds": FileSort((system_files.SOUNDS.folder,), ("sound", "sound-theme")),
    "wallpapers": FileSort((system_files.WALLPAPERS.folder,), ("wallpaper",)),
}
"""By their name on the command line."""
ADDED = "added"
"""The same for what the user has added (added_files.py)."""


@dataclass
class SaveJob:
    """Everything a save would write, computed without writing anything."""

    detected: str | None
    manifest_version: int
    selection: Selection
    from_store: list[store.StoreItem]
    bundle_store: bool
    bundles: list[tuple[store.StoreItem, list[Path]]] = field(default_factory=list)
    unbundled: list[tuple[store.StoreItem, str]] = field(default_factory=list)
    favorites: list[Link] | None = None
    defaults: dict[str, Any] = field(default_factory=dict)
    global_themes: dict[str, designs.Parts] = field(default_factory=dict)
    designs_outside: list[designs.OutsideDesign] = field(default_factory=list)
    """Themes, icons and the like in use that the backup does not contain."""
    home_files: list[HomeFile] = field(default_factory=list)
    """Files that the settings name, such as scripts in the home folder."""
    home_files_left_out: list[LeftOut] = field(default_factory=list)
    fonts: list[str] = field(default_factory=list)
    """The names of the user's own fonts in the backup."""
    added: list[added_files.Found] = field(default_factory=list)
    """What the user has added; one with a ``problem`` is not in the backup."""

    @property
    def added_here(self) -> list[added_files.Found]:
        return [f for f in self.added if not f.problem]

    @property
    def default_count(self) -> int:
        return sum(len(keys) for groups in self.defaults.values() for keys in groups.values())

    @property
    def empty(self) -> bool:
        return not self.selection.config and not self.selection.data


def prepare_save(
    categories: list[str] | None = None,
    *,
    bundle_store: bool = False,
    leave_out: Collection[str] = (),
    plasma_major: int | None = None,
) -> SaveJob:
    """``leave_out``: which of ``FILE_SORTS`` not to save, and ``ADDED``."""
    sorts = [FILE_SORTS[name] for name in leave_out if name != ADDED]
    kinds = {kind for sort in sorts for kind in sort.kinds}
    if FILE_SORTS.keys() <= set(leave_out):
        kinds.add("icon")  # small, and part of the icon: only left out if no files are wanted
    detected = plasma.version()
    version = manifest_version(plasma_major, detected)
    loaded = manifest.load_builtin(version)
    from_store = store.references(paths.data_home(), Path.home())
    store_paths = frozenset(store.data_paths(from_store, paths.data_home(), Path.home()))
    selection = select(
        loaded, paths.config_home(), paths.data_home(), categories, store_paths, Path.home()
    )
    _leave_out(selection, {folder for sort in sorts for folder in sort.folders})
    job = SaveJob(detected, version, selection, from_store, bundle_store)
    if bundle_store:
        job.bundles, job.unbundled = bundles(from_store)
    # Launcher favorites, if their category is chosen; None without a database to read.
    if any(c.favorites and (not categories or c.id in categories) for c in loaded.categories):
        job.favorites = favorites.read(paths.data_home())
    job.defaults = defaults.relevant(defaults.load(paths.data_dirs()), selection)
    named = designs.settings((c.category, c.file, c.document) for c in selection.config)
    folders = designs.Files(paths.data_dirs(), paths.data_home(), Path.home())
    job.global_themes = designs.global_themes(named, folders)
    job.designs_outside = designs.outside_backup(named, folders)
    _look_at_fonts(job, loaded)
    copied = [paths.place(d.path, paths.data_home(), Path.home()) for d in selection.data]
    found, left_out = home_files.find(_with_commands(selection), Path.home(), copied)
    others, others_left_out = system_files.find(
        [(c.category, c.file, c.document) for c in selection.config],
        Path.home(),
        paths.data_dirs(),
        copied,
    )
    job.home_files = [f for f in found + others if f.kind not in kinds]
    job.home_files_left_out = [f for f in left_out + others_left_out if f.kind not in kinds]
    themes = {f.source for f in job.home_files if f.kind == "sound-theme"}
    job.designs_outside = [d for d in job.designs_outside if Path(d.path) not in themes]
    if ADDED not in leave_out:
        job.added = look_at_added(added_files.listed(paths.config_home()), loaded)
    return job


def look_at_added(files: Iterable[str], loaded: manifest.Manifest) -> list[added_files.Found]:
    """What the files and folders a user has added, or wants to, hold here."""
    home, data_home = Path.home(), paths.data_home()
    from_store = store.references(data_home, home)
    covered = added_files.Covered(
        loaded,
        paths.config_home(),
        data_home,
        home,
        paths.data_dirs(),
        frozenset(store.data_paths(from_store, data_home, home)),
    )
    found = []
    for path in files:
        if reason := refusal(path):  # such as a link that leads somewhere else by now
            sort = added_files.sort_of(path, home, paths.config_home(), data_home, folder=False)
            found.append(added_files.Found(path, sort, home / path, problem=reason))
        else:
            found.append(added_files.look_at(path, home, covered))
    return found


def suggested(loaded: manifest.Manifest) -> list[tuple[suggestions.Suggestion, added_files.Found]]:
    """What the user may want to add, also what is on the list already. Without what Keepsake
    saves anyway."""
    from_store = store.installed(paths.data_home(), Path.home())
    found = suggestions.find(paths.config_home(), Path.home(), from_store)
    files = look_at_added((s.path for s in found), loaded)
    return [(s, f) for s, f in zip(found, files, strict=True) if not f.problem]


def look_at_new(
    given: Iterable[str], loaded: manifest.Manifest
) -> tuple[list[added_files.Found], list[str], list[str]]:
    """What the user wants to add and can, to be written with ``add_files``. Also what to say
    about the rest: what is on the list already, and what cannot be added."""
    known = added_files.listed(paths.config_home())
    wanted: list[str] = []
    already, refused = [], []

    def refuse(path: str, reason: str) -> None:
        refused.append(i18n("{path} cannot be added: {reason}", path=path, reason=reason))

    for typed in given:
        try:
            path = added_files.relative(typed, Path.home())
        except added_files.AddedFilesError as error:
            refused.append(str(error))
            continue
        if path != "." and (there := added_files.around(path, [*known, *wanted])) is not None:
            already.append(
                i18n("{path} is added already", path=typed)
                if path == there
                else i18n("{path} is added already, with ~/{there}", path=typed, there=there)
            )
        elif reason := refusal(path):
            refuse(typed, reason)
        else:
            wanted = added_files.outermost([*wanted, path])
    found = look_at_added(wanted, loaded)
    for file in found:
        if file.problem:
            refuse(file.shown, file.problem)
    return [f for f in found if not f.problem], already, refused


def add_files(files: Iterable[added_files.Found]) -> None:
    config_home = paths.config_home()
    known = added_files.listed(config_home)
    added_files.write_list(config_home, added_files.outermost([*known, *(f.path for f in files)]))


def drop_files(files: Collection[str]) -> None:
    """Take them off the list, by their paths as they are there."""
    config_home = paths.config_home()
    known = added_files.listed(config_home)
    added_files.write_list(config_home, [k for k in known if k not in files])


def refusal(path: str) -> str | None:
    """Why a path below the home folder cannot be added here; None if it can."""
    folders = (paths.config_home(), paths.data_home(), paths.state_home())
    return added_files.refusal(path, Path.home(), folders, paths.state_home())


def _leave_out(selection: Selection, folders: Collection[str]) -> None:
    for item in [d for d in selection.data if d.path in folders]:
        selection.data.remove(item)
        selection.skipped.append(Skipped(item.category, item.path, i18n("left out as requested")))


def _look_at_fonts(job: SaveJob, loaded: manifest.Manifest) -> None:
    """Which fonts the backup has, and which ones the settings name that it has not."""
    installed = fonts.installed()
    if installed is None:
        return
    own = [
        paths.place(d.path, paths.data_home(), Path.home())
        for d in job.selection.data
        if d.path in fonts.FOLDERS
    ]
    job.fonts = fonts.of_folders(installed, own)
    have = {*job.fonts, *fonts.WITH_PLASMA}
    seen = set()
    for category, document in _with_profiles(job.selection):
        for name in fonts.in_document(document):
            files = installed.get(name.lower())
            if not files or name.lower() in have or (category, name.lower()) in seen:
                continue
            seen.add((category, name.lower()))
            job.designs_outside.append(
                designs.OutsideDesign(
                    i18n("Font"), name, files[0], category, [loaded.category(category).name()]
                )
            )


def _with_profiles(selection: Selection) -> Iterator[tuple[str, KConfigFile]]:
    """The settings to save with their category, and Konsole's profiles."""
    yield from ((c.category, c.document) for c in selection.config)
    for data in selection.data:
        if data.source.is_dir():
            for path in sorted(data.source.glob("*.profile")):
                if fonts.PROFILES.fullmatch(f"{data.path}/{path.name}") and path.is_file():
                    yield data.category, KConfigFile.read_or_empty(path)


def _with_commands(selection: Selection) -> Iterator[tuple[str, str, KConfigFile]]:
    """The settings to save by category and file, and the desktop files of commands, actions
    and the autostart."""
    yield from ((c.category, c.file, c.document) for c in selection.config)
    for data in selection.data:
        if data.path.split("/")[0] in commands.FOLDERS:
            name, document = Path(data.path).name, KConfigFile.read(data.source)
            is_command = commands.parse(name, document) is not None
            yield data.category, name if is_command else data.path, document
        elif autostart.is_entry(data.path):
            yield data.category, data.path, KConfigFile.read(data.source)
        elif data.path in (commands.ACTIONS, commands.MENUS, commands.ICONS):
            for path in sorted(data.source.glob("*.desktop")):
                if path.is_file() and os.access(path, os.R_OK):
                    yield data.category, f"{data.path}/{path.name}", KConfigFile.read(path)


def archive_path(name: str | Path) -> Path:
    """``backup`` → ``backup.keepsake.tar.gz``; a name ending in ``.tar.gz`` stays."""
    target = Path(name)
    if not target.name.endswith(".tar.gz"):
        target = target.with_name(target.name + archive.SUFFIX)
    return target


def unasked_target(name: str | Path) -> Path | None:
    """The existing backup that saving as ``name`` would replace without the file dialog having
    asked: it only knows the name as typed, not the suffix that comes to it."""
    target = archive_path(name)
    return target if target.name != Path(name).name and target.exists() else None


@running.finish_on_quit
def write_save(job: SaveJob, target: Path, *, force: bool = False) -> None:
    meta = archive.metadata(
        job.selection,
        manifest_plasma=job.manifest_version,
        plasma=job.detected,
        screens=plasma.screens(),
        activities=plasma.activities(paths.config_home()),
        input_devices=plasma.input_devices(),
        system=host.identity(),
        components=known.installed(),
        migrations=migrations.record(paths.config_home()),
        global_themes=job.global_themes,
        system_files={f.name: f.path for f in job.home_files if f.members},
        fonts=job.fonts,
        added=job.added_here,
    )
    archive.write(
        target,
        job.selection,
        meta,
        job.defaults,
        store=[item.to_json() for item in job.from_store],
        bundles=job.bundles,
        home_files=job.home_files,
        favorites=None if job.favorites is None else [x.to_json() for x in job.favorites],
        added=job.added_here,
        force=force,
    )
    with contextlib.suppress(OSError):  # the backup is complete, only the start page lacks it
        _remember(target, job)


LAST_SAVE = "last-save.json"


def last_save() -> dict[str, Any] | None:
    """The most recent backup Keepsake wrote, if its file still exists."""
    try:
        record = json.loads((paths.state_home() / "keepsake" / LAST_SAVE).read_text())
        path = Path(record["path"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not path.is_file():
        return None
    record["size"] = path.stat().st_size
    return record


def _remember(target: Path, job: SaveJob) -> None:
    folder = paths.state_home() / "keepsake"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    record = {
        "path": str(target.resolve()),
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "categories": job.selection.categories,
        "bundle_store": job.bundle_store,
    }
    (folder / LAST_SAVE).write_text(json.dumps(record, indent=2) + "\n")


def bundles(
    items: list[store.StoreItem],
) -> tuple[list[tuple[store.StoreItem, list[Path]]], list[tuple[store.StoreItem, str]]]:
    """Which store entries can be bundled: those a restore can install by copying."""
    home, data_home, data_dirs = Path.home(), paths.data_home(), paths.data_dirs()
    bundles, unbundled = [], []
    for item in items:
        root, reason = store.install_root(item.knsrc, data_dirs, data_home, home)
        if root is not None and not all(paths.below(home / p, root) for p in item.installed):
            reason = i18n("not installed below its usual folder")
        if root is None or reason:
            unbundled.append((item, reason))
        else:
            bundles.append((item, store.bundle_sources(item, home)))
    return bundles, unbundled


def save_report(selection: Selection) -> dict[str, Any]:
    report: dict[str, dict[str, Any]] = {}

    def category(name: str) -> dict[str, Any]:
        return report.setdefault(name, {"config": {}, "data": {}, "skipped": {}})

    for item in selection.config:
        category(item.category)["config"][item.file] = ["][".join(g) for g in item.groups]
    for item in selection.data:
        category(item.category)["data"][item.path] = {"files": item.files, "size": item.size}
    for item in selection.skipped:
        category(item.category)["skipped"][item.path] = item.reason
    return report


def passwords(job: SaveJob) -> list[tuple[str, str]]:
    """The settings to be saved that contain a password: category and file."""
    return this_system.with_passwords(
        (c.category, c.file, c.document) for c in job.selection.config
    )


def added_report(found: added_files.Found) -> dict[str, Any]:
    """What the user has added, or wants to, as JSON-ready data."""
    return {
        "path": found.path,
        "folder": found.folder,
        "sort": found.sort,
        "files": found.files,
        "size": found.size,
        "covered": [{"path": path, "by": by} for path, by in found.covered],
        "unreadable": [str(p) for p in found.unreadable],
        "problem": found.problem,
        "missing_program": suggestions.missing_program(found.path),
    }


def save_summary(job: SaveJob) -> dict[str, Any]:
    """The save as JSON-ready data (without the archive path), for ``--json`` and the GUI."""
    return {
        "plasma": job.detected,
        "manifest": job.manifest_version,
        "defaults": job.default_count,
        "favorites": None if job.favorites is None else len(job.favorites),
        "store": [
            {
                "name": i.name,
                "url": i.url,
                "web": i.web_url,
                "bundled": any(b is i for b, _ in job.bundles),
            }
            for i in job.from_store
        ],
        "store_not_bundled": {i.name: reason for i, reason in job.unbundled},
        "store_files_left_out": sum(d.referenced for d in job.selection.data),
        "designs_outside": [asdict(d) for d in job.designs_outside],
        "home_files": [
            {"categories": list(f.categories), "path": f.path, "kind": f.kind, "size": f.size}
            for f in job.home_files
        ],
        "home_files_left_out": [asdict(f) for f in job.home_files_left_out],
        "added": [added_report(f) for f in job.added],
        "unreadable": [str(p) for p in job.selection.unreadable],
        # In plain text, as in the settings themselves.
        "passwords": [{"category": c, "file": f} for c, f in passwords(job)],
        "categories": save_report(job.selection),
    }


# -- restore ----------------------------------------------------------------------------


def compute_plan(
    source: archive.Archive,
    *,
    categories: list[str] | None = None,
    missing_screens: layout.MissingScreens = "keep",
    plasma_major: int | None = None,
) -> tuple[planning.Plan, str | None]:
    """The restore plan for this system, and the Plasma version found here. The plan has all
    categories; those in its ``left_out`` are for the caller to leave out, unless the user
    chooses them."""
    detected = plasma.version()
    loaded = manifest.load_builtin(manifest_version(plasma_major, detected))
    here = planning.Target(
        config_home=paths.config_home(),
        data_home=paths.data_home(),
        data_dirs=paths.data_dirs(),
        home=Path.home(),
        new_defaults=defaults.load(paths.data_dirs()),
        system=layout.System(
            screens=plasma.screens(), activities=plasma.activities(paths.config_home())
        ),
        installed_store=store.installed(paths.data_home(), Path.home()),
        components=known.installed(),
        plasma=detected,
        identity=host.identity(),
        installed_fonts=fonts.installed(),
        state_home=paths.state_home(),
    )
    plan = planning.compute(source, loaded, here, categories, missing_screens)
    if not categories:  # else the user has chosen
        plan.left_out = {
            **dict.fromkeys(planning.risky(source, loaded, detected), "newer-plasma"),
            **dict.fromkeys(planning.unused(source, loaded, plan), "no-settings-then"),
        }
    return plan, detected


def version_note(saved: str | None, here: str | None) -> str:
    """What to say when a backup comes from another Plasma than this system's; empty
    when the versions match or one of them is unknown."""
    relation = plasma.relation(saved, here)
    if relation == "older":
        return i18n(
            "This backup comes from Plasma {saved}, while this system has Plasma {here}. Its "
            "settings are brought up to date while restoring.",
            saved=saved,
            here=here,
        )
    if relation == "newer":
        if plasma.major(saved) != plasma.major(here):
            return i18n(
                "This backup is from Plasma {saved}, but this system has {here}. Some settings "
                "may not work afterwards. Panels and widgets are left out unless you choose "
                "them, as you could end up without a panel.",
                saved=saved,
                here=here,
            )
        return i18n(
            "This backup is from Plasma {saved}, but this system has {here}. Panels and some "
            "settings may not come back as saved.",
            saved=saved,
            here=here,
        )
    return ""


def _explained(decision: planning.DefaultDecision) -> dict[str, Any]:
    """What a changed default means, in words, as far as known."""
    found = decision.explained
    texts = {
        "label": found.title or decision.label,
        "where": found.where,
        "old_text": found.values.get(decision.old_default),
        "new_text": found.values.get(decision.new_default),
    }
    return {name: text for name, text in texts.items() if text}


def _change_report(change: planning.KeyChange) -> dict[str, Any]:
    return {
        "group": list(change.group),
        "key": change.key,
        "locale": change.locale,
        "from": change.current,
        "to": change.target,
        # Only made if the user wants it, and only then the setting is restored.
        "folder": None if change.folder is None else paths.short(change.folder),
        "reason": change.reason,
        "origin": change.origin,
        "note": change.note,
        "default": change.default,
    }


def plan_report(plan: planning.Plan, source: archive.Archive, detected: str | None) -> dict:
    """The plan as JSON-ready data, for ``--json`` and the GUI."""
    return {
        "archive": {
            "plasma": source.meta.get("plasma"),
            "created": source.meta.get("created"),
            "system": planning.made_on(source, host.identity()),
            # Only for information, not to be restored: KWin arranges the screens by itself.
            "screens": source.meta.get("screens"),
        },
        "plasma": detected,
        "version": plasma.relation(source.meta.get("plasma"), detected),
        "major_step": plasma.major(source.meta.get("plasma")) != plasma.major(detected),
        "version_note": version_note(source.meta.get("plasma"), detected),
        "config": [
            {
                "category": c.category,
                "file": c.file,
                "layout": c.file == layout.LAYOUT,
                "unchanged": c.unchanged,
                "home_rewritten": c.home_rewritten,
                "changes": [_change_report(k) for k in c.changes],
                # Only restored if the user wants it, as they are from another system.
                "system_specific": [_change_report(k) for k in c.system_specific],
                "takes_system_specific": c.takes_system_specific,
                "makes_folders": c.makes_folders,
            }
            for c in plan.config
        ],
        "decisions": [
            {
                "index": index,
                "category": d.category,
                "file": d.file,
                "group": d.group,
                "key": d.key,
                "current": d.current,
                "old_default": d.old_default,
                "new_default": d.new_default,
                "choice": d.choice,
                "set_here": d.set_here,
                **_explained(d),
            }
            for index, d in enumerate(plan.decisions)
        ],
        "data": [
            {
                "category": d.category,
                "path": d.path,
                "new": planning.count_files(d.writes, "new"),
                "changed": planning.count_files(d.writes, "changed"),
                "unchanged": d.unchanged,
                "removed": len(d.removed),
                # Only written if the user wants it, as they are from another system.
                "system_specific": d.only_there,
                "only_started": d.only_started,
                "title": d.title,
                "about": d.about,
                **({"kind": d.kind, "kept": d.kept_for} if d.kind else {}),
            }
            for d in plan.data
        ],
        # What the user had added: only written if ``take`` is set.
        "added": [
            {
                "path": a.path,
                "sort": a.sort,
                "asks": a.asks,
                "other_system": a.other_system,
                "take": a.take,
                "new": planning.count_files(a.data.writes, "new"),
                "changed": planning.count_files(a.data.writes, "changed"),
                "newer_here": a.newer,
                "unchanged": a.data.unchanged,
                "removed": len(a.data.removed),
                "missing_program": suggestions.missing_program(a.path),
                "old_home": a.old_home,
            }
            for a in plan.added
        ],
        "left_out": plan.left_out,
        "notes": [
            {"text": n.text, "warning": n.warning, "about": n.about, "category": n.category}
            for n in plan.notes
        ],
        "migrations": None
        if plan.migrations is None
        else {
            "unknown": plan.migrations.unknown,
            "kconf_update": plan.migrations.kconf_update,
            "shell": plan.migrations.shell,
            "count": plan.migrations.count,
        },
        "favorites": None
        if plan.favorites is None
        else {
            "add": [link.to_json() for link in plan.favorites.add],
            "remove": [link.to_json() for link in plan.favorites.remove],
            "unchanged": plan.favorites.unchanged,
        },
        "missing_apps": [
            {
                "app": m.app,
                "reason": m.reason,
                "places": m.places,
                "favorite": m.favorite,
                "command": m.command,
                "system_specific": m.system_specific,
            }
            for m in plan.missing_apps
        ],
        "commands": [
            {"file": c.file, "name": c.name, "command": c.command} for c in plan.shortcut_commands
        ],
        "missing_designs": [asdict(d) for d in plan.missing_designs],
        "store": [
            {
                "index": index,
                "name": e.item.name,
                "kind": e.item.kind,
                "url": e.item.url,
                "web": e.item.web_url,
                "status": e.status,
                "reason": e.reason,
                "files": planning.count_files(e.writes),
                "installer": e.command,
                "executables": e.executables,
                "install": e.install,
            }
            for index, e in enumerate(plan.store)
        ],
        "skipped": [
            {"category": s.category, "path": s.path, "reason": s.reason} for s in plan.skipped
        ],
    }


def comparison_report(
    found: comparing.Comparison, source: archive.Archive, base: archive.Archive
) -> dict:
    """Two backups compared, as JSON-ready data: a plan report whose "from" side is the
    base backup."""
    report = plan_report(found.plan, source, base.meta.get("plasma"))
    report["base"] = {
        "plasma": base.meta.get("plasma"),
        "created": base.meta.get("created"),
        "only_in": found.only_in_base,
        "store": [{"name": i.name, "url": i.url, "kind": i.kind} for i in found.store_only_in_base],
    }
    return report


def login_note(result: running.Result) -> str:
    """What only takes effect at the next login."""
    if result.shortcuts == "login":
        return i18n(
            "Global shortcuts of applications that are not in use here yet take effect only "
            "after logging out and back in, as do some other changes."
        )
    if result.shortcuts == "file":
        return i18n(
            "Log out and back in now. Otherwise Plasma may overwrite your global shortcuts."
        )
    return i18n("Some changes only take effect after logging out and back in.")


def change_kind(folder: Path) -> Literal["restore", "layout", "undo"]:
    """What a backup folder is the backup of, from the log it holds."""
    if (folder / "undo.json").is_file():
        return "undo"
    return "layout" if (folder / "edit.json").is_file() else "restore"


def change_title(folder: Path, *, seconds: bool = False) -> str:
    """What the change backed up in ``folder`` was, such as "Restore of 2026-12-23 16:45"."""
    when = change_time(folder, seconds=seconds)
    match change_kind(folder):
        case "undo":
            return i18n("Undo of {when}", when=when)
        case "layout":
            return i18n("Layout change of {when}", when=when)
        case _:
            return i18n("Restore of {when}", when=when)


def change_time(folder: Path, *, seconds: bool = False) -> str:
    made = backup_time(folder)
    return made.strftime(f"%Y-%m-%d %H:%M{':%S' if seconds else ''}") if made else folder.name


def local_time(saved: str | None) -> str:
    """When a backup was made (``created``, in UTC) as the user's clock showed it."""
    try:
        return datetime.fromisoformat(saved or "").astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, OverflowError):  # none, or from a damaged backup
        return saved or "?"


def backup_time(folder: Path) -> datetime | None:
    """When a restore's backup folder was made, from its name (``20261221-101500``)."""
    try:
        return datetime.strptime(folder.name[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def undo_report(plan: undo.UndoPlan) -> dict:
    """What undoing would change, as JSON-ready data."""
    return {
        "folder": str(plan.folder),
        "kind": change_kind(plan.folder),
        "brings_back": undo.about(plan.folder)[1],
        "later": [str(p) for p in undo.later_changes(plan, paths.state_home())],
        "put_back": [str(target) for _, target in plan.put_back],
        "remove": [str(p) for p in plan.remove],
        "left": [str(p) for p in plan.left],
        "favorites": plan.favorites,
        "outside": [str(p) for p in plan.outside],
        "warnings": plan.warnings,
        "empty": plan.empty(),
    }


def result_report(result: running.Result | None) -> dict:
    """What was done, as JSON-ready data; ``changed`` is false and ``backup`` None if there was
    nothing to do (``result`` None)."""
    changed = result is not None
    result = result or running.Result(Path())
    return {
        "changed": changed,
        "backup": str(result.backup) if changed else None,
        "config_files": result.config_files,
        "data_files": result.data_files,
        "store_installed": result.store_installed,
        "installers_started": result.installers_started,
        "favorites_changed": result.favorites_changed,
        "migrations_run": result.migrations_run,
        "plasmashell_restarted": result.plasmashell_restarted,
        "kwin_reconfigured": result.kwin_reconfigured,
        "shortcuts": result.shortcuts,
        "notified": result.notified,
        "warnings": result.warnings,
        "incomplete": result.incomplete,
        "planned_config_files": result.planned_config_files,
        "planned_data_files": result.planned_data_files,
        "error": result.error,
        "login_note": login_note(result) if changed else "",
        "removed": result.removed,
    }


# -- layout -------------------------------------------------------------------------------


def saved_layout(source: archive.Archive) -> tuple[KConfigFile, KConfigFile]:
    """The backup's panel layout and shell settings; the shell settings may be empty."""
    found = {m.file: m.document for m in source.config}
    if layout.LAYOUT not in found:
        raise archive.ArchiveError(i18n("the archive has no panel layout (category panels)"))
    return found[layout.LAYOUT], found.get(layout.SHELL, KConfigFile())


def _current(name: str) -> KConfigFile:
    path = paths.config_home() / name
    return KConfigFile.read(path) if path.is_file() else KConfigFile()


def layout_entries(source: archive.Archive | None) -> list[dict[str, Any]]:
    """The desktops and panels of a backup, or of this system without one. For a backup,
    ``screen_present`` says whether its screen exists here (None if unknown)."""
    screens = plasma.screens()
    if source is None:
        return layout.describe(
            _current(layout.LAYOUT), screens, plasma.activities(paths.config_home())
        )
    document, _ = saved_layout(source)
    entries = layout.describe(document, source.meta.get("screens"), source.meta.get("activities"))
    for entry in entries:
        screen = entry["screen"]
        entry["screen_present"] = (
            None if screens is None or screen is None else 0 <= screen < len(screens)
        )
    return entries


@dataclass
class LayoutChange:
    """One panel or widget of a backup to add to the current layout.

    ``build`` works out the edit on the layout files as they are now. It runs once to
    check the request and show what it does, and again when applying, on the files as the
    stopped shell left them."""

    saved: KConfigFile
    saved_shell: KConfigFile
    panel: str | None = None
    screen: int | None = None
    edge: str | None = None
    widget: str | None = None
    to_panel: str | None = None
    to_desktop: int | None = None
    screens: int | None = None
    """How many screens this system has; None if unknown."""
    activity: str | None = None
    """The activity a widget goes to on a desktop: the current one, or the only one."""

    def build(self) -> layout_edit.Edit:
        current, current_shell = _current(layout.LAYOUT), _current(layout.SHELL)
        if self.panel:
            if self.screen is None:
                raise layout_edit.LayoutEditError(i18n("a panel needs the screen to put it on"))
            return layout_edit.restore_panel(
                self.saved,
                self.saved_shell,
                current,
                current_shell,
                self.panel,
                self.screen,
                self.edge,
                self.screens,
            )
        if self.widget is None:
            raise layout_edit.LayoutEditError(i18n("neither a panel nor a widget was chosen"))
        return layout_edit.restore_widget(
            self.saved,
            current,
            current_shell,
            self.widget,
            to_panel=self.to_panel,
            to_desktop=self.to_desktop,
            activity=self.activity,
        )


def prepare_layout_change(
    source: archive.Archive,
    *,
    panel: str | None = None,
    screen: int | None = None,
    edge: str | None = None,
    widget: str | None = None,
    to_panel: str | None = None,
    to_desktop: int | None = None,
) -> LayoutChange:
    """A panel of the backup to add on ``screen`` (at ``edge``, or where it was), or a
    widget of it to add to a panel or desktop of this system, with what it needs to know
    about this system's screens and activities."""
    saved, saved_shell = saved_layout(source)
    screens = plasma.screens()
    activities = plasma.activities(paths.config_home())
    activity = activities.get("current") or (
        next(iter(activities["ids"])) if len(activities["ids"]) == 1 else None
    )
    return LayoutChange(
        saved,
        saved_shell,
        panel=panel,
        screen=screen,
        edge=edge,
        widget=widget,
        to_panel=to_panel,
        to_desktop=to_desktop,
        screens=None if screens is None else len(screens),
        activity=activity,
    )


def apply_layout_change(change: LayoutChange, *, reload: bool) -> tuple[str, running.Result]:
    """Add the panel or widget, with the shell stopped; the summary of what was added, and
    the result with the backup of the previous layout."""
    targets = [paths.config_home() / layout.LAYOUT, paths.config_home() / layout.SHELL]
    summary: list[str] = []

    def write() -> dict[Path, bytes]:
        edit = change.build()
        summary.append(edit.summary)
        return {targets[0]: edit.layout.dump(), targets[1]: edit.shell.dump()}

    result = apply.edit_files(
        targets, write, paths.state_home(), reload=reload, log={"edit": summary}
    )
    return summary[0], result
