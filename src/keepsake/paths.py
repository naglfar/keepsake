"""XDG base directories as Plasma uses them."""

import os
from pathlib import Path


def _xdg(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "")
    # The XDG spec says relative paths are invalid and must be ignored.
    if value and os.path.isabs(value):
        return Path(value)
    return Path.home() / fallback


def config_home() -> Path:
    """``$XDG_CONFIG_HOME``, usually ``~/.config``."""
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_home() -> Path:
    """``$XDG_DATA_HOME``, usually ``~/.local/share``."""
    return _xdg("XDG_DATA_HOME", ".local/share")
