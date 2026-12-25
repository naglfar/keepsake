#!/usr/bin/env python3
"""Check src/keepsake/known/setting_names.toml against a version of Plasma.

Lists the texts that KDE's catalogs do not have (they would stay English), and the config
keys the sources do not mention (misspelt, or gone). Some of both are always listed: the
table also has texts and keys that only older versions of Plasma have.

Usage: tools/check_setting_names.py <folder of the checkouts> <version>
such as: tools/check_setting_names.py ~/kde/src v6.8.0
"""

import ast
import re
import subprocess
import sys
import tomllib
from pathlib import Path

TABLE = Path(__file__).parent.parent / "src/keepsake/known/setting_names.toml"
CHECKOUTS = (
    "kwin", "plasma-workspace", "plasma-desktop", "plasma-pa", "breeze", "powerdevil",
    "kscreenlocker",
)  # fmt: skip
STRING = r'((?:"(?:[^"\\]|\\.)*"\s*)+)'
MESSAGE = re.compile(rf"^(?:msgctxt {STRING})?msgid {STRING}", re.MULTILINE)


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True
    ).stdout


def joined(strings: str) -> str:
    return "".join(ast.literal_eval(line) for line in strings.splitlines() if line.strip())


def catalog(source: Path, version: str, name: str) -> set[tuple[str | None, str]]:
    """Its texts with their contexts. German has a translation of all of Plasma."""
    for checkout in CHECKOUTS:
        text = git(source / checkout, "show", f"{version}:po/de/{name}.po")
        if text:
            return {(joined(c) if c else None, joined(t)) for c, t in MESSAGE.findall(text)}
    return set()


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    source, version = Path(sys.argv[1]), sys.argv[2]
    missing = 0
    for page in tomllib.loads(TABLE.read_text())["page"]:
        place = f"{page['file']} [{page['groups'][0]}]"
        name = page.get("catalog")
        known = catalog(source, version, name) if name else set()
        settings = page.get("settings", {})
        texts = [(t, None) if isinstance(t, str) else (t["text"], t["context"])
                 for t in settings.values()]  # fmt: skip
        if name and "section" in page:
            texts.append((page["section"], None))
        for text, context in texts:
            if (context, text) not in known:
                near = [c for c, t in known if t.strip(":") == text.strip(":")]
                print(f"{place}: {name} has no {text!r}" + (f", but with {near}" if near else ""))
                missing += 1
        for key in [*settings, *page.get("own", {}), *page.get("page_itself", [])]:
            if not any(
                git(source / c, "grep", "-iwlF", key, version, "--", "*.cpp", "*.h", "*.kcfg")
                for c in CHECKOUTS
            ):
                print(f"{place}: no source mentions {key}")
                missing += 1
    print(f"{missing} to look at")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
