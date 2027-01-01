"""The Keepsake archive: a plain gzip-compressed tar file, named ``*.keepsake.tar.gz``.

Layout::

    keepsake.json                       metadata, see ``metadata()``
    defaults.json                       KConfigXT defaults of all keys in scope on the
                                        old system: file → group → key → {value, type}
    favorites.json                     launcher favorites from kactivitymanagerd's
                                        database (favorites.py), with the panels
    store.json                          things installed from the KDE Store, saved as
                                        references; their files are left out (store.py)
    store/<knsrc>/<id>/<path>           with --bundle-store: the files of such an entry,
                                        <path> relative to the home directory
    categories/<id>/config/<file>       the selected groups of a KConfig file
    categories/<id>/data/<path>         assets from $XDG_DATA_HOME, symlinks kept as such; those
                                        below the home folder itself have ~/ in front of <path>
    categories/<id>/files/<path>        files that the settings name, such as scripts, <path>
                                        relative to the home directory (home_files.py)
    categories/<id>/system/<folder>/<name>
                                        wallpapers and sounds of the system in use, <folder> is
                                        ``wallpapers`` or ``sounds`` (system_files.py)
    files/<path>                        files and folders the user has added, <path> relative to
                                        the home directory; which ones is in the metadata
                                        (added_files.py). Not known to 1.0.0b3 and earlier

Paths inside the archive only identify what an item is. Which category it belongs to and where
it is restored to is decided by the manifest of the Keepsake that reads it, never by the archive
(grouping.py). The exceptions are the files that settings name and those the user has added: see
home_files.py and added_files.py for what is accepted.

``FORMAT`` goes up only if earlier versions would misread a backup. What a new version adds is
optional when read. After such a step, ``Archive`` translates the older format when it opens
one, so that the rest of the code only knows the latest. The file itself is never changed.
"""

import hashlib
import io
import json
import os
import tarfile
import tempfile
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

from keepsake import __version__, added_files, grouping
from keepsake.i18n import i18n
from keepsake.kconfig import KConfigFile, by_qt
from keepsake.paths import inside, to_disk
from keepsake.selection import (
    DataSelection,
    Selection,
    excluded,
    scope_from_json,
    scope_to_json,
)
from keepsake.store import StoreItem

if TYPE_CHECKING:
    from keepsake.added_files import Found
    from keepsake.home_files import HomeFile

FORMAT = 1
METADATA_NAME = "keepsake.json"
DEFAULTS_NAME = "defaults.json"
STORE_NAME = "store.json"
FAVORITES_NAME = "favorites.json"
ADDED = "files"
SUFFIX = ".keepsake.tar.gz"


def metadata(
    selection: Selection,
    *,
    manifest_plasma: int,
    plasma: str | None,
    screens: list[dict] | None = None,
    activities: dict[str, Any] | None = None,
    input_devices: list[dict] | None = None,
    system: str | None = None,
    components: dict[str, str] | None = None,
    migrations: dict[str, Any] | None = None,
    global_themes: dict[str, dict[str, str]] | None = None,
    system_files: dict[str, str] | None = None,
    fonts: list[str] | None = None,
    added: Sequence["Found"] = (),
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
        # Which system it is (host.identity()): some settings only fit that one.
        "system": system,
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
        # The designs the chosen global themes name (designs.py), as those may be missing on
        # the new system and then cannot be read there.
        "global_themes": global_themes or {},
        # The path each saved wallpaper or sound of the system had, to know the settings that
        # name it.
        "system_files": system_files or {},
        # The names of the user's own fonts in the backup: their files are not read again.
        "fonts": fonts or [],
        # What the user has added: a file, or a folder with all that is in it.
        "added": [{"path": f.path, "folder": f.folder} for f in added],
        "categories": categories,
        # What was looked at: a setting missing in the backup was at its default then.
        "scope": scope_to_json(selection),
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
    home_files: Sequence["HomeFile"] = (),
    favorites: list[dict[str, str]] | None = None,
    added: Sequence["Found"] = (),
    force: bool = False,
) -> None:
    """``bundles`` pairs a store entry with its installed files (see store.py)."""
    # Written atomically: a temporary file next to the target, then a rename.
    if path.exists() and not force:
        raise FileExistsError(i18n("{path} already exists (use --force to overwrite)", path=path))

    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        # Level 6, as gzip itself uses: level 9 takes half as long again for a file not
        # 2 % smaller, with the hundred thousand icons a theme may bring.
        with (
            os.fdopen(descriptor, "wb") as raw,
            _Writer.open(fileobj=raw, mode="w:gz", compresslevel=6) as tar,
        ):
            _add_bytes(tar, METADATA_NAME, json.dumps(meta, indent=2).encode() + b"\n")
            _add_bytes(tar, DEFAULTS_NAME, json.dumps(defaults, indent=1).encode() + b"\n")
            for item in selection.config:
                name = f"categories/{item.category}/config/{item.file}"
                _add_bytes(tar, name, item.document.dump())
            if favorites is not None:
                _add_bytes(tar, FAVORITES_NAME, json.dumps(favorites, indent=1).encode() + b"\n")
            if store is not None:
                _add_bytes(tar, STORE_NAME, json.dumps(store, indent=2).encode() + b"\n")
            for item in selection.data:
                name = f"categories/{item.category}/data/{item.path}"
                if item.content is not None:
                    _add_bytes(tar, name, item.content)
                    continue
                tar.add(item.source, arcname=name, filter=_data_filter(item))
            for file in home_files:
                for rest, source in file.members:
                    name = f"categories/{file.category}/system/{file.name}"
                    tar.add(source, arcname=f"{name}/{rest}" if rest else name, filter=_anonymize)
                if file.members:
                    continue
                name = f"categories/{file.category}/files/{file.path}"
                tar.add(file.source, arcname=name, filter=_anonymize)
            base = home or Path.home()
            for entry, sources in bundles:
                for source in sources:
                    relative = source.relative_to(base).as_posix()
                    name = f"store/{entry.knsrc}/{entry.id}/{relative}"
                    tar.add(source, arcname=name, filter=_anonymize)
            for entry in added:
                for rest, source in entry.members:
                    name = f"{ADDED}/{entry.path}"
                    _add_file(tar, f"{name}/{rest}" if rest else name, source)
        os.chmod(temporary, 0o600)  # settings can be personal
        to_disk(temporary)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class _Writer(tarfile.TarFile):
    """Stores each file with its content. By itself, tarfile stores a further hard link to
    a file only as a reference to the first, and a restore takes no hard links from an
    archive."""

    def gettarinfo(self, *args: Any, **kwargs: Any) -> tarfile.TarInfo:
        self.inodes.clear()  # the files seen so far
        return super().gettarinfo(*args, **kwargs)


def _add_file(tar: tarfile.TarFile, name: str, source: Path) -> None:
    """A file, folder or link that any program may be changing just now. One that is gone is left
    out, as if it had been before."""
    try:
        info = _anonymize(tar.gettarinfo(source, arcname=name))
        if not info.isfile():
            tar.addfile(info)
            return
        handle = source.open("rb")
    except FileNotFoundError:
        return
    with handle:
        if info.size > MAX_SETTINGS_FILE:
            tar.addfile(info, handle)
            return
        # In one go, so that the size fits also if the program writes to it meanwhile.
        content = handle.read()
        info.size = len(content)
        tar.addfile(info, io.BytesIO(content))


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o644
    info.mtime = int(datetime.now(UTC).timestamp())
    tar.addfile(info, io.BytesIO(data))


def _data_filter(item: DataSelection) -> Callable[[tarfile.TarInfo], tarfile.TarInfo | None]:
    prefix = f"categories/{item.category}/data/"

    def keep(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        relative = info.name.removeprefix(prefix)
        if item.exclude and excluded(relative, item.exclude):
            return None  # saved as a KDE Store reference; a directory is skipped whole
        return _anonymize(info)

    return keep


def _anonymize(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    # Whole seconds: a fraction does not fit the plain tar header, so each member would
    # carry an extra header of its own, three blocks instead of one, and reading the
    # archive takes twice as long.
    info.mtime = int(info.mtime)
    return info


def _offset(info: tarfile.TarInfo) -> int:
    return info.offset_data


def _sha256(tar: tarfile.TarFile, info: tarfile.TarInfo) -> str:
    handle = tar.extractfile(info)
    if handle is None:
        raise ArchiveError(i18n("{path}: not a regular file", path=info.name))
    return hashlib.file_digest(handle, "sha256").hexdigest()


class ArchiveError(ValueError):
    """Not a Keepsake archive, or one this version cannot read."""


MAX_SETTINGS_FILE = 16 * 1024 * 1024
"""The largest settings or JSON file read: real ones have kilobytes. Each is read whole
and parsed when the archive is opened, so a small archive that unpacks to gigabytes of
settings would otherwise fill the memory."""
MAX_SETTINGS_TOTAL = 64 * 1024 * 1024

DAMAGED = (tarfile.TarError, EOFError, zlib.error, OSError)
"""What reading a damaged or cut-off archive raises: copied only in part, say."""


@dataclass(frozen=True)
class ConfigMember:
    category: str
    file: str
    document: KConfigFile


@dataclass(frozen=True)
class DataMember:
    category: str
    path: str
    """Relative to ``$XDG_DATA_HOME``, or for ``Archive.files`` to the home folder, as it was
    on the old system."""
    info: tarfile.TarInfo


@dataclass
class AddedMember:
    """A file or folder the user had added. That the path is a proper one is checked, but not
    what is there."""

    path: str
    """Relative to the home folder."""
    folder: bool
    members: list[DataMember] = field(default_factory=list)
    """Those of a folder begin with itself; their paths are relative to the home folder, too."""


class Archive:
    """Read access to an archive. Member names are only used to identify items."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self._tar = tarfile.open(path, "r:gz")  # noqa: SIM115 - owned by the object
        except (tarfile.TarError, OSError) as error:
            raise ArchiveError(
                i18n("{path}: not a readable archive ({reason})", path=path, reason=error)
            ) from error
        except (EOFError, zlib.error) as error:  # cut off or garbled in its first block
            raise ArchiveError(
                i18n("{path}: damaged or incomplete archive ({reason})", path=path, reason=error)
            ) from error
        self._settings_read = 0
        try:
            self.meta = self._json(METADATA_NAME, required=True)
            if not isinstance(self.meta, dict) or self.meta.get("format") != FORMAT:
                found = self.meta.get("format") if isinstance(self.meta, dict) else None
                if isinstance(found, int) and found > FORMAT:
                    raise ArchiveError(
                        i18n(
                            "{path}: made by a newer version of Keepsake. Update Keepsake to "
                            "open it.",
                            path=path,
                        )
                    )
                raise ArchiveError(
                    i18n("{path}: unsupported archive format {format}", path=path, format=found)
                )
            _check(METADATA_NAME, self.meta, METADATA)
            self.defaults: dict[str, Any] = self._json(DEFAULTS_NAME, required=False) or {}
            _check(DEFAULTS_NAME, self.defaults, _defaults)
            raw_store = self._json(STORE_NAME, required=False) or []
            _check(STORE_NAME, raw_store, _list_of(dict))
            self.store: list[StoreItem] = [
                item for raw in raw_store if (item := _store_item(raw)) is not None
            ]
            """KDE Store entries of the backup; one that cannot be read is left out."""
            self.favorites: list[dict[str, Any]] | None = self._json(FAVORITES_NAME, required=False)
            _check(FAVORITES_NAME, self.favorites, _optional(_list_of(dict)))
            self.config: list[ConfigMember] = []
            self.data: list[DataMember] = []
            self.files: list[DataMember] = []
            """Files that the settings name, such as scripts."""
            self.system_files: list[DataMember] = []
            """Wallpapers and sounds of the old system; ``path`` is ``<folder>/<name>``, for a
            folder with the path below it."""
            self.bundled: dict[tuple[str, str], list[DataMember]] = {}
            """Files of bundled store entries by (knsrc, id); paths relative to home."""
            self.added: list[AddedMember] = self._added()
            """What the user had added, none of it within another."""
            self.ignored: list[str] = []
            self._digests: dict[str, str] | None = None
            self._index()
            self._group()
        except DAMAGED as error:
            self._tar.close()
            raise ArchiveError(
                i18n("{path}: damaged or incomplete archive ({reason})", path=path, reason=error)
            ) from error
        except BaseException:
            self._tar.close()
            raise

    def __enter__(self) -> "Archive":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._tar.close()

    def read(self, info: tarfile.TarInfo, *, limit: int | None = None) -> bytes:
        """A member's content. With ``limit``, a bigger one is refused before it is read."""
        if limit is not None and info.size > limit:
            raise ArchiveError(
                i18n("{path}: too large ({size} bytes)", path=info.name, size=info.size)
            )
        try:
            return self.open(info).read()
        except DAMAGED as error:
            raise ArchiveError(
                i18n("{path}: damaged archive ({reason})", path=info.name, reason=error)
            ) from error

    def open(self, info: tarfile.TarInfo) -> IO[bytes]:
        """A member's content to read bit by bit, for files too big to hold in memory."""
        try:
            handle = self._tar.extractfile(info)
        except DAMAGED as error:
            raise ArchiveError(
                i18n("{path}: damaged archive ({reason})", path=info.name, reason=error)
            ) from error
        if handle is None:
            raise ArchiveError(i18n("{path}: not a regular file", path=info.name))
        return handle

    def _settings(self, info: tarfile.TarInfo) -> bytes:
        """A settings or JSON member, within the limits for those."""
        if self._settings_read + info.size > MAX_SETTINGS_TOTAL:
            raise ArchiveError(
                i18n("{path}: the settings in the archive are too large", path=info.name)
            )
        self._settings_read += info.size
        return self.read(info, limit=MAX_SETTINGS_FILE)

    def digest(self, info: tarfile.TarInfo) -> str:
        """SHA-256 of a regular file in the archive, for comparing backups. The first call
        hashes all data files in the order they are stored: a gzip stream can only be
        read forwards cheaply."""
        if self._digests is None:
            self._digests = {}
            files = sorted(
                (
                    m.info
                    for m in [
                        *self.data,
                        *self.files,
                        *self.system_files,
                        *(m for entry in self.added for m in entry.members),
                    ]
                    if m.info.isfile()
                ),
                key=_offset,
            )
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
                raise ArchiveError(
                    i18n("not a Keepsake archive: {name} is missing", name=name)
                ) from None
            return None
        try:
            return json.loads(self._settings(info))
        except ArchiveError:
            raise
        except ValueError as error:  # not JSON, or not UTF-8
            raise ArchiveError(f"{name}: {error}") from error

    def _added(self) -> list[AddedMember]:
        found: list[AddedMember] = []
        for raw in self.meta.get("added") or []:
            path = raw["path"]
            # One within another would be written twice, or through a link in the other.
            if added_files.is_path(path) and not any(
                inside(path, f.path) or inside(f.path, path) for f in found
            ):
                found.append(AddedMember(path, raw["folder"]))
        return found

    def _index_added(self, info: tarfile.TarInfo, path: str) -> None:
        entry = next((f for f in self.added if inside(path, f.path)), None)
        if entry is None or not (
            (info.isfile() or info.isdir() or info.issym())
            if entry.folder and path != entry.path
            else info.isdir()
            if entry.folder
            else info.isfile() and path == entry.path
        ):
            self.ignored.append(info.name)
            return
        entry.members.append(DataMember("", path, info))

    def _index(self) -> None:
        # Keepsake stores each path once. A second member of the same path (in a made-up
        # archive) is ignored: planned twice, the second would fail mid-restore.
        seen: set[tuple[str, ...]] = set()

        def again(*key: str) -> bool:
            if key in seen:
                self.ignored.append(info.name)
                return True
            seen.add(key)
            return False

        for info in self._tar.getmembers():
            # As PurePosixPath would split it ("a//./b" is a/b), a fifteenth of the time.
            parts = tuple(p for p in info.name.split("/") if p and p != ".")
            if info.name in (METADATA_NAME, DEFAULTS_NAME, STORE_NAME, FAVORITES_NAME):
                continue
            if parts and parts[0] == "store":
                if not again(*parts):
                    self._index_bundled(info, parts)
                continue
            if len(parts) > 1 and parts[0] == ADDED and ".." not in parts:
                if info.name.startswith("/"):
                    self.ignored.append(info.name)
                elif not again(*parts):
                    self._index_added(info, "/".join(parts[1:]))
                continue
            if (
                len(parts) < 4
                or parts[0] != "categories"
                or parts[2] not in ("config", "data", "files", "system")
                or ".." in parts
                or info.name.startswith("/")
            ):
                self.ignored.append(info.name)
                continue
            category, kind, rest = parts[1], parts[2], "/".join(parts[3:])
            if again(category, kind, rest):
                continue
            if kind == "config":
                if info.isfile():
                    document = KConfigFile.parse(self._settings(info), verbatim=by_qt.is_one(rest))
                    self.config.append(ConfigMember(category, rest, document))
                else:
                    self.ignored.append(info.name)
            elif kind in ("files", "system"):
                if info.isfile():
                    (self.files if kind == "files" else self.system_files).append(
                        DataMember(category, rest, info)
                    )
                else:
                    self.ignored.append(info.name)
            elif info.isfile() or info.isdir() or info.issym():
                self.data.append(DataMember(category, rest, info))
            else:
                self.ignored.append(info.name)

    def _group(self) -> None:
        """Sorts what was read into the categories of today."""
        manifest = grouping.manifest_for(self.meta.get("manifest"))
        self.config = grouping.config(self.config, manifest)
        self.data, again = grouping.data(self.data, manifest)
        self.ignored += [member.info.name for member in again]
        self.added = [entry for entry in self.added if entry.members]
        self.files = grouping.files(self.files, self.config, self.meta.get("home") or "")
        self.scope = scope_from_json(self.meta.get("scope") or {})
        """What was looked at when the backup was made, by file."""
        self.looked_at = grouping.looked_at((e for es in self.scope.values() for e in es), manifest)
        """The categories of that."""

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


# -- checking what the archive's JSON files hold --------------------------------------------
#
# Everything later reads these as Keepsake wrote them; one of another form (from a damaged
# or made-up archive) is refused here, with a clear message, rather than failing somewhere
# in the middle of a restore.

Check = Callable[[Any], bool]


def _check(name: str, value: Any, check: Check) -> None:
    if not check(value):
        raise ArchiveError(i18n("{path}: unexpected content", path=name))


def _optional(check: Check) -> Check:
    return lambda value: value is None or check(value)


def _list_of(kind: type) -> Check:
    return lambda value: isinstance(value, list) and all(isinstance(x, kind) for x in value)


def _store_item(raw: dict[str, Any]) -> StoreItem | None:
    try:
        return StoreItem.from_json(raw)
    except (KeyError, TypeError, ValueError):
        return None


def _map_of(check: Check) -> Check:
    return lambda value: (
        isinstance(value, dict) and all(isinstance(k, str) and check(v) for k, v in value.items())
    )


def _text(value: Any) -> bool:
    return isinstance(value, str)


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, str | int | float)


_screens = _optional(lambda v: _list_of(dict)(v) and all(_map_of(_scalar)(s) for s in v))
_activities = _optional(
    lambda v: (
        isinstance(v, dict)
        and _map_of(_text)(v.get("ids") or {})
        and _optional(_text)(v.get("current"))
    )
)
_migrations = _optional(
    lambda v: (
        isinstance(v, dict)
        and _map_of(_list_of(str))(v.get("kconf_update") or {})
        and _list_of(str)(v.get("shell") or [])
    )
)

_added = lambda v: (  # noqa: E731
    _list_of(dict)(v) and all(_text(e.get("path")) and isinstance(e.get("folder"), bool) for e in v)
)

METADATA: Check = lambda meta: all(  # noqa: E731 - reads as the table it is
    check(meta.get(key))
    for key, check in {
        "created": _optional(_text),
        "plasma": _optional(_text),
        "keepsake": _optional(_text),
        "home": _optional(_text),
        "system": _optional(_text),
        "manifest": _optional(lambda v: isinstance(v, int) and not isinstance(v, bool)),
        "screens": _screens,
        "activities": _activities,
        "input_devices": _optional(_list_of(dict)),
        "components": _optional(_map_of(_text)),
        "migrations": _migrations,
        "global_themes": _optional(_map_of(_map_of(_text))),
        "system_files": _optional(_map_of(_text)),
        "fonts": _optional(_list_of(str)),
        "added": _optional(_added),
        "categories": _optional(lambda v: isinstance(v, dict)),
        "scope": _optional(_map_of(_map_of(_map_of(_list_of(str))))),
    }.items()
)
"""What ``metadata()`` writes."""

# file → group → key → {"value": …, "type": …}, both text, as ``defaults.to_json`` writes
# them. The plan uses both directly.
_defaults = _map_of(
    _map_of(
        _map_of(lambda d: isinstance(d, dict) and _text(d.get("value")) and _text(d.get("type")))
    )
)
