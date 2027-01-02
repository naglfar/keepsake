"""The bookmarks of the file dialog, Dolphin, Konqueror and Kate.

A restore takes the order, folders and names of the backup, and keeps the bookmarks that only this
system has, in their folders. KDE reads such a file again when it changes."""

from collections import Counter
from collections.abc import Iterator
from xml.dom import minidom

from keepsake import xbel

SHARED = "kfile/bookmarks.xml"
"""Those of the file dialog. Dolphin has the same, if the file is there."""
DOLPHIN = "dolphin/bookmarks.xml"
"""Dolphin's own, as long as the other file is missing."""
KATE = "kate/fsbookmarks.xml"
"""Those of the file browser in Kate."""
FILES = (SHARED, DOLPHIN, "konqueror/bookmarks.xml", KATE)

ENTRIES = ("bookmark", "folder", "separator")
STATE = {"time_added", "time_visited", "visit_count"}
"""What KDE notes of a bookmark when it is opened."""


class Bookmarks:
    def __init__(self, document: minidom.Document) -> None:
        self._document = document
        self._root = document.documentElement

    @classmethod
    def parse(cls, content: bytes) -> "Bookmarks | None":
        """None if it is not such a file."""
        document = xbel.parse(content)
        return None if document is None else cls(document)

    def dump(self) -> bytes:
        return xbel.dump(self._document)

    def move_home(self, old: str, new: str) -> None:
        for entry in _bookmarks(self._root):
            path = xbel.path(entry)
            if path is None or (there := xbel.moved(path, old, new)) == path:
                continue
            xbel.set_path(entry, there)
            # The file dialog uses the address as the name.
            for name in [n for n in xbel.elements(entry) if n.tagName == "title"]:
                if xbel.text(name) in (path, xbel.LOCAL + path):
                    xbel.set_text(self._document, name, xbel.text(name).replace(path, there))

    def add(self, here: "Bookmarks") -> None:
        """Add the bookmarks that only ``here`` has, below the others of their folder. One that is
        elsewhere in this one has been moved since, and is not added again."""
        known = Counter(map(_address, _bookmarks(self._root)))
        only_here = set()
        for entry in _bookmarks(here._root):
            if known[_address(entry)]:
                known[_address(entry)] -= 1
            else:
                only_here.add(entry)
        self._add(self._root, here._root, only_here)

    def _add(
        self, mine: minidom.Element, other: minidom.Element, only_here: set[minidom.Element]
    ) -> None:
        folders = {xbel.title(f): f for f in reversed(_entries(mine)) if f.tagName == "folder"}
        for entry in _entries(other):
            if entry.tagName == "bookmark" and entry in only_here:
                mine.appendChild(self._document.importNode(entry, True))
            elif entry.tagName == "folder":
                inner = list(_bookmarks(entry))
                folder = folders.get(xbel.title(entry))
                if folder is not None:
                    self._add(folder, entry, only_here)
                elif all(e in only_here for e in inner):  # with its separators, also an empty one
                    mine.appendChild(self._document.importNode(entry, True))
                elif any(e in only_here for e in inner):
                    folder = mine.appendChild(self._document.importNode(entry, False))
                    for node in xbel.elements(entry):
                        if node.tagName not in ENTRIES:
                            folder.appendChild(self._document.importNode(node, True))
                    self._add(folder, entry, only_here)

    def same_as(self, other: "Bookmarks") -> bool:
        return _form(self._root) == _form(other._root)


def _entries(folder: minidom.Element) -> list[minidom.Element]:
    return [node for node in xbel.elements(folder) if node.tagName in ENTRIES]


def _bookmarks(folder: minidom.Element) -> Iterator[minidom.Element]:
    """All below ``folder``, also in the folders in it."""
    for entry in _entries(folder):
        if entry.tagName == "bookmark":
            yield entry
        elif entry.tagName == "folder":
            yield from _bookmarks(entry)


def _address(entry: minidom.Element) -> str:
    path = xbel.path(entry)
    return entry.getAttribute("href") if path is None else path.rstrip("/")


def _form(node: minidom.Element) -> tuple:
    """An element without what means nothing: the order of attributes, whether a folder is open in
    the editor, and what KDE notes of its use."""
    inner = [_form(n) for n in xbel.elements(node) if n.tagName not in STATE]
    inner = [f for f in inner if f[0] not in ("info", "metadata") or f[2] or f[3]]
    return (
        node.tagName,
        tuple(sorted((k, v) for k, v in node.attributes.items() if k != "folded")),
        "" if inner else xbel.text(node).strip(),
        tuple(inner),
    )
