"""Writes translations for tests."""

import struct
from pathlib import Path


def write_mo(path: Path, messages: dict[str, str]) -> None:
    """A minimal gettext catalogue; a context is written as ``context\\x04msgid``, a
    plural as ``singular\\0plural`` with its forms joined by ``\\0``."""
    keys = sorted(messages)
    ids = b"".join(k.encode() + b"\0" for k in keys)
    strs = b"".join(messages[k].encode() + b"\0" for k in keys)
    start = 7 * 4 + 16 * len(keys)
    offsets, position = [], start
    for k in keys:
        offsets += [len(k.encode()), position]
        position += len(k.encode()) + 1
    values, position = [], start + len(ids)
    for k in keys:
        values += [len(messages[k].encode()), position]
        position += len(messages[k].encode()) + 1
    header = struct.pack("Iiiiiii", 0x950412DE, 0, len(keys), 28, 28 + 8 * len(keys), 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        header
        + struct.pack(f"{len(offsets)}i", *offsets)
        + struct.pack(f"{len(values)}i", *values)
        + ids
        + strs
    )
