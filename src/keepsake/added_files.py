"""Files and folders the user has added to the backup: settings of programs that Keepsake does
not know, such as those of a KRunner plugin or a KWin effect.

Which ones is kept in ``~/.config/keepsake/files.json``. They are saved as they are, whole, and
each is restored to the same place in the home folder.

Nearly everything may be added, as the user has chosen it. What may not is a folder that holds
the settings of everything (``refusal``), and single files that Keepsake looks after itself
(``Covered``): two parts of a restore must never write the same file. The latter are left out of
an added folder, and the rest of it is saved.

With a restore it is the other way round: the paths come from the backup, which may be made up.
So nothing is taken for granted there, see ``plan.AddedPlan``."""

import contextlib
import fnmatch
import json
import os
import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from keepsake import autostart, commands, disk, file_types, home_files, own_apps, paths
from keepsake.i18n import i18n, i18nc
from keepsake.manifest import Manifest
from keepsake.paths import inside
from keepsake.selection import excluded

Sort = Literal["plain", "runs", "keys"]
"""``runs``: may be run without anybody asking for it, such as ``.bashrc``. ``keys``: holds keys
or passwords, such as ``.ssh``."""

KEYS = (
    ".ssh", ".gnupg", ".pki", ".password-store", ".netrc", ".aws", ".kube",
    ".config/gh", ".config/rclone", ".config/kdeconnect",
    ".local/share/keyrings", ".local/share/kwalletd",
)  # fmt: skip
RUNS = (
    *home_files.GUARDED, *home_files.PROGRAMS, ".bashrc.d", ".profile.d", ".zsh", ".oh-my-zsh",
)  # fmt: skip
"""Beside these, every hidden file directly in the home folder, such as ``.bashrc``."""
LARGE = 100 * 1024 * 1024
"""From this size on, the user is asked before a folder is added."""
BACKUPS = "*.keepsake.tar.gz"
"""Never part of a backup: each would hold all those before it."""
OWN = "keepsake"
"""Keepsake's own folder in the config and the state folder."""


class AddedFilesError(ValueError):
    """The list cannot be read, or something cannot be added to it."""


# -- the list -----------------------------------------------------------------------------


def list_file(config_home: Path) -> Path:
    return config_home / OWN / "files.json"


def listed(config_home: Path) -> list[str]:
    """The paths the user has added, relative to the home folder."""
    file = list_file(config_home)
    try:
        # As ``write_list`` has it: the name of a file may be no proper UTF-8.
        found = json.loads(file.read_bytes().decode("utf-8", "surrogateescape"))["files"]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as error:
        found = error
    if not isinstance(found, list) or not all(isinstance(p, str) and is_path(p) for p in found):
        # Not taken as empty: the next backup would lack these files without a word.
        raise AddedFilesError(i18n("{path}: the list of added files is damaged", path=file))
    return outermost(found)


def write_list(config_home: Path, files: Iterable[str]) -> None:
    file = paths.through_links(list_file(config_home))
    file.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps({"files": sorted(files)}, indent=2, ensure_ascii=False) + "\n"
    disk.atomic_write(file, content.encode("utf-8", "surrogateescape"), 0o600)


def outermost(files: Iterable[str]) -> list[str]:
    """Without those that lie in another one, as they are saved with that."""
    files = list(dict.fromkeys(files))
    return [f for f in files if not any(f != other and inside(f, other) for other in files)]


def is_path(path: str) -> bool:
    """Whether it is a proper path below the home folder, as ``relative`` returns them."""
    return (
        bool(path)
        and "\0" not in path
        and path == os.path.normpath(path)
        and not path.startswith("/")
        and path.split("/")[0] not in ("", ".", "..")
    )


def relative(path: str, home: Path) -> str:
    """What the user has typed or chosen as a path below the home folder."""
    full = os.path.abspath(os.path.expanduser(path))
    for root in (str(home), os.path.realpath(home)):
        if inside(full, root):
            return os.path.relpath(full, root)
    raise AddedFilesError(i18n("{path} is not in your home folder", path=path))


# -- what a path means --------------------------------------------------------------------


def refusal(path: str, home: Path, folders: Iterable[Path], state_home: Path) -> str | None:
    """Why a path can be neither added nor restored; None if it can. ``folders`` are those for
    the settings, data and state of all programs."""
    folders = list(folders)
    place = home / path
    for there, base in ((place, home), (Path(os.path.realpath(place)), home.resolve())):
        # A folder that holds one of them, such as the home folder, holds everything as well.
        if any(inside(root, there) for f in (base, *folders) for root in (f, f.resolve())):
            return i18n("holds the files of all programs. Choose single folders in it")
        for own in (list_file(folders[0]).parent, state_home / OWN):
            if inside(there, own) or inside(there, own.resolve()):
                return i18n("belongs to Keepsake itself")
    if fnmatch.fnmatchcase(place.name, BACKUPS):
        return i18n("is a backup itself")
    return None


def sort_of(path: str, home: Path, config_home: Path, data_home: Path, *, folder: bool) -> Sort:
    """How careful to be with it, also for where links on the way to it lead, and with the
    settings and data of programs in other places than usual."""
    found = {_sort(path, folder)}
    usual = ((home, ""), (config_home, ".config"), (data_home, ".local/share"))
    for root, name in usual:
        for place, base in (
            (home / path, root),
            (os.path.realpath(home / path), os.path.realpath(root)),
        ):
            if inside(place, base):
                there = os.path.normpath(os.path.join(name, os.path.relpath(place, base)))
                found.add(_sort(there, folder))
    return "keys" if "keys" in found else "runs" if "runs" in found else "plain"


def _sort(path: str, folder: bool) -> Sort:
    def touches(known: tuple[str, ...]) -> bool:
        return any(inside(path, k) or inside(k, path) for k in known)

    if touches(KEYS):
        return "keys"
    hidden = not folder and "/" not in path and path.startswith(".")
    return "runs" if hidden or touches(RUNS) else "plain"


def warning(sort: Sort) -> str:
    """What the user should know before such files are saved or restored."""
    if sort == "keys":
        return i18n("Holds keys or passwords, backups are not encrypted")
    return i18n("May be run by itself, such as when you log in") if sort == "runs" else ""


def not_installed(program: str) -> str:
    return i18n("{program} is not installed here", program=program) if program else ""


class Covered:
    """The files that Keepsake looks after itself, whichever categories are chosen."""

    def __init__(
        self,
        manifest: Manifest,
        config_home: Path,
        data_home: Path,
        home: Path,
        data_dirs: Iterable[Path] = (),
        store_paths: frozenset[str] = frozenset(),
    ) -> None:
        self.manifest, self.home = manifest, home
        self.config_home, self.data_home = config_home, data_home
        self.store_paths = store_paths
        self.files: dict[str, str] = dict.fromkeys(manifest.never, "")
        self.patterns: dict[str, list[tuple[re.Pattern[str], str]]] = {}
        self.singles: dict[str, str] = {}
        """Of folders shared with programs, only those files that are the user's own."""
        for category in manifest.categories:
            for entry in category.config:
                if entry.is_pattern:
                    folder, _, name = entry.file.rpartition("/")
                    pattern = re.compile(fnmatch.translate(name))
                    self.patterns.setdefault(folder, []).append((pattern, category.id))
                else:
                    self.files.setdefault(entry.file, category.id)
            here: list[str] = []
            if category.own_apps:
                here += own_apps.here(data_home, home, data_dirs)
            if category.commands:
                here += commands.here(data_home)
            if category.file_types:
                here += file_types.here(data_home)
            if category.autostart:
                here += autostart.here(home)
            for path in here:
                self.singles.setdefault(path, category.id)
        self.linked = self._links()

    def _links(self) -> dict[str, Path]:
        """Where links lead that stand for files and folders of these: someone who keeps their
        settings in a repository might add that as well."""
        places = [self.config_home, self.data_home]
        places += [self.config_home / file for file in self.files]
        places += [self._place(d) for c in self.manifest.categories for d in c.data]
        places += [self._place(path) for path in self.singles]
        for folder, patterns in self.patterns.items():
            for name in _names(self.config_home / folder):
                if any(p.match(name) for p, _ in patterns):
                    places.append(self.config_home / folder / name)
        found = {}
        for place in places:
            real = os.path.realpath(place)
            if real != str(place) and os.path.exists(real):
                found.setdefault(real, place)
        return found

    def _place(self, path: str) -> Path:
        return paths.place(path, self.data_home, self.home)

    def by(self, path: Path) -> str | None:
        """What looks after a file, for the user; None if nothing does."""
        found = self._by(path)
        if found is None and self.linked:
            real = os.path.realpath(path)
            for root, place in self.linked.items():
                if inside(real, root):
                    found = self._by(place / os.path.relpath(real, root))
                    if found is not None:
                        break
        return found

    def by_any(self, places: Iterable[Path]) -> str | None:
        """The same for a file that can be reached in several ways."""
        return next((by for p in places if (by := self.by(p)) is not None), None)

    def _by(self, path: Path) -> str | None:
        if inside(path, self.config_home):
            file = os.path.relpath(path, self.config_home)
            if file in self.files:
                return self._name(self.files[file])
            folder, _, name = file.rpartition("/")
            for pattern, category_id in self.patterns.get(folder, ()):
                if pattern.match(name) and not name.startswith("."):
                    return self._name(category_id)
        names = []
        if inside(path, self.data_home):
            names.append(os.path.relpath(path, self.data_home))
        if inside(path, self.home):
            names.append("~/" + os.path.relpath(path, self.home))
        for name in names:
            if excluded(name, self.store_paths):
                return i18n("KDE Store")
            if name in self.singles:
                return self._name(self.singles[name])
            for category in self.manifest.categories:
                for folder in category.data:
                    if name == folder or (
                        name.startswith(folder + "/") and category.takes(folder, name)
                    ):
                        return category.name()
        return None

    def _name(self, category_id: str) -> str:
        if not category_id:
            return i18nc("what looks after a file", "Plasma, only for this system")
        return self.manifest.category(category_id).name()


def _names(folder: Path) -> list[str]:
    try:
        return os.listdir(folder)
    except OSError:
        return []


# -- what is in it ------------------------------------------------------------------------


@dataclass
class Found:
    """What a path the user has added holds now."""

    path: str
    sort: Sort
    source: Path
    """Where it is read from: for a link, where the link leads."""
    folder: bool = False
    members: list[tuple[str, Path]] = field(default_factory=list)
    """Path below it → where it is read from; folders before what is in them. The first one is
    the folder itself, or the file, with an empty path."""
    files: int = 0
    size: int = 0
    covered: list[tuple[str, str]] = field(default_factory=list)
    """Files left out as Keepsake saves them anyway: path below it, and what looks after it."""
    unreadable: list[Path] = field(default_factory=list)
    problem: str = ""
    """Why nothing of it is saved."""

    @property
    def shown(self) -> str:
        return "~/" + self.path

    @property
    def large(self) -> bool:
        return self.size > LARGE

    @property
    def asks(self) -> bool:
        """Whether it is only added with the user's consent."""
        return self.sort != "plain" or self.large


def look_at(path: str, home: Path, covered: Covered) -> Found:
    place = home / path
    source = Path(os.path.realpath(place))
    folder = source.is_dir()
    sort = sort_of(path, home, covered.config_home, covered.data_home, folder=folder)
    found = Found(path, sort, source, folder)
    # What is added may itself be a link, or lie behind one, to what Keepsake looks after.
    places = list(dict.fromkeys((place, source)))
    if not source.exists():
        found.problem = i18n("does not exist")
    elif not found.folder and not source.is_file():
        found.problem = i18n("not a file or folder")
    elif not _readable(source, found.folder):
        found.unreadable.append(place)
        found.problem = i18n("cannot be read")
    elif found.folder:
        found.members.append(("", source))
        for rest, item in _walk(source):
            _add(found, rest, item, [p / rest for p in places], covered)
        if not found.files:
            found.problem = (
                i18n("Keepsake already saves all of it")
                if found.covered
                else i18n("cannot be read")
                if found.unreadable
                else i18nc("a folder is", "empty")
            )
    elif by := covered.by_any(places):
        found.covered.append(("", by))
        found.problem = i18n("Keepsake already saves it")
    else:
        found.members.append(("", source))
        found.files, found.size = 1, source.stat().st_size
    if found.problem:
        found.members, found.files, found.size = [], 0, 0
    return found


def _add(
    found: Found, rest: str, item: os.DirEntry[str], places: list[Path], covered: Covered
) -> None:
    link, folder = item.is_symlink(), item.is_dir(follow_symlinks=False)
    if not (link or folder or item.is_file(follow_symlinks=False)):
        return  # such as the socket of a running program
    if not folder and (by := covered.by_any(places)):
        found.covered.append((rest, by))
    elif not folder and fnmatch.fnmatchcase(item.name, BACKUPS):
        found.covered.append((rest, i18n("a backup")))
    elif not link and not _readable(item.path, folder):
        found.unreadable.append(places[0])
    else:
        found.members.append((rest, Path(item.path)))
        if not folder:
            found.files += 1
            with contextlib.suppress(OSError):  # gone by now
                found.size += 0 if link else item.stat(follow_symlinks=False).st_size


def _readable(path: Path | str, folder: bool) -> bool:
    return os.access(path, os.R_OK | os.X_OK if folder else os.R_OK)


def _walk(folder: Path) -> Iterator[tuple[str, os.DirEntry[str]]]:
    """Everything below ``folder``, each folder before what is in it, in order. Links to folders
    are not followed: they are saved as links."""
    pending = [(str(folder), "")]
    while pending:
        current, prefix = pending.pop()
        try:
            with os.scandir(current) as entries:
                items = sorted(entries, key=lambda e: e.name)
        except OSError:
            continue  # named as not readable by whoever looks at the folder itself
        for item in items:
            yield prefix + item.name, item
        pending += [
            (item.path, f"{prefix}{item.name}/")
            for item in reversed(items)
            if item.is_dir(follow_symlinks=False)
        ]


def around(path: str, others: Collection[str]) -> str | None:
    """The one of ``others`` that a path is, or lies in."""
    return next((o for o in others if inside(path, o)), None)
