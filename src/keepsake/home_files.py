"""Files in the home folder that settings name: scripts of commands, sounds and pictures.

A setting only has the path, so on a new system it would lead nowhere. Such a file is saved
with the category of the setting and restored to the same place.

This is the only case where a path comes from the backup and not from the manifest, and a
made-up backup can have any settings to go with it. So a restore only takes a file that a
setting in the same category names (``named``), only below the home folder and not in the places
where the session or applications would act on it by themselves (``refusal``). Another version
that is there stays, unless the user wants the saved one."""

import os
import shlex
import shutil
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal
from urllib.parse import unquote

from keepsake import autostart, commands, own_apps, power, search
from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile
from keepsake.paths import inside

Kind = Literal["command", "sound", "sound-theme", "wallpaper", "icon"]

MAX_SIZE = 32 * 1024 * 1024
"""Larger files are only named: scripts, sounds and pictures are smaller."""
PRIVATE = (".ssh", ".gnupg", ".pki")
"""Folders with keys: nothing is taken from there, and nothing written there."""
GUARDED = (
    ".config/autostart", ".config/autostart-scripts", ".config/plasma-workspace",
    ".config/systemd", ".config/environment.d", ".config/fish", ".kde", ".kde4",
    ".local/lib", ".local/state/keepsake",
    ".local/share/applications", ".local/share/kglobalaccel", ".local/share/dbus-1",
    ".local/share/systemd", ".local/share/kservices5", ".local/share/kservices6",
    ".local/share/krunner", ".local/share/kio", ".local/share/kwin", ".local/share/plasma",
)  # fmt: skip
"""Folders whose files are run or read without anybody asking for it, or that other parts of a
restore look after: no script goes there. So do files directly in ``~/.config``, hidden ones
directly in the home folder such as ``.bashrc``, and the hooks in ``.git``."""
ENDINGS = {
    "sound": (".aac", ".flac", ".m4a", ".mp3", ".oga", ".ogg", ".opus", ".wav"),
    "wallpaper": (
        ".avif", ".bmp", ".gif", ".heic", ".heif", ".jpeg", ".jpg", ".jxl", ".png", ".svg",
        ".svgz", ".tif", ".tiff", ".webp",
    ),
    "icon": (".gif", ".ico", ".jpeg", ".jpg", ".png", ".svg", ".svgz", ".webp", ".xpm"),
}  # fmt: skip
"""What a sound or picture has to be called."""
PROGRAMS = (".local/bin", "bin")
"""Where a program is that a command names without its folder."""
LAYOUT, LOCKER = "plasma-org.kde.plasma.desktop-appletsrc", "kscreenlockerrc"


@dataclass(frozen=True)
class Named:
    kind: Kind
    guessed: bool = False
    """The command only has the name of a program, which may as well be one of the system."""


@dataclass(frozen=True)
class HomeFile:
    category: str
    path: str
    """Relative to the home folder; absolute for one of the system (system_files.py)."""
    kind: Kind
    source: Path
    """Where it is read from: for a link, where the link leads."""
    size: int
    categories: tuple[str, ...] = ()
    """All categories with a setting that names it. It is in the backup once, with the first."""
    members: tuple[tuple[str, Path], ...] = ()
    """For one of the system: its files below ``path`` and where they are read from. A single
    picture or sound is one with an empty name."""
    name: str = ""
    """What it is called in the backup then, such as ``wallpapers/Hills.png``."""

    @property
    def shown(self) -> str:
        return shown(self.path)


@dataclass(frozen=True)
class LeftOut:
    category: str
    path: str
    reason: str
    kind: Kind

    @property
    def shown(self) -> str:
        return shown(self.path)


def shown(path: str) -> str:
    return path if path.startswith("/") else "~/" + path


def about(kind: Kind) -> str:
    """What such a file is, for the user."""
    if kind == "command":
        return i18nc("a file that a setting uses", "Script or program")
    if kind == "sound":
        return i18nc("a file that a setting uses", "Sound")
    if kind == "sound-theme":
        return i18n("Sound theme")
    if kind == "icon":
        return i18nc("a file that a setting uses", "Picture of an icon")
    return i18nc("a file that a setting uses", "Wallpaper")


# -- what settings name -------------------------------------------------------------------


def named(
    settings: Iterable[tuple[str, str, KConfigFile]], home: str
) -> dict[tuple[str, str], Named]:
    """(category, path relative to ``home``) → what it is. ``settings`` are category, file name
    and content, also of the desktop files that hold commands."""
    found: dict[tuple[str, str], Named] = {}
    for category, file, document in settings:
        for path, what in _in_document(file, document, home):
            before = found.get((category, path))
            if before is None or (before.guessed and not what.guessed):
                found[category, path] = what
    return found


def refusal(path: str, kind: Kind) -> str | None:
    """Why a file is neither saved nor restored, by its place in the home folder; None if it is.
    To be asked again for where a link leads."""
    name = PurePosixPath(path).name
    if _below(path, PRIVATE):
        return i18n("a folder for keys")
    if kind != "command":
        known = name.lower().endswith(ENDINGS[kind])
        return None if known else i18n("not a file of this kind")
    hidden = "/" not in path and name.startswith(".")
    if hidden or os.path.dirname(path) == ".config" or ".git" in path.split("/")[:-1]:
        return i18n("not a place for scripts")
    return i18n("not a place for scripts") if _below(path, GUARDED) else None


def _below(path: str, folders: Iterable[str]) -> bool:
    return any(path == folder or path.startswith(folder + "/") for folder in folders)


def refusal_at(place: Path, home: Path, kind: Kind) -> str | None:
    """The same for a place, also for where the links on the way to it lead. A link out of the
    home folder is no reason."""
    reason = refusal(os.path.relpath(place, home), kind)
    real, real_home = os.path.realpath(place), os.path.realpath(home)
    if reason is not None or not inside(real, real_home):
        return reason
    there = os.path.relpath(real, real_home)
    if kind == "command":
        return refusal(there, kind)
    # The name of the link has the right ending; what it leads to may be called anything.
    return i18n("a folder for keys") if _below(there, PRIVATE) else None


def _in_document(file: str, document: KConfigFile, home: str) -> Iterator[tuple[str, Named]]:
    if commands.is_action(file):
        for action in commands.actions(file, document):
            yield from in_command(action.command, home)
        # Chosen by the user, or that of a website, which Plasma has loaded into its cache.
        picture = document.get(commands.GROUP, "Icon") if commands.is_icon(file) else None
        if picture and (path := _relative(picture, home)):
            yield path, Named("icon")
        return
    if autostart.is_entry(file):
        yield from in_command(autostart.command(file, document).command, home)
        return
    if own_apps.is_app(file):
        yield from in_command(own_apps.command(document, file).command, home)
        return
    if file.endswith(".desktop"):
        command = commands.parse(file, document)
        if command is not None:
            yield from in_command(command.command, home)
        return
    keys: tuple[str, ...]
    kind: Kind
    if file in (power.NEW, power.OLD):
        keys, kind = (*power.COMMANDS, "scriptCommand"), "command"
    elif file == search.ACTIONS:
        keys, kind = search.COMMANDS, "command"
    elif file.endswith(".notifyrc"):
        keys, kind = ("Sound",), "sound"
    elif file in (LAYOUT, LOCKER):
        keys, kind = ("Image",), "wallpaper"
    else:
        return
    for group in document.groups():
        if kind == "wallpaper" and "Wallpaper" not in group:
            continue  # widgets have pictures as well, such as an icon
        for (key, _locale), entry in document.entries(group).items():
            if key not in keys or not entry.value:
                continue
            if kind == "command":
                yield from in_command(entry.value, home)
                continue
            value = entry.value
            if value.startswith("file://"):
                value = unquote(value.removeprefix("file://"))
            if path := _relative(value, home):
                yield path, Named(kind)


def in_command(line: str, home: str) -> Iterator[tuple[str, Named]]:
    """The program and, after an interpreter, the script, if they are in the home folder.
    What else the command names may be anything, such as a file it writes."""
    try:
        words = shlex.split(line)
    except ValueError:
        return
    if not words:
        return
    program = words[0]
    if "/" not in program:
        if program not in ("", ".", ".."):
            guess = Named("command", guessed=True)
            yield from ((f"{folder}/{program}", guess) for folder in PROGRAMS)
    elif path := _relative(program, home):
        yield path, Named("command")
    if commands.INTERPRETERS.fullmatch(PurePosixPath(program).name):
        script = next((word for word in words[1:] if not word.startswith("-")), "")
        if path := _relative(script, home):
            yield path, Named("command")


def _relative(path: str, home: str) -> str | None:
    """The path below ``home``; None if it is somewhere else."""
    full = commands.expanded(path, home)
    if not full.startswith("/") or not home.strip("/"):
        return None
    full = os.path.normpath(full)
    if not inside(full, home) or full == os.path.normpath(home):
        return None
    return os.path.relpath(full, home)


# -- saving -------------------------------------------------------------------------------


def find(
    settings: Iterable[tuple[str, str, KConfigFile]], home: Path, copied: Iterable[Path]
) -> tuple[list[HomeFile], list[LeftOut]]:
    """The files here that the settings name, each once, and those that have to stay out.
    ``copied``: folders and files that are in the backup anyway."""
    folders = list(copied)
    found: list[HomeFile] = []
    left_out: list[LeftOut] = []
    by_path: dict[str, list[tuple[str, Named]]] = {}
    for (category, path), what in named(settings, str(home)).items():
        by_path.setdefault(path, []).append((category, what))
    for path, uses in by_path.items():
        place = home / path
        if not _is_file(place) or any(inside(place, f) for f in folders):
            continue
        if all(what.guessed for _, what in uses) and hides_program(place):
            continue  # the system's program of that name is the one that runs
        category, kind = uses[0][0], uses[0][1].kind
        source = Path(os.path.realpath(place))
        size = source.stat().st_size
        reason = refusal_at(place, home, kind)
        if reason is None and not os.access(source, os.R_OK):
            reason = i18n("cannot be read")
        if reason is None and size > MAX_SIZE:
            reason = i18n("too large")
        if reason is not None:
            left_out.append(LeftOut(category, path, reason, kind))
        else:
            categories = tuple(dict.fromkeys(category for category, _ in uses))
            found.append(HomeFile(category, path, kind, source, size, categories))
    return found, left_out


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:  # a folder on the way may not be entered
        return False


def in_hidden_folder(place: Path, home: Path) -> bool:
    """Whether a file is in a hidden folder, itself or where links on the way to it lead. Many
    programs run or read what is in one of theirs, and there are too many to know them all. Not
    ``~/.local/bin``, which is meant for scripts."""
    for path, root in (
        (place, home),
        (Path(os.path.realpath(place)), Path(os.path.realpath(home))),
    ):
        folder = os.path.relpath(path.parent, root)
        parts = folder.split("/")
        if parts[0] == "..":
            continue
        if not _below(folder, PROGRAMS) and any(p.startswith(".") and p != "." for p in parts):
            return True
    return False


def hides_program(place: Path) -> bool:
    """Whether a file in a folder for programs has the name of another one that is found."""
    if place.parent.name != "bin":
        return False
    known = shutil.which(place.name)
    return known is not None and not _same(known, place)


def _same(one: str, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False
