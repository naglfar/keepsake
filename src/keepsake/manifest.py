"""The manifest: which settings and assets Keepsake knows about, grouped into categories.

There is one built-in manifest per Plasma major version (``manifests/plasma<N>.toml``)
for the desktop, and manifests for applications (``manifests/applications/*.toml``),
which are loaded with it: application settings depend on the application, not on the
Plasma version. Target locations always come from the manifests, never from an archive,
so every path in them must be relative and must not leave its base directory.
"""

import functools
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from importlib import resources
from pathlib import Path, PurePosixPath
from typing import Any

from keepsake.i18n import Message, i18nc

SUPPORTED_FORMAT = 1
BUILTIN = (5, 6)
"""The Plasma major versions with a manifest."""
TITLE = "a category of settings"
DESCRIPTION = "what a category of settings contains"
"""The contexts of the texts, for translators."""


class ManifestError(ValueError):
    """The manifest is malformed."""


@dataclass(frozen=True)
class ConfigEntry:
    """A KConfig file below ``$XDG_CONFIG_HOME``.

    ``groups`` limits the entry to these top-level groups; ``None`` means the whole file.
    ``exclude_groups`` removes top-level groups again, e.g. ones that are per screen.
    ``keys`` and ``exclude_keys`` do the same for key names, in all selected groups and
    their subgroups. All of them may contain shell-style globs such as ``Colors:*``. An excluded
    key can be limited to a top-level group: ``Xwayland/Scale``.
    """

    file: str
    """With a ``*`` in its name: all files of that kind, which ``matches`` finds."""
    groups: tuple[str, ...] | None = None
    exclude_groups: tuple[str, ...] = ()
    keys: tuple[str, ...] | None = None
    exclude_keys: tuple[str, ...] = ()
    replace: bool = False
    """Restore the selected part of the file as a whole instead of key by key, for files
    whose groups are numbered objects (containments, applets) that must not be mixed."""
    system_specific: tuple[str, ...] = ()
    """``Group/key`` of settings that only fit the system they were made on, such as those for
    its graphics card: from a backup of another one, they are only restored if the user wants
    it. The group is the top-level one; both may contain globs."""

    def is_system_specific(self, group: tuple[str, ...], key: str) -> bool:
        top = group[0] if group else ""  # some files have none
        return any(
            fnmatchcase(top, g) and fnmatchcase(key, k)
            for g, _, k in (pattern.rpartition("/") for pattern in self.system_specific)
        )

    @property
    def is_pattern(self) -> bool:
        return "*" in self.file

    def matches(self, name: str) -> bool:
        """Whether a file is one of those; never one in another folder. The name may be from
        an archive."""
        folder, _, pattern = self.file.rpartition("/")
        its_folder, _, file = name.rpartition("/")
        return (
            self.is_pattern
            and its_folder == folder
            and not file.startswith(".")
            and fnmatchcase(file, pattern)
        )


@dataclass(frozen=True)
class Category:
    id: str
    title: str
    """In English, as is the description; ``name()`` and ``about()`` are for the user."""
    description: str
    config: tuple[ConfigEntry, ...]
    data: tuple[str, ...]
    """Files or directories below ``$XDG_DATA_HOME`` (themes, icons, plasmoids, ...), or with
    ``~/`` in front below the home folder."""
    only: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Of some of these folders, only the files that match one of the patterns, relative to the
    folder; a ``*`` is within one part of the path. The rest is state, or keys."""
    favorites: bool = False
    """The category also carries the launcher favorites from kactivitymanagerd's
    database (favorites.py), which are not a file."""
    commands: bool = False
    """The category also carries the commands that have a global shortcut (commands.py)."""
    autostart: bool = False
    """The category also carries what starts with the session (autostart.py)."""
    file_types: bool = False
    """The category also carries the user's own file types (file_types.py)."""
    own_apps: bool = False
    """The category also carries the user's own applications (own_apps.py)."""
    section: str = "plasma"
    """``plasma`` for the desktop itself, ``applications`` for an application's settings."""
    apps: tuple[str, ...] = ()
    """Desktop file ids of the application, to tell whether it is installed."""
    migrations: tuple[str, ...] = ()
    """kconf_update files (``*.upd``, globs allowed) that migrate this category's
    settings, or after a ``:`` only some of the ids in one (``kwin.upd:*-shortcuts``). When an
    older backup is restored, the ones it missed are run again on it (migrations.py); only
    those of restored categories, as many are written for old
    settings and would change fresh ones."""

    def takes(self, folder: str, path: str) -> bool:
        """Whether a file in one of the folders in ``data`` belongs to it."""
        patterns = self.only.get(folder)
        if patterns is None:
            return True
        parts = path.removeprefix(folder + "/").split("/")
        return any(
            len(parts) == len(wanted) and all(map(fnmatchcase, parts, wanted))
            for wanted in (pattern.split("/") for pattern in patterns)
        )

    def name(self) -> str:
        return i18nc(TITLE, self.title)

    def about(self) -> str:
        return i18nc(DESCRIPTION, self.description)


@dataclass(frozen=True)
class Manifest:
    format: int
    plasma: int
    categories: tuple[Category, ...]
    never: tuple[str, ...]
    """Config files that are never restored, whatever a category says."""
    never_groups: tuple[str, ...] = ()
    """Top-level groups that are never restored in any file, e.g. ``$Version``."""

    def category(self, category_id: str) -> Category:
        for category in self.categories:
            if category.id == category_id:
                return category
        raise KeyError(category_id)


def load(path: Path) -> Manifest:
    with path.open("rb") as file:
        try:
            raw = tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise ManifestError(f"{path}: {error}") from error
    try:
        return _parse(raw)
    except ManifestError as error:
        raise ManifestError(f"{path}: {error}") from error


DEFAULT_PLASMA = 6
"""The Plasma major version whose manifest is used when the version is not known."""


TRANSLATED = frozenset({"System Monitor", "Other applications"})
"""Of the applications, those that are called something else in other languages."""


def texts() -> Iterator[Message]:
    """The texts to be translated, for ``tools/collect_texts.py``: all but the names of most
    applications."""
    for plasma in BUILTIN:
        for category in load_builtin(plasma).categories:
            if category.section == "plasma" or category.title in TRANSLATED:
                yield Message(category.title, TITLE)
            yield Message(category.description, DESCRIPTION)


@functools.cache
def load_builtin(plasma: int) -> Manifest:
    """The desktop manifest of a Plasma major version, with all application manifests.
    Read once; a manifest cannot be changed (frozen, with tuples throughout)."""
    folder = resources.files("keepsake.manifests")
    resource = folder / f"plasma{plasma}.toml"
    if not resource.is_file():
        raise ManifestError(f"no built-in manifest for Plasma {plasma}")
    with resources.as_file(resource) as path:
        desktop = load(path)
    applications = folder / "applications"
    extra: list[Category] = []
    if applications.is_dir():
        for item in sorted(applications.iterdir(), key=lambda i: i.name):
            if item.name.endswith(".toml"):
                with resources.as_file(item) as path:
                    extra += load_applications(path)
    return with_categories(desktop, extra)


def load_applications(path: Path) -> list[Category]:
    """The categories of an application manifest: no Plasma version, and an
    [applications] table of what all its categories leave out."""
    with path.open("rb") as file:
        try:
            raw = tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise ManifestError(f"{path}: {error}") from error
    try:
        format_ = _require(raw, "format", int)
        if format_ != SUPPORTED_FORMAT:
            raise ManifestError(f"unsupported manifest format {format_}")
        shared = raw.get("applications", {})
        if not isinstance(shared, dict):
            raise ManifestError("[applications] must be a table")
        return [
            _parse_category(item, shared, "applications")
            for item in _require(raw, "category", list)
        ]
    except ManifestError as error:
        raise ManifestError(f"{path}: {error}") from error


def with_categories(manifest: Manifest, extra: list[Category]) -> Manifest:
    categories = (*manifest.categories, *extra)
    _check_ids(categories)
    return Manifest(
        format=manifest.format,
        plasma=manifest.plasma,
        categories=categories,
        never=manifest.never,
        never_groups=manifest.never_groups,
    )


def _check_ids(categories: tuple[Category, ...]) -> None:
    ids = [category.id for category in categories]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ManifestError(f"duplicate category ids: {', '.join(duplicates)}")


def _parse(raw: dict[str, Any]) -> Manifest:
    format_ = _require(raw, "format", int)
    if format_ != SUPPORTED_FORMAT:
        raise ManifestError(f"unsupported manifest format {format_}")

    categories = tuple(
        _parse_category(item, {}, "plasma") for item in _require(raw, "category", list)
    )
    _check_ids(categories)

    return Manifest(
        format=format_,
        plasma=_require(raw, "plasma", int),
        categories=categories,
        never=tuple(_relative_path(p, "never") for p in raw.get("never", [])),
        never_groups=tuple(raw.get("never_groups", [])),
    )


def _parse_category(raw: Any, shared: dict[str, Any], section: str) -> Category:
    """``section`` follows from the file; ``shared`` is an application manifest's
    [applications] table: groups and keys every category of it leaves out (window
    geometry, recent files, dialog state)."""
    if not isinstance(raw, dict):
        raise ManifestError("each [[category]] must be a table")
    category_id = _require(raw, "id", str)
    where = f"category {category_id!r}"
    config = tuple(_parse_config(item, where) for item in raw.get("config", []))
    if section == "applications":
        extra_groups = tuple(shared.get("exclude_groups", []))
        extra_keys = tuple(shared.get("exclude_keys", []))
        config = tuple(
            replace(
                e,
                exclude_groups=e.exclude_groups + extra_groups,
                exclude_keys=e.exclude_keys + extra_keys,
            )
            for e in config
        )
    data, only = [], {}
    for item in raw.get("data", []):
        if isinstance(item, dict):
            files = _require(item, "files", list)
            item = _require(item, "folder", str)
            only[item] = tuple(_relative_path(p, where) for p in files)
        data.append(_relative_path(item, where))
    return Category(
        id=category_id,
        title=_require(raw, "title", str),
        description=raw.get("description", ""),
        config=config,
        data=tuple(data),
        only=only,
        favorites=bool(_optional(raw, "favorites", bool, False)),
        commands=bool(_optional(raw, "commands", bool, False)),
        autostart=bool(_optional(raw, "autostart", bool, False)),
        file_types=bool(_optional(raw, "file_types", bool, False)),
        own_apps=bool(_optional(raw, "own_apps", bool, False)),
        section=section,
        apps=tuple(raw.get("apps", [])),
        migrations=tuple(raw.get("migrations", [])),
    )


def _parse_config(raw: Any, where: str) -> ConfigEntry:
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: config entries must be tables")
    groups = raw.get("groups")
    keys = raw.get("keys")
    file = _relative_path(_require(raw, "file", str), where)
    specific = tuple(raw.get("system_specific", []))
    if not all(isinstance(p, str) and all(p.rpartition("/")) for p in specific):
        raise ManifestError(f"{where}: {file}: system_specific must have the form group/key")
    if specific and raw.get("replace"):
        raise ManifestError(f"{where}: {file}: what is replaced as a whole cannot be divided")
    return ConfigEntry(
        file=file,
        groups=tuple(groups) if groups is not None else None,
        exclude_groups=tuple(raw.get("exclude_groups", [])),
        keys=tuple(keys) if keys is not None else None,
        exclude_keys=tuple(raw.get("exclude_keys", [])),
        replace=_optional(raw, "replace", bool, False),
        system_specific=specific,
    )


def _relative_path(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{where}: path must be a non-empty string")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ManifestError(f"{where}: path {value!r} must be relative and stay inside its base")
    return value


def _optional(raw: dict[str, Any], key: str, kind: type, default: Any) -> Any:
    if key not in raw:
        return default
    return _require(raw, key, kind)


def _require(raw: dict[str, Any], key: str, kind: type) -> Any:
    if key not in raw:
        raise ManifestError(f"missing key {key!r}")
    value = raw[key]
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise ManifestError(f"key {key!r} must be of type {kind.__name__}")
    return value
