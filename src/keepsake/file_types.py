"""File types the user has made or changed, as on the page "File Associations" of System Settings.

Each is an XML file in ``mime/packages``. Programs put theirs there as well, with any number of
types and any name. The file of the user is named after the one type in it."""

import re
from pathlib import Path

from keepsake.paths import inside

FOLDER = "mime/packages"
MAX_SIZE = 1024 * 1024
"""In bytes; real ones have a few hundred."""

TYPE = re.compile(rb"<mime-type\b[^>]*?\btype\s*=\s*[\"']([^\"'<>]+)[\"']")
BY_ENDING = "user-extension-"
"""Begins the name of a file that "Open With" has made for an ending without a type."""


def is_own(name: str, content: bytes) -> bool:
    types = TYPE.findall(content)
    if len(types) != 1 or not name.endswith(".xml"):
        return False
    named_after = types[0].decode("utf-8", "replace").replace("/", "-")
    return name.startswith(BY_ENDING) or name.lower() == f"{named_after}.xml".lower()


def here(data_home: Path) -> list[str]:
    """Those of this system, relative to ``data_home``."""
    found = []
    for path in sorted((data_home / FOLDER).glob("*.xml")):
        try:
            if path.stat().st_size <= MAX_SIZE and is_own(path.name, path.read_bytes()):
                found.append(f"{FOLDER}/{path.name}")
        except OSError:
            continue
    return found


def concerns(path: str | Path, data_home: Path) -> bool:
    """Whether the system has to be told of a change to a file."""
    return inside(path, data_home / "mime")
