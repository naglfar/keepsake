"""What the user may want to add to the backup (added_files.py), as Keepsake does not know the
settings of every program. Only ever suggested: nothing here is added by itself.

There are three signs, all of them of something that is installed here:

- a program from a short list (``KNOWN``), whose settings cannot be told from its name,
- a file or folder in ``~/.config`` named like a search plugin, or an effect or script of KWin,
- one that the installer of something from the KDE Store names. Installers are only read.
"""

import os
import re
import shutil
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from keepsake import kcm_sources, kwin_addons, search_plugins
from keepsake.i18n import i18n, languages
from keepsake.paths import inside, is_real_folder
from keepsake.store import StoreItem


@dataclass(frozen=True)
class Known:
    name: str
    path: str
    """Its settings, below ``~/.config``."""
    program: str = ""
    """Its command, to tell whether it is installed."""
    effect: str = ""
    """The same for an effect of KWin: the name of its plugin."""


KNOWN = (
    Known("InputActions", "inputactions", effect="kwin_gestures"),
    Known("Input Remapper", "input-remapper-2", program="input-remapper-control"),
    Known("libinput-gestures", "libinput-gestures.conf", program="libinput-gestures"),
    Known("Touchégg", "touchegg", program="touchegg"),
)

ENDINGS = ("", "rc", ".conf", ".ini", ".json", ".toml", ".yaml", ".yml")
"""What the name of a settings file has after that of its program."""
AGAIN = ("autostart", "systemd", "environment.d", "menus")
"""Folders in ``~/.config`` that installers put files into themselves, for all programs."""
LARGEST = 256 * 1024
"""No installer script is larger. Some entries bring a program with ``install`` in its name."""

_CONFIG = r"""
    (?: (?: ~ | \$HOME | \$\{HOME\} ) "? / \.config
      | \$XDG_CONFIG_HOME
      | \$\{XDG_CONFIG_HOME (?: :?- (?: [^{}] | \$\{\w+\} )* )? \}
    ) "? /
"""
_NAMED = re.compile(_CONFIG + r"([\w.@+-]+)", re.VERBOSE)


@dataclass(frozen=True)
class Suggestion:
    path: str
    """Relative to the home folder."""
    reason: str


def is_installed(known: Known) -> bool:
    if known.program:
        return shutil.which(known.program) is not None
    return any(
        (folder / "kwin/effects/plugins" / f"{known.effect}.so").is_file()
        for folder in kcm_sources.plugin_folders(Path("/"))
    )


def missing_program(path: str) -> str:
    """The name of the program that an added path belongs to if it is not installed here;
    empty if it is, or if the program is not a known one."""
    for known in KNOWN:
        if inside(path, f".config/{known.path}") and not is_installed(known):
            return known.name
    return ""


def find(config_home: Path, home: Path, from_store: Iterable[StoreItem]) -> list[Suggestion]:
    """All there are, whether added already or not. Each path once, with the best reason."""
    if not inside(config_home, home):
        return []
    here = _names(config_home)
    found: dict[str, str] = {}
    for known in KNOWN:
        if known.path in here and is_installed(known):
            found[known.path] = i18n("Settings of {program}", program=known.name)
    for name, title in _like_plugins(here):
        found.setdefault(name, i18n("Has the name of a plugin: {plugin}", plugin=title))
    for item in from_store:
        for name in sorted(named_by_installer(item, home) & here):
            reason = i18n("Used by {name} from the KDE Store", name=item.name)
            found.setdefault(name, reason)
    folder = os.path.relpath(config_home, home)
    return [Suggestion(f"{folder}/{name}", reason) for name, reason in sorted(found.items())]


def _names(folder: Path) -> set[str]:
    try:
        return set(os.listdir(folder))
    except OSError:
        return set()


def _like_plugins(here: set[str]) -> Iterator[tuple[str, str]]:
    wanted = languages()
    titles = {
        _plain(id_): kcm_sources.Module(names=names).name(wanted) or id_
        for id_, names in search_plugins.read().items()
    }
    for id_, addon in kwin_addons.read().items():
        titles.setdefault(_plain(id_), addon.names.name(wanted) or id_)
    for name in sorted(here):
        for ending in ENDINGS:
            if name.endswith(ending) and (title := titles.get(_plain(name.removesuffix(ending)))):
                yield name, title
                break


def _plain(name: str) -> str:
    """Programs are not consistent in how they write their own name."""
    return name.lower().replace("_", "-")


def named_by_installer(item: StoreItem, home: Path) -> set[str]:
    """What the scripts that install and uninstall an entry name in ``~/.config``."""
    found: set[str] = set()
    for path in item.installed:
        if is_real_folder(home / path):
            for script in _installers(home / path):
                found.update(_NAMED.findall(script))
    return {name for name in found if name not in (*AGAIN, ".", "..")}


def _installers(folder: Path) -> Iterator[str]:
    """The text of each, in the folder and those directly in it."""
    for pattern in ("*install*", "*/*install*"):
        for path in sorted(folder.glob(pattern)):
            try:
                if path.is_file() and path.stat().st_size <= LARGEST:
                    text = path.read_bytes()
                    if b"\0" not in text:
                        yield text.decode("utf-8", "replace")
            except OSError:
                continue
