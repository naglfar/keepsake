#!/usr/bin/env python3
"""Collect Keepsake's translatable texts, for translators.

Writes them to po/keepsake.pot (not in git, as it can be made anew at any time) and brings
the translations in po/*.po up to date with them. Needs GNU gettext.

Usage: tools/collect_texts.py
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent
CODE = ROOT / "src/keepsake"
TEMPLATE = ROOT / "po/keepsake.pot"
KEYWORDS = ("i18n:1", "i18nc:1c,2", "i18np:1,2", "i18ncp:1c,2,3", "mark:1")
"""The functions of src/keepsake/i18n.py, and which argument is what (c: context)."""


def collect(language: str, files: list[Path]) -> None:
    """Add the texts of these files to the template."""
    subprocess.run(
        [
            "xgettext",
            f"--language={language}",
            "--from-code=UTF-8",
            "--keyword=",  # without gettext's own function names
            *(f"--keyword={keyword}" for keyword in KEYWORDS),
            "--add-comments=i18n:",
            "--package-name=keepsake",
            "--join-existing",
            f"--output={TEMPLATE}",
            *(str(file.relative_to(ROOT)) for file in sorted(files)),
        ],
        cwd=ROOT,
        check=True,
    )


def main() -> None:
    TEMPLATE.parent.mkdir(exist_ok=True)
    TEMPLATE.write_text("")
    # i18n.py itself only defines the functions.
    collect("Python", [f for f in CODE.rglob("*.py") if f.name != "i18n.py"])
    collect("JavaScript", list(CODE.rglob("*.qml")))
    for translation in sorted(TEMPLATE.parent.glob("*.po")):
        subprocess.run(
            ["msgmerge", "--update", "--backup=none", "--quiet", translation, TEMPLATE],
            check=True,
        )
    texts = TEMPLATE.read_text().count("\nmsgid ") - 1  # without the header
    print(f"{texts} texts in {TEMPLATE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
