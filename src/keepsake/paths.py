"""XDG base directories as Plasma uses them."""

import os
from pathlib import Path


def _xdg(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "")
    # The XDG spec says relative paths are invalid and must be ignored.
    if value and os.path.isabs(value):
        return Path(value)
    return Path.home() / fallback


def through_links(path: Path) -> Path:
    """Where writing a settings file should go. One that is a symbolic link (into a dotfiles
    repository, say) is written where the link leads, as KConfig itself does: replacing it
    would turn the link into a file of its own and leave the repository's copy as it was."""
    return Path(os.path.realpath(path)) if path.is_symlink() else path


def is_real_folder(path: str | Path) -> bool:
    """Whether ``path`` is a folder itself, not a link to one."""
    return os.path.isdir(path) and not os.path.islink(path)


def inside(path: str | Path, root: str | Path) -> bool:
    """Whether ``path`` is ``root`` or lies below it. Both are compared as written, with
    ``..`` and repeated slashes taken out; links are not followed."""
    path, root = os.path.normpath(path), os.path.normpath(root)
    return path == root or path.startswith(root + os.sep)


def to_disk(path: str | Path) -> None:
    """Make sure a written file is on the disk, before it replaces another: without this a
    crash or power cut soon after can leave the replaced file empty."""
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def below(path: str | Path, root: str | Path) -> bool:
    """Whether ``path`` lies below ``root``, not ``root`` itself; as ``inside``."""
    return inside(path, root) and os.path.normpath(path) != os.path.normpath(root)


def short(path: Path) -> str:
    """For the user to read: ``~/`` for the home folder."""
    home = Path.home()
    return "~/" + str(path.relative_to(home)) if path.is_relative_to(home) else str(path)


def place(path: str, data_home: Path, home: Path) -> Path:
    """Where a folder or file of the manifest's ``data`` is: below ``$XDG_DATA_HOME``, or with
    ``~/`` in front below the home folder."""
    return home / path[2:] if path.startswith("~/") else data_home / path


def config_home() -> Path:
    """``$XDG_CONFIG_HOME``, usually ``~/.config``."""
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_home() -> Path:
    """``$XDG_DATA_HOME``, usually ``~/.local/share``."""
    return _xdg("XDG_DATA_HOME", ".local/share")


def state_home() -> Path:
    """``$XDG_STATE_HOME``, usually ``~/.local/state``."""
    return _xdg("XDG_STATE_HOME", ".local/state")


def data_dirs() -> list[Path]:
    """``$XDG_DATA_HOME`` followed by ``$XDG_DATA_DIRS``, in order of precedence."""
    value = os.environ.get("XDG_DATA_DIRS", "") or "/usr/local/share:/usr/share"
    system = [Path(p) for p in value.split(":") if p and os.path.isabs(p)]
    return [data_home(), *system]
