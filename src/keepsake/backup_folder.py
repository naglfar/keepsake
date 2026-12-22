"""The backup folder of a restore, a layout change or an undo: what undo needs.

One is made for each run, ``~/.local/state/keepsake/backups/<time>/``, and holds:

- ``files/``: a copy of every file the run changed or took away, as it was before;
- ``absent.json``: the paths it created;
- ``favourites.json``: the launcher favourites it changed, if any;
- ``restore.json``: each settings key a restore changed, to tell applications;
- ``edit.json`` or ``undo.json``: marks the folder as a layout change's or an undo's;
- ``stopped.json``: how far it got, if it stopped part-way."""

import contextlib
import filecmp
import json
import os
import shutil
from collections.abc import Generator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from keepsake import disk, running
from keepsake.paths import inside, is_real_folder, through_links


def named_now(state_home: Path) -> Path:
    """Where a restore keeps the earlier versions of what it changes: named by the time."""
    return state_home / "keepsake" / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S")


def make(folder: Path) -> Path:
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


def undid(folder: Path) -> Path | None:
    """The backup folder an undo took back, if ``folder`` is the backup of an undo."""
    undid = undo_log(folder).get("undid")
    return Path(undid) if isinstance(undid, str) else None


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
            copy = copy_of(path, self.folder)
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


def _same(copy: Path, path: Path) -> bool:
    """Whether ``path`` is as its ``copy`` from before: the same link, or the same bytes."""
    if copy.is_symlink() or path.is_symlink():
        return copy.is_symlink() and path.is_symlink() and os.readlink(copy) == os.readlink(path)
    return path.is_file() and filecmp.cmp(copy, path, shallow=False)
