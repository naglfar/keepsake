"""Default values from installed KConfigXT definitions (``config.kcfg/*.kcfg``).

Most defaults only exist in compiled code, but the settings modules install their
definitions. The archive records them for every key in the saved scope, set or not, so a
restore on another Plasma version can see where a default changed: for a key the user
never set (or set to the old default), it can ask whether to keep the old behavior or
take the new default.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from keepsake.selection import Selection, wants_group, wants_key

_NAMESPACE = "{http://www.kde.org/standards/kcfg/1.0}"

# Definitions whose config file is passed in at runtime (<kcfgfile arg="true"/>), for the
# files Keepsake handles.
RUNTIME_FILES = {
    "kwin.kcfg": "kwinrc",
    "nightlightsettings.kcfg": "kwinrc",
}

Index = dict[str, dict[str, dict[str, "Default | None"]]]
"""file → group → key → default; None where definitions disagree."""


@dataclass(frozen=True)
class Default:
    value: str
    type: str
    label: str | None = field(default=None, compare=False)
    """What the .kcfg file says the setting is; about half of them do. Not translated."""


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
    """The known defaults of all keys in the saved scope, for the archive's
    ``defaults.json`` (as ``to_json``)."""
    result: Index = {}
    for _category, entry in selection.scope:
        for group, keys in index.get(entry.file, {}).items():
            if not wants_group(entry, (group,), selection.never_groups):
                continue
            for key, default in keys.items():
                if default is not None and wants_key(entry, key):
                    result.setdefault(entry.file, {}).setdefault(group, {})[key] = default
    return to_json(result)


def to_json(index: Index) -> dict[str, Any]:
    """The defaults as plain data: file → group → key → {value, type}. This is how a
    backup stores them, and how ``origin.Classifier`` reads them."""
    return {
        file: {
            group: {key: {"value": d.value, "type": d.type} for key, d in keys.items() if d}
            for group, keys in groups.items()
        }
        for file, groups in index.items()
    }


def from_json(data: dict[str, Any]) -> Index:
    """Defaults as ``to_json`` wrote them, back in the form of ``load``."""
    index: Index = {}
    for file, groups in data.items():
        for group, keys in groups.items():
            for key, default in keys.items():
                if isinstance(default, dict) and "value" in default:
                    index.setdefault(file, {}).setdefault(group, {})[key] = Default(
                        str(default["value"]), str(default.get("type", "String"))
                    )
    return index


def _read(path: Path, index: Index) -> None:
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return
    config_file = root.find(f"{_NAMESPACE}kcfgfile")
    name = config_file.get("name") if config_file is not None else None
    name = name or RUNTIME_FILES.get(path.name)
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
            kind = entry.get("type", "String")
            if kind == "Enum":
                default = _enum_value(entry, default)
            defaults = index.setdefault(name, {}).setdefault(group_name, {})
            value = Default(default, kind, _label(entry))
            if key in defaults and defaults[key] != value:
                defaults[key] = None  # conflicting definitions: unknown
            else:
                defaults.setdefault(key, value)


def _label(entry: ET.Element) -> str | None:
    label = " ".join((entry.findtext(f"{_NAMESPACE}label") or "").split())
    return label or None


def _static_default(entry: ET.Element) -> str | None:
    for element in entry.findall(f"{_NAMESPACE}default"):
        # C++ to be run, not a value; kwin.kcfg says so in a way of its own.
        code = element.get("code") == "true" or element.get("type") == "code"
        if code or element.get("param"):
            continue
        return (element.text or "").strip()
    return None


def _enum_value(entry: ET.Element, default: str) -> str:
    """What KConfigXT writes for an enum default: the choice's value, else its name.

    Defaults are often written as C++ names such as ``Options::ClickToFocus``.
    """
    name = default.rsplit("::", 1)[-1]
    for choice in entry.iter(f"{_NAMESPACE}choice"):
        if choice.get("name") == name:
            return choice.get("value") or name
    return name
