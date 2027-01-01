"""The backup folder of a restore, a layout change or an undo: what undo needs.

One is made for each run, ``~/.local/state/keepsake/backups/<time>/``, and holds:

- ``run.json``: a number that says in which order the folders were made;
- ``files/``: a copy of every file the run changed or took away, as it was before;
- ``absent.json``: the paths it created;
- ``favorites.json``: the launcher favorites it changed, if any;
- ``listed.json``: what it changed in the list of files the user has added, if anything;
- ``restore.json``: each settings key a restore changed, to tell applications;
- ``source.json``: which backup a restore was from, and what of it was restored;
- ``edit.json`` or ``undo.json``: marks the folder as a layout change's or an undo's;
- ``stopped.json``: how far it got, if it stopped part-way."""

import contextlib
import filecmp
import json
import os
import shutil
from collections.abc import Generator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from keepsake import disk, folder_view, running
from keepsake.i18n import i18n
from keepsake.paths import inside, is_real_folder, through_links


def all_in(state_home: Path) -> Path:
    """The folder that holds them all; missing before the first restore."""
    return state_home / "keepsake" / "backups"


def make_all_in(state_home: Path) -> Path:
    """``all_in()``, made if it is missing."""
    folder = all_in(state_home)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


def named_now(state_home: Path) -> Path:
    """Where a restore keeps the earlier versions of what it changes: named by the time, with
    ``-2`` and so on if one was made in the same second. Never that one: a run that is cut off
    before it has made its own folder would be noted there as stopped."""
    base = all_in(state_home) / datetime.now().strftime("%Y%m%d-%H%M%S")
    folder, number = base, 1
    while folder.exists():
        number += 1
        folder = base.with_name(f"{base.name}-{number}")
    return folder


def make(folder: Path) -> Path:
    """``folder``, made now, or ``folder-2`` and so on if a restore in the same second
    already made it. A backup is never mixed into another one: that would replace its
    earlier versions with versions already restored."""
    folder.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    run = 1 + max((_run_number(p) for p in folder.parent.iterdir()), default=0)
    base, number = folder, 1
    while True:
        try:
            folder.mkdir(mode=0o700)
            break
        except FileExistsError:
            number += 1
            folder = base.with_name(f"{base.name}-{number}")
    write_log(folder / "run.json", {"number": run})
    return folder


def _run_number(folder: Path) -> int:
    """The number in ``run.json``; 0 if there is none that can be read."""
    try:
        number = json.loads((folder / "run.json").read_text())["number"]
    except (OSError, ValueError, LookupError, TypeError):
        return 0
    return number if type(number) is int and number > 0 else 0


def order(folder: Path) -> tuple[int, str, int]:
    """To sort backup folders by when they were made. Not by their names: those have the local
    time, which jumps back with the end of summer time, on a journey, or when the clock is
    set. Then an undo would seem older than the restore it took back."""
    # 20261221-101500, and 20261221-101500-2 for a second one in the same second.
    day, _, rest = folder.name.partition("-")
    time, _, number = rest.partition("-")
    return _run_number(folder), f"{day}-{time}", int(number) if number.isdigit() else 1


def backups(state_home: Path) -> list[Path]:
    """The backup folders of restores, layout changes and undos, the latest last."""
    folder = all_in(state_home)
    if not folder.is_dir():
        return []

    return sorted((p for p in folder.iterdir() if p.is_dir()), key=order)


def undid(folder: Path) -> Path | None:
    """The backup folder an undo took back, if ``folder`` is the backup of an undo."""
    undid = undo_log(folder).get("undid")
    return beside(folder, undid) if isinstance(undid, str) else None


def beside(folder: Path, recorded: str) -> Path:
    """Another backup folder that ``folder`` names: the one next to it, if there is one.
    The recorded path is from when it was written; the backups may have been moved."""
    path = Path(recorded)
    here = folder.parent / path.name
    return here if here.is_dir() else path


def undo_log(folder: Path) -> dict:
    """The ``undo.json`` of an undo's backup folder; empty for other folders."""
    try:
        log = json.loads((folder / "undo.json").read_text())
    except (OSError, ValueError):
        return {}
    return log if isinstance(log, dict) else {}


def copy_of(path: Path, folder: Path) -> Path:
    """Where the backup folder keeps its copy of ``path``."""
    return folder / "files" / path.relative_to(path.anchor)


def write_log(path: Path, content: Any) -> None:
    """Write a file undo needs, whole or not at all: on a full disk the one before stays."""
    disk.atomic_write(path, (json.dumps(content, indent=2) + "\n").encode(), 0o600)


@dataclass(frozen=True)
class Source:
    """The backup a restore was from, to tell one restore from another later."""

    file: str
    """Its name, without the folder: the file may be anywhere by now, or gone."""
    created: str | None
    """When it was made, in UTC."""
    categories: list[str]
    """The ids of those the restore was to change something in."""
    store: bool
    """Whether it was to install entries of the KDE Store."""
    color_scheme: str | None = None
    """The one that applied before, as Plasma may move its name (moved_scheme.py)."""
    added: list[str] = field(default_factory=list)
    """Files and folders the user had added to the backup (added_files.py)."""


def write_source(folder: Path, source: Source) -> None:
    write_log(folder / "source.json", asdict(source))


def source(folder: Path) -> Source | None:
    """The backup a restore was from. None for a layout change, and if the file is damaged:
    it only helps the user to choose, undo does not need it."""
    try:
        log = json.loads((folder / "source.json").read_text())
        file, created, categories = log["file"], log["created"], log["categories"]
        if (
            isinstance(file, str)
            and isinstance(created, str | None)
            and isinstance(categories, list)
            and all(isinstance(c, str) for c in categories)
        ):
            scheme = log.get("color_scheme")  # not before 1.0.0
            scheme = scheme if isinstance(scheme, str) else None
            added = log.get("added")  # not before 1.0.0
            added = [p for p in added if isinstance(p, str)] if isinstance(added, list) else []
            return Source(file, created, categories, bool(log["store"]), scheme, added)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


class Backup:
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
        self.scripts_ran = False

    def copy(self, paths: Sequence[Path]) -> None:
        """Back up files about to be changed; those that do not exist yet count as new."""
        for path in paths:
            if path in self.seen:
                continue
            self.seen.add(path)
            if folder_view.is_it(path):
                folder_view.into_file(path)
            # lexists: a symbolic link is copied as a link, also one that leads nowhere.
            if not os.path.lexists(path):
                self._add_absent(path)
                continue
            copy = copy_of(path, self.folder)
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
        self.copy([path for path in paths if not is_real_folder(path)])

    def _add_absent(self, path: Path) -> None:
        """List ``path``, and the folders above it that have to be made for it."""
        self.absent.append(path)
        for folder in path.parents:
            if folder in self.seen or os.path.lexists(folder):
                break
            self.seen.add(folder)
            self.absent.append(folder)

    @contextlib.contextmanager
    def prepared(
        self, settings: Sequence[Path], folders: Sequence[Path]
    ) -> Generator[None, None, None]:
        """Back up ``settings``, which the block changes, and already take the snapshot of
        ``folders``, for update scripts that run at its end. With all copies made before
        anything is written, a full disk is noticed while nothing has changed."""
        self.scripts_ran = False
        try:
            self.copy(settings)
            self.save()
            self.snapshot(folders)
            yield
        finally:
            if not self.scripts_ran:  # then the snapshot has nothing to say
                with running.quit_held():
                    self._drop(self.taken)

    def before_scripts(self, folders: Sequence[Path]) -> list[str]:
        """Bring the snapshot up to date right before the scripts run: what applications
        have changed since it was taken is not the scripts' doing. Returns warnings."""
        self.scripts_ran = True
        return self.snapshot(folders)

    def snapshot(self, folders: Sequence[Path]) -> list[str]:
        """Back up every file directly in ``folders`` that is not backed up yet, before
        something runs that may change any of them; ``keep_changed()`` then drops the
        copies of those it left alone. Taken again, it renews the copies of files that have
        changed since. Of a link, both are backed up: the link, which may
        be replaced by a file, and the file it leads to, which may be changed through it.

        A file that may not be read is left out, with a warning: the restore goes on, only
        undo cannot put that file back. Any other failure, such as a full disk, is raised:
        nothing may run that changes files without a copy. Returns the warnings."""
        # All of them before the first is copied: if copying is cut short, those not
        # reached yet must not look like new ones.
        self.watched = {folder: set(_files_in(folder)) for folder in folders}
        outdated = [path for path in self.taken if not _unchanged(path, self.folder)]
        self._drop(outdated)
        self.taken = [path for path in self.taken if path not in outdated]
        self.seen -= set(outdated)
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
                        i18n(
                            "could not back up {path} before running update scripts ({reason}), "
                            "so undo cannot put it back",
                            path=path,
                            reason=error.strerror or error,
                        )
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
        self._drop([path for path in self.taken if _unchanged(path, self.folder)])

    def _drop(self, paths: Sequence[Path]) -> None:
        for path in paths:
            _drop_copy(path, self.folder)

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
            with contextlib.suppress(OSError), running.quit_held():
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
        write_log(self.folder / "absent.json", listed)


def _files_in(folder: Path) -> list[Path]:
    """The files and links directly in ``folder``; none if it cannot be read."""
    try:
        return sorted(p for p in folder.iterdir() if p.is_symlink() or p.is_file())
    except OSError:
        return []


def copied(folder: Path) -> list[Path]:
    """The places of the files, links and empty folders a backup folder has copies of."""
    files = folder / "files"
    found = []
    for current, folders, names in os.walk(files):
        place = Path("/") / Path(current).relative_to(files)
        if not folders and not names:
            found.append(place)
        # Links to folders were saved as links: put back as such, not walked into.
        links = [n for n in folders if os.path.islink(os.path.join(current, n))]
        found += [place / name for name in (*names, *links)]
    return found


def drop_unchanged(folder: Path) -> None:
    """Drop the copies of what is still as it was, after a run that stopped before it
    changed anything: it has nothing to undo and must not hide the run before it."""
    for path in copied(folder):
        if _unchanged(path, folder):
            _drop_copy(path, folder)


def _drop_copy(path: Path, folder: Path) -> None:
    copy = copy_of(path, folder)
    with contextlib.suppress(OSError):  # gone already, or its folder is not empty
        copy.unlink()
        os.removedirs(copy.parent)


def _unchanged(path: Path, folder: Path) -> bool:
    """Whether ``path`` is as its copy in ``folder``; False if it cannot be read now."""
    try:
        return _same(copy_of(path, folder), path)
    except OSError:
        return False


def _same(copy: Path, path: Path) -> bool:
    """Whether ``path`` is as its ``copy`` from before: the same link, or the same bytes."""
    if copy.is_symlink() or path.is_symlink():
        return copy.is_symlink() and path.is_symlink() and os.readlink(copy) == os.readlink(path)
    return path.is_file() and filecmp.cmp(copy, path, shallow=False)
