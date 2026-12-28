"""The designs the settings name: global theme, colors, Plasma style, icons, cursors and
window decoration.

The settings only hold their names. Designs from the KDE Store or made by hand are in the
backup, or listed as store entries. Those from a package of the distribution are not, so on
another system the name may lead nowhere. ``save`` says which ones the user has to install
there (``outside_backup``), and the restore plan lists those that are missing
(``missing``). Neither copies or installs any.

A global theme names further designs in its ``contents/defaults``. Plasma does not copy
them into the user's settings, so that file has to be read as well. The backup records what
it names (``global_themes``), for a system that does not have the global theme.

What happens without a design is taken from the source of Plasma 6.8: ``startplasma`` and
``KLookAndFeelManager`` (global theme, colors), KSvg (Plasma style), KIconThemes, KWin
(cursors) and Aurorae (window decorations).
"""

import json
import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from keepsake import kcm_sources, paths
from keepsake.i18n import i18n, languages, mark
from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.named_files import NamedFiles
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
    """In English: also what the backup records (``global_themes``)."""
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
    with_plasma: tuple[str, ...] = ()
    """Names of designs that come with Plasma itself."""
    goes_with: tuple[str, ...] | None = None
    """If nothing usable takes the place of a missing design, a restore leaves the setting as it
    is. These keys of the group then stay as well; None if the setting is restored anyway."""


def _global_theme(key: str) -> Setting:
    return Setting(
        kind=mark("Global theme"),
        file=GLOBALS,
        group=("KDE",),
        key=key,
        folder=THEME_FOLDER,
        needs=("metadata.json", "metadata.desktop"),
        effect=mark("Plasma uses the Breeze global theme instead."),
        with_plasma=(
            "org.kde.breeze.desktop",
            "org.kde.breezedark.desktop",
            "org.kde.breezetwilight.desktop",
        ),
    )


THEME = _global_theme("LookAndFeelPackage")
DAY_AND_NIGHT = (
    _global_theme("DefaultLightLookAndFeel"),
    _global_theme("DefaultDarkLookAndFeel"),
)
COLORS = Setting(
    kind=mark("Color scheme"),
    file=GLOBALS,
    group=("General",),
    key="ColorScheme",
    folder="color-schemes",
    needs=(),  # a file, not a folder
    effect=mark("Applications use the Breeze colors instead."),
    with_plasma=("BreezeLight", "BreezeDark", "BreezeClassic"),
)
COLORS_KEPT = mark(
    "Your colors are kept. Only the scheme itself is missing from the list in System Settings."
)
COLORS_UNCHANGED = mark("Switching to that global theme does not change the colors.")
PARTS = (
    COLORS,
    Setting(
        kind=mark("Plasma style"),
        file="plasmarc",
        group=("Theme",),
        key="name",
        folder="plasma/desktoptheme",
        needs=("metadata.json", "metadata.desktop"),
        effect=mark("Panels and widgets use the Breeze style instead."),
        builtin=("default",),
        with_plasma=("breeze-dark", "breeze-light"),
    ),
    Setting(
        kind=mark("Icon theme"),
        file=GLOBALS,
        group=("Icons",),
        key="Theme",
        folder="icons",
        needs=("index.theme", "index.desktop"),
        effect=mark("Many icons are missing then, such as in panels."),
        builtin=("hicolor",),
        with_plasma=("breeze", "breeze-dark"),
        goes_with=(),
    ),
    Setting(
        kind=mark("Cursor theme"),
        file="kcminputrc",
        group=("Mouse",),
        key="cursorTheme",
        folder="icons",
        needs=("cursors", "index.theme"),
        effect=mark("The default cursors of this system are used instead."),
        builtin=("default",),
        with_plasma=("breeze_cursors", "Breeze_Light", "Breeze_Snow"),
    ),
    Setting(
        kind=mark("Window decoration"),
        file="kwinrc",
        group=("org.kde.kdecoration2",),
        key="theme",
        folder="aurorae/themes",
        needs=("decoration.svg", "decoration.svgz"),
        effect=mark(
            "Windows may have no title bar until you choose another decoration in System Settings."
        ),
        prefix=AURORAE,
        goes_with=("library",),
    ),
    Setting(
        kind=mark("Sound theme"),
        file=GLOBALS,
        group=("Sounds",),
        key="Theme",
        folder="sounds",
        needs=("index.theme",),
        effect=mark("Notifications have other sounds instead, or none."),
        builtin=("freedesktop",),
        with_plasma=("ocean",),
    ),
)
"""What a global theme can name, too."""
GTK = Setting(
    kind=mark("GTK theme"),
    file="gtk-3.0/settings.ini",
    group=("Settings",),
    key="gtk-theme-name",
    folder="themes",
    needs=("gtk-3.0", "gtk-4.0", "gtk-3.20"),
    effect=mark("GTK applications use the Adwaita theme instead."),
    builtin=("Adwaita", "HighContrast"),
    with_plasma=("Breeze",),
    goes_with=(),
)
OWN = (*PARTS, GTK)
"""What the user's settings can name; a global theme has no GTK theme."""
OLD_FOLDERS = {"icons": ".icons", "themes": ".themes"}
"""Where such designs are as well, below the home folder."""
STAYS = mark(
    "The current one stays. Once the missing one is installed, choose it in System Settings."
)
STAYS_UNLESS_INSTALLED = mark(
    "The current one stays, unless you install the missing one from this backup."
)


@dataclass
class Used:
    """A design the settings name."""

    setting: Setting
    name: str
    effect: str
    category: str
    """The category whose settings lead to it."""
    used_by: list[str] = field(default_factory=list)
    """``your settings``, or the global theme that names it."""


@dataclass
class MissingDesign:
    kind: str
    """What it is, such as ``Icon theme``."""
    name: str
    effect: str
    category: str
    used_by: list[str]
    store: str = ""
    """The KDE Store entry of the backup that contains it, if one does."""


@dataclass
class OutsideDesign:
    """A design in use that the backup does not contain."""

    kind: str
    name: str
    path: str
    category: str
    used_by: list[str]


@dataclass
class Staying:
    design: MissingDesign
    setting: Setting

    def named_by(self, key: str, value: str | None) -> bool:
        return key == self.setting.key and value == self.setting.prefix + self.design.name


Settings = Mapping[str, tuple[str, KConfigFile]]
"""Settings file → its category and content, for the files that name designs."""
Parts = dict[str, str]
"""What a global theme names: kind → value as in the settings."""


@dataclass
class Files:
    """Where designs are: the folders of this system and, for a restore, the files it
    writes."""

    data_dirs: list[Path]
    data_home: Path
    home: Path
    restored: Mapping[str, bool] = field(default_factory=dict)
    """Paths the restore writes, relative to ``data_home``, and whether each is a link."""
    read_restored: Callable[[str], bytes | None] = lambda _path: None
    store: list[StoreItem] = field(default_factory=list)
    """Entries of the backup that are not installed here."""
    recorded: Mapping[str, Parts] = field(default_factory=dict)
    """What the backup says its global themes name, for one that is not here."""

    def find(self, setting: Setting, name: str) -> Path | None:
        """Where this system has a design; None if it has not. The user's own comes first,
        as for Plasma."""
        if setting is COLORS:
            for folder in self.data_dirs:
                for file in _listed(folder / setting.folder):
                    if _is_scheme(file, name):
                        return folder / setting.folder / file
            return None
        folders = [folder / setting.folder / name for folder in self.data_dirs]
        if setting.folder in OLD_FOLDERS:
            folders.append(self.home / OLD_FOLDERS[setting.folder] / name)
        return next((f for f in folders if any(os.path.exists(f / n) for n in setting.needs)), None)

    def has(self, setting: Setting, name: str) -> bool:
        """Whether the design is there after the restore."""
        return (
            name in setting.builtin
            or self._restores(setting, name)
            or self.find(setting, name) is not None
        )

    def _restores(self, setting: Setting, name: str) -> bool:
        path = f"{setting.folder}/{name}"
        if setting is COLORS:
            folder = setting.folder + "/"
            return any(
                _is_scheme(file.removeprefix(folder), name)
                for file in self.restored
                if file.startswith(folder)
            )
        places = [path]
        if setting.folder in OLD_FOLDERS:
            places.append(f"~/{OLD_FOLDERS[setting.folder]}/{name}")
        return any(
            self.restored.get(place)  # a theme that is a link to another one
            or any(f"{place}/{need}" in self.restored for need in setting.needs)
            for place in places
        )

    def in_store(self, setting: Setting, name: str) -> str:
        """The name of the store entry that contains the design; empty if none does."""
        folders = [self.data_home / setting.folder]
        if setting.folder in OLD_FOLDERS:
            folders.append(self.home / OLD_FOLDERS[setting.folder])
        for item in self.store:
            for path in (self.home / p for p in item.installed):
                if path.parent not in folders:
                    continue
                if path.name == name or (setting is COLORS and _is_scheme(path.name, name)):
                    return item.name
        return ""

    def parts(self, theme: str) -> Parts:
        """The designs a global theme names, without a color scheme it brings along."""
        content = self._theme_file(theme, "defaults") if _is_name(theme) else None
        if content is None:
            return self.recorded.get(theme, {})
        defaults = KConfigFile.parse(content)
        found: Parts = {}
        for part in PARTS:
            if part is COLORS and self._theme_file(theme, "colors") is not None:
                continue
            if value := defaults.get((part.file, *part.group), part.key):
                found[part.kind] = value
        return found

    def _theme_file(self, theme: str, file: str) -> bytes | None:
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


class Names:
    """What System Settings calls the designs, from their own files: ``breeze_cursors`` is
    "Breeze Dark"."""

    def __init__(self, files: Files) -> None:
        self._files = files
        self._settings = {(s.file, s.group, s.key): s for s in (THEME, *DAY_AND_NIGHT, *OWN)}
        self._found: dict[tuple[str, str], str | None] = {}

    def find(self, file: str, group: GroupPath, key: str, value: str | None) -> str | None:
        """The name for the value of a setting; None if it is no design, or not here."""
        setting = self._settings.get((file, group, key))
        if setting is None or not value or not value.startswith(setting.prefix):
            return None
        name = value.removeprefix(setting.prefix)
        if not _is_name(name):
            return None
        if (setting.kind, name) not in self._found:
            path = self._files.find(setting, name)
            self._found[setting.kind, name] = name_in(path) if path else None
        return self._found[setting.kind, name]


def name_in(path: Path) -> str | None:
    """The name in the folder of a design or widget, or in the file of a color scheme."""
    if path.suffix == ".colors":
        return NamedFiles({"": path}).name("", "General")
    try:
        names = kcm_sources.names(json.loads((path / "metadata.json").read_bytes()))
    except (OSError, ValueError):
        names = {}
    if names:
        return kcm_sources.Module(names=names).name(languages()) or None
    described = NamedFiles({n: path / n for n in ("metadata.desktop", "index.theme")})
    return (
        described.name("metadata.desktop", "Desktop Entry")
        or described.name("index.theme", "Icon Theme")
        or described.name("index.theme", "Sound Theme")
    )


def settings(files: Iterable[tuple[str, str, KConfigFile]]) -> Settings:
    """Of settings files (category, file, content), those that name designs. Categories
    share files such as kwinrc; only one of them has the part with the names."""
    found: dict[str, tuple[str, KConfigFile]] = {}
    for category, file, document in files:
        if any(
            setting.file == file and document.get(setting.group, setting.key)
            for setting in (THEME, *DAY_AND_NIGHT, *OWN)
        ):
            found.setdefault(file, (category, document))
    return found


def used(saved: Settings, current: Callable[[str], KConfigFile], files: Files) -> list[Used]:
    """The designs named by the ``saved`` settings, or by a global theme they choose.
    ``current`` gives the settings of the system they are for: what is set there and not in
    ``saved`` stays."""
    found: dict[tuple[str, str], Used] = {}

    def add(setting: Setting, raw: str, category: str, user: str, effect: str = "") -> None:
        name = raw.removeprefix(setting.prefix)
        if not raw.startswith(setting.prefix) or not _is_name(name):
            return
        design = found.setdefault(
            (setting.kind, name), Used(setting, name, effect or setting.effect, category)
        )
        if user not in design.used_by:
            design.used_by.append(user)

    # Plasma copies the colors of the scheme in use into kdeglobals.
    colors = ""
    if GLOBALS in saved and any(
        g[0].startswith("Colors:") for g in saved[GLOBALS][1].groups() if g
    ):
        colors = COLORS_KEPT

    for setting in (THEME, *DAY_AND_NIGHT, *OWN):
        if raw := _value(saved, setting):
            effect = colors if setting is COLORS else ""
            add(setting, raw, saved[setting.file][0], i18n("your settings"), effect)

    in_use = _value(saved, THEME)
    for theme in _themes(saved):
        parts = files.parts(theme)
        for part in PARTS:
            # The user's own choice counts more than the theme in use. The themes for day
            # and night replace it when Plasma switches to them.
            if theme == in_use and (
                _value(saved, part) or current(part.file).get(part.group, part.key)
            ):
                continue
            effect = ""
            if part is COLORS:
                effect = colors if theme == in_use else COLORS_UNCHANGED
            user = i18n("the global theme “{name}”", name=theme)
            add(part, parts.get(part.kind, ""), saved[GLOBALS][0], user, effect)
    return list(found.values())


def missing(
    saved: Settings, current: Callable[[str], KConfigFile], files: Files
) -> list[MissingDesign]:
    """The designs the settings of a backup use that will not be there after the restore."""
    return [
        MissingDesign(
            kind=i18n(design.setting.kind),
            name=design.name,
            effect=i18n(design.effect),
            category=design.category,
            used_by=design.used_by,
            store=files.in_store(design.setting, design.name),
        )
        for design in used(saved, current, files)
        if not files.has(design.setting, design.name)
    ]


def staying(found: list[MissingDesign], file: str, group: GroupPath) -> Iterator[Staying]:
    """The missing designs without which a setting in this group is better left as it is."""
    for setting in OWN:
        if setting.goes_with is None or (setting.file, setting.group) != (file, group):
            continue
        for design in found:
            if design.kind == i18n(setting.kind):
                yield Staying(design, setting)


def outside_backup(saved: Settings, files: Files) -> list[OutsideDesign]:
    """The designs in use that a backup of this system does not contain, as they are not in
    ``data_home``. Those that come with Plasma are left out: any system has them."""
    found = []
    for design in used(saved, lambda _file: KConfigFile(), files):
        setting, name = design.setting, design.name
        if name in setting.builtin or name in setting.with_plasma:
            continue
        path = files.find(setting, name)
        saved_along = (files.data_home, files.home / OLD_FOLDERS["themes"])
        if path is None or any(paths.inside(path, folder) for folder in saved_along):
            continue
        found.append(
            OutsideDesign(i18n(setting.kind), name, str(path), design.category, design.used_by)
        )
    return found


def global_themes(saved: Settings, files: Files) -> dict[str, Parts]:
    """What the chosen global themes name, to be recorded in the backup."""
    return {theme: parts for theme in _themes(saved) if (parts := files.parts(theme))}


def _themes(saved: Settings) -> list[str]:
    """The global themes in use: the current one first, then those for day and night."""
    names = (_value(saved, setting) for setting in (THEME, *DAY_AND_NIGHT))
    return [name for name in dict.fromkeys(names) if name]


def _value(saved: Settings, setting: Setting) -> str:
    if setting.file not in saved:
        return ""
    return saved[setting.file][1].get(setting.group, setting.key) or ""


def _listed(folder: Path) -> list[str]:
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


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
