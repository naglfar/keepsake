"""Which category what is in a backup belongs to. That is for the manifest of this Keepsake to
say, not for the folder it has in the archive: categories may be split, merged and renamed
from version to version, and a backup of an earlier one is then still restored in full."""

import os
from collections.abc import Iterable, Sequence
from dataclasses import replace
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from keepsake import autostart, commands, file_types, home_files, own_apps
from keepsake.kconfig import KConfigFile
from keepsake.manifest import BUILTIN, DEFAULT_PLASMA, ConfigEntry, Manifest, load_builtin
from keepsake.selection import filter_document

if TYPE_CHECKING:
    from keepsake.archive import ConfigMember, DataMember


def manifest_for(plasma: int | None) -> Manifest:
    """The manifest for a backup of that major version of Plasma."""
    return load_builtin(plasma if plasma in BUILTIN else DEFAULT_PLASMA)


def _covers(entry: ConfigEntry, file: str) -> bool:
    return entry.file == file or entry.matches(file)


def config(members: Sequence["ConfigMember"], manifest: Manifest) -> list["ConfigMember"]:
    """The settings by the categories of ``manifest``. Several can share a file, each with
    groups or keys of its own: its parts are put together and divided anew. A file no
    category has stays where it is, to be named as not restored."""
    files: dict[str, list[ConfigMember]] = {}
    for member in members:
        files.setdefault(member.file, []).append(member)
    found = []
    for file, parts in files.items():
        wanted = [
            (category.id, entry)
            for category in manifest.categories
            for entry in category.config
            if _covers(entry, file) and file not in manifest.never
        ]
        if not wanted:
            found += parts
            continue
        whole = parts[0].document
        if len(parts) > 1:
            whole = KConfigFile.parse(
                b"\n".join(part.document.dump() for part in parts), verbatim=whole.verbatim
            )
        for category_id, entry in wanted:
            document = filter_document(whole, entry, manifest.never_groups)
            if document.groups():
                found.append(replace(parts[0], category=category_id, document=document))
    return found


def data(members: Sequence["DataMember"], manifest: Manifest) -> tuple[list, list["DataMember"]]:
    """The data files by the categories of ``manifest``, and those that are in the archive a
    second time, in the folder of another category."""
    places = {path: c.id for c in manifest.categories for path in c.data}
    own = None
    for category in manifest.categories:
        if category.commands:
            places |= dict.fromkeys(commands.FOLDERS, category.id)
        if category.autostart:
            places |= dict.fromkeys(autostart.FOLDERS, category.id)
        if category.file_types:
            places[file_types.FOLDER] = category.id
        if category.own_apps:
            others = [f for f in own_apps.FOLDERS if f not in commands.FOLDERS]
            places |= dict.fromkeys(others, category.id)
            own = category.id
    known: dict[str, str | None] = {}
    # The commands of shortcuts and the user's own applications are in the same folder, and
    # only the first were saved before.

    def place(path: str) -> str | None:
        """Asked once per folder: an icon theme has a hundred thousand files."""
        if path not in known:
            above = os.path.dirname(path)
            known[path] = places.get(path) or (place(above) if above else None)
        return known[path]

    found: dict[str, DataMember] = {}
    again = []
    for member in members:
        category = places.get(member.path) or place(os.path.dirname(member.path))
        if member.path in found:
            again.append(member)
        elif category in (None, member.category) or (
            member.category == own and own_apps.is_app(member.path)
        ):
            found[member.path] = member
        else:
            found[member.path] = replace(member, category=category)
    return list(found.values()), again


def files(
    members: Sequence["DataMember"], settings: Iterable["ConfigMember"], home: str
) -> list["DataMember"]:
    """The files that settings name, such as scripts, by the category of such a setting."""
    if not members:
        return []
    users: dict[str, list[str]] = {}
    for category, path in home_files.named(
        ((s.category, s.file, s.document) for s in settings), home
    ):
        users.setdefault(path, []).append(category)
    return [
        m
        if m.category in users.get(m.path, [m.category])
        else replace(m, category=users[m.path][0])
        for m in members
    ]


def looked_at(scope: Iterable[ConfigEntry], manifest: Manifest) -> list[str]:
    """The categories of which at least a part was looked at when a backup was made."""
    entries = list(scope)
    return [
        category.id
        for category in manifest.categories
        if any(_meet(one, other) for one in category.config for other in entries)
    ]


def _meet(one: ConfigEntry, other: ConfigEntry) -> bool:
    """Whether there can be a setting that both have."""
    if not _covers(one, other.file) and not _covers(other, one.file):
        return False
    return _overlap(
        one.groups, other.groups, one.exclude_groups + other.exclude_groups
    ) and _overlap(one.keys, other.keys, one.exclude_keys + other.exclude_keys)


def _overlap(
    one: tuple[str, ...] | None, other: tuple[str, ...] | None, without: tuple[str, ...]
) -> bool:
    """Whether two lists of patterns have a name in common, None being all names."""
    if one is None:
        one, other = other, one
    if one is None:
        return True
    return any(
        not any(fnmatchcase(name, pattern) for pattern in without)
        and (other is None or any(fnmatchcase(name, p) or fnmatchcase(p, name) for p in other))
        for name in one
    )
