"""Wallpapers in use that are not in the home folder, but came with the old system.

Their path leads nowhere on another distribution, but a picture works everywhere. So one the
user has chosen is saved along, and restored to the user's own wallpapers. The setting is
changed to the new place then. This is also done if the new system has one at the same path, as
that may be another picture; two copies of the same do no harm. One that was only preselected is
not in the settings: it is a default, and the new system has its own.

A wallpaper is a single picture, or a folder with one for each resolution (a "package"), of
which a setting names the folder or a picture in it. Of a package only the pictures and its
description are taken.

The backup has them under their name alone, and notes the path each had: it says which setting
is meant, never where something is written."""

import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path
from urllib.parse import quote, unquote

from keepsake.home_files import ENDINGS, LAYOUT, LOCKER, MAX_SIZE, HomeFile, LeftOut
from keepsake.i18n import i18n
from keepsake.kconfig import KConfigFile
from keepsake.paths import inside

FOLDER = "wallpapers"
"""Below ``$XDG_DATA_HOME``; also the name of the folder in the backup."""
WITH_PLASMA = ("Next",)
"""Those that every Plasma has; the others of its own are a package of their own."""
MAX_PACKAGE = 64 * 1024 * 1024
"""Plasma's own have up to 40 MB, for all resolutions together."""
DAY_AND_NIGHT = "#day-night"
"""What Plasma puts behind the path of a package whose picture changes with the time of day."""
_IN_PACKAGE = re.compile(r"(/.+)/contents/images[^/]*/[^/]+")
_PARTS = re.compile(r"metadata\.(?:json|desktop)|contents/images[\w-]*/[^/]+")


def _split(value: str) -> tuple[str, Callable[[str], str]]:
    """The path in a setting, and how to write another one in the same way."""
    suffix = DAY_AND_NIGHT if value.endswith(DAY_AND_NIGHT) else ""
    path = value.removesuffix(suffix)
    end = "/" if len(path) > 1 and path.endswith("/") else ""
    if path.startswith("file://"):
        plain = unquote(path.removeprefix("file://"))
        return os.path.normpath(plain), lambda new: "file://" + quote(new) + end + suffix
    return os.path.normpath(path) if path else "", lambda new: new + end + suffix


def root_of(path: str) -> str:
    """The wallpaper that a path belongs to: the package of a picture, or the path itself."""
    found = _IN_PACKAGE.fullmatch(path)
    return found[1] if found else path


def _values(file: str, document: KConfigFile, keys: tuple[str, ...]) -> Iterator[tuple]:
    if file not in (LAYOUT, LOCKER):
        return
    for group in document.groups():
        if "Wallpaper" in group:
            for key in keys:
                if value := document.get(group, key):
                    yield group, key, value


def named(
    settings: Iterable[tuple[str, str, KConfigFile]], home: str
) -> dict[str, dict[str, None]]:
    """Wallpapers outside of the home folder by path, with the categories of the settings."""
    found: dict[str, dict[str, None]] = {}
    for category, file, document in settings:
        for _group, _key, value in _values(file, document, ("Image",)):
            path = _split(value)[0]
            if path.startswith("/") and not (home.strip("/") and inside(path, home)):
                found.setdefault(root_of(path), {})[category] = None
    return found


def accepts(name: str, rest: str) -> bool:
    """Whether a file can be a wallpaper (no ``rest``) or belong to the package ``name``."""
    if not name or name.startswith(".") or "/" in name or "\0" in name + rest:
        return False
    if not rest:
        return _is_picture(name)
    return _PARTS.fullmatch(rest) is not None and (
        rest.startswith("metadata.") or _is_picture(rest)
    )


def _is_picture(name: str) -> bool:
    return name.lower().endswith(ENDINGS["wallpaper"])


def is_package(folder: Path) -> bool:
    try:
        return any(
            entry.name.startswith("images") and entry.is_dir()
            for entry in (folder / "contents").iterdir()
        )
    except OSError:
        return False


def find(
    settings: Iterable[tuple[str, str, KConfigFile]], home: Path
) -> tuple[list[HomeFile], list[LeftOut]]:
    """The wallpapers to save, and those that have to stay out."""
    found: list[HomeFile] = []
    left_out: list[LeftOut] = []
    names: set[str] = set()
    for root, uses in named(settings, str(home)).items():
        place, categories = Path(root), tuple(uses)
        if place.name in WITH_PLASMA and place.parent.name == FOLDER:
            continue
        package = is_package(place)
        if not package and not place.is_file():
            continue  # not here either
        members = tuple(_members(place)) if package else (("", place.resolve()),)
        size = sum(_size(source) for _, source in members)
        reason = None
        if not members or not (package or accepts(place.name, "")):
            reason = i18n("not a file of this kind")
        elif not all(os.access(source, os.R_OK) for _, source in members):
            reason = i18n("cannot be read")
        elif size > (MAX_PACKAGE if package else MAX_SIZE):
            reason = i18n("too large")
        elif place.name in names:
            reason = i18n("another one has the same name")
        if reason is not None:
            left_out.append(LeftOut(categories[0], root, reason))
            continue
        names.add(place.name)
        found.append(HomeFile(categories[0], root, "wallpaper", place, size, categories, members))
    return found, left_out


def _members(package: Path) -> Iterator[tuple[str, Path]]:
    """The files of a package with the place to read them from: distributions often have links
    to pictures elsewhere in it."""
    folders = [package, *sorted((package / "contents").glob("images*"))]
    for folder in folders:
        for path in sorted(folder.iterdir()):
            rest = path.relative_to(package).as_posix()
            if accepts(package.name, rest) and path.is_file():
                yield rest, path.resolve()


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def move(file: str, document: KConfigFile, moved: Mapping[str, str]) -> None:
    """Change the paths of wallpapers in a settings file: old path → new one."""
    for group, key, value in list(_values(file, document, ("Image", "PreviewImage"))):
        path, written = _split(value)
        root = root_of(path)
        if root in moved:
            document.set(group, key, written(moved[root] + path.removeprefix(root)))


def path_in(value: str) -> str:
    """The path of the wallpaper in a setting; empty if there is none, only a name."""
    path = _split(value)[0]
    return path if path.startswith("/") else ""
