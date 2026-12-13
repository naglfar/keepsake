"""The Keepsake archive: a plain gzip-compressed tar file, named ``*.keepsake.tar.gz``.

Layout::

    keepsake.json                       metadata, see ``metadata()``
    defaults.json                       KConfigXT defaults of the saved keys on the old
                                        system: file → group → key → {value, type}
    categories/<id>/config/<file>       the selected groups of a KConfig file
    categories/<id>/data/<path>         assets from $XDG_DATA_HOME, symlinks kept as such

Paths inside the archive only identify what an item is. Where it is restored to is decided
by the manifest at restore time, never by the archive.
"""

import io
import json
import os
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from keepsake import __version__
from keepsake.selection import Selection

FORMAT = 1
METADATA_NAME = "keepsake.json"
DEFAULTS_NAME = "defaults.json"
SUFFIX = ".keepsake.tar.gz"


def metadata(selection: Selection, *, manifest_plasma: int, plasma: str | None) -> dict[str, Any]:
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
        "categories": categories,
    }


def write(
    path: Path,
    selection: Selection,
    meta: dict[str, Any],
    defaults: dict[str, Any],
    *,
    force: bool = False,
) -> None:
    """Write the archive atomically: a temporary file next to the target, then a rename."""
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
            for item in selection.data:
                name = f"categories/{item.category}/data/{item.path}"
                tar.add(item.source, arcname=name, filter=_anonymise)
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


def _anonymise(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info
