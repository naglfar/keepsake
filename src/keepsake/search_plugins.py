"""Names of the search plugins, for labels.py.

krunnerrc has them by their ids: ``[Plugins] krunner_servicesEnabled`` switches one on or off,
``[Plugins][Favorites] plugins`` lists those whose results come first, and ``[Runners][<id>]``
has the settings of one. Most are Qt plugins, others are programs with a desktop file."""

from pathlib import Path

from keepsake import kcm_sources, paths
from keepsake.kconfig import KConfigFile

FOLDERS = ("kf6/krunner", "kf5/krunner")
DESKTOP_FILES = ("krunner/dbusplugins", "kservices5")
GROUP = ("Desktop Entry",)
ID = "X-KDE-PluginInfo-Name"


def read(root: Path = Path("/"), data_dirs: list[Path] | None = None) -> dict[str, dict[str, str]]:
    """Plugin id → its name in each language ("" is the untranslated one)."""
    found: dict[str, dict[str, str]] = {}
    for folder in kcm_sources.plugin_folders(root):
        for below in FOLDERS:
            for plugin in sorted((folder / below).glob("*.so")):
                metadata = kcm_sources.plugin_metadata(plugin)
                if names := kcm_sources.names(metadata):
                    told = metadata["KPlugin"].get("Id") if isinstance(metadata, dict) else None
                    found.setdefault(told if isinstance(told, str) and told else plugin.stem, names)
    for data_dir in paths.data_dirs() if data_dirs is None else data_dirs:
        for below in DESKTOP_FILES:
            for path in sorted((data_dir / below).glob("*.desktop")):
                try:
                    document = KConfigFile.read(path)
                except OSError:
                    continue
                if "Plasma/Runner" not in (document.get(GROUP, "X-KDE-ServiceTypes") or ""):
                    continue
                names = {
                    locale or "": entry.value
                    for (key, locale), entry in document.entries(GROUP).items()
                    if key == "Name" and entry.value
                }
                if names:
                    found.setdefault(document.get(GROUP, ID) or path.stem, names)
    return found
