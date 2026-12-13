"""Default values from installed KConfigXT definitions (``config.kcfg/*.kcfg``).

Most defaults only exist in compiled code, but the settings modules install their
definitions. Recording them for the saved keys lets a restore on a newer Plasma recognise
a value that merely equalled the old default, and leave it to the new default instead.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from keepsake.selection import Selection

_NAMESPACE = "{http://www.kde.org/standards/kcfg/1.0}"

Index = dict[str, dict[str, dict[str, "Default | None"]]]
"""file → group → key → default; None where definitions disagree."""


@dataclass(frozen=True)
class Default:
    value: str
    type: str


def load(data_dirs: list[Path]) -> Index:
    """Read all ``config.kcfg/*.kcfg`` files; earlier directories take precedence."""
    index: Index = {}
    seen: set[str] = set()
    for directory in data_dirs:
        folder = directory / "config.kcfg"
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.kcfg")):
            if path.name in seen:
                continue
            seen.add(path.name)
            _read(path, index)
    return index


def relevant(index: Index, selection: Selection) -> dict[str, Any]:
    """The defaults of the saved keys, as stored in the archive's ``defaults.json``."""
    result: dict[str, dict[str, dict[str, dict[str, str]]]] = {}
    for item in selection.config:
        known = index.get(item.file)
        if not known:
            continue
        for group in item.groups:
            if len(group) != 1 or group[0] not in known:
                continue
            for key, locale in item.document.entries(group):
                default = known[group[0]].get(key)
                if locale is None and default is not None:
                    target = result.setdefault(item.file, {}).setdefault(group[0], {})
                    target[key] = {"value": default.value, "type": default.type}
    return result


def _read(path: Path, index: Index) -> None:
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return
    config_file = root.find(f"{_NAMESPACE}kcfgfile")
    name = config_file.get("name") if config_file is not None else None
    if not name:  # the file is chosen at runtime
        return
    for group in root.iter(f"{_NAMESPACE}group"):
        group_name = group.get("name")
        if not group_name or group.get("parentGroupName"):
            continue
        for entry in group.iter(f"{_NAMESPACE}entry"):
            key = entry.get("key") or entry.get("name")
            if not key or "$(" in key:  # parameterised entries
                continue
            default = _static_default(entry)
            if default is None:
                continue
            defaults = index.setdefault(name, {}).setdefault(group_name, {})
            value = Default(default, entry.get("type", "String"))
            if key in defaults and defaults[key] != value:
                defaults[key] = None  # conflicting definitions: unknown
            else:
                defaults.setdefault(key, value)


def _static_default(entry: ET.Element) -> str | None:
    for element in entry.findall(f"{_NAMESPACE}default"):
        if element.get("code") == "true" or element.get("param"):
            continue
        return (element.text or "").strip()
    return None
