#!/usr/bin/env python3
"""Find settings of KDE programs that Keepsake does not yet save.

Reads which files in ~/.config and which files and folders in ~/.local/share the installed KDE
programs name and lists those that are in no category and not in tools/left_out.toml, which
acts as an ignore list.

For each found application name we look for files:
- that end in "rc", and the files that the descriptions of settings (*.kcfg) name
- that are also folders in /usr/share, as most of these can have the user's own files too, if it
  is a folder in another one or begins like a name of KDE's,
- that the program itself makes from its name, such as "kid3rc", if they are there on this system,
- that are there on this system, in ~/.config or ~/.local/share (marked with a *).

Usage: tools/find_unsaved.py [--all]
  --all  also list what is left out, and why
"""

import re
import sys
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from keepsake import commands, file_types, manifest, own_apps, paths
from keepsake.paths import inside

LEFT_OUT = Path(__file__).parent / "left_out.toml"
PROGRAMS = (
    "bin", "libexec/*", "lib/*", "lib64/*", "lib/*-linux-gnu/*", "lib/kf6/**/*",
    "lib*/qt6/plugins/**/*", "lib/*-linux-gnu/qt6/plugins/**/*", "libexec/kf6/**/*",
)  # fmt: skip
BY_CODE = (
    *commands.FOLDERS, own_apps.APPS, own_apps.MENUS, own_apps.DIRECTORIES, file_types.FOLDER,
)  # fmt: skip
"""Folders in no manifest: only some of the files in them are the user's."""
LARGEST = 64 * 1024 * 1024
KDE = b"libKF6"
"""In each program and library that uses one of KDE's: its name is in the list of what to load."""
NAME = re.compile(r"/?([A-Za-z0-9_][\w.+-]*(?:/[\w.+-]+)*)/?")
BYTES = re.compile(rb"[\w./+-]{4,80}")
WIDE = re.compile(rb"(?:[\w./+-]\0){4,80}")
"""As Qt has its texts in a program."""
SETTINGS = re.compile(r"[A-Za-z][\w.-]*[a-z]rc")
NOT_SETTINGS = ("*.knsrc", "*.rc", "*.qrc", "*Src", "*_rc", "*-src", "*.src", "lib*")
"""These only look alike: descriptions of a shop or a window, and names in the code."""


@dataclass
class Found:
    settings: dict[str, set[str]] = field(default_factory=dict)
    data: dict[str, set[str]] = field(default_factory=dict)
    """Each name with the programs that have it."""


def names_in(path: Path) -> set[str]:
    """What may be the name of a file or folder in a program; empty for one not of KDE."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > LARGEST:
            return set()
        content = path.read_bytes()
    except OSError:
        return set()
    if not content.startswith(b"\x7fELF") or not (KDE in content or path.name.startswith("libKF6")):
        return set()
    texts = {m.decode("latin1") for m in BYTES.findall(content)}
    texts |= {m.decode("utf-16-le") for m in WIDE.findall(content)}
    return {m[1] for text in texts if (m := NAME.fullmatch(text))}


def programs(prefix: Path) -> list[Path]:
    patterns = (p if "*" in p else f"{p}/*" for p in PROGRAMS)
    return sorted({path for pattern in patterns for path in prefix.glob(pattern)})


def described(data_dirs: Iterable[Path]) -> Iterator[tuple[str, str]]:
    """The settings files that the descriptions name, and which description does."""
    for folder in data_dirs:
        for path in sorted((folder / "config.kcfg").glob("*.kcfg")):
            try:
                root = ET.parse(path).getroot()
            except (OSError, ET.ParseError):
                continue
            for element in root.iter():
                name = element.get("name") if element.tag.endswith("kcfgfile") else None
                if name:
                    yield name, path.name


def from_their_names(data_dirs: Iterable[Path], config: Path) -> Iterator[tuple[str, str]]:
    """What is named like an application of KDE's in ``~/.config``, and its desktop file. Most
    programs do not have that name as a text, as KConfig makes it."""
    for folder in data_dirs:
        for path in sorted((folder / "applications").glob("org.kde.*.desktop")):
            program = path.stem.removeprefix("org.kde.")
            for name in (f"{program}rc", program):
                if (config / name).exists():
                    yield name, path.name


def find(names: Iterable[tuple[str, set[str]]], config: Path, data: list[Path]) -> Found:
    """``names``: those in each program. ``data``: the user's folder first, then the system's."""
    found = Found()
    by_name: dict[str, set[str]] = {}
    for program, its in names:
        for name in its:
            by_name.setdefault(name, set()).add(program)
    for name, who in by_name.items():
        is_settings = "/" not in name and SETTINGS.fullmatch(name)
        if (is_settings and not any(fnmatchcase(name, p) for p in NOT_SETTINGS)) or (
            "." in name.strip(".") and (config / name).is_file()
        ):
            found.settings[name] = who
        here = data[0] / name
        of_kde = "/" in name or name.startswith(("k", "plasma", "org.kde."))
        if (
            here.is_dir()
            or ("." in name and here.is_file())
            or (of_kde and any((folder / name).is_dir() for folder in data[1:]))
        ):
            found.data[name] = who
    for name, where in (*described(data[1:]), *from_their_names(data[1:], config)):
        found.settings.setdefault(name, set()).add(where)
    return found


def is_saved(name: str, categories: Iterable[manifest.Category], *, settings: bool) -> bool:
    if not settings and any(inside(name, f) or inside(f, name) for f in BY_CODE):
        return True
    for category in categories:
        if settings and any(e.file == name or e.matches(name) for e in category.config):
            return True
        for path in category.data:
            path = path.removeprefix("~/.config/") if settings else path
            if inside(name, path) or inside(path, name):
                return True
    return False


def left_out(kind: str) -> dict[str, str]:
    """The patterns of what is left out, and why."""
    groups = tomllib.loads(LEFT_OUT.read_text())[kind]
    return {name: group["why"] for group in groups for name in group["names"]}


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["--all"]):
        print(__doc__)
        return 2
    files = programs(Path("/usr"))
    with ProcessPoolExecutor(max_workers=4) as pool:
        names = list(
            zip((p.name for p in files), pool.map(names_in, files, chunksize=32), strict=True)
        )
    of_kde = [(program, its) for program, its in names if its]
    print(f"{len(of_kde)} programs and libraries use KDE's libraries")
    config, data = paths.config_home(), paths.data_dirs()
    found = find(of_kde, config, data)
    # Also what only Plasma 5 has: the one of today may still name it, to take it over.
    categories = [c for version in (6, 5) for c in manifest.load_builtin(version).categories]
    count = 0
    for kind, its, here in (("settings", found.settings, config), ("data", found.data, data[0])):
        reasons = left_out(kind)
        print(f"\n{paths.short(here)}:")
        for name, who in sorted(its.items(), key=lambda item: item[0].lower()):
            if is_saved(name, categories, settings=kind == "settings"):
                continue
            why = next((w for pattern, w in reasons.items() if fnmatchcase(name, pattern)), None)
            if why is None:
                count += 1
            elif not arguments:
                continue
            mark = "*" if (here / name).exists() else " "
            some = ", ".join(sorted(who)[:3]) + (", …" if len(who) > 3 else "")
            print(f"{mark} {name}  ({some})" + (f": {why}" if why else ""))
    print(f"\n{count} to look at")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
