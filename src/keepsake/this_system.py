"""Settings that must fit what this system has: the language and formats, and the folders for
documents and the like. What does not fit is left as it is here. Also the names of some of them,
and passwords in the address of a proxy."""

import ctypes
import os
import re
from collections.abc import Iterable
from pathlib import Path

from keepsake.i18n import i18n, mark
from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.named_files import Shown
from keepsake.paths import below

REGION = "plasma-localerc"
FORMATS = ("Formats",)
FOLDERS = "user-dirs.dirs"
"""Of xdg-user-dirs, for all desktops. It has no groups, and its values are in quotes."""
PROXY = "kioslaverc"
PROXIES = ("Proxy Settings",)
AUTOMOUNT = "kded_device_automounterrc"
TRASH = "ktrashrc"
TRASH_DEFAULTS = {
    "Days": ("7", "Int"),
    "LimitReachedAction": ("0", "Int"),
    "Percent": ("10", "Double"),
    "UseSizeLimit": ("true", "Bool"),
    "UseTimeLimit": ("false", "Bool"),
}
"""Compiled into KIO (``trashimpl.cpp``), the same for each disk. Dolphin always writes all."""
FILES = (REGION, FOLDERS, PROXY, AUTOMOUNT)

FOLDER_NAMES = {
    "XDG_DESKTOP_DIR": mark("Desktop"),
    "XDG_DOCUMENTS_DIR": mark("Documents"),
    "XDG_DOWNLOAD_DIR": mark("Downloads"),
    "XDG_MUSIC_DIR": mark("Music"),
    "XDG_PICTURES_DIR": mark("Pictures"),
    "XDG_PROJECTS_DIR": mark("Projects"),
    "XDG_PUBLICSHARE_DIR": mark("Public"),
    "XDG_TEMPLATES_DIR": mark("Templates"),
    "XDG_VIDEOS_DIR": mark("Videos"),
}
LOCALE = re.compile(r"[\w.@-]+", re.ASCII)
LC_ALL_MASK = 0x1FBF
"""Of glibc."""
PASSWORD = re.compile(r"(?:[\w+.-]+://)?[^/@\s:]*:[^/\s]+@")
"""In an address: ``http://user:password@host``."""


def has_locale(name: str) -> bool:
    """Whether a locale such as ``de_DE.UTF-8`` is installed. With one that is not, programs fall
    back to plain English without umlauts, and some do not start."""
    if not LOCALE.fullmatch(name):  # from a backup; a path would be opened
        return False
    try:
        library = ctypes.CDLL(None)
        library.newlocale.restype = ctypes.c_void_p
        library.newlocale.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p)
        library.freelocale.argtypes = (ctypes.c_void_p,)
        found = library.newlocale(LC_ALL_MASK, name.encode(), None)
    except (OSError, AttributeError):
        return False
    if found:
        library.freelocale(found)
    return bool(found)


def folder(value: str, home: Path) -> Path | None:
    """The folder that a value in ``user-dirs.dirs`` stands for."""
    path = value.strip().strip('"')
    if path == "$HOME" or path.startswith("$HOME/"):
        path = str(home) + path[len("$HOME") :]
    return Path(path) if path.startswith("/") else None


def folders(config_home: Path, home: Path) -> dict[str, Path]:
    """The folders for documents and the like by their key, such as ``XDG_MUSIC_DIR``."""
    document = KConfigFile.read_or_empty(config_home / FOLDERS)
    return {
        key: found
        for (key, _), entry in document.entries(()).items()
        if (found := folder(entry.value or "", home)) is not None
    }


def to_make(file: str, value: str | None, home: Path) -> Path | None:
    """The folder that a value names, if it is missing and can be made: only below the home
    folder, as one elsewhere is likely on a disk that is not mounted."""
    place = folder(value, home) if file == FOLDERS and value else None
    if place is None or ".." in place.parts or not below(place, home):
        return None
    if any(c in str(place) for c in '\\"$`') or os.path.lexists(place):
        return None
    above = next(p for p in place.parents if os.path.lexists(p))
    return place if above.is_dir() and os.access(above, os.W_OK) else None


def has_password(file: str, group: GroupPath, value: str | None) -> bool:
    """Whether a value is the address of a proxy with a password in it, in plain text as in the
    file. It is saved as it is, but the user should know."""
    return file == PROXY and group == PROXIES and bool(value and PASSWORD.match(value))


def is_password(file: str, group: GroupPath, key: str, value: str | None) -> bool:
    """The same, or the password alone, as Kid3 has it."""
    return has_password(file, group, value) or (
        bool(value) and (file, group, key) == ("kid3rc", ("Network",), "ProxyPassword")
    )


def with_passwords(documents: Iterable[tuple[str, str, KConfigFile]]) -> list[tuple[str, str]]:
    """The (category, file) of the settings with a password, each once."""
    return list(
        dict.fromkeys(
            (category, file)
            for category, file, document in documents
            if file in (PROXY, "kid3rc")
            for group in document.groups()
            for (key, _locale), entry in document.entries(group).items()
            if is_password(file, group, key, entry.value)
        )
    )


def fit(
    file: str, saved: KConfigFile, current: KConfigFile, home: Path
) -> list[tuple[str, Path | None]]:
    """Take what this system has where the saved value cannot be used; says so for the user. A
    folder that can be made comes with the text about it, and its setting is left to the plan."""

    def stays(group: GroupPath, key: str) -> None:
        here = current.get(group, key)
        if here is None:
            saved.remove(group, key)
        else:
            saved.set(group, key, here)

    notes: dict[str, Path | None] = {}
    for group in saved.groups():
        for (key, locale), entry in list(saved.entries(group).items()):
            value = entry.value
            if not value or entry.deleted or locale is not None:
                continue
            if file == REGION and group == FORMATS and not has_locale(value):
                stays(group, key)
                text = i18n(
                    "the language or region “{name}” is not installed here, so what uses it stays "
                    "as it is",
                    name=value,
                )
                notes[text] = None
            elif file == FOLDERS:
                place = folder(value, home)
                if place is None or not place.is_dir():
                    makes = to_make(file, value, home)
                    if makes is None:
                        stays(group, key)
                    elif current.get(group, key) == value:
                        continue  # named here as well: nothing to restore
                    text = i18n(
                        "the folder {path} for “{name}” does not exist here, so that stays "
                        "as it is",
                        path=place or value,
                        name=folder_name(key),
                    )
                    notes[text] = makes
    return list(notes.items())


def folder_name(key: str) -> str:
    known = FOLDER_NAMES.get(key)
    return i18n(known) if known else key


def shown(file: str, group: GroupPath, key: str, value: str | None) -> Shown:
    """What to call such a setting where the table of names (setting_names.toml) cannot tell."""
    if file == FOLDERS:
        path = value.strip().strip('"').replace("$HOME", "~", 1) if value else None
        return Shown(i18n("Folders"), folder_name(key), path)
    if file == AUTOMOUNT and len(group) == 2:
        device = group[1].rpartition("/")[2]
        return Shown(i18n("Device {name}", name=device))
    return Shown()
