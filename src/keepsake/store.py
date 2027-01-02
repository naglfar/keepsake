"""Things installed from the KDE Store.

KNewStuff records every installation in ``$XDG_DATA_HOME/knewstuff3/<name>.knsregistry``
with the store id, the provider and the installed paths. By default Keepsake keeps those
records and leaves the files out of the archive; a restore lists what the new system
lacks and offers to open each entry in Discover (``plasma-discover kns://<knsrc>/<id>``),
where installing is the user's click.

``save --bundle-store`` puts the files into the archive as well, and ``restore`` can then
install them itself. Where they go is decided by the new system's ``.knsrc`` file, never
by the archive. Where the ``.knsrc`` has an ``InstallationCommand`` (KRunner plugins,
service menus), KNewStuff runs it on the installed files; a restore does the same, with the
command of the new system's ``.knsrc`` and after the user confirmed it for that entry.

``knewstuff-dialog6 --url`` is not used: since KNewStuff 6.6 its entry page shows an
empty entry (``AtticaProvider::loadEntryDetails`` emits the request instead of the
loaded content). Discover looks entries up by search and is not affected.
"""

import os
import shlex
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from keepsake import host
from keepsake.i18n import i18n, mark
from keepsake.kconfig import KConfigFile
from keepsake.paths import below, is_real_folder, through_links, to_disk

KNSRC_FOLDER = "knsrcfiles"
REGISTRY_FOLDER = "knewstuff3"

# KPackage based types install into the package type's folder, which the .knsrc file does
# not name (``StandardResource=tmp``). These are the folders of the package types Plasma
# ships; anything else is not installed from an archive.
KPACKAGE_ROOTS = {
    "aurorae.knsrc": "aurorae/themes",
    "kwineffect.knsrc": "kwin/effects",
    "kwinscripts.knsrc": "kwin/scripts",
    "kwinswitcher.knsrc": "kwin/tabbox",
    "lookandfeel.knsrc": "plasma/look-and-feel",
    "ksplash.knsrc": "plasma/look-and-feel",
    "plasma-themes.knsrc": "plasma/desktoptheme",
    "plasmoids.knsrc": "plasma/plasmoids",
    "wallpaperplugin.knsrc": "plasma/wallpapers",
    "systemmonitor-faces.knsrc": "ksysguard/sensorfaces",
}


KINDS = {
    "aurorae.knsrc": mark("Window decoration"),
    "colorschemes.knsrc": mark("Color scheme"),
    "gtk_themes.knsrc": mark("GTK theme"),
    "icons.knsrc": mark("Icon theme"),
    "krunner.knsrc": mark("KRunner plugin"),
    "kwineffect.knsrc": mark("KWin effect"),
    "kwinscripts.knsrc": mark("KWin script"),
    "kwinswitcher.knsrc": mark("Task switcher"),
    "lookandfeel.knsrc": mark("Global theme"),
    "ksplash.knsrc": mark("Splash screen"),
    "plasma-systemmonitor.knsrc": mark("System Monitor page"),
    "plasma-themes.knsrc": mark("Plasma style"),
    "plasmoids.knsrc": mark("Widget"),
    "sddmtheme.knsrc": mark("Login screen theme"),
    "servicemenu.knsrc": mark("Dolphin service menu"),
    "systemmonitor-faces.knsrc": mark("System Monitor display style"),
    "wallpaper.knsrc": mark("Wallpaper"),
    "wallpaperplugin.knsrc": mark("Wallpaper plugin"),
    "window-decorations.knsrc": mark("Window decoration"),
    "xcursor.knsrc": mark("Cursor theme"),
    "yakuake.knsrc": mark("Yakuake skin"),
}

SAVED_AS_FILES = frozenset({"plasma-systemmonitor.knsrc"})
"""Entries that are saved like files of the user's own, and not as references: the user changes
such a page in the file that was installed, and the store only has the original."""


@dataclass(frozen=True)
class StoreItem:
    knsrc: str
    """The KNewStuff configuration, such as ``icons.knsrc``."""
    provider: str
    """The provider's host name, such as ``api.kde-look.org``."""
    id: str
    name: str
    version: str = ""
    installed: tuple[str, ...] = field(default_factory=tuple)
    """Installed paths relative to the home directory, as recorded by KNewStuff."""
    homepage: str = ""
    record: str = ""
    """The registry record as KNewStuff wrote it, to register a bundled entry again."""

    @property
    def url(self) -> str:
        """The entry in Discover."""
        return f"kns://{self.knsrc}/{self.id}"

    @property
    def kind(self) -> str:
        """What sort of thing it is, such as ``Icon theme``."""
        kind = KINDS.get(self.knsrc)
        return i18n(kind) if kind else self.knsrc.removesuffix(".knsrc")

    @property
    def web_url(self) -> str:
        if self.homepage.startswith("https://"):
            return self.homepage
        return f"https://store.kde.org/p/{self.id}"

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["installed"] = list(self.installed)
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "StoreItem":
        return cls(
            knsrc=str(data["knsrc"]),
            provider=str(data["provider"]),
            id=str(data["id"]),
            name=str(data.get("name", "")),
            version=str(data.get("version", "")),
            installed=tuple(str(p) for p in data.get("installed", [])),
            homepage=str(data.get("homepage", "")),
            record=str(data.get("record", "")),
        )


def installed(data_home: Path, home: Path) -> list[StoreItem]:
    """Store entries whose files still exist, from all registries."""
    folder = data_home / REGISTRY_FOLDER
    items: dict[tuple[str, str], StoreItem] = {}
    for registry in sorted(folder.glob("*.knsregistry")):
        knsrc = registry.name.removesuffix(".knsregistry") + ".knsrc"
        try:
            root = ET.parse(registry).getroot()
        except (ET.ParseError, OSError):
            continue
        for stuff in root.findall("stuff"):
            item_id = (stuff.findtext("id") or "").strip()
            provider = _host(stuff.findtext("providerid") or "")
            files = [_relative(f.text or "", home) for f in stuff.findall("installedfile")]
            files = [f for f in files if f]
            if not item_id or not provider or not any((home / f).exists() for f in files):
                continue  # stale record: nothing of it is installed any more
            item = StoreItem(
                knsrc=knsrc,
                provider=provider,
                id=item_id,
                name=(stuff.findtext("name") or item_id).strip(),
                version=(stuff.findtext("version") or "").strip(),
                installed=tuple(files),
                homepage=(stuff.findtext("homepage") or "").strip(),
                record=ET.tostring(stuff, encoding="unicode"),
            )
            key = (knsrc, item_id)
            if key in items:  # the same entry installed twice: merge the paths
                merged = (*items[key].installed, *item.installed)
                item = StoreItem(**{**asdict(item), "installed": tuple(dict.fromkeys(merged))})
            items[key] = item
    return list(items.values())


def references(data_home: Path, home: Path) -> list[StoreItem]:
    """Those that a backup only names."""
    return [item for item in installed(data_home, home) if item.knsrc not in SAVED_AS_FILES]


def data_paths(items: list[StoreItem], data_home: Path, home: Path) -> set[str]:
    """The installed paths as the manifest's ``data`` has them: relative to ``$XDG_DATA_HOME``,
    or with ``~/`` in front to the home folder."""
    installed = {home / path for item in items for path in item.installed}
    return {
        os.path.relpath(path, data_home)
        if below(path, data_home)
        else "~/" + os.path.relpath(path, home)
        for path in installed
    }


# -- where an entry is installed --------------------------------------------------------


def install_root(
    knsrc: str, data_dirs: list[Path], data_home: Path, home: Path
) -> tuple[Path | None, str]:
    """The folder this system installs entries of ``knsrc`` into, or None and why not.

    Taken from the system's ``.knsrc`` file, so an archive cannot choose where its files
    go."""
    config = _knsrc(knsrc, data_dirs)
    if config is None:
        return None, i18n(
            "{file} does not exist on this system (the application is missing)", file=knsrc
        )

    def value(key: str) -> str:
        return _value(config, key)

    if target := value("TargetDir") or value("XdgTargetDir"):
        root = data_home / target
    elif target := value("InstallPath"):
        root = home / target
    elif knsrc in KPACKAGE_ROOTS:
        root = data_home / KPACKAGE_ROOTS[knsrc]
    else:
        return None, i18n("Keepsake does not know where this kind of entry is installed")
    if ".." in Path(target).parts or Path(target).is_absolute():
        return None, i18n("{file} names an unusual install path", file=knsrc)
    return root, ""


def content_warning(knsrc: str, data_dirs: list[Path]) -> bool:
    """Whether the ``.knsrc`` warns that entries contain executable code."""
    config = _knsrc(knsrc, data_dirs)
    return config is not None and _value(config, "ContentWarning") == "Executables"


def installer(
    item: StoreItem, data_dirs: list[Path], home: Path, *, folder: bool = False
) -> list[str] | None:
    """The command KNewStuff runs after installing the entry's files, as this system's
    ``.knsrc`` defines it, with ``%f`` replaced by the first installed path as KNewStuff
    does (``Installation::runPostInstallationCommand``). None if there is none.

    KNewStuff only strips the ``*`` of ``dir/*``, so a folder keeps its trailing slash,
    and installers rely on it: ``krunner-plugininstaller`` looks for ``install.sh`` in
    ``QFileInfo(path).absoluteDir()``, which is the parent without the slash. ``folder``
    says whether the first path is a folder, for records that do not tell."""
    config = _knsrc(item.knsrc, data_dirs)
    command = _value(config, "InstallationCommand") if config is not None else ""
    if not command or not item.installed:
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    first = item.installed[0]
    suffix = _suffixes(item).get(first, "/" if folder else "").removesuffix("*")
    path = str(home / first) + suffix
    return [word.replace("%f", path) for word in words]


def run_installer(command: list[str]) -> bool:
    """Run an installer in the foreground; it may open a terminal or ask questions."""
    try:
        return subprocess.run(command, check=False, env=host.environment()).returncode == 0
    except OSError:
        return False


def _knsrc(knsrc: str, data_dirs: list[Path]) -> KConfigFile | None:
    for folder in data_dirs:
        source = folder / KNSRC_FOLDER / knsrc
        if source.is_file():
            return KConfigFile.read(source)
    return None


def _value(config: KConfigFile, key: str) -> str:
    for group in (("KNewStuff3",), ("KNewStuff",)):
        if (value := config.get(group, key)) is not None:
            return value.strip()
    return ""


def bundle_sources(item: StoreItem, home: Path) -> list[Path]:
    """The installed files and folders of an entry that exist, for the archive."""
    return [home / p for p in item.installed if os.path.lexists(home / p)]


# -- registering bundled entries ----------------------------------------------------------


def register(data_home: Path, item: StoreItem, home: Path) -> Path:
    """Add the entry to this system's registry, so KNewStuff and Discover know it is
    installed and can update or remove it. Returns the registry file.

    The record comes from the archive, but its installed paths do not: KNewStuff deletes
    them on uninstall, so they are rebuilt from ``item.installed``, which the restore
    plan has checked against the install folder."""
    path = data_home / REGISTRY_FOLDER / (item.knsrc.removesuffix(".knsrc") + ".knsregistry")
    try:
        root = ET.parse(path).getroot() if path.is_file() else None
    except ET.ParseError:
        root = None
    if root is None or root.tag != "hotnewstuffregistry":
        root = ET.Element("hotnewstuffregistry")
    for stuff in root.findall("stuff"):
        if (stuff.findtext("id") or "").strip() == item.id:
            root.remove(stuff)

    try:
        record = ET.fromstring(item.record) if item.record else None
    except ET.ParseError:
        record = None
    if record is None or record.tag != "stuff":
        record = ET.Element("stuff")
        for tag, text in (("name", item.name), ("providerid", item.provider), ("id", item.id)):
            ET.SubElement(record, tag).text = text
    # Keep the form KNewStuff used ("dir/*" for icons, "dir/" for packages).
    suffixes = _suffixes(item)
    for tag in ("installedfile", "uninstalledfile"):
        for element in record.findall(tag):
            record.remove(element)
    for relative in item.installed:
        target = home / relative
        default = "/*" if is_real_folder(target) else ""
        ET.SubElement(record, "installedfile").text = str(target) + suffixes.get(relative, default)
    root.append(record)

    text = ET.tostring(root, encoding="unicode")
    data = f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE khotnewstuff3>\n{text}\n'
    target = through_links(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(data)
        os.chmod(temporary, 0o644)
        to_disk(temporary)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return path


# -- opening entries ----------------------------------------------------------------------


def discover() -> str | None:
    return shutil.which("plasma-discover")


def open_in_discover(item: StoreItem) -> bool:
    """Show the entry in Discover. Does not wait: a running Discover just switches page."""
    executable = discover()
    if executable is None:
        return False
    try:
        subprocess.Popen(
            [executable, item.url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=host.environment(),
        )
    except OSError:
        return False
    return True


def _suffixes(item: StoreItem) -> dict[str, str]:
    """How the record wrote each installed path after the path itself: ``/*``, ``/`` or
    nothing."""
    try:
        record = ET.fromstring(item.record) if item.record else None
    except ET.ParseError:
        return {}
    suffixes: dict[str, str] = {}
    for element in record.findall("installedfile") if record is not None else []:
        raw = (element.text or "").strip()
        bare = raw.removesuffix("*").rstrip("/")
        for relative in item.installed:
            if bare.endswith("/" + relative):
                suffixes[relative] = raw[len(bare) :]
    return suffixes


def _host(provider: str) -> str:
    provider = provider.strip()
    return urlparse(provider).hostname or provider.split("/")[0] if "//" in provider else provider


def _relative(path: str, home: Path) -> str | None:
    """``/home/me/.local/share/icons/Tela/*`` → ``.local/share/icons/Tela``."""
    path = path.strip().removesuffix("*").rstrip("/")
    return os.path.relpath(path, home) if path and below(path, home) else None
