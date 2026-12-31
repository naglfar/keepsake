"""Take a restore, a layout change or an undo back, from its backup folder."""

import errno
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from keepsake import (
    added_files,
    apply,
    backup_folder,
    disk,
    favorites,
    file_types,
    input_methods,
    layout,
    moved_scheme,
    running,
    session,
    shortcuts,
    store,
)
from keepsake.i18n import i18n
from keepsake.origin import SHORTCUTS
from keepsake.paths import below, config_home, inside, is_real_folder, through_links


@dataclass
class UndoPlan:
    """What undoing a restore puts back, read from its backup folder. Works the same for a
    layout change and for an undo, whose folders have the same form."""

    folder: Path
    put_back: list[tuple[Path, Path]] = field(default_factory=list)
    """(earlier version under ``files/``, where it goes); also folders that were empty."""
    links_made: set[Path] = field(default_factory=set)
    """Where an undo had put a link back: undoing that puts the file that was there before
    in the link's place, not where it leads."""
    remove: list[Path] = field(default_factory=list)
    """What the restore created and is there now; a folder stands for all that is in it."""
    left: list[Path] = field(default_factory=list)
    """What others have added to folders the restore created. It stays, and so do those
    folders."""
    favorites: dict[str, list[dict[str, str]]] | None = None
    """``favorites.json``: the launcher favorites it removed and added."""
    listed: dict[str, list[str]] | None = None
    """``listed.json``: the same of the list of files the user has added."""
    outside: list[Path] = field(default_factory=list)
    """Files that cannot be put back: they are outside the home folder, reached through a
    link in it, and their folder is gone (a disk that is not mounted, say). Undo makes no
    folders there."""

    warnings: list[str] = field(default_factory=list)
    """What cannot be undone: the backup folder is damaged, or something is in the way."""

    def empty(self) -> bool:
        changes = self.favorites and (self.favorites["removed"] or self.favorites["added"])
        return not (self.put_back or self.remove or changes)


@dataclass
class Change:
    """A restore or layout change, with all undos since that were about it."""

    start: Path
    """Its own backup folder."""
    last: Path
    """That of the latest run about it."""
    folder: Path
    """The one to undo next: this takes the change back, or brings it back if ``undone``."""
    undone: bool


def changes_made(state_home: Path) -> list[Change]:
    """The restores and layout changes made here, the latest first."""
    last_about: dict[Path, Path] = {}
    for folder in backup_folder.backups(state_home):
        last_about[about(folder)[0]] = folder
    found = []
    for start, last in last_about.items():
        folder = _to_undo(last)
        found.append(Change(start, last, folder, undone=about(folder)[1]))
    return sorted(found, key=lambda change: backup_folder.order(change.start), reverse=True)


def about(folder: Path) -> tuple[Path, bool]:
    """What undoing the run of ``folder`` is about in the end: the restore or layout change
    at the start of a chain of undos, and whether this brings it back. The undo of an undo
    does; to the user it is about the restore, not about the steps between."""
    seen, back = {folder}, False
    while (before := backup_folder.undid(folder)) is not None and before not in seen:
        seen.add(before)
        folder, back = before, not back
    return folder, back


def _to_undo(folder: Path) -> Path:
    """The run to undo when ``folder`` is the latest: that one, or if it is an undo that
    stopped, what it was undoing. The user does not want that undone but finished."""
    undid = backup_folder.undid(folder) if (folder / "stopped.json").is_file() else None
    return undid if undid is not None and undid.is_dir() else folder


def later_changes(plan: UndoPlan, state_home: Path) -> list[Path]:
    """Other restores and layout changes, made later and still in effect, that changed some
    of the same files: ``plan`` puts back versions from before them."""
    changes = changes_made(state_home)
    mine = about(plan.folder)[0]
    places = set(backup_folder.copied(plan.folder)) | created_paths(plan.folder)
    return [
        change.start
        for change in changes
        if change.start != mine
        and not change.undone
        and backup_folder.order(change.last) > backup_folder.order(plan.folder)
        and places & (set(backup_folder.copied(change.start)) | created_paths(change.start))
    ]


def created_paths(folder: Path) -> set[Path]:
    """The paths in ``absent.json``; none if it is damaged."""
    return {Path(p) for p in _created(folder, UndoPlan(folder))}


def plan_latest_undo(state_home: Path, home: Path) -> UndoPlan | None:
    """What undoing the latest restore, layout change or undo would do; None if there was
    none.

    Runs with nothing to undo are passed over, as
    they would hide the restore before them: those that stopped before they changed
    anything, and those whose changes are all gone by now. If there are no others, the
    latest is returned, with nothing in its plan."""
    latest = None
    for folder in reversed(backup_folder.backups(state_home)):
        plan = plan_undo(_to_undo(folder), home)
        if not plan.empty() or plan.warnings:
            return plan
        latest = latest or plan
    return latest


def plan_undo(folder: Path, home: Path) -> UndoPlan:
    """Read what undoing the restore whose backup is ``folder`` would do. An undo that
    finished others that had stopped is undone together with them."""
    plan = UndoPlan(folder)
    created: set[str] = set()
    seen: set[str] = set()
    changed_favorites = []
    changed_list = []
    # The oldest first: it has a file as it was before all of them.
    for part in (*_finished(folder), folder):
        plan.links_made |= {Path(p) for p in backup_folder.undo_log(part).get("links", [])}
        _add_copies(part, seen, home, plan)
        listed = _created(part, plan)
        created |= listed - seen
        seen |= listed | {str(p) for p in backup_folder.copied(part)}
        changed_favorites.append(_changed_favorites(part, plan))
        changed_list.append(_changed_list(part, plan))
    plan.put_back.sort(key=lambda pair: pair[1])
    for path in sorted(created):
        if os.path.dirname(path) in created or not os.path.lexists(path):
            continue  # looked at with its folder, or removed since
        remove, left = _sort_created(path, created)
        plan.remove += remove
        plan.left += left
    plan.favorites = _together([f for f in changed_favorites if f is not None])
    plan.listed = _together([c for c in changed_list if c is not None])
    return plan


def _folder_of(copy: Path, folder: Path) -> Path:
    """The backup folder that has the copy: ``folder``, or one that it finished."""
    return next((f for f in _finished(folder) if inside(copy, f)), folder)


def _finished(folder: Path) -> list[Path]:
    """The backups of the stopped undos that the undo of ``folder`` finished."""
    listed = backup_folder.undo_log(folder).get("finished", [])
    return [f for f in (backup_folder.beside(folder, p) for p in listed) if f.is_dir()]


def _stopped_undos(undoing: Path, state_home: Path) -> list[Path]:
    """The latest runs, as far as they are undos of ``undoing`` that stopped: another one
    now finishes them."""
    found: list[Path] = []
    for folder in reversed(backup_folder.backups(state_home)):
        if not (folder / "stopped.json").is_file() or backup_folder.undid(folder) != undoing:
            break
        found.insert(0, folder)
    return found


def _add_copies(folder: Path, seen: set[str], home: Path, plan: UndoPlan) -> None:
    """Add the copies in ``folder`` to the plan, but for the places in ``seen``."""
    in_the_way: set[Path] = set()
    for place in backup_folder.copied(folder):
        if str(place) in seen:
            continue
        copy, parent = backup_folder.copy_of(place, folder), place.parent
        if is_real_folder(copy):  # an empty one
            if not os.path.lexists(place) and (inside(place, home) or parent.is_dir()):
                plan.put_back.append((copy, place))
            continue
        if not inside(place, home) and not parent.is_dir():
            plan.outside.append(place)
            continue
        blocked = disk.in_the_way(parent)
        if blocked is not None:
            if parent not in in_the_way:  # once, not for each file in it
                in_the_way.add(parent)
                plan.warnings.append(
                    i18n(
                        "{path} is no folder any more. What was in it is in {copy}",
                        path=blocked,
                        copy=copy.parent,
                    )
                )
        elif is_real_folder(place):
            plan.warnings.append(
                i18n("{path} is a folder now. The earlier file is {copy}", path=place, copy=copy)
            )
        else:
            plan.put_back.append((copy, place))


def _together(recorded: list[dict[str, list[Any]]]) -> dict[str, list[Any]] | None:
    """The favorites, or added files, that several runs have changed, one after the other, as one
    change."""
    if not recorded:
        return None
    total: dict[str, list[Any]] = {"removed": [], "added": []}
    for changes in recorded:
        for kind, other in (("removed", "added"), ("added", "removed")):
            for item in changes[kind]:
                if item in total[other]:  # back as it was
                    total[other].remove(item)
                else:
                    total[kind].append(item)
    return total


def _created(folder: Path, plan: UndoPlan) -> set[str]:
    """The paths a restore created, from ``absent.json``."""
    path = folder / "absent.json"
    if not path.exists():
        return set()
    try:
        listed = json.loads(path.read_text())
        if isinstance(listed, list) and all(isinstance(p, str) for p in listed):
            return set(listed)
    except (OSError, ValueError):
        pass
    plan.warnings.append(
        i18n("{path} is damaged: new files cannot be told from others and stay", path=path)
    )
    return set()


def _changed_favorites(folder: Path, plan: UndoPlan) -> dict[str, list[dict[str, str]]] | None:
    """The launcher favorites a restore changed, from ``favorites.json``."""
    path = folder / "favorites.json"
    if not path.exists():
        return None
    try:
        recorded = json.loads(path.read_text())
        for raw in [*recorded["removed"], *recorded["added"]]:
            favorites.Link.from_json(raw)
        return recorded
    except (OSError, ValueError, KeyError, TypeError):
        plan.warnings.append(
            i18n("{path} is damaged: launcher favorites stay as they are", path=path)
        )
        return None


def _changed_list(folder: Path, plan: UndoPlan) -> dict[str, list[str]] | None:
    """What a restore changed in the list of added files, from ``listed.json``."""
    path = folder / "listed.json"
    if not path.exists():
        return None
    try:
        recorded = json.loads(path.read_text())
        found = {kind: list(recorded[kind]) for kind in ("removed", "added")}
        if all(isinstance(p, str) and added_files.is_path(p) for k in found for p in found[k]):
            return found
    except (OSError, ValueError, KeyError, TypeError):
        pass
    plan.warnings.append(
        i18n("{path} is damaged: the list of added files stays as it is", path=path)
    )
    return None


def _sort_created(path: str, created: set[str]) -> tuple[list[Path], list[Path]]:
    """What is at ``path`` now: what of it the restore created, and what it did not. A
    folder with nothing else in it is listed as one, not file by file."""
    if path not in created:
        return [], [Path(path)]
    remove: list[Path] = []
    left: list[Path] = []
    if is_real_folder(path):
        try:
            entries = sorted(os.listdir(path))
        except OSError:  # not readable: what is in it is not known
            return [], [Path(path)]
        for entry in entries:
            found = _sort_created(os.path.join(path, entry), created)
            remove += found[0]
            left += found[1]
    return (remove, left) if left else ([Path(path)], [])


@running.finish_on_quit
@running.one_at_a_time
def undo(
    plan: UndoPlan,
    state_home: Path,
    *,
    data_home: Path,
    reload: bool = True,
    progress: running.Progress = running.quiet,
) -> running.Result:
    """Put back the earlier versions of what a restore changed, take away what it created,
    and turn its launcher favorites back. Its own backup folder holds what it changes, in
    the same form, so an undo can be undone in turn; what it takes away is moved there."""
    finished = [str(f) for f in _stopped_undos(plan.folder, state_home)]
    result = running.Result(backup=backup_folder.named_now(state_home))
    result.planned_config_files = len(plan.put_back)
    try:
        result.backup = backup_folder.make(result.backup)
        links = [str(target) for copy, target in plan.put_back if copy.is_symlink()]
        log = {"undid": str(plan.folder), "links": links, "finished": finished}
        (result.backup / "undo.json").write_text(json.dumps(log) + "\n")
        shell = session.plasmashell() if reload else None
        backup = backup_folder.Backup(result.backup)
        with running.shell_stopped(shell, result, progress), backup.settled():
            # Once the shell is stopped: it writes its state as it exits.
            progress(running.Step.BACK_UP, 0, 0)
            put_back = [(c, t, _where_to_put(c, t, plan.links_made)) for c, t in plan.put_back]
            backup.copy([where for _, _, where in put_back])
            backup.save()
            registries = data_home / store.REGISTRY_FOLDER
            before = shortcuts.read(config_home())
            for index, (copy, target, where) in enumerate(put_back):
                progress(running.Step.SETTINGS, index, len(put_back))
                # As with a restore, data files go without; the store's registries do not.
                is_data = below(where, data_home) and not below(where, registries)
                _put_back(copy, where, sync=not is_data)
                result.config_files.append(str(target))
            for copy, _, where in put_back:
                if where == through_links(config_home() / moved_scheme.FILE):
                    earlier = backup_folder.source(_folder_of(copy, plan.folder))
                    if earlier is not None:
                        moved_scheme.bring_back(config_home(), earlier.color_scheme)
            for target in plan.remove:
                _move_into(target, result.backup)
                result.removed.append(str(target))
            if plan.listed is not None:
                apply.change_list(plan.listed["removed"], plan.listed["added"], result)
            activities = through_links(config_home() / layout.ACTIVITIES)
            if reload and activities in (*(where for _, _, where in put_back), *plan.remove):
                apply.restart_activities(result)
            # Read now: the session may soon overwrite the file (see shortcuts).
            after = shortcuts.read(config_home())
            if plan.favorites is not None:
                progress(running.Step.FAVORITES, 0, 0)
                _turn_back_favorites(plan.favorites, result, data_home)
            shortcuts_file = through_links(config_home() / SHORTCUTS)
            if shortcuts_file in (*(where for _, _, where in put_back), *plan.remove):
                progress(running.Step.SHORTCUTS, 0, 0)
                if reload:
                    shortcuts.put_back(before, after, result, data_home)
                elif shortcuts.changes(before, after):
                    result.shortcuts = "file"
        changed = [*result.config_files, *result.removed]
        if reload and any(file_types.concerns(path, data_home) for path in changed):
            session.update_file_types(data_home)
        if reload:
            input_methods.update(Path.home(), changed)
        if reload and result.config_files:
            progress(running.Step.NOTIFY, 0, 0)
            _notify_undone(plan.folder, result)
    except BaseException as error:
        raise apply.stopped(result, [], error) from error
    return result


def _move_into(path: Path, backup: Path) -> None:
    """Move a file or folder into a backup folder's ``files/``. From another disk it has to
    be copied: first beside ``files/``, so that a copy cut short never gets there, where
    undo would put it back; the original goes only after that."""
    kept = backup_folder.copy_of(path, backup)
    kept.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(path, kept)
        return
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
    is_folder = is_real_folder(path)
    partial = backup / "partial"
    try:
        if is_folder:
            shutil.copytree(path, partial, symlinks=True)
        else:
            shutil.copy2(path, partial, follow_symlinks=False)
        os.rename(partial, kept)
    except BaseException:
        if is_folder:
            shutil.rmtree(partial, ignore_errors=True)
        else:
            partial.unlink(missing_ok=True)
        raise
    if is_folder:
        shutil.rmtree(path)
    else:
        path.unlink()


def _where_to_put(copy: Path, target: Path, links_made: set[Path]) -> Path:
    """Where the earlier version of ``target`` goes: usually there. If the user has made it
    a link to a file since (into a dotfiles repository, say), where that leads, as the
    restore writes settings; otherwise the link would be replaced by a file of its own."""
    linked_by_user = target.is_symlink() and target not in links_made
    if linked_by_user and target.is_file() and not copy.is_symlink():
        return through_links(target)
    return target


def _put_back(copy: Path, target: Path, *, sync: bool) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if copy.is_symlink():
        link = target.with_name(f".{target.name}.keepsake-link")
        link.unlink(missing_ok=True)
        try:
            os.symlink(os.readlink(copy), link)
            os.replace(link, target)
        except BaseException:
            link.unlink(missing_ok=True)
            raise
        return
    if copy.is_dir():
        target.mkdir(exist_ok=True)
        return
    found = copy.stat()
    with copy.open("rb") as handle:
        disk.atomic_write(target, handle, found.st_mode & 0o777, mtime=found.st_mtime, sync=sync)


def _turn_back_favorites(
    recorded: dict[str, list[dict[str, str]]], result: running.Result, data_home: Path
) -> None:
    """Unlink what the restore added, link again what it removed; logged as a restore is."""
    added = [favorites.Link.from_json(raw) for raw in recorded.get("added", [])]
    removed = [favorites.Link.from_json(raw) for raw in recorded.get("removed", [])]
    apply.change_favorites(added, removed, result, data_home, back=True)


def _notify_undone(folder: Path, result: running.Result) -> None:
    """Tell running applications about the keys the restore had changed (its
    ``restore.json``), as the restore itself did."""
    entries = _restore_log(folder)
    # By the log too: a link may lead to a file of another name.
    files = {Path(p).name for p in result.config_files} | {entry["file"] for entry in entries}
    if "kwinrc" in files:
        result.kwin_reconfigured = session.reconfigure_kwin()
    session.reread(sorted(files))
    for entry in entries:
        groups: dict[str, list[str]] = {}
        for change in entry.get("changes", []):
            if change.get("group"):
                groups.setdefault("\x1d".join(change["group"]), []).append(change["key"])
        told = session.notify(entry["file"], groups)
        if told and entry["file"] not in result.notified:
            result.notified.append(entry["file"])


def _restore_log(folder: Path) -> list[dict]:
    """The ``restore.json`` that names the keys an undo from ``folder`` changes. An undo
    of an undo changes the keys of the restore it took back: its ``undo.json`` leads
    there. A layout change has none; it changes only files of the Plasma shell, which is
    started again anyway."""
    seen = set()
    while (undid := backup_folder.undid(folder)) is not None and folder not in seen:
        seen.add(folder)
        folder = undid
    try:
        entries = json.loads((folder / "restore.json").read_text())
    except (OSError, ValueError):
        return []
    return entries if isinstance(entries, list) else []
