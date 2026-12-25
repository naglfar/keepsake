#!/usr/bin/env python3
"""Collect Keepsake's translatable texts, for translators.

Writes them to src/keepsake/po/keepsake.pot (not in git, as it can be made anew at any time)
and brings the translations beside it up to date with them. A new translation starts as a
copy of it, such as de.po. Needs GNU gettext.

Usage: tools/collect_texts.py
"""

import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from keepsake import manifest  # noqa: E402
from keepsake.i18n import Message  # noqa: E402
from keepsake.known import changed_defaults, setting_names  # noqa: E402

CODE = ROOT / "src/keepsake"
TEMPLATE = CODE / "po/keepsake.pot"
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
            "--no-wrap",
            "--add-location=file",  # line numbers would change with every edit
            "--join-existing",
            f"--output={TEMPLATE}",
            *(str(file.relative_to(ROOT)) for file in sorted(files)),
        ],
        cwd=ROOT,
        check=True,
    )


def add(place: str, messages: Iterable[Message]) -> None:
    """Add the texts of a table, which xgettext cannot read. Above each are the settings it is
    for: a short one such as "Active" cannot be translated without."""
    entries = ['msgid ""\nmsgstr "Content-Type: text/plain; charset=UTF-8\\n"\n']
    settings: dict[tuple[str | None, str], list[str]] = {}
    for message in messages:
        found = settings.setdefault((message.context, message.text), [])
        if message.setting and message.setting not in found:
            found.append(message.setting)
    for (context, text), used in settings.items():
        # A PO file writes strings as JSON does.
        lines = [*(f"#. {setting}" for setting in used), f"#: {place}"]
        if context:
            lines.append(f"msgctxt {json.dumps(context, ensure_ascii=False)}")
        lines += [f"msgid {json.dumps(text, ensure_ascii=False)}", 'msgstr ""\n']
        entries.append("\n".join(lines))
    subprocess.run(
        ["msgcat", "--use-first", "--no-wrap", f"--output-file={TEMPLATE}", TEMPLATE, "-"],
        input="\n".join(entries).encode(),
        check=True,
    )


def main() -> None:
    TEMPLATE.parent.mkdir(exist_ok=True)
    TEMPLATE.write_text("")
    # i18n.py itself only defines the functions.
    collect("Python", [f for f in CODE.rglob("*.py") if f.name != "i18n.py"])
    collect("JavaScript", list(CODE.rglob("*.qml")))
    add("src/keepsake/manifests", manifest.texts())
    add("src/keepsake/known/changed_defaults.toml", changed_defaults.texts())
    add("src/keepsake/known/setting_names.toml", setting_names.texts())
    for translation in sorted(TEMPLATE.parent.glob("*.po")):
        subprocess.run(
            [
                "msgmerge",
                "--update",
                "--no-wrap",
                "--backup=none",
                "--quiet",
                translation,
                TEMPLATE,
            ],
            check=True,
        )
    texts = TEMPLATE.read_text().count("\nmsgid ") - 1  # without the header
    print(f"{texts} texts in {TEMPLATE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
