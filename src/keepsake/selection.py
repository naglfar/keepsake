"""Select what to save: the manifest applied to the current system.

The result is a plain description of the files and groups that would go into an
archive. Nothing is written here, so the same selection backs ``save --dry-run``.
"""

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from pathlib import Path

from keepsake import (
    autostart,
    commands,
    file_types,
    folder_view,
    moved_scheme,
    own_apps,
    paths,
)
from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import DEFAULT_GROUP, GroupPath, KConfigFile, LineKind, by_qt
from keepsake.manifest import Category, ConfigEntry, Manifest


@dataclass
class ConfigSelection:
    category: str
    file: str
    """Relative to ``$XDG_CONFIG_HOME``."""
    document: KConfigFile
    """Only the selected groups, with their lines unchanged."""
    groups: list[GroupPath]


@dataclass
class DataSelection:
    category: str
    path: str
    """Relative to ``$XDG_DATA_HOME``, or with ``~/`` in front to the home folder."""
    source: Path
    """Where it is read from: for a folder or file that is a link, where the link leads."""
    files: int
    size: int
    exclude: frozenset[str] = frozenset()
    """Paths below it, relative to ``$XDG_DATA_HOME``, that are left out of the archive:
    installed from the KDE Store and saved as references, or not readable."""
    referenced: int = 0
    """Files left out for that reason."""
    content: bytes | None = None
    """What to save if it is not just what ``source`` has (folder_view.py)."""


def excluded(path: str, exclude: frozenset[str]) -> bool:
    """Whether ``path`` (relative to ``$XDG_DATA_HOME``) is or lies below an excluded one."""
    parts = path.split("/")
    return any("/".join(parts[:n]) in exclude for n in range(1, len(parts) + 1))


@dataclass
class Skipped:
    category: str
    path: str
    reason: str


@dataclass
class Selection:
    config: list[ConfigSelection] = field(default_factory=list)
    data: list[DataSelection] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    scope: list[tuple[str, ConfigEntry]] = field(default_factory=list)
    """Every (category, config entry) that was looked at, including files that do not
    exist: keys missing from a file are at their default, which matters too."""
    never_groups: tuple[str, ...] = ()
    unreadable: list[Path] = field(default_factory=list)
    """Files and folders that belong in the backup but may not be read: the rest is saved
    without them, and the user has to be told."""

    @property
    def categories(self) -> list[str]:
        seen = dict.fromkeys(item.category for item in [*self.config, *self.data])
        return list(seen)


SCOPE_FIELDS = ("groups", "exclude_groups", "keys", "exclude_keys")


def scope_to_json(selection: Selection) -> dict[str, dict[str, dict[str, list[str]]]]:
    """What was looked at, for the backup: category → file → the entry's limits. A setting
    within them that the backup does not have was at its default when it was made; one outside
    of them is simply not known, such as one that only a later Keepsake saves."""
    found: dict[str, dict[str, dict[str, list[str]]]] = {}
    for category, entry in selection.scope:
        limits = {name: list(getattr(entry, name) or ()) for name in SCOPE_FIELDS}
        limits["exclude_groups"] += selection.never_groups
        if entry.groups is None:
            del limits["groups"]
        if entry.keys is None:
            del limits["keys"]
        found.setdefault(category, {})[entry.file] = limits
    return found


def scope_from_json(
    raw: dict[str, dict[str, dict[str, list[str]]]],
) -> dict[str, list[ConfigEntry]]:
    """File → what of it was looked at, as ``scope_to_json`` wrote it. By which category does not
    matter, as the categories may be others by now."""
    found: dict[str, list[ConfigEntry]] = {}
    for files in raw.values():
        for file, limits in files.items():
            entry = ConfigEntry(
                file,
                groups=tuple(limits["groups"]) if "groups" in limits else None,
                exclude_groups=tuple(limits.get("exclude_groups", ())),
                keys=tuple(limits["keys"]) if "keys" in limits else None,
                exclude_keys=tuple(limits.get("exclude_keys", ())),
            )
            found.setdefault(file, []).append(entry)
    return found


class UnknownCategoryError(ValueError):
    pass


def select(
    manifest: Manifest,
    config_home: Path,
    data_home: Path,
    categories: list[str] | None = None,
    store_paths: frozenset[str] = frozenset(),
    home: Path | None = None,
) -> Selection:
    """``store_paths`` (as ``DataSelection.path``) are left out of the data. Without ``home``, what
    is below the home folder itself is not looked at."""
    selection = Selection(never_groups=manifest.never_groups)
    for category in _categories(manifest, categories):
        for pattern in category.config:
            if pattern.is_pattern:  # of a file that is not there, all is at the default
                selection.scope.append((category.id, pattern))
            for entry in with_files(pattern, names_for(pattern, config_home)):
                _select_config(selection, manifest, category, entry, config_home)
        for path in category.data:
            if home is not None or not path.startswith("~/"):
                source = paths.place(path, data_home, home or data_home)
                _select_data(selection, category, path, source, store_paths)
        if category.own_apps and home is not None:
            for path in own_apps.here(data_home, home, paths.data_dirs()):
                source = paths.place(path, data_home, home)
                _select_data(selection, category, path, source, store_paths)
        if category.commands:
            for path in commands.here(data_home):
                _select_data(selection, category, path, data_home / path, store_paths)
        if category.file_types:
            for path in file_types.here(data_home):
                _select_data(selection, category, path, data_home / path, store_paths)
        if category.autostart and home is not None:
            for path in autostart.here(home):
                source = paths.place(path, data_home, home)
                _select_data(selection, category, path, source, store_paths)
    return selection


def with_files(entry: ConfigEntry, names: Iterable[str]) -> list[ConfigEntry]:
    """The entry itself, or for a pattern one for each of ``names`` that it matches."""
    if not entry.is_pattern:
        return [entry]
    return [replace(entry, file=name) for name in sorted(set(names)) if entry.matches(name)]


def names_for(entry: ConfigEntry, config_home: Path) -> list[str]:
    """The files in the folder of a pattern, relative to ``config_home``."""
    folder = entry.file.rpartition("/")[0]
    try:
        names = os.listdir(config_home / folder)
    except OSError:
        return []
    return [f"{folder}/{name}" for name in names] if folder else names


def group_matches(group: GroupPath, patterns: tuple[str, ...]) -> bool:
    """Whether the group's top-level name matches one of the shell-style patterns."""
    return group != DEFAULT_GROUP and any(fnmatchcase(group[0], p) for p in patterns)


def wants_group(entry: ConfigEntry, group: GroupPath, never: tuple[str, ...]) -> bool:
    if group_matches(group, never) or group_matches(group, entry.exclude_groups):
        return False
    return entry.groups is None or group_matches(group, entry.groups)


def wants_key(entry: ConfigEntry, group: GroupPath, key: str) -> bool:
    for pattern in entry.exclude_keys:
        top, slash, name = pattern.rpartition("/")
        if fnmatchcase(key, name) and (not slash or group_matches(group, (top,))):
            return False
    return entry.keys is None or any(fnmatchcase(key, p) for p in entry.keys)


def filter_document(
    document: KConfigFile, entry: ConfigEntry, never: tuple[str, ...]
) -> KConfigFile:
    """The selected groups and keys of a document; kept lines stay byte for byte."""
    lines = [
        line
        for line in document.lines
        if wants_group(entry, line.group, never)
        and not (
            line.kind is LineKind.ENTRY
            and line.entry
            and not wants_key(entry, line.group, line.entry.key)
        )
    ]
    # Drop groups that lost all their entries, together with their headers and blank lines.
    filled = {line.group for line in lines if line.kind is LineKind.ENTRY}
    lines = [line for line in lines if line.group in filled]
    return replace(document, lines=lines)


def _categories(manifest: Manifest, wanted: list[str] | None) -> list[Category]:
    if not wanted:
        return list(manifest.categories)
    known = {c.id for c in manifest.categories}
    unknown = [c for c in wanted if c not in known]
    if unknown:
        raise UnknownCategoryError(
            i18n(
                "unknown categories: {unknown} (known: {known})",
                unknown=", ".join(unknown),
                known=", ".join(sorted(known)),
            )
        )
    return [c for c in manifest.categories if c.id in wanted]


def _select_config(
    selection: Selection,
    manifest: Manifest,
    category: Category,
    entry: ConfigEntry,
    config_home: Path,
) -> None:
    def skip(reason: str) -> None:
        selection.skipped.append(Skipped(category.id, entry.file, reason))

    if entry.file in manifest.never:
        return skip(i18n("never restored"))
    path = config_home / entry.file
    if os.path.lexists(path) and not path.is_file():
        # Such as a link into a folder that is not mounted: that says nothing about what is
        # set, so it is not in the scope.
        return skip(i18n("not a file, or a link to something missing"))
    try:
        content = KConfigFile.read(path) if path.is_file() else None
    except OSError as error:
        if path not in selection.unreadable:  # several categories may share a file
            selection.unreadable.append(path)
        return skip(i18n("cannot be read ({reason})", reason=error.strerror or error))
    selection.scope.append((category.id, entry))
    content = content or KConfigFile(verbatim=by_qt.is_one(entry.file))
    moved_scheme.add_moved(entry.file, content, config_home, paths.data_dirs())
    if not path.is_file() and not content.lines:
        return skip(i18n("not present (Plasma uses its defaults)"))

    document = filter_document(content, entry, manifest.never_groups)
    groups = document.groups()
    if not groups:
        return skip(i18n("no matching settings"))
    selection.config.append(ConfigSelection(category.id, entry.file, document, groups))


def _select_data(
    selection: Selection,
    category: Category,
    path: str,
    source: Path,
    store_paths: frozenset[str],
) -> None:
    if path == folder_view.FILE:
        return _select_view(selection, category, path, source)
    if not os.path.lexists(source):
        selection.skipped.append(Skipped(category.id, path, i18n("not present")))
        return
    if excluded(path, store_paths):
        selection.skipped.append(
            Skipped(category.id, path, i18n("from the KDE Store, saved as reference"))
        )
        return
    if source.is_symlink():
        # A folder or file kept elsewhere (e.g. a dotfiles repository) and linked here.
        source = Path(os.path.realpath(source))
        if not source.exists():
            selection.skipped.append(
                Skipped(category.id, path, i18n("a link to something missing"))
            )
            return
    files = size = referenced = 0
    unreadable: dict[str, Path] = {}
    others: set[str] = set()
    if not _readable(source):
        unreadable[path] = source
    elif source.is_dir():
        for relative, item in _walk(source, path):
            symlink = item.is_symlink()
            folder = item.is_dir(follow_symlinks=False)
            if not (symlink or folder or item.is_file(follow_symlinks=False)):
                continue
            if not folder and not category.takes(path, relative):
                others.add(relative)
                continue
            if excluded(relative, store_paths):
                referenced += not folder
                continue
            if not symlink and not _readable(item.path):
                unreadable[relative] = Path(item.path)
                continue
            if folder:
                continue
            files += 1
            size += 0 if symlink else item.stat(follow_symlinks=False).st_size
    else:
        files, size = 1, source.stat().st_size
    selection.unreadable += unreadable.values()
    if files == 0:
        reason = (
            i18n("only KDE Store content, saved as references")
            if referenced
            else i18n("cannot be read")
            if unreadable
            else i18nc("a folder is", "empty")
        )
        selection.skipped.append(Skipped(category.id, path, reason))
        return
    selection.data.append(
        DataSelection(
            category.id,
            path,
            source,
            files,
            size,
            store_paths | set(unreadable) | others,
            referenced,
        )
    )


def _select_view(selection: Selection, category: Category, path: str, source: Path) -> None:
    """Dolphin's view for all folders, which need not be in the file."""
    try:
        content = folder_view.read(source)
    except OSError:
        selection.unreadable.append(source)
        selection.skipped.append(Skipped(category.id, path, i18n("cannot be read")))
        return
    if content is None:
        selection.skipped.append(Skipped(category.id, path, i18n("not present")))
        return
    content = folder_view.to_save(content)
    selection.data.append(
        DataSelection(category.id, path, source, 1, len(content), content=content)
    )


def _readable(path: Path | str) -> bool:
    """Whether a file can be read, or a folder listed and entered."""
    return os.access(path, os.R_OK | os.X_OK if os.path.isdir(path) else os.R_OK)


def _walk(folder: Path, relative: str) -> Iterator[tuple[str, os.DirEntry[str]]]:
    """Everything below ``folder``, with its path as ``relative/…``; symbolic links to
    folders are not followed, and folders that cannot be read are left out. Much faster
    than ``Path.rglob`` for the hundred thousand files of an icon theme."""
    pending = [(str(folder), relative)]
    while pending:
        current, prefix = pending.pop()
        try:
            with os.scandir(current) as entries:
                found = list(entries)
        except OSError:
            continue
        for entry in found:
            name = f"{prefix}/{entry.name}"
            if entry.is_dir(follow_symlinks=False):
                pending.append((entry.path, name))
            yield name, entry
