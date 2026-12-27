"""What a settings dialog made with Qt Designer (a ``.ui`` file) calls the settings.

KConfig ties each control to its setting by name: ``kcfg_Duration`` is for ``Duration``. A
check box says itself what it is for, most others have a label beside them."""

import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field

PREFIX = "kcfg_"
WITH_TEXT = ("QCheckBox", "QRadioButton")

Words = tuple[str, str | None]
"""A text in English, and its context for translators."""


@dataclass(frozen=True)
class Control:
    label: tuple[Words, ...]
    """Parts to be joined: "Dim:" of the row, "Desktop" of the check box."""
    box: Words | None = None
    """The title of the group box it is in."""
    values: dict[str, Words] = field(default_factory=dict)
    """Of a combo box, which is saved as the number of the entry."""


def read(text: str | bytes) -> dict[str, Control]:
    """The controls by the name of their setting; those without any label are left out."""
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError, LookupError):
        return {}
    buddies = {
        buddy: words
        for label in _widgets(root, "QLabel")
        if (buddy := _plain(label, "buddy")) and (words := _words(label, "text"))
    }
    parents = {child: parent for parent in root.iter() for child in parent}
    found = {}
    for widget in _widgets(root):
        name = widget.get("name", "")
        if not name.startswith(PREFIX):
            continue
        kind = widget.get("class")
        own = _words(widget, "title" if kind == "QGroupBox" else "text")
        if kind in WITH_TEXT and own:
            beside = _row_label(widget, parents, above=True)
            label = (beside, own) if beside else (own,)
        elif kind == "QGroupBox" and own:
            label = (own,)
        else:
            beside = buddies.get(name) or _row_label(widget, parents)
            label = (beside,) if beside else ()
        if label:
            entries = widget.findall("item") if kind == "QComboBox" else []
            texts = [_words(entry, "text") for entry in entries]
            values = {str(i): words for i, words in enumerate(texts) if words}
            found[name.removeprefix(PREFIX)] = Control(label, _box(widget, parents), values)
    return found


def _widgets(root: ET.Element, kind: str | None = None) -> Iterator[ET.Element]:
    return (w for w in root.iter("widget") if kind in (None, w.get("class")))


def _property(element: ET.Element, name: str) -> ET.Element | None:
    return next((p for p in element.findall("property") if p.get("name") == name), None)


def _plain(element: ET.Element, name: str) -> str:
    found = _property(element, name)
    return "".join(found.itertext()).strip() if found is not None else ""


def _words(element: ET.Element, name: str) -> Words | None:
    found = _property(element, name)
    text = found.find("string") if found is not None else None
    if text is None or not (text.text or "").strip():
        return None
    return text.text or "", text.get("comment")


def _row_label(
    widget: ET.Element, parents: dict[ET.Element, ET.Element], above: bool = False
) -> Words | None:
    """The label in the first column of the control's row. ``above``: or else of the closest
    row above that has one, if a check box is there, too: the first of several has it for all."""
    item = widget
    while item in parents and not (item.tag == "item" and item.get("row")):
        item = parents[item]
    if item.tag != "item" or int(item.get("column", 0)) == 0:
        return None
    own = int(item.get("row", 0))
    first, boxes = {}, {own}
    for other in parents[item].findall("item"):
        row, content = int(other.get("row", 0)), other.find("widget")
        if int(other.get("column", 0)) == 0:
            first[row] = content
        elif content is not None and content.get("class") in WITH_TEXT:
            boxes.add(row)
    row = max((r for r in first if r <= own), default=own) if above else own
    label = first.get(row)
    if row not in boxes or label is None or label.get("class") != "QLabel":
        return None
    return _words(label, "text")


def _box(widget: ET.Element, parents: dict[ET.Element, ET.Element]) -> Words | None:
    while (widget := parents.get(widget)) is not None:  # type: ignore[assignment]
        if widget.get("class") == "QGroupBox":
            return _words(widget, "title")
    return None
