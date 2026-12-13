"""Things installed from the KDE Store, saved as references instead of files.

KNewStuff records every installation in ``$XDG_DATA_HOME/knewstuff3/<name>.knsregistry``
with the store id, the provider and the installed paths. Keepsake keeps those records,
leaves the files out of the archive, and on restore offers to open the store dialog for
each missing entry (``knewstuff-dialog6 --url kns://<name>.knsrc/<provider>/<id>``).

Installing is always the user's click in that dialog: store content is third-party code
(KRunner plugins and service menus bring scripts), and KNewStuff has no headless
installer anyway.
"""

import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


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

    @property
    def url(self) -> str:
        return f"kns://{self.knsrc}/{self.provider}/{self.id}"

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
        )


def installed(data_home: Path, home: Path) -> list[StoreItem]:
    """Store entries whose files still exist, from all registries."""
    folder = data_home / "knewstuff3"
    items: dict[tuple[str, str], StoreItem] = {}
    for registry in sorted(folder.glob("*.knsregistry")):
        knsrc = registry.name.removesuffix(".knsregistry") + ".knsrc"
        try:
            root = ET.parse(registry).getroot()
        except ET.ParseError:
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
            )
            key = (knsrc, item_id)
            if key in items:  # the same entry installed twice: merge the paths
                merged = (*items[key].installed, *item.installed)
                item = StoreItem(**{**asdict(item), "installed": tuple(dict.fromkeys(merged))})
            items[key] = item
    return list(items.values())


def data_paths(items: list[StoreItem], data_home: Path, home: Path) -> set[str]:
    """The installed paths that lie below ``$XDG_DATA_HOME``, relative to it."""
    paths = set()
    for item in items:
        for path in item.installed:
            absolute = os.path.normpath(home / path)
            base = os.path.normpath(data_home)
            if absolute.startswith(base + os.sep):
                paths.add(os.path.relpath(absolute, base))
    return paths


def dialog() -> str | None:
    for name in ("knewstuff-dialog6", "knewstuff-dialog"):
        if found := shutil.which(name):
            return found
    return None


def open_dialog(item: StoreItem) -> bool:
    """Open the store dialog for one entry and wait until the user closes it."""
    executable = dialog()
    if executable is None:
        return False
    try:
        return subprocess.run([executable, "--url", item.url], check=False).returncode == 0
    except OSError:
        return False


def _host(provider: str) -> str:
    provider = provider.strip()
    return urlparse(provider).hostname or provider.split("/")[0] if "//" in provider else provider


def _relative(path: str, home: Path) -> str | None:
    """``/home/me/.local/share/icons/Tela/*`` → ``.local/share/icons/Tela``."""
    path = path.strip().removesuffix("*").rstrip("/")
    if not path:
        return None
    absolute = os.path.normpath(path)
    base = os.path.normpath(home)
    if not absolute.startswith(base + os.sep):
        return None
    return os.path.relpath(absolute, base)
