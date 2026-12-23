"""Designs that the restored settings name but this system does not have.

The settings only hold the name of a global theme, color scheme, Plasma style, icon theme,
cursor theme or window decoration. Those from the KDE Store or made by hand are in the
backup, or listed as store entries. Those from a package of the old distribution are not,
so on another distribution the name may lead nowhere. The restore plan lists them; it
installs nothing.

A global theme names further designs in its ``contents/defaults``. Plasma does not copy
them into the user's settings, so that file has to be read as well.

What happens without a design is taken from the source of Plasma 6.8: ``startplasma`` and
``KLookAndFeelManager`` (global theme, colors), KSvg (Plasma style), KIconThemes, KWin
(cursors) and Aurorae (window decorations).
"""

import os
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.store import StoreItem

GLOBALS = "kdeglobals"
THEME_FOLDER = "plasma/look-and-feel"
AURORAE = "__aurorae__svg__"
"""How KWin marks the decorations that are image files. Others are compiled plugins, which
are not looked for."""


@dataclass(frozen=True)
class Setting:
    """A setting that names a design."""

    kind: str
    file: str
    group: GroupPath
    key: str
    folder: str
    """Where such designs are, below the data folders."""
    needs: tuple[str, ...]
    """Files or folders of which a design must have at least one."""
    effect: str
    """What happens without the design, for the user."""
    prefix: str = ""
    """What the value has before the design's name; other values are ignored."""
    builtin: tuple[str, ...] = ()
    """Names that always work."""


def _global_theme(key: str) -> Setting:
    return Setting(
        kind="Global theme",
        file=GLOBALS,
        group=("KDE",),
        key=key,
        folder=THEME_FOLDER,
        needs=("metadata.json", "metadata.desktop"),
        effect="Plasma uses the Breeze global theme instead.",
    )


THEME = _global_theme("LookAndFeelPackage")
DAY_AND_NIGHT = (
    _global_theme("DefaultLightLookAndFeel"),
    _global_theme("DefaultDarkLookAndFeel"),
)
COLORS = Setting(
    kind="Color scheme",
    file=GLOBALS,
    group=("General",),
    key="ColorScheme",
    folder="color-schemes",
    needs=(),  # a file, not a folder
    effect="Applications use the Breeze colors instead.",
)
COLORS_KEPT = (
    "Your colors are kept. Only the scheme itself is missing from the list in System Settings."
)
COLORS_UNCHANGED = "Switching to that global theme does not change the colors."
PARTS = (
    COLORS,
    Setting(
        kind="Plasma style",
        file="plasmarc",
        group=("Theme",),
        key="name",
        folder="plasma/desktoptheme",
        needs=("metadata.json", "metadata.desktop"),
        effect="Panels and widgets use the Breeze style instead.",
        builtin=("default",),
    ),
    Setting(
        kind="Icon theme",
        file=GLOBALS,
        group=("Icons",),
        key="Theme",
        folder="icons",
        needs=("index.theme", "index.desktop"),
        effect="Applications use other icons instead, usually Breeze.",
        builtin=("hicolor",),
    ),
    Setting(
        kind="Cursor theme",
        file="kcminputrc",
        group=("Mouse",),
        key="cursorTheme",
        folder="icons",
        needs=("cursors", "index.theme"),
        effect="The default cursors of this system are used instead.",
        builtin=("default",),
    ),
    Setting(
        kind="Window decoration",
        file="kwinrc",
        group=("org.kde.kdecoration2",),
        key="theme",
        folder="aurorae/themes",
        needs=("decoration.svg", "decoration.svgz"),
        effect="Windows may have no title bar until you choose another decoration in "
        "System Settings.",
        prefix=AURORAE,
    ),
)
"""What a global theme can name, too."""


@dataclass
class MissingDesign:
    kind: str
    """What it is, such as ``Icon theme``."""
    name: str
    effect: str
    category: str
    """The category whose restore brings the setting."""
    used_by: list[str] = field(default_factory=list)
    """``your settings``, or the global theme that names it."""
    store: str = ""
    """The KDE Store entry of the backup that contains it, if one does."""


@dataclass
class Files:
    """The designs there will be after the restore: those of this system, and those among
    the files the restore writes."""

    data_dirs: list[Path]
    data_home: Path
    home: Path
    restored: Mapping[str, bool]
    """Paths the restore writes, relative to ``data_home``, and whether each is a link."""
    read_restored: Callable[[str], bytes | None]
    store: list[StoreItem] = field(default_factory=list)
    """Entries of the backup that are not installed here."""

    def has(self, setting: Setting, name: str) -> bool:
        if name in setting.builtin:
            return True
        if setting is COLORS:
            return any(_is_scheme(file, name) for file in self._schemes())
        path = f"{setting.folder}/{name}"
        if self.restored.get(path):  # a theme that is a link to another one
            return True
        if any(f"{path}/{need}" in self.restored for need in setting.needs):
            return True
        folders = [folder / path for folder in self.data_dirs]
        if setting.folder == "icons":
            folders.append(self.home / ".icons" / name)
        return any(os.path.exists(f / need) for f in folders for need in setting.needs)

    def in_store(self, setting: Setting, name: str) -> str:
        """The name of the store entry that contains the design; empty if none does."""
        folder = self.data_home / setting.folder
        for item in self.store:
            for path in (self.home / p for p in item.installed):
                if path.parent != folder:
                    continue
                if path.name == name or (setting is COLORS and _is_scheme(path.name, name)):
                    return item.name
        return ""

    def theme_file(self, theme: str, file: str) -> bytes | None:
        """A file of a global theme, from the first place that has it."""
        path = f"{THEME_FOLDER}/{theme}/contents/{file}"
        for folder in self.data_dirs:
            if folder == self.data_home and path in self.restored:
                return self.read_restored(path)
            try:
                return (folder / path).read_bytes()
            except OSError:
                continue
        return None

    def _schemes(self) -> Iterator[str]:
        for path in self.restored:
            if path.startswith(COLORS.folder + "/"):
                yield path.removeprefix(COLORS.folder + "/")
        for folder in self.data_dirs:
            try:
                yield from os.listdir(folder / COLORS.folder)
            except OSError:
                continue


def named_in(file: str, document: KConfigFile) -> bool:
    """Whether a settings file names any design."""
    return any(
        setting.file == file and document.get(setting.group, setting.key)
        for setting in (THEME, *DAY_AND_NIGHT, *PARTS)
    )


def missing(
    saved: Mapping[str, tuple[str, KConfigFile]],
    current: Callable[[str], KConfigFile],
    files: Files,
) -> list[MissingDesign]:
    """The designs named by the backup's settings (``saved``: file → its category and
    content), or by a global theme they choose, that will not be there after the restore.
    ``current`` gives this system's settings: one set here and not in the backup stays."""
    found: dict[tuple[str, str], MissingDesign] = {}

    def value(setting: Setting) -> str:
        if setting.file not in saved:
            return ""
        return saved[setting.file][1].get(setting.group, setting.key) or ""

    def check(setting: Setting, raw: str, category: str, user: str, effect: str = "") -> None:
        name = raw.removeprefix(setting.prefix)
        if not raw.startswith(setting.prefix) or not _is_name(name):
            return
        if files.has(setting, name):
            return
        entry = found.get((setting.kind, name))
        if entry is None:
            entry = MissingDesign(
                kind=setting.kind,
                name=name,
                effect=effect or setting.effect,
                category=category,
                store=files.in_store(setting, name),
            )
            found[setting.kind, name] = entry
        if user not in entry.used_by:
            entry.used_by.append(user)

    # Plasma copies the colors of the scheme in use into kdeglobals.
    colors = ""
    if GLOBALS in saved and any(
        g[0].startswith("Colors:") for g in saved[GLOBALS][1].groups() if g
    ):
        colors = COLORS_KEPT

    for setting in (THEME, *DAY_AND_NIGHT, *PARTS):
        if raw := value(setting):
            effect = colors if setting is COLORS else ""
            check(setting, raw, saved[setting.file][0], "your settings", effect)

    in_use = value(THEME)
    for theme in dict.fromkeys(value(setting) for setting in (THEME, *DAY_AND_NIGHT)):
        content = files.theme_file(theme, "defaults") if _is_name(theme) else None
        if content is None:
            continue
        defaults = KConfigFile.parse(content)
        for part in PARTS:
            # The user's own choice counts more than the theme in use. The themes for day
            # and night replace it when Plasma switches to them.
            if theme == in_use and (value(part) or current(part.file).get(part.group, part.key)):
                continue
            effect = ""
            if part is COLORS:
                if files.theme_file(theme, "colors") is not None:
                    continue  # it brings its colors along
                effect = colors if theme == in_use else COLORS_UNCHANGED
            raw = defaults.get((part.file, *part.group), part.key) or ""
            check(part, raw, saved[GLOBALS][0], f"the global theme “{theme}”", effect)
    return list(found.values())


def _is_name(text: str) -> bool:
    """Whether it can be the name of a folder; a damaged backup may hold anything."""
    return bool(text) and "/" not in text and "\0" not in text


def _is_scheme(file: str, name: str) -> bool:
    """Whether a file has the color scheme ``name``. As in Plasma
    (``KLookAndFeelManager::colorSchemeFile``) it need only end with the name without its
    special characters: the KDE Store puts a number in front."""
    if file == f"{name}.colors":
        return True
    plain = re.sub(r"[\W,.-]+(.?)", lambda m: m[1].upper(), name.replace("'", ""))
    return bool(plain) and file.endswith(f"{plain[0].upper()}{plain[1:]}.colors")
