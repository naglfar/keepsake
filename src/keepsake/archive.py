"""The Keepsake archive: a plain gzip-compressed tar file, named ``*.keepsake.tar.gz``.

Layout::

    keepsake.json                       metadata, see ``metadata()``
    defaults.json                       KConfigXT defaults of all keys in scope on the
                                        old system: file → group → key → {value, type}
    favourites.json                     launcher favourites from kactivitymanagerd's
                                        database (favourites.py), with the panels
    store.json                          things installed from the KDE Store, saved as
                                        references; their files are left out (store.py)
    store/<knsrc>/<id>/<path>           with --bundle-store: the files of such an entry,
                                        <path> relative to the home directory
    categories/<id>/config/<file>       the selected groups of a KConfig file
    categories/<id>/data/<path>         assets from $XDG_DATA_HOME, symlinks kept as such

Paths inside the archive only identify what an item is. Where it is restored to is decided
by the manifest at restore time, never by the archive.
"""

import hashlib
import io
import json
import os
import tarfile
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from keepsake import __version__
from keepsake.kconfig import KConfigFile
from keepsake.selection import Selection, excluded

FORMAT = 1
METADATA_NAME = "keepsake.json"
DEFAULTS_NAME = "defaults.json"
STORE_NAME = "store.json"
FAVOURITES_NAME = "favourites.json"
SUFFIX = ".keepsake.tar.gz"


def metadata(
    selection: Selection,
    *,
    manifest_plasma: int,
    plasma: str | None,
    screens: list[dict] | None = None,
    activities: dict[str, Any] | None = None,
    input_devices: list[dict] | None = None,
    components: dict[str, str] | None = None,
    migrations: dict[str, Any] | None = None,
) -> dict[str, Any]:
    categories: dict[str, dict[str, Any]] = {}
    for item in selection.config:
        category = categories.setdefault(item.category, {"config": {}, "data": []})
        category["config"][item.file] = [list(group) for group in item.groups]
    for item in selection.data:
        category = categories.setdefault(item.category, {"config": {}, "data": []})
        category["data"].append(item.path)
    return {
        "format": FORMAT,
        "keepsake": __version__,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "plasma": plasma,
        "manifest": manifest_plasma,
        # Absolute paths in settings (wallpapers, for example) contain the old home.
        "home": str(Path.home()),
        # Panels refer to screens by position and to activities by id; both are needed to
        # map them onto another machine.
        "screens": screens,
        "activities": activities,
        # Input settings are per device; which devices were there, and what they were
        # (virtual, a keyboard's pointer interface), is needed to offer them to others.
        "input_devices": input_devices,
        # Versions of components whose defaults Keepsake knows per version (known/).
        "components": components or {},
        # Migrations this system went through, to run those a restore elsewhere missed.
        "migrations": migrations,
        "categories": categories,
    }


def write(
    path: Path,
    selection: Selection,
    meta: dict[str, Any],
    defaults: dict[str, Any],
    *,
    store: list[dict[str, Any]] | None = None,
    bundles: Sequence[tuple[Any, list[Path]]] = (),
    home: Path | None = None,
    favourites: list[dict[str, str]] | None = None,
    force: bool = False,
) -> None:
    """``bundles`` pairs a store entry with its installed files (see store.py)."""
    # Written atomically: a temporary file next to the target, then a rename.
    if path.exists() and not force:
        raise FileExistsError(f"{path} already exists (use --force to overwrite)")

    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
            _add_bytes(tar, METADATA_NAME, json.dumps(meta, indent=2).encode() + b"\n")
            _add_bytes(tar, DEFAULTS_NAME, json.dumps(defaults, indent=1).encode() + b"\n")
            for item in selection.config:
                name = f"categories/{item.category}/config/{item.file}"
                _add_bytes(tar, name, item.document.dump())
            if favourites is not None:
                _add_bytes(tar, FAVOURITES_NAME, json.dumps(favourites, indent=1).encode() + b"\n")
            if store is not None:
                _add_bytes(tar, STORE_NAME, json.dumps(store, indent=2).encode() + b"\n")
            for item in selection.data:
                name = f"categories/{item.category}/data/{item.path}"
                tar.add(item.source, arcname=name, filter=_data_filter(item))
            base = home or Path.home()
            for entry, sources in bundles:
                for source in sources:
                    relative = source.relative_to(base).as_posix()
                    name = f"store/{entry.knsrc}/{entry.id}/{relative}"
                    tar.add(source, arcname=name, filter=_anonymise)
        os.chmod(temporary, 0o600)  # settings can be personal
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o644
    info.mtime = int(datetime.now(UTC).timestamp())
    tar.addfile(info, io.BytesIO(data))


def _data_filter(item: Any) -> Any:
    prefix = f"categories/{item.category}/data/"

    def keep(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        relative = info.name.removeprefix(prefix)
        if item.exclude and excluded(relative, item.exclude):
            return None  # saved as a KDE Store reference; a directory is skipped whole
        return _anonymise(info)

    return keep


def _anonymise(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def _offset(info: tarfile.TarInfo) -> int:
    return info.offset_data


def _sha256(tar: tarfile.TarFile, info: tarfile.TarInfo) -> str:
    handle = tar.extractfile(info)
    if handle is None:
        raise ArchiveError(f"{info.name}: not a regular file")
    return hashlib.file_digest(handle, "sha256").hexdigest()


class ArchiveError(ValueError):
    """Not a Keepsake archive, or one this version cannot read."""


@dataclass(frozen=True)
class ConfigMember:
    category: str
    file: str
    document: KConfigFile


@dataclass(frozen=True)
class DataMember:
    category: str
    path: str
    """Relative to ``$XDG_DATA_HOME``, as it was on the old system."""
    info: tarfile.TarInfo


class Archive:
    """Read access to an archive. Member names are only used to identify items."""

    def __init__(self, path: Path) -> None:
        try:
            self._tar = tarfile.open(path, "r:gz")  # noqa: SIM115 - owned by the object
        except (tarfile.TarError, OSError) as error:
            raise ArchiveError(f"{path}: not a readable archive ({error})") from error
        try:
            self.meta = self._json(METADATA_NAME, required=True)
            if self.meta.get("format") != FORMAT:
                raise ArchiveError(f"{path}: unsupported archive format {self.meta.get('format')}")
            self.defaults: dict[str, Any] = self._json(DEFAULTS_NAME, required=False) or {}
            self.store: list[dict[str, Any]] = self._json(STORE_NAME, required=False) or []
            self.favourites: list[dict[str, Any]] | None = self._json(
                FAVOURITES_NAME, required=False
            )
            self.config: list[ConfigMember] = []
            self.data: list[DataMember] = []
            self.bundled: dict[tuple[str, str], list[DataMember]] = {}
            """Files of bundled store entries by (knsrc, id); paths relative to home."""
            self.ignored: list[str] = []
            self._digests: dict[str, str] | None = None
            self._index()
        except BaseException:
            self._tar.close()
            raise

    def __enter__(self) -> "Archive":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._tar.close()

    def read(self, info: tarfile.TarInfo) -> bytes:
        handle = self._tar.extractfile(info)
        if handle is None:
            raise ArchiveError(f"{info.name}: not a regular file")
        return handle.read()

    def digest(self, info: tarfile.TarInfo) -> str:
        """SHA-256 of a regular file in the archive, for comparing backups. The first call
        hashes all data files in the order they are stored: a gzip stream can only be
        read forwards cheaply."""
        if self._digests is None:
            self._digests = {}
            files = sorted((m.info for m in self.data if m.info.isfile()), key=_offset)
            for member in files:
                self._digests[member.name] = _sha256(self._tar, member)
        if info.name not in self._digests:
            self._digests[info.name] = _sha256(self._tar, info)
        return self._digests[info.name]

    def _json(self, name: str, *, required: bool) -> Any:
        try:
            info = self._tar.getmember(name)
        except KeyError:
            if required:
                raise ArchiveError(f"not a Keepsake archive: {name} is missing") from None
            return None
        try:
            return json.loads(self.read(info))
        except ValueError as error:
            raise ArchiveError(f"{name}: {error}") from error

    def _index(self) -> None:
        for info in self._tar.getmembers():
            parts = PurePosixPath(info.name).parts
            if info.name in (METADATA_NAME, DEFAULTS_NAME, STORE_NAME, FAVOURITES_NAME):
                continue
            if parts and parts[0] == "store":
                self._index_bundled(info, parts)
                continue
            if (
                len(parts) < 4
                or parts[0] != "categories"
                or parts[2] not in ("config", "data")
                or ".." in parts
                or info.name.startswith("/")
            ):
                self.ignored.append(info.name)
                continue
            category, kind, rest = parts[1], parts[2], "/".join(parts[3:])
            if kind == "config":
                if info.isfile():
                    document = KConfigFile.parse(self.read(info))
                    self.config.append(ConfigMember(category, rest, document))
                else:
                    self.ignored.append(info.name)
            elif info.isfile() or info.isdir() or info.issym():
                self.data.append(DataMember(category, rest, info))
            else:
                self.ignored.append(info.name)

    def _index_bundled(self, info: tarfile.TarInfo, parts: tuple[str, ...]) -> None:
        if (
            len(parts) < 4
            or not parts[1].endswith(".knsrc")
            or ".." in parts
            or info.name.startswith("/")
            or not (info.isfile() or info.isdir() or info.issym())
        ):
            self.ignored.append(info.name)
            return
        member = DataMember(f"store:{parts[1]}", "/".join(parts[3:]), info)
        self.bundled.setdefault((parts[1], parts[2]), []).append(member)
