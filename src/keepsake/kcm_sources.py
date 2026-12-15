"""The QML and names of this system's System Settings modules (KCMs), for labels.py.

A KCM carries its QML as Qt resources inside its plugin; loading the plugin makes them
readable under ``:/kcm/<module>/``. This runs in a process of its own, as loading
plugins runs their code and one that fails must not take Keepsake with it:
``python -m keepsake.kcm_sources`` prints ``{"qml": {path: text}, "names": {module:
{language: name}}}`` as JSON.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

TIMEOUT = 30


def read() -> dict[str, Any]:
    """What the helper process finds; empty without PySide6 or KCMs."""
    try:
        done = subprocess.run(
            [sys.executable, "-m", "keepsake.kcm_sources"],
            capture_output=True,
            timeout=TIMEOUT,
            check=True,
        )
        found = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def name(names: dict[str, str], languages: list[str]) -> str:
    """A module's name in the first of ``languages`` it has (``de_DE`` → ``de``)."""
    for language in languages:
        for candidate in (language, language.split("_")[0]):
            if candidate in names:
                return names[candidate]
    return names.get("", "")


def _main() -> int:
    from PySide6.QtCore import (
        QCoreApplication,
        QDirIterator,
        QFile,
        QIODevice,
        QLibraryInfo,
        QPluginLoader,
    )

    QCoreApplication([])
    folders = {Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))}
    folders |= {Path(p) for p in QCoreApplication.libraryPaths()}
    names: dict[str, dict[str, str]] = {}
    for folder in sorted(folders):
        for plugin in sorted((folder / "plasma/kcms").glob("**/*.so")):
            loader = QPluginLoader(str(plugin))
            meta = loader.metaData().get("MetaData", {}).get("KPlugin", {})
            module = plugin.stem
            if module not in names:
                names[module] = {
                    ("" if k == "Name" else k[5:-1]): v
                    for k, v in meta.items()
                    if k == "Name" or (k.startswith("Name[") and k.endswith("]"))
                }
                loader.load()
    qml = {}
    found = QDirIterator(":/kcm", QDirIterator.IteratorFlag.Subdirectories)
    while found.hasNext():
        path = found.next()
        if path.endswith(".qml"):
            file = QFile(path)
            if file.open(QIODevice.OpenModeFlag.ReadOnly):
                qml[path] = bytes(file.readAll().data()).decode("utf-8", "replace")
    json.dump({"qml": qml, "names": names}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(_main())
