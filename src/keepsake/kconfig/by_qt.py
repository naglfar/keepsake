"""Settings files that are not KConfig's but Qt's (``QSettings``). They look the same, but a value
is escaped in another way: read and written by KConfig's rules, a quotation mark or an umlaut in it
is damaged, and all lines after it with it. So their values are kept as they are in the file, and
only read for showing and comparing them."""

import re
from pathlib import Path

FILES = ("KDE/Sonnet.conf", "klanguageoverridesrc")
"""Below ``$XDG_CONFIG_HOME``."""
SIMPLE = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
ESCAPE = re.compile(r"\\(?:x([0-9a-fA-F]+)|([0-7]+)|(.))|([\",])", re.DOTALL)


def is_one(path: str | Path) -> bool:
    """``path``: with or without the folders above."""
    return any(f"/{path}".endswith(f"/{file}") for file in FILES)


def items(value: str) -> list[str]:
    """What a value stands for: the items of a list, or the one there is."""
    found, text, quoted, end = [], "", False, 0
    for match in ESCAPE.finditer(value):
        part = value[end : match.start()]
        text += part if quoted or text else part.lstrip()
        end = match.end()
        code, octal, other, mark = match.groups()
        if code or octal:
            # All digits that follow belong to it. Qt 5 writes each character beyond ASCII so.
            text += chr((int(code, 16) if code else int(octal, 8)) & 0xFFFF)
        elif other:
            text += SIMPLE.get(other, other)
        elif mark == '"':
            quoted = not quoted
        elif quoted:
            text += mark
        else:
            found.append(text)
            text = ""
    text += value[end:] if quoted or text else value[end:].lstrip()
    found = [t[1:] if t.startswith("@@") else t for t in (*found, text)]
    # Characters such as emojis are in two parts.
    return [t.encode("utf-16", "surrogatepass").decode("utf-16", "replace") for t in found]
