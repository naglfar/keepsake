"""Keepsake: back up and restore KDE Plasma settings."""

from importlib.metadata import PackageNotFoundError, version

# The application id: the name of the desktop file and of the icon, which icon themes
# can replace. Changing it means renaming the files in data/ as well.
APP_ID = "org.amilias.keepsake"

try:
    __version__ = version("keepsake")
except PackageNotFoundError:  # running from a source tree without installation
    __version__ = "0.0.0+unknown"
