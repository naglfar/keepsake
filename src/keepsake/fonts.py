"""Fonts: those that settings name, those that are the user's own, and how they are drawn.

A setting only has the name of a font. Without that font here another one is used, so the plan
names it (``plan._name_missing_fonts``). The user's own fonts are folders of the manifest; which
fonts are in them is noted in the backup, as Keepsake cannot read font files itself.

How fonts are drawn is in ``~/.config/fontconfig``: System Settings writes ``fonts.conf``, and
users add rules by hand. The order of the red, green and blue parts of a pixel is that of the
screen, so from a backup of another system the rules for it are left out, and those here stay."""

import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path, PurePosixPath

from keepsake import host
from keepsake.kconfig import KConfigFile
from keepsake.paths import inside

FOLDERS = ("fonts", "~/.fonts")
"""Where the user's own fonts are, as the manifest has them."""
RULES = "~/.config/fontconfig"
PROFILES = re.compile(r"konsole/[^/]+\.profile")
"""Konsole's profiles, which are no settings files of the manifest."""
WITH_PLASMA = ("noto sans", "hack")
"""The fonts that Plasma itself asks for."""
MAX_SIZE = 1024 * 1024
"""Of a file with rules, or a profile."""

_GENERIC = {
    "sans", "sans serif", "sans-serif", "serif", "monospace", "mono", "system-ui", "cursive",
    "fantasy", "emoji", "math",
}  # fmt: skip
"""Names that stand for whatever font the system has for them."""
_QT_FONT = re.compile(r'"?([^,"]+),-?\d+(?:\.\d+)?,-?\d+,\d+,\d+,.*')
"""How Qt writes a font: ``Noto Sans,10,-1,5,400,0,…``, with its name and size first."""

Families = Mapping[str, list[str]]
"""Name of a font in lower case → its files."""


def installed() -> Families | None:
    """The fonts of this system; None if fontconfig cannot be asked."""
    if shutil.which("fc-list") is None:
        return None
    try:
        result = subprocess.run(
            ["fc-list", "--format", "%{file}\t%{family}\n"],
            capture_output=True,
            timeout=30,
            check=True,
            env=host.environment(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return parse(result.stdout.decode("utf-8", "surrogateescape"))


def parse(listed: str) -> Families:
    found: dict[str, list[str]] = {}
    for line in listed.splitlines():
        file, _, names = line.partition("\t")
        for name in names.split(","):
            if name := name.replace("\\", "").strip():
                found.setdefault(name.lower(), []).append(file)
    return found


def of_folders(families: Families, folders: Iterable[Path]) -> list[str]:
    """The fonts that have a file in one of the folders."""
    roots = list(folders)
    return sorted(
        name for name, files in families.items() if any(inside(f, r) for f in files for r in roots)
    )


def named(key: str, value: str | None) -> str | None:
    """The font a setting names; None if it names none, or none in particular."""
    lower = key.lower()
    if not value or not ("font" in lower or lower == "fixed"):
        return None
    if lower == "fontfamily":
        name = value
    elif found := _QT_FONT.fullmatch(value):
        name = found[1]
    else:
        return None
    name = re.sub(r"\s*\[[^]]*\]$", "", name).strip()  # Qt puts the maker behind it
    return name if name and name.lower() not in _GENERIC else None


def in_document(document: KConfigFile) -> Iterator[str]:
    for group in document.groups():
        for (key, _locale), entry in document.entries(group).items():
            if name := named(key, entry.value):
                yield name


# -- rules ----------------------------------------------------------------------------------

_BLOCKS = re.compile(r"<!--.*?-->|[ \t]*<match\b.*?</match>[ \t]*\n?", re.DOTALL)


def is_rules(path: str) -> bool:
    """Whether a file of the backup is one that fontconfig reads."""
    parent, name = PurePosixPath(path).parent.as_posix(), PurePosixPath(path).name
    return (parent == RULES and name == "fonts.conf") or (
        parent == f"{RULES}/conf.d" and name.endswith(".conf")
    )


def with_pixels_of(saved: str, here: str) -> str:
    """The saved rules, but for the order of a pixel's parts, which is as in ``here``."""
    if _for_pixels(saved) == _for_pixels(here):
        return saved
    text = _BLOCKS.sub(lambda found: "" if _is_for_pixels(found[0]) else found[0], saved)
    own = "".join(
        block if block.endswith("\n") else block + "\n"
        for block in _BLOCKS.findall(here)
        if _is_for_pixels(block)
    )
    head, end, rest = text.rpartition("</fontconfig>")
    if not own or not end:
        return text
    return (head if head.endswith("\n") else head + "\n") + own + end + rest


def _for_pixels(text: str) -> list[str]:
    return [" ".join(b.split()) for b in _BLOCKS.findall(text) if _is_for_pixels(b)]


def has_rules(text: str) -> bool:
    """Whether there is anything in it but a description."""
    try:
        return any(e.tag not in ("description", "its:rules") for e in ET.fromstring(text))
    except (ET.ParseError, ValueError):
        return True


def _is_for_pixels(block: str) -> bool:
    if block.startswith("<!--"):
        return False
    try:
        edits = ET.fromstring(block.strip()).findall("edit")
    except ET.ParseError:
        return False
    return bool(edits) and all(edit.get("name") == "rgba" for edit in edits)
