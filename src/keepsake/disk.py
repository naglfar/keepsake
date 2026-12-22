"""Writing files and making folders without leaving anything half done."""

import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import IO


def atomic_write(
    path: Path,
    data: bytes | IO[bytes],
    mode: int,
    *,
    mtime: float | None = None,
    sync: bool = True,
) -> None:
    """Write to a new file beside ``path`` and put it in its place. ``sync``: on the disk
    first; data files (a hundred thousand icons) go without, their loss is no harm."""
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            if isinstance(data, bytes):
                handle.write(data)
            else:
                shutil.copyfileobj(data, handle)
            if sync:
                handle.flush()
                os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        if mtime is not None:
            os.utime(temporary, (time.time(), mtime))
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def default_mode() -> int:
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def in_the_way(folder: Path) -> Path | None:
    """What keeps ``folder`` from being made or used: a file, or a link that leads nowhere,
    in its place or in that of a folder above it. None if nothing does."""
    for path in (folder, *folder.parents):
        if os.path.lexists(path):
            return None if path.is_dir() else path
    return None
