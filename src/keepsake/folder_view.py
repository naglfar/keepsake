"""How Dolphin shows all folders (``dolphin/view_properties/global``): icons or a list, the order,
whether hidden files are shown.

It is in a file there or, since Dolphin 24.12, in an extended attribute of the folder, where the
disk can keep those. Each version reads the file first. So a backup always has the file, and a
restore writes it; Dolphin then moves it into the attribute itself.

Only this folder: beside it are those of single folders, which tell where the user has been."""

import os
from pathlib import Path

from keepsake import disk
from keepsake.kconfig import KConfigFile

FOLDER = "dolphin/view_properties/global"
FILE = f"{FOLDER}/.directory"
ATTRIBUTE = "user.kde.fm.viewproperties#1"
MAX_SIZE = 1 << 20

GROUPS = (("Dolphin",), ("Settings",))
"""Without one of them in the file, Dolphin reads the attribute."""
CHANGED = (("Dolphin",), "Timestamp")
"""When the view was last changed. Dolphin only looks at it for single folders."""
DEFAULT = b"[Dolphin]\nVersion=4\n"
"""Dolphin's own defaults. Without the version it takes the rest for that of an old one."""


def is_it(path: Path) -> bool:
    return path.as_posix().endswith("/" + FILE)


def read(path: Path) -> bytes | None:
    """What Dolphin reads for the file ``path``, from there or the attribute; None if nothing is
    set. Raises OSError if the file cannot be read."""
    content = path.read_bytes() if path.is_file() else b""
    if has_view(content):
        return content
    attribute = _attribute(path.parent)
    if not attribute:
        return None
    return content + b"\n" * bool(content and not content.endswith(b"\n")) + attribute


def has_view(content: bytes) -> bool:
    groups = KConfigFile.parse(content).groups()
    return any(group in groups for group in GROUPS)


def to_save(content: bytes) -> bytes:
    document = KConfigFile.parse(content)
    document.remove(*CHANGED)
    return document.dump()


def same(one: bytes, other: bytes) -> bool:
    return _values(one) == _values(other)


def into_file(path: Path) -> None:
    """Put what applies now into the file, before that is copied for undo. Dolphin may move what a
    restore writes into the attribute, where undo would not find it. The earlier version as a file
    applies in any case, even if it only says that nothing had been set."""
    if os.path.lexists(path) and not path.is_file():
        return
    content = path.read_bytes() if path.is_file() else b""
    if has_view(content):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    applies = read(path) or content + b"\n" * bool(content) + DEFAULT
    disk.atomic_write(path, applies, 0o600, sync=False)


def _values(content: bytes) -> dict:
    document = KConfigFile.parse(to_save(content))
    return {(g, k): e.value for g in GROUPS for k, e in document.entries(g).items()}


def _attribute(folder: Path) -> bytes | None:
    if not hasattr(os, "getxattr"):  # not on every system
        return None
    try:
        return os.getxattr(folder, ATTRIBUTE)
    except OSError:  # none, or the disk cannot keep any
        return None
