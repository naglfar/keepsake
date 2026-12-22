"""Carry out a restore plan.

Order: back up everything that will be touched, stop the Plasma shell (it writes its
state on exit), re-read and change the config files, write the assets, then bring the
session back and tell running applications about the changes.
"""

import contextlib
import errno
import filecmp
import functools
import json
import os
import shutil
import signal
import tempfile
import threading
import time
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import IO, Any, ParamSpec, Protocol, TypeVar

from keepsake import favourites, migrations, session, store
from keepsake.archive import Archive
from keepsake.kconfig import KConfigFile, Line, LineKind
from keepsake.manifest import ConfigEntry
from keepsake.paths import below, inside, through_links
from keepsake.plan import ConfigPlan, DataFile, KeyChange, Plan, StoreEntry
from keepsake.selection import wants_group


class Step(Enum):
    """The steps of a restore, in order, each with its share of one progress bar across
    the whole restore: writing files is by far the longest part."""

    BACK_UP = ("Backing up the files that change", 0.03)
    STOP_SHELL = ("Stopping the Plasma shell", 0.03)
    SETTINGS = ("Writing settings", 0.04)
    FILES = ("Writing files", 0.77)
    FAVOURITES = ("Updating launcher favourites", 0.02)
    MIGRATIONS = ("Bringing the restored settings up to date", 0.02)
    START_SHELL = ("Starting the Plasma shell", 0.05)
    INSTALLER = ("Starting the installer of", 0.02)
    NOTIFY = ("Telling running applications", 0.02)

    def __init__(self, label: str, share: float) -> None:
        self.label = label
        self.share = share

    @property
    def span(self) -> tuple[float, float]:
        """Where this step starts and ends on the bar, from 0 to 1."""
        steps = list(Step)
        start = sum(s.share for s in steps[: steps.index(self)])
        return start, start + self.share


class Progress(Protocol):
    """Told what a restore is doing: ``done`` of ``total`` (0 when a step cannot be
    counted); ``detail`` names what the step is about, such as an installer's entry.
    Passed by position only, so an implementation may name them as it likes."""

    def __call__(self, step: Step, done: int, total: int, detail: str = "", /) -> None: ...


# Ways to be asked to quit: Ctrl+C, a plain kill, the terminal closing.
QUIT_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def _quiet(_step: Step, _done: int, _total: int, _detail: str = "") -> None:
    pass


P = ParamSpec("P")
R = TypeVar("R")


def _finish_on_quit(function: Callable[P, R]) -> Callable[P, R]:
    """A request to quit while files are written stops the work as Ctrl+C does, so the
    ``finally`` that starts the Plasma shell again still runs; by default SIGTERM and
    SIGHUP end the process on the spot and leave the shell stopped. Requests after the
    first are ignored until the work is over, so a second Ctrl+C cannot skip the restart.

    Only the main thread receives signals; the GUI runs this in a worker and keeps
    itself open until it is done."""

    @functools.wraps(function)
    def guarded(*args: P.args, **kwargs: P.kwargs) -> R:
        if threading.current_thread() is not threading.main_thread():
            return function(*args, **kwargs)
        asked: list[int] = []

        def quit_requested(number: int, _frame: object) -> None:
            if not asked:
                asked.append(number)
                raise KeyboardInterrupt

        before = {number: signal.signal(number, quit_requested) for number in QUIT_SIGNALS}
        try:
            return function(*args, **kwargs)
        finally:
            for number, handler in before.items():
                signal.signal(number, signal.SIG_DFL if handler is None else handler)

    return guarded


@dataclass
class Result:
    backup: Path
    config_files: list[str] = field(default_factory=list)
    data_files: int = 0
    store_installed: list[str] = field(default_factory=list)
    installers_started: list[str] = field(default_factory=list)
    """Entries whose installer ran; it may still be busy in a window of its own."""
    incomplete: list[str] = field(default_factory=list)
    favourites_changed: int = 0
    migrations_run: int = 0
    plasmashell_restarted: bool = False
    kwin_reconfigured: bool = False
    notified: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    planned_config_files: int = 0
    planned_data_files: int = 0
    error: str | None = None
    """Why the restore stopped part-way; None when it ran to the end."""
    removed: list[str] = field(default_factory=list)
    """Undo: what the undone restore had created, moved into this backup."""


class RestoreError(Exception):
    """A restore that stopped part-way. ``result`` says what was written until then; the
    previous versions of those files are in ``result.backup``."""

    def __init__(self, result: Result, cause: BaseException) -> None:
        self.result = result
        self.interrupted = isinstance(cause, KeyboardInterrupt)
        super().__init__("interrupted" if self.interrupted else str(cause) or type(cause).__name__)


@_finish_on_quit
def execute(
    plan: Plan,
    archive: Archive,
    state_home: Path,
    *,
    reload: bool = True,
    install: Sequence[StoreEntry] | None = None,
    data_home: Path | None = None,
    home: Path | None = None,
    progress: Progress = _quiet,
    installer_pause: float = 0.0,
) -> Result:
    """``install`` are the bundled store entries to install; by default those the plan
    marks with ``install``. ``progress`` is told what is being done, for a progress
    display: a restore can take half a minute with the Plasma shell stopped."""
    if install is None:
        install = plan.chosen_installs
    if plan.open_decisions:
        raise ValueError("there are undecided changed defaults")

    config = [(c, plan.resolved_changes(c)) for c in plan.config]
    config = [(c, changes) for c, changes in config if changes]
    data = [w for d in plan.data for w in d.writes]
    data += [w for e in install for w in e.writes]
    home = home or Path.home()
    data_home = data_home or home / ".local/share"
    registries = [
        data_home / store.REGISTRY_FOLDER / (k + ".knsregistry")
        for k in dict.fromkeys(e.item.knsrc.removesuffix(".knsrc") for e in install)
    ]

    result = Result(backup=_backup_folder(state_home))
    result.planned_config_files, result.planned_data_files = len(config), len(data)
    try:
        progress(Step.BACK_UP, 0, 0)
        missed = plan.migrations if plan.migrations and plan.migrations.count else None
        records = [p for p in (missed.kconf_updaterc, missed.plasmashellrc) if p] if missed else []
        result.backup = _new_folder(result.backup)
        backup = _Backup(result.backup)
        # Other files first: the shell does not write them, and it is down for less time.
        backup.copy([w.target for w in data if w.status == "changed"])
        backup.new([w.target for w in data if w.status == "new"])

        changes_favourites = plan.changes_favourites()
        shell = session.plasmashell() if reload and (config or changes_favourites) else None
        counter = _Counter(progress, len(data))
        folders = _Folders()
        installed_later = registries if any(e.command for e in install) else []
        with _shell_stopped(shell, result, progress), backup.settled(installed_later):
            # Settings once the shell is stopped: it writes its state as it exits.
            settings = [c.path for c, _ in config] + registries + records
            if missed is not None:
                settings += migrations.targets(missed)
            backup.copy([through_links(p) for p in settings])
            backup.save()
            for index, (item, changes) in enumerate(config):
                progress(Step.SETTINGS, index, len(config))
                _write_config(item, changes, plan.never_groups)
                result.config_files.append(item.file)
            for data_plan in plan.data:
                if data_plan.writes:
                    try:
                        folders.make(data_plan.root, data_plan.root)
                    except UnsafeMemberError as error:  # once, not for each file in it
                        result.warnings.append(f"skipped {data_plan.path}: {error}")
                        continue
                for write in data_plan.writes:
                    counter.tick()
                    try:
                        _write_data(archive, write, data_plan.root, folders)
                    except UnsafeMemberError as error:
                        result.warnings.append(f"skipped {write.member.path}: {error}")
                        continue
                    result.data_files += 1
            if changes_favourites:
                progress(Step.FAVOURITES, 0, 0)
                _apply_favourites(plan, result, data_home)
            if missed is not None:
                # With the shell stopped, so it runs its layout scripts when it starts.
                progress(Step.MIGRATIONS, 0, 0)
                watched = _watched(missed, state_home)
                try:
                    result.warnings += backup.snapshot(watched)
                    result.warnings += migrations.replay(missed)
                finally:
                    # Also when it stops, and not cut short itself: what the scripts have
                    # done until then has to be recorded.
                    with _quit_held():
                        backup.keep_changed()
                result.migrations_run = missed.count
            for entry in install:
                complete = _write_entry(archive, entry, result, home, counter, folders)
                if complete and entry.command is None:
                    _register(entry, result, data_home, home)

        # Installers run with the session back, as they do from KNewStuff: they may open a
        # terminal or restart services. Only a successful one registers the entry.
        with backup.settled():
            for entry in install:
                if entry.command is None or entry.item.name in result.incomplete:
                    continue
                progress(Step.INSTALLER, 0, 0, entry.item.name)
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
                        f"{entry.item.name}: the installer failed ({' '.join(entry.command)})"
                    )

        if reload and config:
            progress(Step.NOTIFY, 0, 0)
            if any(item.file == "kwinrc" for item, _ in config):
                result.kwin_reconfigured = session.reconfigure_kwin()
            for item, changes in config:
                if session.notify(item.file, _groups(changes)):
                    result.notified.append(item.file)

    except BaseException as error:
        raise _stopped(result, config, error) from error
    _log(result, config)
    return result


@contextlib.contextmanager
def _shell_stopped(
    shell: session.Shell | None,
    result: Result,
    progress: Progress,
    otherwise: str = "panels may need a re-login",
) -> Generator[None, None, None]:
    """Stops Plasma shell for the block and restarts it afterwards, also when the block
    fails or the stop itself is interrupted. If it does not stop, a warning says so, and
    what may happen ``otherwise``."""
    if shell is None:
        yield
        return
    try:
        progress(Step.STOP_SHELL, 0, 0)
        if not session.stop_plasmashell(shell):
            result.warnings.append(f"could not stop the Plasma shell; {otherwise}")
        yield
    finally:
        progress(Step.START_SHELL, 0, 0)
        with _quit_held():
            result.plasmashell_restarted = session.start_plasmashell(shell)
        if not result.plasmashell_restarted:
            result.warnings.append("could not start the Plasma shell again")


@contextlib.contextmanager
def _quit_held() -> Generator[None, None, None]:
    """A request to quit that arrives in the block waits until it is over, and is then
    handled as usual: starting the shell again must not be cut short. Held by a handler
    that only notes it; an ignored signal would be inherited by a shell started here."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    held: list[int] = []
    before = {n: signal.signal(n, lambda number, _: held.append(number)) for n in QUIT_SIGNALS}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
        if held:
            signal.raise_signal(held[0])


FAILURES_IN_A_ROW = 3
"""Favourite links that fail one after the other before the rest is given up: the
service is not answering, and each call waits for it with the shell stopped."""


def _apply_favourites(plan: Plan, result: Result, data_home: Path) -> None:
    assert plan.favourites is not None
    _change_favourites(plan.favourites.remove, plan.favourites.add, result, data_home, "changed")


def _change_favourites(
    remove: list[favourites.Link],
    add: list[favourites.Link],
    result: Result,
    data_home: Path,
    what: str,
) -> None:
    """Remove and add launcher favourites. They are not files but links kept by
    kactivitymanagerd, so it is asked to change them itself while the launchers are not running.

    The changed links are written to ``favourites.json`` in the backup folder, where undo
    finds them. That happens even if this is interrupted, so undo can also turn back what
    was changed until then. A link that is already as wanted is not written there: it was
    not changed here, and undo would turn it into something it never was."""
    now = favourites.read(data_home)
    if now is not None:
        remove = [link for link in remove if link in now]
        add = [link for link in add if link not in now]
    done: dict[str, list[dict[str, str]]] = {"removed": [], "added": []}
    calls = [("removed", favourites.unlink, link) for link in remove]
    calls += [("added", favourites.link, link) for link in add]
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
        result.favourites_changed = len(done["removed"]) + len(done["added"])
        with _quit_held():
            _write_log(result.backup / "favourites.json", done)
    failed = len(calls) - result.favourites_changed
    if failed:
        result.warnings.append(
            f"launcher favourites that could not be {what}: {failed} "
            "(is kactivitymanagerd running?)"
        )


class _Counter:
    """Reports written files now and then, not for each of a hundred thousand icons."""

    def __init__(self, progress: Progress, total: int) -> None:
        self.progress, self.total, self.done = progress, total, 0

    def tick(self) -> None:
        if self.done % 250 == 0:
            self.progress(Step.FILES, self.done, self.total)
        self.done += 1


def _write_entry(
    archive: Archive,
    entry: StoreEntry,
    result: Result,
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
        result.warnings.append(f"{entry.item.name}: not installed: {error}")
        return False
    for write in entry.writes:
        counter.tick()
        try:
            _write_data(archive, write, entry.root, folders)
        except UnsafeMemberError as error:
            result.warnings.append(f"{entry.item.name}: skipped {write.member.path}: {error}")
            continue
        result.data_files += 1
    if all((home / p).exists() or (home / p).is_symlink() for p in entry.item.installed):
        return True
    result.incomplete.append(entry.item.name)
    result.warnings.append(f"{entry.item.name}: incomplete, not installed")
    return False


def _register(entry: StoreEntry, result: Result, data_home: Path, home: Path) -> None:
    store.register(data_home, entry.item, home)
    result.store_installed.append(entry.item.name)


@_finish_on_quit
def edit_files(
    paths: list[Path],
    build: Callable[[], dict[Path, bytes]],
    state_home: Path,
    *,
    reload: bool = True,
    log: dict | None = None,
) -> Result:
    """Change files the Plasma shell owns: stop the shell, back them up, let ``build``
    read the files afresh and return their new content, write it, start the shell."""
    result = Result(backup=_backup_folder(state_home))
    result.planned_config_files = len(paths)
    try:
        result.backup = _new_folder(result.backup)
        # First: it also marks the folder as a layout change's if this stops part-way.
        (result.backup / "edit.json").write_text(json.dumps(log or {}, indent=2) + "\n")
        shell = session.plasmashell() if reload else None
        backup = _Backup(result.backup)
        otherwise = "the change may be overwritten"
        with _shell_stopped(shell, result, _quiet, otherwise), backup.settled():
            # Once the shell is stopped: it writes these files as it exits.
            backup.copy([through_links(p) for p in paths])
            backup.save()
            for link, data in build().items():
                path = through_links(link)
                mode = path.stat().st_mode & 0o777 if path.exists() else _default_mode()
                path.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write(path, data, mode)
                result.config_files.append(link.name)
    except BaseException as error:
        raise _stopped(result, [], error) from error
    return result


def _stopped(
    result: Result, config: list[tuple[ConfigPlan, list[KeyChange]]], error: BaseException
) -> RestoreError:
    """The error for a restore that stopped part-way. Before returning it, writes to the
    restore's backup folder which files were written (``restore.json``, ``stopped.json``).
    The same folder holds the previous file versions under ``files/``, so together they
    document how to undo the restore by hand."""
    stopped = RestoreError(result, error)
    result.error = str(stopped)
    try:
        if result.backup.is_dir():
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


def _backup_folder(state_home: Path) -> Path:
    """Where a restore keeps the earlier versions of what it changes: named by the time."""
    return state_home / "keepsake" / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S")


def _new_folder(folder: Path) -> Path:
    """``folder``, made now, or ``folder-2`` and so on if a restore in the same second
    already made it. A backup is never mixed into another one: that would replace its
    earlier versions with versions already restored."""
    folder.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    base, number = folder, 1
    while True:
        try:
            folder.mkdir(mode=0o700)
            return folder
        except FileExistsError:
            number += 1
            folder = base.with_name(f"{base.name}-{number}")


class _Backup:
    """What a restore needs to be undone, in its backup folder: ``files/`` holds a copy of
    each file it changes, as it was; ``absent.json`` lists the paths it may create, which
    did not exist before and go again to undo it. Every file and folder is listed, also the
    thousands of an icon theme: only so can undo tell them from what the user has added to
    the same folders since."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.absent: list[Path] = []
        self.seen: set[Path] = set()
        self.taken: list[Path] = []
        """What ``snapshot()`` copied: files, links and the files these lead to."""
        self.watched: dict[Path, set[Path]] = {}
        """The folders ``snapshot()`` looked at, and the files and links it found there."""

    def copy(self, paths: Sequence[Path]) -> None:
        """Back up files about to be changed; those that do not exist yet count as new."""
        for path in paths:
            if path in self.seen:
                continue
            self.seen.add(path)
            # lexists: a symbolic link is copied as a link, also one that leads nowhere.
            if not os.path.lexists(path):
                self._add_absent(path)
                continue
            copy = self.folder / "files" / path.relative_to(path.anchor)
            copy.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(path, copy, follow_symlinks=False)
            except BaseException:
                # No copy at all, rather than half of one that undo would put back.
                self.seen.discard(path)
                copy.unlink(missing_ok=True)
                raise

    def new(self, paths: Sequence[Path]) -> None:
        """Paths about to be created, as the plan has them. What has appeared since the plan
        was made is no longer new: a file is backed up as one that changes, a folder stays
        out of ``absent.json``, so undo leaves it and what else is in it alone."""
        for path in paths:
            if path not in self.seen and (path.is_symlink() or not path.is_dir()):
                self.copy([path])

    def _add_absent(self, path: Path) -> None:
        """List ``path``, and the folders above it that have to be made for it."""
        self.absent.append(path)
        for folder in path.parents:
            if folder in self.seen or os.path.lexists(folder):
                break
            self.seen.add(folder)
            self.absent.append(folder)

    def snapshot(self, folders: Sequence[Path]) -> list[str]:
        """Back up every file directly in ``folders`` that is not backed up yet, before
        something runs that may change any of them; ``keep_changed()`` then drops the
        copies of those it left alone. Of a link, both are backed up: the link, which may
        be replaced by a file, and the file it leads to, which may be changed through it.

        A file that may not be read is left out, with a warning: the restore goes on, only
        undo cannot put that file back. Any other failure, such as a full disk, is raised:
        nothing may run that changes files without a copy. Returns the warnings."""
        # All of them before the first is copied: if copying is cut short, those not
        # reached yet must not look like new ones.
        self.watched = {folder: set(_files_in(folder)) for folder in folders}
        warnings = []
        for found in sorted(set().union(*self.watched.values())):
            is_file_link = found.is_symlink() and not found.is_dir()
            for path in (found, through_links(found)) if is_file_link else (found,):
                if path in self.seen:
                    continue
                try:
                    self.copy([path])
                except PermissionError as error:
                    warnings.append(
                        f"could not back up {path} before running update scripts "
                        f"({error.strerror or error}); undo cannot put it back"
                    )
                else:
                    self.taken.append(path)
        return warnings

    def keep_changed(self) -> None:
        """After ``snapshot()``: list the files that have appeared in its folders, and drop
        the copies of what is still as it was. Undo would otherwise put back files that
        were never touched, over what the user has changed in them since."""
        for folder, before in self.watched.items():
            self.absent += [p for p in _files_in(folder) if p not in before | self.seen]
        self.save()
        for path in self.taken:
            copy = self.folder / "files" / path.relative_to(path.anchor)
            with contextlib.suppress(OSError):  # one that cannot be read now: keep the copy
                if _same(copy, path):
                    copy.unlink()
                    os.removedirs(copy.parent)  # only while empty

    @contextlib.contextmanager
    def settled(self, later: Sequence[Path] = ()) -> Generator[None, None, None]:
        """Drop from ``absent.json`` what does not exist after the block, except what is
        only made ``later``. A restore may leave out paths it could have made, or stop
        before them; an application that makes one of them afterwards would lose it to
        undo. So this ends before the Plasma shell runs again, as it makes files too."""
        try:
            yield
        finally:
            # If it fails (a full disk), the longer list stays: that is still usable.
            with contextlib.suppress(OSError), _quit_held():
                made = [
                    path
                    for path in self.absent
                    if os.path.lexists(path) or any(inside(p, path) for p in later)
                ]
                if made != self.absent:
                    self.absent = made
                    self.save()

    def save(self) -> None:
        listed = [str(p) for p in self.absent]
        _write_log(self.folder / "absent.json", listed)


def _write_log(path: Path, content: Any) -> None:
    """Write a file undo needs, whole or not at all: on a full disk the one before stays."""
    _atomic_write(path, (json.dumps(content, indent=2) + "\n").encode(), 0o600)


def _watched(missed: migrations.Missed, state_home: Path) -> list[Path]:
    """The folders whose files a restore backs up as a whole before it runs migrations
    again: only when a ``Script=`` line may change files no ``File=`` line names. Most
    such scripts change files directly in the config folder, some in the state folder;
    their subfolders, and other folders, are too large to copy and stay as they are."""
    if missed.kconf_updaterc is None or not migrations.runs_scripts(missed):
        return []
    return [missed.kconf_updaterc.parent, state_home]


def _files_in(folder: Path) -> list[Path]:
    """The files and links directly in ``folder``; none if it cannot be read."""
    try:
        return sorted(p for p in folder.iterdir() if p.is_symlink() or p.is_file())
    except OSError:
        return []


def _same(copy: Path, path: Path) -> bool:
    """Whether ``path`` is as its ``copy`` from before: the same link, or the same bytes."""
    if copy.is_symlink() or path.is_symlink():
        return copy.is_symlink() and path.is_symlink() and os.readlink(copy) == os.readlink(path)
    return path.is_file() and filecmp.cmp(copy, path, shallow=False)


def _write_config(item: ConfigPlan, changes: list[KeyChange], never: tuple[str, ...]) -> None:
    path = through_links(item.path)
    # Read again: the shell may have written the file while it was stopped.
    document = KConfigFile.read(path) if path.is_file() else KConfigFile()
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
    mode = path.stat().st_mode & 0o777 if path.exists() else _default_mode()
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, document.dump(), mode)


def _replace_scope(
    current: KConfigFile, replacement: KConfigFile, entry: ConfigEntry, never: tuple[str, ...]
) -> KConfigFile:
    """Everything outside the entry's groups stays; its groups come from the archive."""
    kept = [line for line in current.lines if not wants_group(entry, line.group, never)]
    if kept and kept[-1].ending == b"":
        kept[-1].raw += b"\n"
    if kept and replacement.lines and kept[-1].kind is not LineKind.BLANK:
        kept.append(Line(b"\n", LineKind.BLANK, kept[-1].group))
    return KConfigFile(lines=kept + list(replacement.lines), immutable=current.immutable)


class UnsafeMemberError(Exception):
    """An archive member would be written, or point, outside its asset directory."""


def _write_data(archive: Archive, write: DataFile, root: Path, folders: "_Folders") -> None:
    """Write one asset. Only regular files, directories and symlinks get here; hard links
    and special files are never taken from an archive (see ``Archive``)."""
    info = write.member.info
    target = write.target
    if info.isdir():
        folders.make(target, root)
        return
    folders.make(target.parent, root)
    if info.issym():
        # Resolve against what is on disk now, including symlinks restored just before:
        # a lexical check alone lets a chain such as "up -> ." plus "up/x -> .." escape.
        folders.check_inside(Path(os.path.join(target.parent, info.linkname)), root)
        if target.is_symlink():
            target.unlink()
            folders.forget()  # what was checked through the old link may lead elsewhere
        elif target.exists():
            # Made by an earlier member of the same archive, such as the folder of "a/b"
            # before a link "a": the plan skips a link over what was there before, and a
            # restore never removes what it wrote.
            raise UnsafeMemberError("exists and is not a symlink")
        os.symlink(info.linkname, target)
        return
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise UnsafeMemberError("exists and is not a regular file")
    # Group and world write bits are dropped, special bits are never taken over.
    with archive.open(info) as content:  # streamed: a wallpaper may be big
        # With the time it has in the archive, same as tar does: a later plan then
        # sees the file is unchanged without reading it.
        _atomic_write(target, content, (info.mode & 0o755) or 0o644, mtime=info.mtime, sync=False)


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
            blocked = _in_the_way(root)
            if blocked is not None:
                raise UnsafeMemberError(f"{blocked} is no folder, or a link that leads nowhere")
            root.mkdir(parents=True, exist_ok=True)
            self.checked.add(root)
        current = root
        for part in path.relative_to(root).parts:
            current = current / part
            if current in self.checked:
                continue
            if current.exists() or current.is_symlink():
                self.check_inside(current, root)
                if not current.is_dir():
                    raise UnsafeMemberError(f"{current} is not a directory")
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
            raise UnsafeMemberError(f"{path} leads outside {root}")

    def forget(self) -> None:
        self.checked.clear()


def _in_the_way(folder: Path) -> Path | None:
    """What keeps ``folder`` from being made or used: a file, or a link that leads nowhere,
    in its place or in that of a folder above it. None if nothing does."""
    for path in (folder, *folder.parents):
        if os.path.lexists(path):
            return None if path.is_dir() else path
    return None


def _atomic_write(
    path: Path,
    data: bytes | IO[bytes],
    mode: int,
    *,
    mtime: float | None = None,
    sync: bool = True,
) -> None:
    """Write to a new file beside ``path`` and put it in its place. ``sync``: on the disk
    first; data files (a hundred thousand icons) go without, their loss is no harm."""
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            if isinstance(data, bytes):
                handle.write(data)
            else:
                shutil.copyfileobj(data, handle)
            if sync:
                handle.flush()
                os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        if mtime is not None:
            os.utime(temporary, (time.time(), mtime))
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _default_mode() -> int:
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def _groups(changes: list[KeyChange]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for change in changes:
        if change.group:
            groups.setdefault("\x1d".join(change.group), []).append(change.key)
    return groups


def _log(result: Result, config: list[tuple[ConfigPlan, list[KeyChange]]]) -> None:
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


# -- undo ---------------------------------------------------------------------------------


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
    favourites: dict[str, list[dict[str, str]]] | None = None
    """``favourites.json``: the launcher favourites it removed and added."""
    outside: list[Path] = field(default_factory=list)
    """Files that cannot be put back: they are outside the home folder, reached through a
    link in it, and their folder is gone (a disk that is not mounted, say). Undo makes no
    folders there."""

    warnings: list[str] = field(default_factory=list)
    """What cannot be undone: the backup folder is damaged, or something is in the way."""

    def empty(self) -> bool:
        changes = self.favourites and (self.favourites["removed"] or self.favourites["added"])
        return not (self.put_back or self.remove or changes)


def backups(state_home: Path) -> list[Path]:
    """The backup folders of restores, layout changes and undos, the latest last."""
    folder = state_home / "keepsake" / "backups"
    if not folder.is_dir():
        return []

    def order(path: Path) -> tuple[str, int]:
        # 20261221-101500, and 20261221-101500-2 for a second one in the same second.
        day, _, rest = path.name.partition("-")
        time, _, number = rest.partition("-")
        return f"{day}-{time}", int(number) if number.isdigit() else 1

    return sorted((p for p in folder.iterdir() if p.is_dir()), key=order)


def _undid(folder: Path) -> Path | None:
    """The backup folder an undo took back, if ``folder`` is the backup of an undo."""
    undid = _undo_log(folder).get("undid")
    return Path(undid) if isinstance(undid, str) else None


def _undo_log(folder: Path) -> dict:
    """The ``undo.json`` of an undo's backup folder; empty for other folders."""
    try:
        log = json.loads((folder / "undo.json").read_text())
    except (OSError, ValueError):
        return {}
    return log if isinstance(log, dict) else {}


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
    plan.warnings.append(f"{path} is damaged: new files cannot be told from others and stay")
    return set()


def _changed_favourites(folder: Path, plan: UndoPlan) -> dict[str, list[dict[str, str]]] | None:
    """The launcher favourites a restore changed, from ``favourites.json``."""
    path = folder / "favourites.json"
    if not path.exists():
        return None
    try:
        recorded = json.loads(path.read_text())
        for raw in [*recorded["removed"], *recorded["added"]]:
            favourites.Link.from_json(raw)
        return recorded
    except (OSError, ValueError, KeyError, TypeError):
        plan.warnings.append(f"{path} is damaged: launcher favourites stay as they are")
        return None


def plan_latest_undo(state_home: Path, home: Path) -> UndoPlan | None:
    """What undoing the latest restore, layout change or undo would do; None if there was
    none. Runs that stopped are looked at more closely:

    - An undo that stopped is not what the user wants undone: they want it finished, so
      this is the plan for what it was taking back.
    - One that stopped before it changed anything has nothing to undo and is passed over;
      it would hide the restore before it."""
    latest = None
    for folder in reversed(backups(state_home)):
        undid = _undid(folder) if (folder / "stopped.json").is_file() else None
        plan = plan_undo(undid if undid is not None and undid.is_dir() else folder, home)
        if not plan.empty() or plan.warnings:
            return plan
        latest = latest or plan
    return latest


def plan_undo(folder: Path, home: Path) -> UndoPlan:
    """Read what undoing the restore whose backup is ``folder`` would do."""
    plan = UndoPlan(folder, links_made={Path(p) for p in _undo_log(folder).get("links", [])})
    files = folder / "files"
    for current, folders, names in os.walk(files):
        place = Path("/") / Path(current).relative_to(files)
        if not folders and not names:  # an empty folder
            if not os.path.lexists(place) and (inside(place, home) or place.parent.is_dir()):
                plan.put_back.append((Path(current), place))
            continue
        # Links to folders were saved as links: put back as such, not walked into.
        names += [n for n in folders if os.path.islink(os.path.join(current, n))]
        if names and not inside(place, home) and not place.is_dir():
            plan.outside += [place / name for name in names]
            continue
        blocked = _in_the_way(place)
        if names and blocked is not None:
            plan.warnings.append(f"{blocked} is no folder any more; what was in it is in {current}")
            continue
        for name in names:
            copy, target = Path(current, name), place / name
            if target.is_dir() and not target.is_symlink():
                plan.warnings.append(f"{target} is a folder now; the earlier file is {copy}")
            else:
                plan.put_back.append((copy, target))
    plan.put_back.sort(key=lambda pair: pair[1])
    created = _created(folder, plan)
    for listed in sorted(created):
        if os.path.dirname(listed) in created or not os.path.lexists(listed):
            continue  # looked at with its folder, or removed since
        _sort_created(listed, created, plan)
    plan.favourites = _changed_favourites(folder, plan)
    return plan


def _sort_created(path: str, created: set[str], plan: UndoPlan) -> bool:
    """Sort what is at ``path`` now into ``plan.remove`` and ``plan.left``, by whether the
    restore created it. Whether all of it goes: then it is listed as one, not each file."""
    if path not in created:
        plan.left.append(Path(path))
        return False
    if os.path.isdir(path) and not os.path.islink(path):
        before = len(plan.remove)
        try:
            with os.scandir(path) as entries:
                inside_it = sorted(entry.path for entry in entries)
        except OSError:  # not readable: what is in it is not known
            plan.left.append(Path(path))
            return False
        # A list, not a generator: every entry has to be looked at.
        if not all([_sort_created(entry, created, plan) for entry in inside_it]):
            return False
        del plan.remove[before:]
    plan.remove.append(Path(path))
    return True


@_finish_on_quit
def undo(
    plan: UndoPlan,
    state_home: Path,
    *,
    data_home: Path,
    reload: bool = True,
    progress: Progress = _quiet,
) -> Result:
    """Put back the earlier versions of what a restore changed, take away what it created,
    and turn its launcher favourites back. Its own backup folder holds what it changes, in
    the same form, so an undo can be undone in turn; what it takes away is moved there."""
    result = Result(backup=_backup_folder(state_home))
    result.planned_config_files = len(plan.put_back)
    try:
        result.backup = _new_folder(result.backup)
        links = [str(target) for copy, target in plan.put_back if copy.is_symlink()]
        log = {"undid": str(plan.folder), "links": links}
        (result.backup / "undo.json").write_text(json.dumps(log) + "\n")
        shell = session.plasmashell() if reload else None
        backup = _Backup(result.backup)
        with _shell_stopped(shell, result, progress), backup.settled():
            # Once the shell is stopped: it writes its state as it exits.
            progress(Step.BACK_UP, 0, 0)
            put_back = [(c, t, _where_to_put(c, t, plan.links_made)) for c, t in plan.put_back]
            backup.copy([where for _, _, where in put_back])
            backup.save()
            registries = data_home / store.REGISTRY_FOLDER
            for index, (copy, target, where) in enumerate(put_back):
                progress(Step.SETTINGS, index, len(put_back))
                # As with a restore, data files go without; the store's registries do not.
                is_data = below(where, data_home) and not below(where, registries)
                _put_back(copy, where, sync=not is_data)
                result.config_files.append(str(target))
            for target in plan.remove:
                _move_into(target, result.backup)
                result.removed.append(str(target))
            if plan.favourites is not None:
                progress(Step.FAVOURITES, 0, 0)
                _turn_back_favourites(plan.favourites, result, data_home)
        if reload and result.config_files:
            progress(Step.NOTIFY, 0, 0)
            _notify_undone(plan.folder, result)
    except BaseException as error:
        raise _stopped(result, [], error) from error
    return result


def _move_into(path: Path, backup: Path) -> None:
    """Move a file or folder into a backup folder's ``files/``. From another disk it has to
    be copied: first beside ``files/``, so that a copy cut short never gets there, where
    undo would put it back; the original goes only after that."""
    kept = backup / "files" / path.relative_to(path.anchor)
    kept.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(path, kept)
        return
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
    is_folder = path.is_dir() and not path.is_symlink()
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
    if target in links_made or copy.is_symlink():
        return target
    if target.is_symlink() and target.is_file():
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
        _atomic_write(target, handle, found.st_mode & 0o777, mtime=found.st_mtime, sync=sync)


def _turn_back_favourites(
    recorded: dict[str, list[dict[str, str]]], result: Result, data_home: Path
) -> None:
    """Unlink what the restore added, link again what it removed; logged as a restore is."""
    added = [favourites.Link.from_json(raw) for raw in recorded.get("added", [])]
    removed = [favourites.Link.from_json(raw) for raw in recorded.get("removed", [])]
    _change_favourites(added, removed, result, data_home, "changed back")


def _notify_undone(folder: Path, result: Result) -> None:
    """Tell running applications about the keys the restore had changed (its
    ``restore.json``), as the restore itself did."""
    entries = _restore_log(folder)
    # By the log too: a link may lead to a file of another name.
    files = {Path(p).name for p in result.config_files} | {entry["file"] for entry in entries}
    if "kwinrc" in files:
        result.kwin_reconfigured = session.reconfigure_kwin()
    for entry in entries:
        groups: dict[str, list[str]] = {}
        for change in entry.get("changes", []):
            if change.get("group"):
                groups.setdefault("\x1d".join(change["group"]), []).append(change["key"])
        if session.notify(entry["file"], groups):
            result.notified.append(entry["file"])


def _restore_log(folder: Path) -> list[dict]:
    """The ``restore.json`` that names the keys an undo from ``folder`` changes. An undo
    of an undo changes the keys of the restore it took back: its ``undo.json`` leads
    there. A layout change has none; it changes only files of the Plasma shell, which is
    started again anyway."""
    seen = set()
    while (undid := _undid(folder)) is not None and folder not in seen:
        seen.add(folder)
        folder = undid
    try:
        entries = json.loads((folder / "restore.json").read_text())
    except (OSError, ValueError):
        return []
    return entries if isinstance(entries, list) else []
