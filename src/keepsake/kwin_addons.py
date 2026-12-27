"""Names of KWin's effects and scripts, for labels.py.

kwinrc has them by their ids: ``[Plugins] scaleEnabled`` switches one on or off, and
``[Effect-scale]`` or ``[Script-…]`` has its settings. What System Settings calls them is in
their metadata, with translations. What the settings are called is in their dialog: of a
script, or an effect that is one, it is installed; for those built into KWin there is a table
(known/)."""

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from keepsake import kcm_sources, known, paths, settings_forms
from keepsake.settings_forms import Control

EFFECTS, SCRIPTS = "kcm_kwin_effects", "kcm_kwin_scripts"
"""The pages of System Settings that list them."""

FOLDERS = {"builtin-effects": EFFECTS, "effects": EFFECTS, "scripts": SCRIPTS}


@dataclass(frozen=True)
class Addon:
    names: kcm_sources.Module
    page: str
    settings: dict[str, Control] = field(default_factory=dict)
    catalog: str = "kwin"
    """The translations that have the texts of its settings."""
    locale: Path | None = None
    """Its own folder of translations, if it brings them along."""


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
                if path.name == "metadata.json":
                    _add(found, path.parent.name, metadata, page, path.parent)
                else:
                    _add(found, path.stem, metadata, page)
    for folder in kcm_sources.plugin_folders(root):
        for plugin in sorted((folder / "kwin/effects/plugins").glob("*.so")):
            _add(found, plugin.stem, kcm_sources.plugin_metadata(plugin), EFFECTS)
    for group, settings in known.names().items():
        id_ = group.removeprefix("Effect-")
        if id_ in found and not found[id_].settings:
            found[id_] = replace(found[id_], settings=settings)
    return found


def _metadata_files(folder: Path) -> list[Path]:
    """A folder for each one; Plasma 6 has a single file for a built-in effect."""
    return [*sorted(folder.glob("*/metadata.json")), *sorted(folder.glob("*.json"))]


def _add(
    found: dict[str, Addon], name: str, metadata: object, page: str, folder: Path | None = None
) -> None:
    """``name``: of the file, which is the id unless the metadata has another; ``folder``: of
    the effect or script, if it has one."""
    names = kcm_sources.names(metadata)
    if names:
        plugin = metadata["KPlugin"] if isinstance(metadata, dict) else {}
        identifier = plugin.get("Id")
        key = identifier if isinstance(identifier, str) and identifier else name
        if key not in found:
            found[key] = _with_settings(
                Addon(kcm_sources.Module(names=names), page), metadata, folder
            )


def _with_settings(addon: Addon, metadata: object, folder: Path | None) -> Addon:
    try:
        dialog = (folder / "contents/ui/config.ui").read_bytes() if folder else b""
    except OSError:
        return addon
    settings = settings_forms.read(dialog)
    if not settings:
        return addon
    catalog = metadata.get("X-KWin-Config-TranslationDomain") if isinstance(metadata, dict) else ""
    locale = folder / "contents/locale"
    return replace(
        addon,
        settings=settings,
        catalog=catalog if isinstance(catalog, str) else "",
        locale=locale if locale.is_dir() else None,
    )
