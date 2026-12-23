"""The user's fonts, for the AppImage.

Elsewhere, plasma-integration tells Qt the fonts chosen in System Settings. The AppImage
has none, and Qt then takes ``Sans Serif 9``, and for small text a font that many systems
do not have. So they are read here from kdeglobals, as plasma-integration does it."""

import os
from pathlib import Path

from PySide6.QtGui import QFont

from keepsake import paths
from keepsake.kconfig import KConfigFile

# Plasma's defaults, which are not written to kdeglobals.
GENERAL = ("font", "Noto Sans", 10)
SMALL = ("smallestReadableFont", "Noto Sans", 8)


def general() -> QFont:
    return _font(*GENERAL)


def small() -> QFont:
    return _font(*SMALL)


def _font(key: str, family: str, size: int) -> QFont:
    for path in _kdeglobals():
        try:
            value = KConfigFile.read(path).get(("General",), key)
        except (OSError, ValueError):
            continue
        font = QFont()
        if value and font.fromString(value):  # it reads the strings of Qt 5 and Qt 6
            return font
    return QFont(family, size)


def _kdeglobals() -> list[Path]:
    """The user's file and then the system's, in order of precedence."""
    system = os.environ.get("XDG_CONFIG_DIRS", "") or "/etc/xdg"
    folders = [paths.config_home(), *(Path(p) for p in system.split(":") if os.path.isabs(p))]
    return [folder / "kdeglobals" for folder in folders]
