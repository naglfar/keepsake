"""Keepsake: back up and restore KDE Plasma settings."""

import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

# The application id: the name of the desktop file and of the icon, which icon themes
# can replace. Changing it means renaming the files in data/ as well.
APP_ID = "org.amilias.keepsake"


def _source_version() -> str:
    """The version when run from a source tree without installation, as the demo is."""
    try:
        project = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())
        return f"{project['project']['version']}+source"
    except (OSError, ValueError, LookupError):
        return "0.0.0+unknown"


try:
    __version__ = version("keepsake")
except PackageNotFoundError:
    __version__ = _source_version()
