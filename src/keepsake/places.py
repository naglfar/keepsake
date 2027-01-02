"""The places in the sidebar of Dolphin and the file dialog (``user-places.xbel``).

KDE keeps all of them in one file: its own, such as the home folder, those the user added, and
one entry for each disk that was ever there. A restore takes the order, names, icons and hidden
ones of the backup, and keeps the places that only this system has. KDE reads the file again when
it changes, and ignores the entries of disks that are missing."""

from collections.abc import Callable, Collection, Iterator, Mapping
from pathlib import Path
from xml.dom import minidom

from keepsake import xbel

FILE = "user-places.xbel"
FOLDERS = {
    "Desktop": "XDG_DESKTOP_DIR",
    "Documents": "XDG_DOCUMENTS_DIR",
    "Downloads": "XDG_DOWNLOAD_DIR",
    "Music": "XDG_MUSIC_DIR",
    "Pictures": "XDG_PICTURES_DIR",
    "Videos": "XDG_VIDEOS_DIR",
}
"""KDE's own places, as the file names them in any language → their key in ``user-dirs.dirs``."""
_VERSION = "kde_places_version"


class Places:
    def __init__(self, document: minidom.Document) -> None:
        self._document = document
        self._root = document.documentElement

    @classmethod
    def parse(cls, content: bytes) -> "Places | None":
        """None if it is not such a file."""
        document = xbel.parse(content)
        return None if document is None else cls(document)

    def dump(self) -> bytes:
        return xbel.dump(self._document)

    def move_home(self, old: str, new: str) -> None:
        for entry in self._entries():
            path = xbel.path(entry)
            if path is not None and (there := xbel.moved(path, old, new)) != path:
                xbel.set_path(entry, there)

    def use_folders(self, folders: Mapping[str, Path], coming: Collection[Path] = ()) -> None:
        """Let KDE's own places lead to the folders of this system (``folders``, by their key)
        where those of the other one are missing: they may be called something else here.
        ``coming`` are folders that will be there."""

        def there(folder: Path) -> bool:
            return folder in coming or folder.is_dir()

        for entry in self._entries():
            path, here = xbel.path(entry), folders.get(_own_folder(entry) or "")
            if path is None or here is None:
                continue
            if not there(Path(path)) and there(here):
                xbel.set_path(entry, str(here))

    def leave_out(self, unwanted: Callable[[str], bool], here: "Places | None") -> bool:
        """Take out the places with such a path that ``here`` does not have; whether there
        were any."""
        known = {_key(e) for e in here._entries()} if here else set()
        out = [
            entry
            for entry in self._entries()
            if (path := xbel.path(entry)) is not None
            and _key(entry) not in known
            and unwanted(path)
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
        # KDE has one place of its own for documents, whichever folder that is.
        own = {name: e for same in by_key.values() for e in same if (name := _own_folder(e))}
        for entry in list(others):
            if same := own.pop(_own_folder(entry), None):
                pairs.append((entry, same))
                others.remove(entry)
                by_key[_key(same)].remove(same)
        if same_system:
            by_id = {
                id_: e for same in by_key.values() for e in same if (id_ := xbel.told(e, "ID"))
            }
            for entry in others:
                if same := by_id.pop(xbel.told(entry, "ID"), None):
                    pairs.append((entry, same))
        for entry, same in pairs:
            kept.remove(same)
            # Only a number that KDE gave it, which would seem to be a change.
            if number := xbel.told(same, "ID"):
                xbel.tell(self._document, entry, "ID", number)
        for entry in kept:
            self._root.appendChild(self._document.importNode(entry, True))
        for key, value in xbel.all_told(here._root).items():
            mine = xbel.told(self._root, key)
            if mine is None:
                xbel.tell(self._document, self._root, key, value)
            elif key == _VERSION and value.isdigit() and mine.isdigit():
                # KDE adds or renames what came after the older one, and nothing twice.
                xbel.tell(self._document, self._root, key, min(value, mine, key=int))

    def same_as(self, other: "Places") -> bool:
        return _form(self._root) == _form(other._root)

    def _entries(self) -> Iterator[minidom.Element]:
        yield from [
            node
            for node in xbel.elements(self._root)
            if node.tagName not in ("info", "title", "desc")
        ]


def _own_folder(entry: minidom.Element) -> str | None:
    """Of KDE's own place for documents or the like, the key of its folder."""
    own = xbel.told(entry, "isSystemItem") == "true"
    return FOLDERS.get(xbel.title(entry)) if own else None


def _key(entry: minidom.Element) -> tuple[str, ...]:
    """What makes two entries the same place: a disk, or an address in the same application."""
    told = xbel.all_told(entry)
    if disk := told.get("uuid") or told.get("UDI"):
        return ("disk", disk)
    if address := entry.getAttribute("href"):
        path = xbel.path(entry)
        return ("place", address if path is None else path.rstrip("/"), told.get("OnlyInApp", ""))
    return ("other", entry.toxml())


def _form(node: minidom.Element) -> tuple:
    """An element without what means nothing: the order of its attributes and of KDE's notes, and
    that something is not hidden."""
    inner = [_form(n) for n in xbel.elements(node)]
    if node.tagName == "metadata":
        inner = sorted(f for f in inner if f[0] != "IsHidden" or f[2] == "true")
    return (
        node.tagName,
        tuple(sorted(node.attributes.items())),
        "" if inner else xbel.text(node).strip(),
        tuple(inner),
    )
