"""Lossless parser and writer for KConfig INI files.

Not implemented yet. Requirements, taken from KConfig's ``src/core/kconfigini.cpp``:

- Keys and group names are case-sensitive.
- Nested groups: ``[Containments][1][Applets][5]`` is a path, not one name.
- Entry flags: ``Key[$e]`` (expand environment variables), ``Key[$i]`` and a group-level
  ``[$i]`` (immutable), ``[$d]`` (deleted).
- Localised keys: ``Name[de]``, ``Name[de_DE]`` are variants of ``Name``.
- Escapes in values: ``\\s \\t \\n \\r \\\\ \\;`` and ``\\xNN`` (written by KConfig in late 2018,
  so older files may still contain it).
- No ``%`` interpolation of any kind.
- Round trip: reading a file and writing it back unchanged must give identical bytes.
  Lines the parser does not understand are kept verbatim.
"""
