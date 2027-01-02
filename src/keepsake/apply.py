"""Carry out a restore plan, or a change to the panel layout.

Order: back up everything that will be touched, stop the Plasma shell (it writes its
state on exit), re-read and change the config files, write the assets, then bring the
session back and tell running applications about the changes.

Symbolic links are treated in three ways, each for a reason:

- Settings are written where a link leads (``paths.through_links``). The user keeps the
  file there, in a dotfiles repository say, and KConfig does the same.
- Data from the archive stays in the folder it is meant for (``_write_data``,
  ``_Folders``). It is never written through a link in there that leads out of it: an
  archive may bring such a link to have files written elsewhere.
- Undo puts a link back as a link, and a file where a link leads that the user has made
  since. Only a link an undo has made itself is replaced again (``undo._where_to_put``).
"""

import contextlib
import json
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from keepsake import (
    added_files,
    backup_folder,
    disk,
    favorites,
    file_types,
    input_methods,
    layout,
    migrations,
    moved_scheme,
    paths,
    plasma,
    running,
    session,
    shortcuts,
    store,
)
from keepsake.archive import Archive
from keepsake.i18n import i18n, i18np
from keepsake.kconfig import KConfigFile, Line, LineKind, by_qt
from keepsake.manifest import ConfigEntry
from keepsake.origin import SHORTCUTS
from keepsake.paths import inside, through_links
from keepsake.plan import ConfigPlan, DataFile, DataPlan, KeyChange, Plan, StoreEntry, count_files
from keepsake.selection import wants_group


@running.finish_on_quit
@running.one_at_a_time
def execute(
    plan: Plan,
    archive: Archive,
    state_home: Path,
    *,
    reload: bool = True,
    install: Sequence[StoreEntry] | None = None,
    data_home: Path | None = None,
    home: Path | None = None,
    progress: running.Progress = running.quiet,
    installer_pause: float = 0.0,
) -> running.Result:
    """``install`` are the bundled store entries to install; by default those the plan
    marks with ``install``. ``progress`` is told what is being done, for a progress
    display: a restore can take half a minute with the Plasma shell stopped."""
    if install is None:
        install = plan.chosen_installs
    if plan.open_decisions:
        raise ValueError("there are undecided changed defaults")

    config = [(c, plan.resolved_changes(c)) for c in plan.config]
    config = [(c, changes) for c, changes in config if changes]
    planned = _file_writes(plan, warnings := [])
    # Last: a link in one of these may lead into a folder that something else is written to.
    added = [(a.data, a.data.writes) for a in plan.taken]
    data = [w for _, writes in planned + added for w in writes]
    data += [w for e in install for w in e.writes]
    home = home or Path.home()
    data_home = data_home or home / ".local/share"
    registries = [
        data_home / store.REGISTRY_FOLDER / (k + ".knsregistry")
        for k in dict.fromkeys(e.item.knsrc.removesuffix(".knsrc") for e in install)
    ]

    result = running.Result(backup=backup_folder.named_now(state_home))
    result.warnings += warnings
    result.planned_config_files, result.planned_data_files = (
        len({c.path for c, _ in config}),  # categories may share a file, such as kdeglobals
        count_files(data),
    )
    try:
        progress(running.Step.BACK_UP, 0, 0)
        missed = plan.migrations if plan.migrations and plan.migrations.count else None
        records = [p for p in (missed.kconf_updaterc, missed.plasmashellrc) if p] if missed else []
        result.backup = backup_folder.make(result.backup)
        backup_folder.write_source(result.backup, _source(plan, archive, config, install))
        backup = backup_folder.Backup(result.backup)
        # Other files first: the shell does not write them, and it is down for less time.
        backup.copy([w.target for w in data if w.status == "changed"])
        backup.new([w.target for w in data if w.status == "new"])
        backup.new([c.folder for _, changes in config for c in changes if c.folder])

        changes_favorites = plan.changes_favorites()
        shell = session.plasmashell() if reload and (config or changes_favorites) else None
        counter = _Counter(progress, len(data))
        folders = _Folders()
        installed_later = registries if any(e.command for e in install) else []
        settings = [c.path for c, _ in config] + registries + records
        watched = []
        if missed is not None:
            settings += migrations.targets(missed)
            watched = _watched(missed, state_home)
        with (
            running.shell_stopped(shell, result, progress),
            backup.settled(installed_later),
            # Settings once the shell is stopped: it writes its state as it exits.
            backup.prepared([through_links(p) for p in settings], watched),
        ):
            config = _make_folders(config, result)
            changed_shortcuts, brought_back = {}, {}
            for index, (item, changes) in enumerate(config):
                progress(running.Step.SETTINGS, index, len(config))
                is_shortcuts = item.file == SHORTCUTS
                before = shortcuts.read(item.path.parent) if is_shortcuts else None
                _write_config(item, changes, plan.never_groups)
                if item.file not in result.config_files:
                    result.config_files.append(item.file)
                if before is not None:
                    # Read now: the session may soon overwrite the file (see shortcuts).
                    changed_shortcuts = shortcuts.changes(before, shortcuts.read(item.path.parent))
            if reload and layout.ACTIVITIES in result.config_files:
                restart_activities(result)
            _write_planned(archive, planned, result, counter, folders)
            if changes_favorites:
                progress(running.Step.FAVORITES, 0, 0)
                _apply_favorites(plan, result, data_home)
            if missed is not None:
                # With the shell stopped, so it runs its layout scripts when it starts.
                progress(running.Step.MIGRATIONS, 0, 0)
                known = shortcuts.registered() if reload else None
                wanted = shortcuts.read(paths.config_home())
                try:
                    result.warnings += backup.before_scripts(watched)
                    result.warnings += migrations.replay(missed)
                finally:
                    # Also when it stops, and not cut short itself: what the scripts have
                    # done until then has to be recorded.
                    with running.quit_held():
                        backup.keep_changed()
                result.migrations_run = missed.count
                if known is not None:
                    brought_back = shortcuts.bring_back(wanted, known)
            for entry in install:
                complete = _write_entry(archive, entry, result, home, counter, folders)
                if complete and entry.command is None:
                    _register(entry, result, data_home, home)
            _write_planned(archive, added, result, counter, folders)
            change_list(plan.to_list, [], result)
            # After the update scripts, which take away shortcuts that are gone, and before
            # the shell starts: it makes the session write all shortcuts to the file.
            if changed_shortcuts and reload:
                progress(running.Step.SHORTCUTS, 0, 0)
                shortcuts.hand_over(changed_shortcuts, result, data_home, brought_back)
            elif changed_shortcuts:
                result.shortcuts = "file"
            elif brought_back:
                result.shortcuts = "login"

        # Installers run with the session back, as they do from KNewStuff: they may open a
        # terminal or restart services. Only a successful one registers the entry.
        with backup.settled():
            for entry in install:
                if entry.command is None or entry.item.name in result.incomplete:
                    continue
                progress(running.Step.INSTALLER, 0, 0, entry.item.name)
                # Installers open their own windows on top; a moment first lets the user read
                # which one comes next.
                time.sleep(installer_pause)
                if store.run_installer(entry.command):
                    # As KNewStuff does: registered once the installer returned, which for
                    # krunner-plugininstaller means its terminal opened, not that install.sh ended.
                    _register(entry, result, data_home, home)
                    result.installers_started.append(entry.item.name)
                else:
                    result.warnings.append(
                        i18n(
                            "{name}: the installer failed ({command})",
                            name=entry.item.name,
                            command=" ".join(entry.command),
                        )
                    )

        if reload and any(file_types.concerns(w.target, data_home) for w in data):
            session.update_file_types(data_home)
        if reload:
            input_methods.update(home, [w.target for w in data])
        if reload and config:
            progress(running.Step.NOTIFY, 0, 0)
            if any(item.file in session.KWIN for item, _ in config):
                result.kwin_reconfigured = session.reconfigure_kwin()
            session.reread(item.file for item, _ in config)
            for item, changes in config:
                told = session.notify(item.file, _groups(changes))
                if told and item.file not in result.notified:
                    result.notified.append(item.file)

    except BaseException as error:
        raise stopped(result, config, error) from error
    _log(result, config)
    return result


def _write_planned(
    archive: Archive,
    planned: list[tuple[DataPlan, list[DataFile]]],
    result: running.Result,
    counter: "_Counter",
    folders: "_Folders",
) -> None:
    for data_plan, writes in planned:
        if writes:
            try:
                folders.make(data_plan.root, data_plan.root)
            except UnsafeMemberError as error:  # once, not for each file in it
                result.warnings.append(
                    i18n("skipped {path}: {reason}", path=data_plan.path, reason=error)
                )
                continue
        for write in writes:
            counter.tick()
            try:
                _write_data(archive, write, data_plan.root, folders)
            except UnsafeMemberError as error:
                result.warnings.append(
                    i18n("skipped {path}: {reason}", path=write.member.path, reason=error)
                )
                continue
            result.data_files += write.is_file


def change_list(add: list[str], remove: list[str], result: running.Result) -> None:
    """What was added on the old system is so on this one as well, once it is restored, and an
    undo takes it off again. Recorded in the backup folder is only what this changes, not the
    whole list: the user may add others before the undo."""
    if not (add or remove):
        return
    config_home = paths.config_home()
    try:
        before = added_files.listed(config_home)
        left = [f for f in before if f not in remove]
        new = [f for f in add if added_files.around(f, left) is None]
        # One that is within a new one goes with it.
        after = added_files.outermost(new + left)
        if set(after) == set(before):
            return
        backup_folder.write_log(
            result.backup / "listed.json",
            {
                "removed": [f for f in before if f not in after],
                "added": [f for f in after if f not in before],
            },
        )
        file = added_files.list_file(config_home)
        if after or file.is_symlink():
            added_files.write_list(config_home, after)
        else:  # an undo leaves no empty list behind
            file.unlink()
            with contextlib.suppress(OSError):
                file.parent.rmdir()
    except (added_files.AddedFilesError, OSError) as error:
        result.warnings.append(
            i18n("the list of added files stays as it is: {reason}", reason=error)
        )


def _make_folders(
    config: list[tuple[ConfigPlan, list[KeyChange]]], result: running.Result
) -> list[tuple[ConfigPlan, list[KeyChange]]]:
    """Make the folders that settings need. Those of a folder that cannot be made are left out."""
    failed: set[Path] = set()
    for folder in dict.fromkeys(c.folder for _, changes in config for c in changes if c.folder):
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            failed.add(folder)
            reason = error.strerror or error
            result.warnings.append(
                i18n("skipped {path}: {reason}", path=paths.short(folder), reason=reason)
            )
    if not failed:
        return config
    left = [(item, [c for c in changes if c.folder not in failed]) for item, changes in config]
    return [(item, changes) for item, changes in left if changes]


def restart_activities(result: running.Result) -> None:
    """After the activities have changed, before the Plasma shell starts."""
    known = plasma.activities(paths.config_home())["ids"]
    if not session.restart_activities(known):
        result.warnings.append(
            i18n(
                "could not start the activities service again, so desktops of new activities "
                "may be missing"
            )
        )


def _file_writes(plan: Plan, warnings: list[str]) -> list[tuple[DataPlan, list[DataFile]]]:
    """What to write for each part of the plan. A file that settings of several categories name
    is written once, and not over one that has appeared since the plan was made."""
    found = []
    seen: set[Path] = set()
    for data in plan.data:
        writes = data.writes
        if data.kind is not None:
            writes = [w for w in writes if w.target not in seen]
            seen.update(w.target for w in writes)
            for write in [w for w in writes if w.status == "new" and os.path.lexists(w.target)]:
                writes.remove(write)
                reason = i18n("it has been made in the meantime")
                warnings.append(i18n("skipped {path}: {reason}", path=data.path, reason=reason))
        found.append((data, writes))
    return found


def _source(
    plan: Plan,
    archive: Archive,
    config: list[tuple[ConfigPlan, list[KeyChange]]],
    install: Sequence[StoreEntry],
) -> backup_folder.Source:
    categories = [item.category for item, _ in config]
    categories += [d.category for d in plan.data if d.writes]
    if plan.favorites is not None and plan.changes_favorites():
        categories.append(plan.favorites.category)
    return backup_folder.Source(
        file=archive.path.name,
        created=archive.meta.get("created"),
        categories=list(dict.fromkeys(categories)),
        store=bool(install),
        added=[a.path for a in plan.taken],
        color_scheme=moved_scheme.in_use(paths.config_home()),
    )


FAILURES_IN_A_ROW = 3
"""Favorite links that fail one after the other before the rest is given up: the
service is not answering, and each call waits for it with the shell stopped."""


def _apply_favorites(plan: Plan, result: running.Result, data_home: Path) -> None:
    assert plan.favorites is not None
    change_favorites(plan.favorites.remove, plan.favorites.add, result, data_home)


def change_favorites(
    remove: list[favorites.Link],
    add: list[favorites.Link],
    result: running.Result,
    data_home: Path,
    *,
    back: bool = False,
) -> None:
    """Remove and add launcher favorites. They are not files but links kept by
    kactivitymanagerd, so it is asked to change them itself while the launchers are not running.
    ``back``: for an undo.

    The changed links are written to ``favorites.json`` in the backup folder, where undo
    finds them. That happens even if this is interrupted, so undo can also turn back what
    was changed until then. A link that is already as wanted is not written there: it was
    not changed here, and undo would turn it into something it never was."""
    now = favorites.read(data_home)
    if now is not None:
        remove = [link for link in remove if link in now]
        add = [link for link in add if link not in now]
    done: dict[str, list[dict[str, str]]] = {"removed": [], "added": []}
    calls = [("removed", favorites.unlink, link) for link in remove]
    calls += [("added", favorites.link, link) for link in add]
    failed_in_a_row = 0
    try:
        for kind, call, link in calls:
            if failed_in_a_row >= FAILURES_IN_A_ROW:
                break
            # Noted before the call: if it's interrupted, the service may still change
            # the link. Should it not, undo finds it as it was and leaves it.
            done[kind].append(link.to_json())
            if call(link):
                failed_in_a_row = 0
            else:
                done[kind].pop()
                failed_in_a_row += 1
    finally:
        result.favorites_changed = len(done["removed"]) + len(done["added"])
        with running.quit_held():
            backup_folder.write_log(result.backup / "favorites.json", done)
    failed = len(calls) - result.favorites_changed
    if failed:
        result.warnings.append(
            i18np(
                "{n} launcher favorite could not be changed back (is kactivitymanagerd running?)",
                "{n} launcher favorites could not be changed back (is kactivitymanagerd running?)",
                failed,
            )
            if back
            else i18np(
                "{n} launcher favorite could not be changed (is kactivitymanagerd running?)",
                "{n} launcher favorites could not be changed (is kactivitymanagerd running?)",
                failed,
            )
        )


class _Counter:
    """Reports written files now and then, not for each of a hundred thousand icons."""

    def __init__(self, progress: running.Progress, total: int) -> None:
        self.progress, self.total, self.done = progress, total, 0

    def tick(self) -> None:
        if self.done % 250 == 0:
            self.progress(running.Step.FILES, self.done, self.total)
        self.done += 1


def _write_entry(
    archive: Archive,
    entry: StoreEntry,
    result: running.Result,
    home: Path,
    counter: _Counter,
    folders: "_Folders",
) -> bool:
    """Write the files of a bundled store entry; False if some are missing afterwards."""
    assert entry.root is not None
    try:
        folders.make(entry.root, entry.root)
    except UnsafeMemberError as error:
        result.incomplete.append(entry.item.name)
        result.warnings.append(
            i18n("{name}: not installed: {reason}", name=entry.item.name, reason=error)
        )
        return False
    for write in entry.writes:
        counter.tick()
        try:
            _write_data(archive, write, entry.root, folders)
        except UnsafeMemberError as error:
            result.warnings.append(
                i18n(
                    "{name}: skipped {path}: {reason}",
                    name=entry.item.name,
                    path=write.member.path,
                    reason=error,
                )
            )
            continue
        result.data_files += write.is_file
    if all(os.path.lexists(home / p) for p in entry.item.installed):
        return True
    result.incomplete.append(entry.item.name)
    result.warnings.append(i18n("{name}: incomplete, not installed", name=entry.item.name))
    return False


def _register(entry: StoreEntry, result: running.Result, data_home: Path, home: Path) -> None:
    store.register(data_home, entry.item, home)
    result.store_installed.append(entry.item.name)


@running.finish_on_quit
@running.one_at_a_time
def edit_files(
    paths: list[Path],
    build: Callable[[], dict[Path, bytes]],
    state_home: Path,
    *,
    reload: bool = True,
    log: dict | None = None,
) -> running.Result:
    """Change files the Plasma shell owns: stop the shell, back them up, let ``build``
    read the files afresh and return their new content, write it, start the shell."""
    result = running.Result(backup=backup_folder.named_now(state_home))
    result.planned_config_files = len(paths)
    try:
        result.backup = backup_folder.make(result.backup)
        # First: it also marks the folder as a layout change's if this stops part-way.
        (result.backup / "edit.json").write_text(json.dumps(log or {}, indent=2) + "\n")
        shell = session.plasmashell() if reload else None
        backup = backup_folder.Backup(result.backup)
        not_stopped = i18n("could not stop the Plasma shell, so the change may be overwritten")
        with running.shell_stopped(shell, result, running.quiet, not_stopped), backup.settled():
            # Once the shell is stopped: it writes these files as it exits.
            backup.copy([through_links(p) for p in paths])
            backup.save()
            for link, data in build().items():
                path = through_links(link)
                mode = path.stat().st_mode & 0o777 if path.exists() else disk.default_mode()
                path.parent.mkdir(parents=True, exist_ok=True)
                disk.atomic_write(path, data, mode)
                result.config_files.append(link.name)
    except BaseException as error:
        raise stopped(result, [], error) from error
    return result


def stopped(
    result: running.Result, config: list[tuple[ConfigPlan, list[KeyChange]]], error: BaseException
) -> running.RestoreError:
    """The error for a restore that stopped part-way. Before returning it, writes to the
    restore's backup folder which files were written (``restore.json``, ``stopped.json``).
    The same folder holds the previous file versions under ``files/``, so together they
    document how to undo the restore by hand."""
    stopped = running.RestoreError(result, error)
    result.error = str(stopped)
    try:
        if result.backup.is_dir():
            if not (
                result.config_files
                or result.data_files
                or result.removed
                or result.favorites_changed
            ):
                backup_folder.drop_unchanged(result.backup)
            _log(result, config)
            summary = {
                "error": result.error,
                "config_files_written": result.config_files,
                "config_files_planned": result.planned_config_files,
                "data_files_written": result.data_files,
                "data_files_planned": result.planned_data_files,
            }
            (result.backup / "stopped.json").write_text(json.dumps(summary, indent=2) + "\n")
    except OSError:  # if the actual disk failed; the error still reaches the user
        pass
    return stopped


def _watched(missed: migrations.Missed, state_home: Path) -> list[Path]:
    """The folders whose files a restore backs up as a whole before it runs migrations
    again: only when a ``Script=`` line may change files no ``File=`` line names. Most
    such scripts change files directly in the config folder, some in the state folder;
    their subfolders, and other folders, are too large to copy and stay as they are."""
    if missed.kconf_updaterc is None or not migrations.runs_scripts(missed):
        return []
    return [missed.kconf_updaterc.parent, state_home]


def _write_config(item: ConfigPlan, changes: list[KeyChange], never: tuple[str, ...]) -> None:
    path = through_links(item.path)
    # Read again: the shell may have written the file while it was stopped.
    new = KConfigFile(verbatim=by_qt.is_one(path))
    document = KConfigFile.read(path) if path.is_file() else new
    if item.replacement is not None:
        document = _replace_scope(document, item.replacement, item.entry, never)
        changes = [c for c in changes if c.reason != "backup"]
    for change in changes:
        if change.target is None:
            document.remove(change.group, change.key, change.locale)
        else:
            document.set(
                change.group, change.key, change.target, change.locale, expand=change.expand
            )
    mode = path.stat().st_mode & 0o777 if path.exists() else disk.default_mode()
    path.parent.mkdir(parents=True, exist_ok=True)
    disk.atomic_write(path, document.dump(), mode)


def _replace_scope(
    current: KConfigFile, replacement: KConfigFile, entry: ConfigEntry, never: tuple[str, ...]
) -> KConfigFile:
    """Everything outside the entry's groups stays; its groups come from the archive."""
    kept = [line for line in current.lines if not wants_group(entry, line.group, never)]
    if kept and kept[-1].ending == b"":
        kept[-1].raw += b"\n"
    if kept and replacement.lines and kept[-1].kind is not LineKind.BLANK:
        kept.append(Line(b"\n", LineKind.BLANK, kept[-1].group))
    return replace(current, lines=kept + list(replacement.lines))


class UnsafeMemberError(Exception):
    """An archive member would be written, or point, outside its asset directory."""


def _write_data(archive: Archive, write: DataFile, root: Path, folders: "_Folders") -> None:
    """Write one asset. Only regular files, directories and symlinks get here; hard links
    and special files are never taken from an archive (see ``Archive``)."""
    info = write.member.info
    target = write.target
    if info.isdir():
        folders.make(target, root)
        if write.as_it_is and write.status == "new":
            # Such as ~/.gnupg, which only its owner may read. Always open to the user.
            os.chmod(target, (info.mode & 0o755) | 0o700)
        return
    folders.make(target.parent, root)
    if info.issym():
        # Resolve against what is on disk now, including symlinks restored just before:
        # a lexical check alone lets a chain such as "up -> ." plus "up/x -> .." escape.
        if not write.as_it_is:
            folders.check_inside(Path(os.path.join(target.parent, info.linkname)), root)
        if target.is_symlink():
            target.unlink()
            folders.forget()  # what was checked through the old link may lead elsewhere
        elif target.exists():
            # Made by an earlier member of the same archive, such as the folder of "a/b"
            # before a link "a": the plan skips a link over what was there before, and a
            # restore never removes what it wrote.
            raise UnsafeMemberError(i18n("exists and is not a symlink"))
        os.symlink(info.linkname, target)
        return
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise UnsafeMemberError(i18n("exists and is not a regular file"))
    content = write.at_last() if write.at_last is not None else write.content
    if content is not None:
        # KDE runs an entry of the context menu only if its file is executable.
        mode = 0o644 | (info.mode & 0o111)
        disk.atomic_write(target, content, mode, sync=False)
        return
    # Group and world write bits are dropped, special bits are never taken over.
    with archive.open(info) as stream:  # streamed: a wallpaper may be big
        # With the time it has in the archive, same as tar does: a later plan then
        # sees the file is unchanged without reading it.
        disk.atomic_write(
            target, stream, (info.mode & 0o755) or 0o644, mtime=info.mtime, sync=False
        )


class _Folders:
    """Creates the folders of the files a restore writes, so that none appears outside
    the asset's folder (its root), and remembers the folders already checked: an icon
    theme has a hundred thousand files in a few hundred folders, and resolving every
    level of every path again took most of the restore's time.

    A folder once checked stays where it is: a restore never removes a folder or turns
    one into a link (``_write_data`` skips such a member). Only replacing a symbolic link
    changes where paths through it lead; then everything is checked anew."""

    def __init__(self) -> None:
        self.checked: set[Path] = set()
        self.real_roots: dict[Path, str] = {}

    def make(self, path: Path, root: Path) -> None:
        """Create ``path`` below ``root`` one level at a time, checking every existing
        level before anything is created beneath it."""
        if path in self.checked:
            return
        if root not in self.checked:
            blocked = disk.in_the_way(root)
            if blocked is not None:
                raise UnsafeMemberError(
                    i18n("{path} is no folder, or a link that leads nowhere", path=blocked)
                )
            root.mkdir(parents=True, exist_ok=True)
            self.checked.add(root)
        current = root
        for part in path.relative_to(root).parts:
            current = current / part
            if current in self.checked:
                continue
            if os.path.lexists(current):
                self.check_inside(current, root)
                if not current.is_dir():
                    raise UnsafeMemberError(i18n("{path} is not a directory", path=current))
            else:
                current.mkdir()
            self.checked.add(current)

    def check_inside(self, path: Path, root: Path) -> None:
        """Refuse a path whose real location is outside the asset's folder."""
        real_root = self.real_roots.get(root)
        if real_root is None:
            real_root = self.real_roots[root] = os.path.realpath(root)
        real = os.path.realpath(path)
        if not inside(real, real_root):
            raise UnsafeMemberError(i18n("{path} leads outside {folder}", path=path, folder=root))

    def forget(self) -> None:
        self.checked.clear()


def _groups(changes: list[KeyChange]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for change in changes:
        if change.group:
            groups.setdefault("\x1d".join(change.group), []).append(change.key)
    return groups


def _log(result: running.Result, config: list[tuple[ConfigPlan, list[KeyChange]]]) -> None:
    """``restore.json``: each changed key of the config files that were written."""
    written = set(result.config_files)
    entries = [
        {
            "file": item.file,
            "changes": [
                {
                    "group": list(c.group),
                    "key": c.key,
                    "locale": c.locale,
                    "from": c.current,
                    "to": c.target,
                    "reason": c.reason,
                }
                for c in changes
            ],
        }
        for item, changes in config
        if item.file in written
    ]
    (result.backup / "restore.json").write_text(json.dumps(entries, indent=2) + "\n")
