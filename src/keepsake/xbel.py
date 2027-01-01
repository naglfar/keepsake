"""Reading and changing the XML files in which KDE keeps places and bookmarks (XBEL). With minidom,
as KDE needs the prefixes and the document type as they are."""

from urllib.parse import quote, unquote
from xml.dom import minidom
from xml.parsers.expat import ExpatError

MAX_SIZE = 4 * 1024 * 1024
KDE = "http://www.kde.org"
LOCAL = "file://"
AS_QT = "/!$&'()*+,;=:@~"
"""What Qt leaves as it is in an address."""


def parse(content: bytes) -> minidom.Document | None:
    """None if it is not such a file."""
    if len(content) > MAX_SIZE or b"<!ENTITY" in content:
        return None
    try:
        document = minidom.parseString(content)
    except (ExpatError, ValueError, LookupError):
        return None
    if document.documentElement.tagName != "xbel":
        return None
    strip(document.documentElement)
    return document


def dump(document: minidom.Document) -> bytes:
    return document.toprettyxml(indent=" ", encoding="UTF-8")


def moved(path: str, old: str, new: str) -> str:
    """``path`` with the home folder ``new`` instead of ``old``, if it is in that."""
    old, new = old.rstrip("/"), new.rstrip("/")
    return new + path[len(old) :] if (path + "/").startswith(old + "/") else path


def elements(node: minidom.Node) -> list[minidom.Element]:
    return [n for n in node.childNodes if n.nodeType == n.ELEMENT_NODE]


def strip(node: minidom.Element) -> None:
    """Take out the line breaks between elements."""
    inner = elements(node)
    for child in list(node.childNodes):
        if inner and child.nodeType == child.TEXT_NODE and not child.data.strip():
            node.removeChild(child)
    for child in inner:
        strip(child)


def text(node: minidom.Element) -> str:
    return "".join(n.data for n in node.childNodes if n.nodeType in (n.TEXT_NODE, 4))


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
