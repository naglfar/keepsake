"""The color scheme, which Plasma moves to another file. At login it compares a checksum of the
scheme with that in ``kdeglobals``. If they differ, as with another version of the scheme on a new
system, it applies the scheme again, and moves its name to ``kdedefaults/kdeglobals``: the file with
what the global theme sets (``startplasma.cpp``, ``KLookAndFeelManager::setColors``)."""

from collections.abc import Iterable
from pathlib import Path

from keepsake import disk
from keepsake.kconfig import KConfigFile
from keepsake.paths import through_links

FILE = "kdeglobals"
GROUP, KEY = PLACE = (("General",), "ColorScheme")
DEFAULTS = "kdedefaults"


def in_use(config_home: Path) -> str | None:
    """The name of the scheme that applies, wherever it is; None if none is set."""
    for path in (config_home / FILE, config_home / DEFAULTS / FILE):
        if name := KConfigFile.read_or_empty(path).get(GROUP, KEY):
            return name
    return None


def of_theme(config_home: Path, data_dirs: Iterable[Path]) -> str | None:
    """The scheme of the global theme whose defaults are in that file; None if not known."""
    try:
        theme = (config_home / DEFAULTS / "package").read_text().strip()
    except (OSError, ValueError):
        return None
    if not theme or "/" in theme or theme.startswith("."):
        return None
    for folder in data_dirs:
        path = folder / "plasma/look-and-feel" / theme / "contents/defaults"
        if path.is_file():
            return KConfigFile.read_or_empty(path).get((FILE, *GROUP), KEY)
    return None


def add_moved(
    file: str, document: KConfigFile, config_home: Path, data_dirs: Iterable[Path]
) -> str | None:
    """Add the name to the user's settings if it has been moved: it is not that of the global
    theme, so the user has chosen it. Returns the theme's one then: to go back to it, it has to be
    named."""
    if file != FILE or document.get(GROUP, KEY) is not None:
        return None
    name, theme = in_use(config_home), of_theme(config_home, data_dirs)
    if name is None or theme is None or name == theme:
        return None
    document.set(GROUP, KEY, name)
    return theme


def bring_back(config_home: Path, name: str | None) -> bool:
    """After an undo: name the scheme that applied before, if another one does as Plasma has moved
    its name since. True if that was needed."""
    path = through_links(config_home / FILE)
    if name is None or not path.is_file() or in_use(config_home) == name:
        return False
    document = KConfigFile.read(path)
    document.set(GROUP, KEY, name)
    disk.atomic_write(path, document.dump(), path.stat().st_mode & 0o777)
    return True
