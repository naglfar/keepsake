"""Shortcuts customized in KDE applications.

KXMLGUI keeps a user's copy of an application's UI file in
``$XDG_DATA_HOME/kxmlgui5/<component>/<file>.rc``. Changed shortcuts are in its
``<ActionProperties>`` section, one ``<Action name="…" shortcut="…"/>`` each; the rest
of the copy is menus and toolbars. The files are saved and restored whole; this module
only reads the shortcuts out, to show them.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Shortcut:
    file: str
    """``<component>/<file>.rc``, relative to the kxmlgui5 folder."""
    action: str
    shortcut: str
    """As KXMLGUI writes it: alternatives separated by "; ", empty for none."""


def shortcuts(path: Path, name: str) -> list[Shortcut]:
    """The changed shortcuts of one UI file; ``name`` is how to call the file."""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return []
    namespace = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    found = []
    for action in root.iterfind(f".//{namespace}ActionProperties/{namespace}Action"):
        shortcut = action.get("shortcut")
        if shortcut is not None and action.get("name"):
            found.append(Shortcut(name, action.get("name", ""), shortcut))
    return found


def in_folders(data_home: Path, folders: list[str]) -> list[Shortcut]:
    """The changed shortcuts in the given folders below ``$XDG_DATA_HOME`` that belong to
    kxmlgui5, such as ``kxmlgui5/dolphin``."""
    found = []
    for folder in folders:
        if not folder.startswith("kxmlgui5/"):
            continue
        for path in sorted((data_home / folder).glob("*.rc")):
            found += shortcuts(path, f"{folder.removeprefix('kxmlgui5/')}/{path.name}")
    return found
