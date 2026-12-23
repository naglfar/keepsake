"""Names of KWin's effects and scripts, for labels.py.

kwinrc has them by their ids: ``[Plugins] scaleEnabled`` switches one on or off, and
``[Effect-scale]`` or ``[Script-…]`` has its settings. What System Settings calls them is in
their metadata, with translations."""

import json
from dataclasses import dataclass
from pathlib import Path

from keepsake import kcm_sources, paths

EFFECTS, SCRIPTS = "kcm_kwin_effects", "kcm_kwin_scripts"
"""The pages of System Settings that list them."""

FOLDERS = {"builtin-effects": EFFECTS, "effects": EFFECTS, "scripts": SCRIPTS}


@dataclass(frozen=True)
class Addon:
    names: kcm_sources.Module
    page: str


def read(root: Path = Path("/"), data_dirs: list[Path] | None = None) -> dict[str, Addon]:
    """The effects and scripts by their id; the user's own come before the system's."""
    found: dict[str, Addon] = {}
    for data_dir in paths.data_dirs() if data_dirs is None else data_dirs:
        for folder, page in FOLDERS.items():
            for path in _metadata_files(data_dir / "kwin" / folder):
                try:
                    metadata = json.loads(path.read_text())
                except (OSError, ValueError):
                    continue
                name = path.parent.name if path.name == "metadata.json" else path.stem
                _add(found, name, metadata, page)
    for folder in kcm_sources.plugin_folders(root):
        for plugin in sorted((folder / "kwin/effects/plugins").glob("*.so")):
            _add(found, plugin.stem, kcm_sources.plugin_metadata(plugin), EFFECTS)
    return found


def _metadata_files(folder: Path) -> list[Path]:
    """A folder for each one; Plasma 6 has a single file for a built-in effect."""
    return [*sorted(folder.glob("*/metadata.json")), *sorted(folder.glob("*.json"))]


def _add(found: dict[str, Addon], name: str, metadata: object, page: str) -> None:
    """``name``: of the file, which is the id unless the metadata has another."""
    names = kcm_sources.names(metadata)
    if names:
        plugin = metadata["KPlugin"] if isinstance(metadata, dict) else {}
        identifier = plugin.get("Id")
        key = identifier if isinstance(identifier, str) and identifier else name
        found.setdefault(key, Addon(kcm_sources.Module(names=names), page))
