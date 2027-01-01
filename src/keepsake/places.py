"""The places in the sidebar of Dolphin and the file dialog (``user-places.xbel``).

KDE keeps all of them in one file: its own, such as the home folder, those the user added, and
one entry for each disk that was ever there. A restore takes the order, names, icons and hidden
ones of the backup, and keeps the places that only this system has. KDE reads the file again when
it changes, and ignores the entries of disks that are missing."""

from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from urllib.parse import quote, unquote
from xml.dom import minidom
from xml.parsers.expat import ExpatError

FILE = "user-places.xbel"
MAX_SIZE = 4 * 1024 * 1024
FOLDERS = {
    "Desktop": "XDG_DESKTOP_DIR",
    "Documents": "XDG_DOCUMENTS_DIR",
    "Downloads": "XDG_DOWNLOAD_DIR",
    "Music": "XDG_MUSIC_DIR",
    "Pictures": "XDG_PICTURES_DIR",
    "Videos": "XDG_VIDEOS_DIR",
}
"""KDE's own places, as the file names them in any language → their key in ``user-dirs.dirs``."""
_KDE = "http://www.kde.org"
_VERSION = "kde_places_version"
_LOCAL = "file://"
_AS_QT = "/!$&'()*+,;=:@~"
"""What Qt leaves as it is in an address."""


class Places:
    def __init__(self, document: minidom.Document) -> None:
        self._document = document
        self._root = document.documentElement

    @classmethod
    def parse(cls, content: bytes) -> "Places | None":
        """None if it is not such a file."""
        if len(content) > MAX_SIZE or b"<!ENTITY" in content:
            return None
        try:
            document = minidom.parseString(content)
        except (ExpatError, ValueError, LookupError):
            return None
        if document.documentElement.tagName != "xbel":
            return None
        _strip(document.documentElement)
        return cls(document)

    def dump(self) -> bytes:
        return self._document.toprettyxml(indent=" ", encoding="UTF-8")

    def move_home(self, old: str, new: str) -> None:
        old, new = old.rstrip("/"), new.rstrip("/")
        for entry in self._entries():
            path = _path(entry)
            if path is not None and (path + "/").startswith(old + "/"):
                _set_path(entry, new + path[len(old) :])

    def use_folders(self, folders: Mapping[str, Path]) -> None:
        """Let KDE's own places lead to the folders of this system (``folders``, by their key)
        where those of the other one are missing: they may be called something else here."""
        for entry in self._entries():
            path, key = _path(entry), FOLDERS.get(_title(entry))
            here = folders.get(key or "")
            if path is None or here is None or _told(entry, "isSystemItem") != "true":
                continue
            if not Path(path).is_dir() and here.is_dir():
                _set_path(entry, str(here))

    def leave_out(self, unwanted: Callable[[str], bool], here: "Places | None") -> bool:
        """Take out the places with such a path that ``here`` does not have; whether there
        were any."""
        known = {_key(e) for e in here._entries()} if here else set()
        out = [
            entry
            for entry in self._entries()
            if (path := _path(entry)) is not None and _key(entry) not in known and unwanted(path)
        ]
        for entry in out:
            self._root.removeChild(entry)
        return bool(out)

    def add_to(self, here: "Places", same_system: bool) -> None:
        """Make this what a restore writes: with the places that only ``here`` has below the
        others. On the same system, a place whose address was changed since is the same one."""
        kept = list(here._entries())
        # KDE may have the same disk twice, so each entry is matched with one only.
        by_key: dict[tuple[str, ...], list[minidom.Element]] = {}
        for entry in kept:
            by_key.setdefault(_key(entry), []).append(entry)
        pairs, others = [], []
        for entry in self._entries():
            same = by_key.get(_key(entry))
            if same:
                pairs.append((entry, same.pop(0)))
            else:
                others.append(entry)
        if same_system:
            by_id = {id_: e for same in by_key.values() for e in same if (id_ := _told(e, "ID"))}
            for entry in others:
                if same := by_id.pop(_told(entry, "ID"), None):
                    pairs.append((entry, same))
        for entry, same in pairs:
            kept.remove(same)
            # Only a number that KDE gave it, which would seem to be a change.
            if number := _told(same, "ID"):
                _tell(self._document, entry, "ID", number)
        for entry in kept:
            self._root.appendChild(self._document.importNode(entry, True))
        for key, value in _all_told(here._root).items():
            mine = _told(self._root, key)
            if mine is None:
                _tell(self._document, self._root, key, value)
            elif key == _VERSION and value.isdigit() and mine.isdigit():
                # KDE adds or renames what came after the older one, and nothing twice.
                _tell(self._document, self._root, key, min(value, mine, key=int))

    def same_as(self, other: "Places") -> bool:
        return _form(self._root) == _form(other._root)

    def _entries(self) -> Iterator[minidom.Element]:
        yield from [
            node for node in _elements(self._root) if node.tagName not in ("info", "title", "desc")
        ]


def _elements(node: minidom.Node) -> list[minidom.Element]:
    return [n for n in node.childNodes if n.nodeType == n.ELEMENT_NODE]


def _strip(node: minidom.Element) -> None:
    """Take out the line breaks between elements."""
    inner = _elements(node)
    for child in list(node.childNodes):
        if inner and child.nodeType == child.TEXT_NODE and not child.data.strip():
            node.removeChild(child)
    for child in inner:
        _strip(child)


def _text(node: minidom.Element) -> str:
    return "".join(n.data for n in node.childNodes if n.nodeType in (n.TEXT_NODE, 4))


def _title(entry: minidom.Element) -> str:
    return next((_text(n) for n in _elements(entry) if n.tagName == "title"), "")


def _path(entry: minidom.Element) -> str | None:
    """The folder a place leads to; None if it is not one on a disk."""
    address = entry.getAttribute("href")
    if not address.startswith(_LOCAL + "/"):
        return None
    return unquote(address[len(_LOCAL) :], errors="surrogateescape")


def _set_path(entry: minidom.Element, path: str) -> None:
    entry.setAttribute("href", _LOCAL + quote(path, safe=_AS_QT, errors="surrogateescape"))


def _notes(element: minidom.Element) -> minidom.Element | None:
    """Where KDE notes what it knows of a place, or of the whole list."""
    for info in _elements(element):
        if info.tagName == "info":
            for notes in _elements(info):
                if notes.tagName == "metadata" and notes.getAttribute("owner") == _KDE:
                    return notes
    return None


def _all_told(element: minidom.Element) -> dict[str, str]:
    notes = _notes(element)
    return {n.tagName: _text(n) for n in _elements(notes)} if notes else {}


def _told(element: minidom.Element, key: str) -> str | None:
    return _all_told(element).get(key)


def _tell(document: minidom.Document, element: minidom.Element, key: str, value: str) -> None:
    notes = _notes(element)
    if notes is None:
        info = next((n for n in _elements(element) if n.tagName == "info"), None)
        if info is None:
            info = element.insertBefore(document.createElement("info"), element.firstChild)
        notes = info.appendChild(document.createElement("metadata"))
        notes.setAttribute("owner", _KDE)
    note = next((n for n in _elements(notes) if n.tagName == key), None)
    if note is None:
        note = notes.appendChild(document.createElement(key))
    for child in list(note.childNodes):
        note.removeChild(child)
    note.appendChild(document.createTextNode(value))


def _key(entry: minidom.Element) -> tuple[str, ...]:
    """What makes two entries the same place: a disk, or an address in the same application."""
    told = _all_told(entry)
    if disk := told.get("uuid") or told.get("UDI"):
        return ("disk", disk)
    if address := entry.getAttribute("href"):
        path = _path(entry)
        return ("place", address if path is None else path.rstrip("/"), told.get("OnlyInApp", ""))
    return ("other", entry.toxml())


def _form(node: minidom.Element) -> tuple:
    """An element without what means nothing: the order of its attributes and of KDE's notes, and
    that something is not hidden."""
    inner = [_form(n) for n in _elements(node)]
    if node.tagName == "metadata":
        inner = sorted(f for f in inner if f[0] != "IsHidden" or f[2] == "true")
    return (
        node.tagName,
        tuple(sorted(node.attributes.items())),
        "" if inner else _text(node).strip(),
        tuple(inner),
    )
