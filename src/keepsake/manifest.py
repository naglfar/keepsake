"""The manifest: which settings and assets Keepsake knows about, grouped into categories.

There is one built-in manifest per Plasma major version (``manifests/plasma<N>.toml``).
Target locations always come from the manifest, never from an archive, so every path in
it must be relative and must not leave its base directory.
"""

import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path, PurePosixPath
from typing import Any

SUPPORTED_FORMAT = 1


class ManifestError(ValueError):
    """The manifest is malformed."""


@dataclass(frozen=True)
class ConfigEntry:
    """A KConfig file below ``$XDG_CONFIG_HOME``.

    ``groups`` limits the entry to these top-level groups; ``None`` means the whole file.
    ``exclude_groups`` removes top-level groups again, e.g. ones that are per screen.
    ``keys`` and ``exclude_keys`` do the same for key names, in all selected groups and
    their subgroups. All of them may contain shell-style globs such as ``Colors:*``.
    """

    file: str
    groups: tuple[str, ...] | None = None
    exclude_groups: tuple[str, ...] = ()
    keys: tuple[str, ...] | None = None
    exclude_keys: tuple[str, ...] = ()
    replace: bool = False
    """Restore the selected part of the file as a whole instead of key by key, for files
    whose groups are numbered objects (containments, applets) that must not be mixed."""


@dataclass(frozen=True)
class Category:
    id: str
    title: str
    description: str
    config: tuple[ConfigEntry, ...]
    data: tuple[str, ...]
    """Files or directories below ``$XDG_DATA_HOME`` (themes, icons, plasmoids, ...)."""
    favourites: bool = False
    """The category also carries the launcher favourites from kactivitymanagerd's
    database (favourites.py), which are not a file."""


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


def load_builtin(plasma: int) -> Manifest:
    resource = resources.files("keepsake.manifests") / f"plasma{plasma}.toml"
    if not resource.is_file():
        raise ManifestError(f"no built-in manifest for Plasma {plasma}")
    with resources.as_file(resource) as path:
        return load(path)


def _parse(raw: dict[str, Any]) -> Manifest:
    format_ = _require(raw, "format", int)
    if format_ != SUPPORTED_FORMAT:
        raise ManifestError(f"unsupported manifest format {format_}")

    categories = tuple(_parse_category(item) for item in _require(raw, "category", list))
    ids = [category.id for category in categories]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ManifestError(f"duplicate category ids: {', '.join(duplicates)}")

    return Manifest(
        format=format_,
        plasma=_require(raw, "plasma", int),
        categories=categories,
        never=tuple(_relative_path(p, "never") for p in raw.get("never", [])),
        never_groups=tuple(raw.get("never_groups", [])),
    )


def _parse_category(raw: Any) -> Category:
    if not isinstance(raw, dict):
        raise ManifestError("each [[category]] must be a table")
    category_id = _require(raw, "id", str)
    where = f"category {category_id!r}"
    return Category(
        id=category_id,
        title=_require(raw, "title", str),
        description=raw.get("description", ""),
        config=tuple(_parse_config(item, where) for item in raw.get("config", [])),
        data=tuple(_relative_path(p, where) for p in raw.get("data", [])),
        favourites=bool(_optional(raw, "favourites", bool, False)),
    )


def _parse_config(raw: Any, where: str) -> ConfigEntry:
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: config entries must be tables")
    groups = raw.get("groups")
    keys = raw.get("keys")
    return ConfigEntry(
        file=_relative_path(_require(raw, "file", str), where),
        groups=tuple(groups) if groups is not None else None,
        exclude_groups=tuple(raw.get("exclude_groups", [])),
        keys=tuple(keys) if keys is not None else None,
        exclude_keys=tuple(raw.get("exclude_keys", [])),
        replace=_optional(raw, "replace", bool, False),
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
