"""Defaults of components that write every setting but install no .kcfg file.

KTextEditor (Kate, KWrite, Ark's preview, KDevelop) writes all its settings, defaults
included, and defines the defaults in C++. Its table is generated from the sources by
``tools/ktexteditor_defaults.py``, with the version from which each default applies, so
the values of an older or newer KTextEditor are judged by its own defaults.
"""

import glob
import json
import re
from importlib import resources
from typing import Any

TABLES = ("ktexteditor.json",)
LIBRARY_DIRS = ("/usr/lib", "/usr/lib64", "/usr/lib/*-linux-gnu", "/usr/local/lib")


def _tables() -> list[dict[str, Any]]:
    folder = resources.files(__name__)
    return [json.loads((folder / name).read_text()) for name in TABLES]


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text))


def installed() -> dict[str, str]:
    """Versions of the components with a table, from their library's file name
    (``libKF6TextEditor.so.6.32.0``)."""
    found = {}
    for table in _tables():
        for folder in LIBRARY_DIRS:
            names = glob.glob(f"{folder}/lib{table['library']}.so.*.*.*")
            if names:
                found[table["component"]] = max(
                    (n.rsplit(".so.", 1)[1] for n in names), key=_version
                )
                break
    return found


def defaults(versions: dict[str, str]) -> dict[str, dict[str, dict[str, str]]]:
    """Group → key → {value, type, earlier} for the given component versions; a component
    whose version is unknown gets its newest defaults. ``earlier`` maps defaults of older
    versions to the version that replaced them: a component that writes everything has
    left them in the file, unchanged by the user."""
    result: dict[str, dict[str, dict[str, str]]] = {}
    for table in _tables():
        version = _version(versions.get(table["component"], "")) or None
        for group, keys in table["groups"].items():
            for key, history in keys.items():
                applies = [h for h in history if version is None or _version(h[0]) <= version]
                current = (applies or history[:1])[-1]
                _since, value, kind = current
                position = history.index(current)
                earlier = {
                    old[1]: history[i + 1][0]
                    for i, old in enumerate(history[:position])
                    if old[1] != value
                }
                result.setdefault(group, {})[key] = {
                    "value": value,
                    "type": kind,
                    "earlier": earlier,
                }
    return result
