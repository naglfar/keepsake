"""Emphasis for the terminal, so that headlines, warnings and errors stand out in a long
output.

Only in a terminal: a pipe, a file and the JSON output get plain text. ``NO_COLOR``
(https://no-color.org) turns it off. The colors are of the 16 basic ones, which follow the
terminal's color scheme. Nothing is told by color alone; the words say it, too."""

import os
import sys
from typing import TextIO

BOLD, DIM, RED, YELLOW = "1", "2", "31", "33"


def _paint(text: str, code: str, stream: TextIO | None = None) -> str:
    stream = stream or sys.stdout  # looked up now: it may have been replaced
    plain = os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb"
    if not text or plain or not stream.isatty():
        return text
    return f"\x1b[{code}m{text}\x1b[0m"


def headline(text: str) -> str:
    """What a part of the output is about, or what was done in the end."""
    return _paint(text, BOLD)


def faint(text: str) -> str:
    """What is only there to be complete, such as files that do not change."""
    return _paint(text, DIM)


def warning(text: str, stream: TextIO | None = None) -> str:
    return _paint(text, YELLOW, stream)


def error(text: str) -> str:
    """For stderr, where errors go."""
    return _paint(text, RED, sys.stderr)
