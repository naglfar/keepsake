"""Default values from installed KConfigXT definitions (``config.kcfg/*.kcfg``).

Most defaults only exist in compiled code, but the settings modules install their
definitions. The archive records them for every key in the saved scope, set or not, so a
restore on another Plasma version can see where a default changed: for a key the user
never set (or set to the old default), it can ask whether to keep the old behavior or
take the new default.

KWin's scripts, and those effects that are one, bring such a definition along as well
(``contents/config/main.xml``).
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from keepsake.selection import Selection, wants_group, wants_key

_NAMESPACE = "{*}"  # some of the definitions of KWin's scripts have none
_TYPES = {t.lower(): t for t in ("Bool", "Int", "UInt", "Int64", "UInt64", "Double", "Enum")}
"""Compared by value; KConfig does not mind the case."""

# Definitions whose config file is passed in at runtime (<kcfgfile arg="true"/>), for the
# files Keepsake handles.
RUNTIME_FILES = {
    "kwin.kcfg": "kwinrc",
    "nightlightsettings.kcfg": "kwinrc",
}

KWIN_ADDONS = {"effects": "Effect-", "scripts": "Script-"}
"""The folders in ``kwin/`` → how the groups of their settings begin."""

WEB_KEYWORDS = {
    "EnableWebShortcuts": ("true", "Bool"),
    "KeywordDelimiter": (":", "String"),
    "DefaultWebShortcut": ("duckduckgo", "String"),
    "PreferredWebShortcuts": ("google,youtube,yahoo,wikipedia,wikit", "String"),
    "UsePreferredWebShortcutsOnly": ("false", "Bool"),
}
"""Of ``kuriikwsfilterrc`` since KF6, compiled into KIO (``kuriikwsfiltereng.cpp``). System
Settings writes all of them, also those that the user has not changed."""
SPELLING = "KDE/Sonnet.conf"
SPELL_CHECKING = {
    "autodetectLanguage": ("true", "Bool"),
    "backgroundCheckerEnabled": ("true", "Bool"),
    "checkUppercase": ("true", "Bool"),
    "checkerEnabledByDefault": ("false", "Bool"),
    "preferredLanguages": ("@Invalid()", "String"),
    "skipRunTogether": ("true", "Bool"),
}
"""Of ``KDE/Sonnet.conf``, compiled into Sonnet (``settings.cpp``), which also writes all of
them. An empty list is ``@Invalid()`` in a file of Qt's."""

FILE_DIALOG = {
    "Allow Expansion": ("false", "Bool"),
    "Automatically select filename extension": ("true", "Bool"),
    "Breadcrumb Navigation": ("true", "Bool"),
    "Decoration position": ("2", "Int"),
    "Places Icons Auto-resize": ("true", "Bool"),
    "Places Icons Static Size": ("32", "Int"),
    "Show Full Path": ("false", "Bool"),
    "Show Inline Previews": ("true", "Bool"),
    "Show Preview": ("false", "Bool"),
    "Show Speedbar": ("true", "Bool"),
    "Show hidden files": ("false", "Bool"),
    "Sort by": ("Name", "String"),
    "Sort directories first": ("true", "Bool"),
    "Sort hidden files last": ("false", "Bool"),
    "Sort reversed": ("false", "Bool"),
    "View Style": ("DetailTree", "String"),
}
"""Of ``[KFileDialog Settings]`` in ``kdeglobals``, compiled into KIO, which writes all of them."""

FILE_SIZES = ("0", "Int")
"""``BinaryUnitDialect`` of ``[Locale]`` in ``kdeglobals``, from ``KFormat``."""

GTK_THEME = ("Breeze", "String")
"""``gtk-theme-name`` in ``gtk-3.0/settings.ini``, which kde-gtk-config sets at first."""

Index = dict[str, dict[str, dict[str, "Default | None"]]]
"""file → group → key → default; None where definitions disagree."""


@dataclass(frozen=True)
class Default:
    value: str
    type: str
    label: str | None = field(default=None, compare=False)
    """What the .kcfg file says the setting is; about half of them do. Not translated."""


def load(data_dirs: list[Path]) -> Index:
    """Read all ``config.kcfg/*.kcfg`` files and the definitions of KWin's effects and
    scripts; earlier directories take precedence."""
    index: Index = {}
    seen: set[str] = set()
    for directory in data_dirs:
        for kind, prefix in KWIN_ADDONS.items():
            for path in sorted((directory / "kwin" / kind).glob("*/contents/config/main.xml")):
                group = prefix + path.parents[2].name
                if group not in seen:
                    seen.add(group)
                    _read(path, index, ("kwinrc", group))
        if (directory / "kf6/searchproviders").is_dir():
            index["kuriikwsfilterrc"] = {
                "General": {key: Default(*default) for key, default in WEB_KEYWORDS.items()}
            }
        folder = directory / "config.kcfg"
        if not folder.is_dir():
            continue
        index[SPELLING] = {
            "General": {key: Default(*default) for key, default in SPELL_CHECKING.items()}
        }
        index["gtk-3.0/settings.ini"] = {"Settings": {"gtk-theme-name": Default(*GTK_THEME)}}
        for path in sorted(folder.glob("*.kcfg")):
            if path.name in seen:
                continue
            seen.add(path.name)
            _read(path, index)
        index.setdefault("kdeglobals", {})["KFileDialog Settings"] = {
            key: Default(*default) for key, default in FILE_DIALOG.items()
        }
        index["kdeglobals"]["Locale"] = {"BinaryUnitDialect": Default(*FILE_SIZES)}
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
                if default is not None and wants_key(entry, (group,), key):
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


def _read(path: Path, index: Index, place: tuple[str, str] | None = None) -> None:
    """``place``: the file and group that the settings are in, if the definition does not say."""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError, ValueError, LookupError):
        return
    config_file = root.find(f"{_NAMESPACE}kcfgfile")
    name = config_file.get("name") if config_file is not None else None
    name = place[0] if place else name or RUNTIME_FILES.get(path.name)
    if not name:  # the file is chosen at runtime
        return
    for group in root.findall(f".//{_NAMESPACE}group"):
        parts = (place[1] if place else "", group.get("name"))
        group_name = "][".join(part for part in parts if part)
        if not group_name or group.get("parentGroupName"):
            continue
        for entry in group.findall(f".//{_NAMESPACE}entry"):
            key = entry.get("key") or entry.get("name")
            if not key or "$(" in key:  # parameterised entries
                continue
            default = _static_default(entry)
            if default is None:
                continue
            kind = entry.get("type", "String")
            kind = _TYPES.get(kind.lower(), kind)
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
    for choice in entry.findall(f".//{_NAMESPACE}choice"):
        if choice.get("name") == name:
            return choice.get("value") or name
    return name
