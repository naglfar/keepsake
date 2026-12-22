#!/usr/bin/env python3
"""Generate the table of Qt's key names, as shortcuts are written ("Volume Down").

The CLI runs without Qt but has to tell KDE's shortcut service the keys as Qt's numbers.
Needs PySide6; run it again for a Qt version with new keys.

Usage: tools/qt_keys.py [output.json]
"""

import json
import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

DEFAULT_OUTPUT = Path(__file__).parent.parent / "src/keepsake/known/qt_keys.json"
PORTABLE = QKeySequence.SequenceFormat.PortableText


def names() -> dict[str, int]:
    """Every name Qt reads as a key, lower case → its number. Besides the name Qt writes,
    others for the same key are tried: older versions and files edited by hand use them."""
    found: dict[str, int] = {}
    for key in Qt.Key:
        written = QKeySequence(key.value).toString(PORTABLE)
        spelled = key.name.removeprefix("Key_")
        spaced = re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", spelled)
        for name in (written, spelled, spaced):
            read = QKeySequence.fromString(name, PORTABLE)
            # One character stands for itself, and "Ctrl+" is no key of its own.
            if len(name) > 1 and read.count() == 1 and read[0].toCombined() == key.value:
                found[name.lower()] = key.value
    return dict(sorted(found.items()))


def main() -> None:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    table = names()
    output.write_text(json.dumps(table, indent=0) + "\n")
    print(f"{len(table)} names → {output}")


if __name__ == "__main__":
    main()
