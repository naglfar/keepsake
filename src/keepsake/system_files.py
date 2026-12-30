"""Wallpapers and sounds in use that are not in the home folder, but came with the old system.

A setting only has their path, or the name of a sound theme, which leads nowhere on another
distribution. But a picture or a sound works everywhere. So one the user has chosen is saved
along, and restored to the user's own wallpapers and sounds. One that was only preselected is
not in the settings: it is a default, and the new system has its own.

- **By path** (the wallpapers of the desktop and the lock screen, the sound of an event): the
  setting is changed to the new place. This is also done if the new system has something at the
  same path, as that may be another picture; two copies of the same do no harm.
- **By name** (the sound theme, and in Plasma 5 the sound of an event): Plasma looks for it in the
  folders for sounds, so it is only copied if the new system has none of that name.

A wallpaper is a single picture, or a folder with one for each resolution (a "package"), of
which a setting names the folder or a picture in it. A sound theme is always a folder. Of a
folder only the pictures or sounds and its description are taken.

The backup has them as ``<folder>/<name>``, and notes the path each had: it says which setting
is meant, never where something is written."""

import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote

from keepsake.home_files import ENDINGS, LAYOUT, LOCKER, MAX_SIZE, HomeFile, Kind, LeftOut
from keepsake.i18n import i18n
from keepsake.kconfig import KConfigFile
from keepsake.paths import inside

MAX_PACKAGE = 64 * 1024 * 1024
"""Plasma's own wallpapers have up to 40 MB, for all resolutions together."""
GLOBALS = "kdeglobals"
EVENTS = ".notifyrc"
DAY_AND_NIGHT = "#day-night"
"""What Plasma puts behind the path of a package whose picture changes with the time of day."""
_IN_PACKAGE = re.compile(r"(/.+)/contents/images[^/]*/[^/]+")


@dataclass(frozen=True)
class Sort:
    folder: str
    """Below ``$XDG_DATA_HOME``, and in the backup."""
    kind: Kind
    package: Kind
    """What a folder of them is."""
    parts: re.Pattern[str]
    """The files that belong to such a folder, besides its description."""
    description: re.Pattern[str]
    with_plasma: tuple[str, ...]
    """Those that every Plasma has; further ones of its own are packages of their own."""


WALLPAPERS = Sort(
    "wallpapers",
    "wallpaper",
    "wallpaper",
    re.compile(r"contents/images[\w-]*/[^/]+"),
    re.compile(r"metadata\.(?:json|desktop)"),
    ("Next",),
)
SOUNDS = Sort(
    "sounds",
    "sound",
    "sound-theme",
    re.compile(r"(?:[\w-][\w.-]*/)*[^/]+"),
    re.compile(r"index\.theme"),
    ("ocean", "freedesktop"),
)
SORTS = {sort.folder: sort for sort in (WALLPAPERS, SOUNDS)}

Root = str
"""What a setting means: the path of a wallpaper or sound, or only a name (``by_name``)."""


def _split(value: str) -> tuple[str, Callable[[str], str]]:
    """The path in a setting, and how to write another one in the same way."""
    suffix = DAY_AND_NIGHT if value.endswith(DAY_AND_NIGHT) else ""
    path = value.removesuffix(suffix)
    end = "/" if len(path) > 1 and path.endswith("/") else ""
    if path.startswith("file://"):
        plain = unquote(path.removeprefix("file://"))
        return os.path.normpath(plain), lambda new: "file://" + quote(new) + end + suffix
    return os.path.normpath(path) if path else "", lambda new: new + end + suffix


def _root_of(path: str) -> Root:
    """The wallpaper that a path belongs to: the package of a picture, or the path itself."""
    found = _IN_PACKAGE.fullmatch(path)
    return found[1] if found else path


def _paths(file: str, document: KConfigFile, *, preview: bool = False) -> Iterator[tuple]:
    """The settings of a file that hold such a path, as (folder, group, key, value)."""
    if file in (LAYOUT, LOCKER):
        folder, keys = "wallpapers", ("Image", "PreviewImage") if preview else ("Image",)
    elif file.endswith(EVENTS):
        folder, keys = "sounds", ("Sound",)
    else:
        return
    for group in document.groups():
        if folder == "wallpapers" and "Wallpaper" not in group:
            continue  # widgets have pictures as well, such as an icon
        for key in keys:
            if value := document.get(group, key):
                yield folder, group, key, value


def named(
    settings: Iterable[tuple[str, str, KConfigFile]], home: str
) -> dict[tuple[str, Root], dict[str, None]]:
    """What the settings name that is not in the home folder, by folder and path (or name of a
    theme), with the categories of the settings."""
    found: dict[tuple[str, Root], dict[str, None]] = {}
    for category, file, document in settings:
        for folder, _group, _key, value in _paths(file, document):
            path = _split(value)[0]
            if path.startswith("/") and not (home.strip("/") and inside(path, home)):
                found.setdefault((folder, _root_of(path)), {})[category] = None
            elif folder == "sounds" and accepts(SOUNDS, value, ""):
                found.setdefault((folder, value), {})[category] = None
        theme = document.get(("Sounds",), "Theme") if file == GLOBALS else None
        if theme and _is_name(theme):
            found.setdefault(("sounds", theme), {})[category] = None
    return found


def _is_name(name: str) -> bool:
    return bool(name) and not name.startswith(".") and "/" not in name and "\0" not in name


def accepts(sort: Sort, name: str, rest: str) -> bool:
    """Whether a file can be a single picture or sound (no ``rest``), or belong to the folder
    ``name``."""
    if not _is_name(name) or "\0" in rest or ".." in rest.split("/"):
        return False
    if not rest:
        return _is_media(sort, name)
    if sort.description.fullmatch(rest):
        return True
    return sort.parts.fullmatch(rest) is not None and _is_media(sort, rest)


def _is_media(sort: Sort, name: str) -> bool:
    return name.lower().endswith(ENDINGS["wallpaper" if sort is WALLPAPERS else "sound"])


def is_package(sort: Sort, folder: Path) -> bool:
    try:
        if sort is SOUNDS:
            return (folder / "index.theme").is_file()
        return any(
            entry.name.startswith("images") and entry.is_dir()
            for entry in (folder / "contents").iterdir()
        )
    except OSError:
        return False


def by_name(name: str, data_dirs: Iterable[Path]) -> Path | None:
    """Where a sound theme or a sound is that is only named; the user's own come first."""
    for folder in data_dirs:
        place = folder / SOUNDS.folder / name
        if is_package(SOUNDS, place) or (_is_media(SOUNDS, name) and place.is_file()):
            return place
    return None


# -- saving -------------------------------------------------------------------------------


def find(
    settings: Iterable[tuple[str, str, KConfigFile]],
    home: Path,
    data_dirs: Iterable[Path],
    copied: Iterable[Path] = (),
) -> tuple[list[HomeFile], list[LeftOut]]:
    """What to save, and what has to stay out. ``copied``: folders and files that are in the
    backup anyway."""
    folders, data_dirs = list(copied), list(data_dirs)
    found: list[HomeFile] = []
    left_out: list[LeftOut] = []
    names: set[tuple[str, str]] = set()
    for (folder, root), uses in named(settings, str(home)).items():
        sort, categories = SORTS[folder], tuple(uses)
        by_path = root.startswith("/")
        place = Path(root) if by_path else by_name(root, data_dirs)
        if place is None or any(inside(place, f) for f in folders):
            continue
        if place.name in sort.with_plasma and place.parent.name == folder:
            continue
        package = is_package(sort, place)
        if not package and not place.is_file():
            continue  # not here either
        members = tuple(_members(sort, place)) if package else (("", place.resolve()),)
        size = sum(_size(source) for _, source in members)
        reason = None
        if not members or not (package or accepts(sort, place.name, "")):
            reason = i18n("not a file of this kind")
        elif not all(os.access(source, os.R_OK) for _, source in members):
            reason = i18n("cannot be read")
        elif size > (MAX_PACKAGE if package else MAX_SIZE):
            reason = i18n("too large")
        elif (folder, place.name) in names:
            reason = i18n("another one has the same name")
        kind = sort.package if package else sort.kind
        if reason is not None:
            left_out.append(LeftOut(categories[0], str(place), reason, kind))
            continue
        names.add((folder, place.name))
        found.append(
            HomeFile(
                categories[0], str(place), kind, place, size, categories,
                members, f"{folder}/{place.name}",
            )
        )  # fmt: skip
    return found, left_out


def _members(sort: Sort, package: Path) -> Iterator[tuple[str, Path]]:
    """The files of a folder with the place to read them from: distributions often have links
    to files elsewhere in it."""
    for folder, _, files in sorted(os.walk(package)):
        for name in sorted(files):
            path = Path(folder, name)
            rest = path.relative_to(package).as_posix()
            if accepts(sort, package.name, rest) and path.is_file():
                yield rest, path.resolve()


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


# -- restoring ----------------------------------------------------------------------------


def move(file: str, document: KConfigFile, moved: Mapping[str, str]) -> None:
    """Change the paths in a settings file: old path → new one."""
    for _folder, group, key, value in list(_paths(file, document, preview=True)):
        path, written = _split(value)
        root = _root_of(path)
        if root in moved:
            document.set(group, key, written(moved[root] + path.removeprefix(root)))


def path_in(file: str, group: tuple[str, ...], key: str, value: str | None) -> str:
    """The path in a setting if it is one of these, or the name of a sound; empty if not."""
    document = KConfigFile()
    document.set(group, key, value or "")
    for _folder, _group, _key, found in _paths(file, document):
        path = _split(found)[0]
        return path if path.startswith("/") or accepts(SOUNDS, found, "") else ""
    return ""
