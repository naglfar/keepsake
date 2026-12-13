"""Lossless parser and writer for KConfig INI files.

The reference is KConfig's ``src/core/kconfigini.cpp``. Notable rules:

- Keys and group names are case-sensitive.
- Nested groups: ``[Containments][1][Applets][5]`` is a path, not one name.
- Entry flags: ``Key[$e]`` (expand environment variables), ``Key[$i]`` and a group-level
  ``[$i]`` (immutable), ``Key[$d]`` (deleted).
- Localised keys: ``Name[de]``, ``Name[de_DE]`` are variants of ``Name``.
- Escapes: ``\\s \\t \\n \\r \\\\`` and ``\\xNN``; ``\\;`` and ``\\,`` are kept as they are.
- No ``%`` interpolation of any kind.
- Round trip: lines that are not modified are written back byte for byte, including
  comments and lines KConfig rejects.
"""

from keepsake.kconfig.document import (
    DEFAULT_GROUP,
    Entry,
    GroupPath,
    KConfigFile,
    Line,
    LineKind,
    format_entry,
    format_group,
)
from keepsake.kconfig.escape import Kind, escape, unescape

__all__ = [
    "DEFAULT_GROUP",
    "Entry",
    "GroupPath",
    "KConfigFile",
    "Kind",
    "Line",
    "LineKind",
    "escape",
    "format_entry",
    "format_group",
    "unescape",
]
