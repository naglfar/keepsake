"""Escaping of keys, group names and values, ported from KConfig's ``kconfigini.cpp``
(``stringToPrintable`` and ``printableToString``).

Text is handled as ``str``. Bytes that are not valid UTF-8 are carried as lone surrogates
(Python's ``surrogateescape``), so arbitrary byte values survive a round trip.
"""

import codecs
import re
from enum import Enum, auto

_WHITESPACE = b" \t\n\v\f\r"  # what QByteArray::trimmed() strips


class Kind(Enum):
    KEY = auto()
    GROUP = auto()
    VALUE = auto()


def to_text(data: bytes) -> str:
    return data.decode("utf-8", "surrogateescape")


def to_bytes(text: str) -> bytes:
    return text.encode("utf-8", "surrogateescape")


_RAW_BYTE = re.compile("[\udc80-\udcff]")


def printable(text: str) -> str:
    """Text for showing to the user: a byte that is not UTF-8 (old Latin-1 settings, say)
    as ``\\xNN``. Printing the lone surrogate it is carried as fails, and Qt drops it."""
    return _RAW_BYTE.sub(lambda m: f"\\x{ord(m.group()) - 0xDC00:02x}", text)


def _printable_error(error: UnicodeError) -> tuple[str, int]:
    """An encoding error handler: carried bytes as ``\\xNN``, other characters that the
    output cannot encode as ``backslashreplace`` would."""
    if not isinstance(error, UnicodeEncodeError):
        raise error
    part = error.object[error.start : error.end]
    shown = "".join(
        printable(c) if _RAW_BYTE.match(c) else c.encode("ascii", "backslashreplace").decode()
        for c in part
    )
    return shown, error.end


PRINTABLE_ERRORS = "keepsake-printable"
"""For ``errors=`` of a text stream: see ``_printable_error``."""
codecs.register_error(PRINTABLE_ERRORS, _printable_error)


def unescape(raw: bytes) -> tuple[str, bool]:
    """Decode an escaped key, group name or value.

    Returns the text and whether all escape sequences were valid. Unlike KConfig, which
    leaves a half-rewritten buffer behind on an invalid escape, the backslash and the
    character are kept as they are.
    """
    if b"\\" not in raw:
        return to_text(raw), True

    data = raw.strip(_WHITESPACE)
    out = bytearray()
    valid = True
    i = 0
    n = len(data)
    while i < n:
        char = data[i]
        if char != 0x5C:  # backslash
            out.append(char)
            i += 1
            continue
        i += 1
        if i >= n:  # line ends after a backslash
            out.append(0x5C)
            break
        code = data[i]
        if code == ord("s"):
            out.append(0x20)
        elif code == ord("t"):
            out.append(0x09)
        elif code == ord("n"):
            out.append(0x0A)
        elif code == ord("r"):
            out.append(0x0D)
        elif code == 0x5C:
            out.append(0x5C)
        elif code in b";,":
            # Not real escapes, but allowed in .desktop files; kept including the backslash.
            out += bytes((0x5C, code))
        elif code == ord("x"):
            if i + 2 < n:
                out.append(_from_hex(data[i + 1 : i + 3]))
                i += 2
            else:  # truncated sequence: KConfig keeps an "x" and drops the rest
                out.append(ord("x"))
                break
        else:
            out += bytes((0x5C, code))
            valid = False
        i += 1
    return to_text(bytes(out)), valid


def escape(text: str, kind: Kind) -> bytes:
    """Encode text the way KConfig writes it.

    Deviation: bytes that are not valid UTF-8 are always written as ``\\xNN``. KConfig
    does so for values only, and its UTF-8 check differs from Python's for a few
    already-invalid sequences. Reading back yields the same bytes either way.
    """
    if not text:
        return b""

    out = bytearray()
    start = 0
    if text[0] == " " and kind is not Kind.GROUP:
        out += b"\\s"
        start = 1

    for char in text[start:]:
        point = ord(char)
        if 0xDC80 <= point <= 0xDCFF:  # undecodable byte, see surrogateescape
            out += _hex_escape(point - 0xDC00)
        elif char == "\n":
            out += b"\\n"
        elif char == "\t":
            out += b"\\t"
        elif char == "\r":
            out += b"\\r"
        elif char == "\\":
            out += b"\\\\"
        elif (
            point < 32
            or (point == 0x7F and kind is Kind.VALUE)
            or (char == "=" and kind is Kind.KEY)
            or (char in "[]" and kind is not Kind.VALUE)
        ):
            out += _hex_escape(point)
        else:
            out += to_bytes(char)

    if out.endswith(b" ") and kind is not Kind.GROUP:
        out[-1:] = b"\\s"
    return bytes(out)


def _hex_escape(byte: int) -> bytes:
    return b"\\x%02x" % byte


def _from_hex(pair: bytes) -> int:
    try:
        return int(pair, 16) if len(pair) == 2 and pair.isalnum() else ord("x")
    except ValueError:  # KConfig yields an "x" for an invalid hex digit
        return ord("x")
