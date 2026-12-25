"""Names of settings whose config key System Settings does not tell.

``labels.py`` reads most names from System Settings itself. For the common settings it finds
none for, ``setting_names.toml`` has them: in KDE's own words where possible, so that KDE's
translations apply, and otherwise in Keepsake's."""

import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from functools import cache
from importlib import resources

from keepsake.i18n import Message, i18nc

OWN = "the name of a setting"
"""The context of Keepsake's own names, for translators."""
VALUE = "the value of a setting"
"""The same for the values."""


@dataclass(frozen=True)
class Name:
    text: str | None
    """In English, as KDE's catalog has it; None if the page's name is the setting's."""
    context: str | None = None
    catalog: str | None = None
    """KDE's translations that have the text; None for a text of Keepsake's own."""
    module: str = ""
    """The page of System Settings, such as ``kcm_fonts``."""
    section: str | None = None
    page_catalog: str | None = None
    """The translations that have the section."""
    values: dict[str, str] = field(default_factory=dict)
    """A value as in the file → Keepsake's text for it, in English."""

    def own(self) -> str:
        """A text of Keepsake's own, translated."""
        return i18nc(OWN, self.text or "")

    def own_values(self) -> dict[str, str]:
        return {value: i18nc(VALUE, text) for value, text in self.values.items()}


def texts() -> Iterator[Message]:
    """Keepsake's own texts, for ``tools/collect_texts.py``; KDE translates the others."""
    for page in _pages():
        for key, name in _names(page).items():
            if name.text and not name.catalog:
                yield Message(name.text, OWN, f"{page['file']}: {key}")
            for value, text in name.values.items():
                yield Message(text, VALUE, f"{page['file']}: {key} = {value}")


def find(file: str, group: str, key: str) -> Name | None:
    """``group``: subgroups are joined with ``][``, as in the file."""
    exact, begins = _table()
    found = exact.get((file, group, key))
    if found is None:
        for (name, start, entry), value in begins.items():
            if (name, entry) == (file, key) and group.startswith(start):
                return value
    return found


Table = dict[tuple[str, str, str], Name]


def _pages() -> list[dict]:
    text = (resources.files("keepsake.known") / "setting_names.toml").read_text()
    return tomllib.loads(text)["page"]


@cache
def _table() -> tuple[Table, Table]:
    """The names by file, group and key; the second one by how the group begins."""
    exact: Table = {}
    begins: Table = {}
    for page in _pages():
        for key, name in _names(page).items():
            for group in page["groups"]:
                table = begins if group.endswith("*") else exact
                table[page["file"], group.removesuffix("*"), key] = name
    return exact, begins


def _names(page: dict) -> dict[str, Name]:
    catalog = page.get("catalog")
    place = (page.get("module", ""), page.get("section"), catalog)
    names = {key: Name(None, None, None, *place) for key in page.get("page_itself", [])}
    for key, text in page.get("settings", {}).items():
        told = {"text": text} if isinstance(text, str) else text
        names[key] = Name(told["text"], told.get("context"), catalog, *place)
    for key, text in page.get("own", {}).items():
        names[key] = Name(text, None, None, *place)
    values = page.get("values", {})
    for key in names if "*" in values else values:
        names[key] = replace(names[key], values=values.get(key) or values["*"])
    return names
