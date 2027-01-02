"""Reading and changing the XML files in which KDE keeps places and bookmarks (XBEL). With minidom,
as KDE needs the prefixes and the document type as they are."""

from urllib.parse import quote, unquote
from xml.dom import expatbuilder, minidom
from xml.parsers.expat import ExpatError

MAX_SIZE = 4 * 1024 * 1024
MAX_DEPTH = 100
"""Of folders in each other."""
KDE = "http://www.kde.org"
LOCAL = "file://"
AS_QT = "/!$&'()*+,;=:@~"
"""What Qt leaves as it is in an address."""
PREFIXES = {
    "bookmark": "http://www.freedesktop.org/standards/desktop-bookmarks",
    "kdepriv": "http://www.kde.org/kdepriv",
    "mime": "http://www.freedesktop.org/standards/shared-mime-info",
}
"""What KDE declares at the top of a file it creates. It also reads and writes files without that,
such as those of other programs, and then uses the prefixes all the same."""
_TEXTS = (minidom.Node.TEXT_NODE, minidom.Node.CDATA_SECTION_NODE)


def parse(content: bytes) -> minidom.Document | None:
    """None if it is not such a file. KDE writes UTF-8 and no entities, with which a small
    file could fill the memory. In UTF-16, which has zeros, they would not be found."""
    if len(content) > MAX_SIZE or b"<!ENTITY" in content or b"\0" in content:
        return None
    try:
        # With namespaces, a prefix that is not declared would be an error.
        document = expatbuilder.parseString(content, namespaces=False)
        root = document.documentElement
        if root.tagName != "xbel":
            return None
        for prefix, meaning in PREFIXES.items():
            if not root.hasAttribute(f"xmlns:{prefix}"):
                root.setAttribute(f"xmlns:{prefix}", meaning)
        _tidy(root)
    except (ExpatError, ValueError, LookupError):
        return None
    return document


def dump(document: minidom.Document) -> bytes:
    return document.toprettyxml(indent=" ", encoding="UTF-8")


def moved(path: str, old: str, new: str) -> str:
    """``path`` with the home folder ``new`` instead of ``old``, if it is in that."""
    old, new = old.rstrip("/"), new.rstrip("/")
    return new + path[len(old) :] if (path + "/").startswith(old + "/") else path


def elements(node: minidom.Node) -> list[minidom.Element]:
    return [n for n in node.childNodes if n.nodeType == n.ELEMENT_NODE]


def _tidy(node: minidom.Element, depth: int = 0) -> None:
    """Take out the line breaks between elements, and make one text of several parts: between those,
    minidom would add line breaks."""
    if depth > MAX_DEPTH:
        raise ValueError("too many folders in each other")
    inner = elements(node)
    for child in list(node.childNodes):
        if inner and child.nodeType == child.TEXT_NODE and not child.data.strip():
            node.removeChild(child)
    if len(node.childNodes) > 1 and all(n.nodeType in _TEXTS for n in node.childNodes):
        set_text(node.ownerDocument, node, text(node))
    for child in inner:
        _tidy(child, depth + 1)


def text(node: minidom.Element) -> str:
    return "".join(n.data for n in node.childNodes if n.nodeType in _TEXTS)


def title(entry: minidom.Element) -> str:
    return next((text(n) for n in elements(entry) if n.tagName == "title"), "")


def path(entry: minidom.Element) -> str | None:
    """The folder a place leads to; None if it is not one on a disk."""
    address = entry.getAttribute("href")
    if not address.startswith(LOCAL + "/"):
        return None
    return unquote(address[len(LOCAL) :], errors="surrogateescape")


def set_path(entry: minidom.Element, path: str) -> None:
    entry.setAttribute("href", LOCAL + quote(path, safe=AS_QT, errors="surrogateescape"))


def notes_of(element: minidom.Element) -> minidom.Element | None:
    """Where KDE notes what it knows of a place, or of the whole list."""
    for info in elements(element):
        if info.tagName == "info":
            for notes in elements(info):
                if notes.tagName == "metadata" and notes.getAttribute("owner") == KDE:
                    return notes
    return None


def all_told(element: minidom.Element) -> dict[str, str]:
    notes = notes_of(element)
    return {n.tagName: text(n) for n in elements(notes)} if notes else {}


def told(element: minidom.Element, key: str) -> str | None:
    return all_told(element).get(key)


def tell(document: minidom.Document, element: minidom.Element, key: str, value: str) -> None:
    notes = notes_of(element)
    if notes is None:
        info = next((n for n in elements(element) if n.tagName == "info"), None)
        if info is None:
            info = element.insertBefore(document.createElement("info"), element.firstChild)
        notes = info.appendChild(document.createElement("metadata"))
        notes.setAttribute("owner", KDE)
    note = next((n for n in elements(notes) if n.tagName == key), None)
    if note is None:
        note = notes.appendChild(document.createElement(key))
    set_text(document, note, value)


def set_text(document: minidom.Document, node: minidom.Element, value: str) -> None:
    for child in list(node.childNodes):
        node.removeChild(child)
    node.appendChild(document.createTextNode(value))
