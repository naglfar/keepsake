"""A KConfig INI file as an editable, lossless document.

Parsing follows ``KConfigIniBackend::parseConfig`` in KConfig. Every line keeps its raw
bytes, so lines that are not modified are written back exactly as they were, including
comments, line endings and lines KConfig would reject.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from pathlib import Path

from keepsake.kconfig import by_qt
from keepsake.kconfig.escape import Kind, escape, to_bytes, to_text, unescape

GroupPath = tuple[str, ...]
"""A group as the list of its nesting levels: ``[A][B]`` is ``("A", "B")``."""

DEFAULT_GROUP: GroupPath = ()
"""Entries before the first group header belong to this group."""

_WHITESPACE = b" \t\n\v\f\r"


@dataclass(frozen=True)
class Entry:
    key: str
    value: str | None
    """``None`` for a deleted entry (``Key[$d]``)."""
    locale: str | None = None
    immutable: bool = False
    expand: bool = False
    deleted: bool = False
    valid_escapes: bool = True
    """False if the key or value contained an escape sequence KConfig rejects."""


class LineKind(Enum):
    BLANK = auto()
    COMMENT = auto()
    GROUP = auto()
    ENTRY = auto()
    INVALID = auto()
    """Rejected by KConfig (and ignored by it); kept verbatim."""


@dataclass
class Line:
    raw: bytes
    """The line including its line ending, if it had one."""
    kind: LineKind
    group: GroupPath
    """The group the line belongs to; for a header, the group it opens."""
    entry: Entry | None = None
    group_immutable: bool = False
    """For a header: the group carries ``[$i]``."""

    @property
    def ending(self) -> bytes:
        if self.raw.endswith(b"\r\n"):
            return b"\r\n"
        if self.raw.endswith(b"\n"):
            return b"\n"
        return b""


@dataclass
class KConfigFile:
    lines: list[Line] = field(default_factory=list)
    immutable: bool = False
    """The whole file is marked immutable by a leading ``[$i]`` line."""
    verbatim: bool = False
    """Values are as in the file, as it is one of Qt's (by_qt.py)."""

    # -- reading and writing ------------------------------------------------------------

    @classmethod
    def parse(cls, data: bytes, *, verbatim: bool = False) -> KConfigFile:
        document = cls(verbatim=verbatim)
        group: GroupPath = DEFAULT_GROUP
        group_immutable = False
        for raw in _split_lines(data):
            line = _parse_line(raw, group, verbatim)
            if line.kind is LineKind.GROUP:
                if line.group == DEFAULT_GROUP and line.group_immutable:
                    document.immutable = True
                group = line.group
                group_immutable = line.group_immutable or document.immutable
            elif line.kind is LineKind.ENTRY and group_immutable and line.entry:
                line.entry = replace(line.entry, immutable=True)
            document.lines.append(line)
        return document

    @classmethod
    def read(cls, path: Path) -> KConfigFile:
        return cls.parse(path.read_bytes(), verbatim=by_qt.is_one(path))

    @classmethod
    def read_or_empty(cls, path: Path) -> KConfigFile:
        """An empty document if the file is missing or cannot be read. Only for what does
        without it, never for a file that is saved or written."""
        try:
            return cls.read(path)
        except OSError:
            return cls()

    def dump(self) -> bytes:
        return b"".join(line.raw for line in self.lines)

    # -- queries ------------------------------------------------------------------------

    def groups(self) -> list[GroupPath]:
        """All groups that have a header or entries, in order of first appearance."""
        seen: dict[GroupPath, None] = {}
        for line in self.lines:
            if line.kind is LineKind.GROUP or (
                line.kind is LineKind.ENTRY and line.group == DEFAULT_GROUP
            ):
                seen.setdefault(line.group)
        return list(seen)

    def entries(self, group: GroupPath) -> dict[tuple[str, str | None], Entry]:
        """The effective entries of a group, keyed by ``(key, locale)``.

        A later line for the same key overrides an earlier one, as in KConfig.
        """
        return {(e.key, e.locale): e for e in self._entries_in(group)}

    def get(self, group: GroupPath, key: str, locale: str | None = None) -> str | None:
        entry = self.entries(group).get((key, locale))
        return None if entry is None or entry.deleted else entry.value

    # -- modifications ------------------------------------------------------------------

    def set(
        self,
        group: GroupPath,
        key: str,
        value: str,
        locale: str | None = None,
        *,
        expand: bool = False,
    ) -> None:
        """Set an entry, rewriting its last line or inserting a new one."""
        entry = Entry(key=key, value=value, locale=locale, expand=expand)
        index = self._last_entry_index(group, key, locale)
        if index is not None:
            old = self.lines[index]
            raw = format_entry(entry, verbatim=self.verbatim) + (old.ending or b"")
            self.lines[index] = Line(raw, LineKind.ENTRY, group, entry)
            return
        self._insert_entry(group, entry)

    def remove(self, group: GroupPath, key: str, locale: str | None = None) -> bool:
        """Remove all lines of an entry. Returns whether anything was removed."""
        before = len(self.lines)
        self.lines = [
            line
            for line in self.lines
            if not (
                line.kind is LineKind.ENTRY
                and line.group == group
                and line.entry is not None
                and (line.entry.key, line.entry.locale) == (key, locale)
            )
        ]
        return len(self.lines) != before

    def remove_group(self, group: GroupPath, *, subgroups: bool = True) -> bool:
        """Remove a group's headers and lines, by default together with its subgroups.

        Comments and blank lines inside the group go with it.
        """

        def doomed(line: Line) -> bool:
            if subgroups and group != DEFAULT_GROUP:
                return line.group[: len(group)] == group
            return line.group == group

        before = len(self.lines)
        self.lines = [line for line in self.lines if not doomed(line)]
        return len(self.lines) != before

    # -- internals ----------------------------------------------------------------------

    def _entries_in(self, group: GroupPath) -> Iterator[Entry]:
        for line in self.lines:
            if line.kind is LineKind.ENTRY and line.group == group and line.entry:
                yield line.entry

    def _last_entry_index(self, group: GroupPath, key: str, locale: str | None) -> int | None:
        for index in range(len(self.lines) - 1, -1, -1):
            line = self.lines[index]
            if (
                line.kind is LineKind.ENTRY
                and line.group == group
                and line.entry is not None
                and (line.entry.key, line.entry.locale) == (key, locale)
            ):
                return index
        return None

    def _newline(self) -> bytes:
        for line in self.lines:
            if line.ending:
                return line.ending
        return b"\n"

    def _insert_entry(self, group: GroupPath, entry: Entry) -> None:
        newline = self._newline()
        raw = format_entry(entry, verbatim=self.verbatim) + newline
        new = Line(raw, LineKind.ENTRY, group, entry)

        # After the last header or entry of the group's last section, before blank lines.
        anchor = None
        for index, line in enumerate(self.lines):
            if line.group == group and line.kind in (LineKind.GROUP, LineKind.ENTRY):
                anchor = index
        if anchor is None and group == DEFAULT_GROUP:
            # No default-group entries yet: put it at the very top.
            self.lines.insert(0, new)
            return
        if anchor is not None:
            self._terminate(anchor, newline)
            self.lines.insert(anchor + 1, new)
            return

        # A new group goes to the end, separated by a blank line like KConfig writes it.
        if self.lines:
            self._terminate(len(self.lines) - 1, newline)
            if self.lines[-1].kind is not LineKind.BLANK:
                self.lines.append(Line(newline, LineKind.BLANK, self.lines[-1].group))
        header = format_group(group) + newline
        self.lines.append(Line(header, LineKind.GROUP, group))
        self.lines.append(new)

    def _terminate(self, index: int, newline: bytes) -> None:
        """Make sure a line ends with a newline before something is inserted after it."""
        line = self.lines[index]
        if not line.ending:
            line.raw += newline


def format_group(group: GroupPath, *, immutable: bool = False) -> bytes:
    if group == DEFAULT_GROUP:
        raise ValueError("the default group has no header")
    out = bytearray()
    for position, part in enumerate(group):
        out += b"["
        if position == len(group) - 1 and _looks_like_option(part):
            # "$i" and friends would be read as options; KConfig protects them.
            out += b"\\x24" + escape(part[1:], Kind.GROUP)
        else:
            out += escape(part, Kind.GROUP)
        out += b"]"
    if immutable:
        out += b"[$i]"
    return bytes(out)


def format_entry(entry: Entry, *, verbatim: bool = False) -> bytes:
    out = bytearray(escape(entry.key, Kind.KEY))
    if entry.locale is not None and entry.locale != "C":
        out += b"[" + to_bytes(entry.locale) + b"]"
    if entry.deleted:
        out += b"[$di]" if entry.immutable else b"[$d]"
        return bytes(out)
    if entry.immutable or entry.expand:
        out += b"[$" + (b"i" if entry.immutable else b"") + (b"e" if entry.expand else b"") + b"]"
    value = entry.value or ""
    out += b"=" + (to_bytes(value) if verbatim else escape(value, Kind.VALUE))
    return bytes(out)


def _looks_like_option(part: str) -> bool:
    return 1 <= len(part) <= 10 and part[0] == "$" and all("a" <= c <= "z" for c in part[1:])


def _split_lines(data: bytes) -> list[bytes]:
    """Split after each ``\\n`` only, like QIODevice::readLine; a ``\\r`` stays in the line."""
    lines = [part + b"\n" for part in data.split(b"\n")]
    lines[-1] = lines[-1][:-1]
    return lines if lines[-1] else lines[:-1]


def _parse_line(raw: bytes, current: GroupPath, verbatim: bool = False) -> Line:
    line = raw.strip(_WHITESPACE)
    if not line:
        return Line(raw, LineKind.BLANK, current)
    if line[0:1] == b"#":
        return Line(raw, LineKind.COMMENT, current)
    if line[0:1] == b"[":
        return _parse_group(raw, line, current)
    return _parse_entry(raw, line, current, verbatim)


def _parse_group(raw: bytes, line: bytes, current: GroupPath) -> Line:
    parts: list[str] = []
    immutable = False
    start = 1
    while True:
        end = line.find(b"]", start)
        if end < 0:
            # KConfig warns and keeps the previous group.
            return Line(raw, LineKind.INVALID, current)
        name = line[start:end]
        if end + 1 == len(line) and name == b"$i":
            immutable = True
        else:
            parts.append(unescape(name)[0])
        start = end + 2
        if not (start <= len(line) and line[end + 1 : end + 2] == b"["):
            break
    return Line(raw, LineKind.GROUP, tuple(parts), group_immutable=immutable)


def _parse_entry(raw: bytes, line: bytes, group: GroupPath, verbatim: bool = False) -> Line:
    invalid = Line(raw, LineKind.INVALID, group)

    equals = line.find(b"=")
    if equals < 0:
        key, value = line, None
    else:
        key, value = line[:equals].strip(_WHITESPACE), line[equals + 1 :].strip(_WHITESPACE)
    if not key:
        return invalid

    locale: bytes | None = None
    immutable = expand = False
    while (start := key.rfind(b"[")) >= 0:
        end = key.find(b"]", start)
        if end < 0:
            return invalid
        if end > start + 1 and key[start + 1 : start + 2] == b"$":
            for option in key[start + 2 : end]:
                if option == ord("i"):
                    immutable = True
                elif option == ord("e"):
                    expand = True
                elif option == ord("d"):
                    # KConfig stops here: no value needed, outer brackets stay in the key.
                    name, valid = unescape(key[:start])
                    entry = Entry(
                        name, None, immutable=immutable, deleted=True, valid_escapes=valid
                    )
                    return Line(raw, LineKind.ENTRY, group, entry)
        else:
            if locale is not None:
                return invalid  # a second locale
            locale = key[start + 1 : end]
        key = key[:start]

    if value is None:
        return invalid

    name, key_valid = unescape(key)
    text, value_valid = (to_text(value), True) if verbatim else unescape(value)
    entry = Entry(
        key=name,
        value=text,
        locale=to_text(locale) if locale is not None else None,
        immutable=immutable,
        expand=expand,
        valid_escapes=key_valid and value_valid,
    )
    return Line(raw, LineKind.ENTRY, group, entry)
