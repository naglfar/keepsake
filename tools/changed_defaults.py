#!/usr/bin/env python3
"""List the defaults that changed between two versions of Plasma and are not explained yet.

A restore asks about them, so each should have an entry in
``src/keepsake/known/changed_defaults.toml``. The defaults are read from the .kcfg files in
the git history of KWin, Plasma and Dolphin; those only a distribution changes are not found.

Usage: tools/changed_defaults.py <folder of the checkouts> <old> <new> <Dolphin old> <new>
such as: tools/changed_defaults.py ~/kde/src v5.27.0 v6.8.0 v23.08.0 v26.12.0
"""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from keepsake import defaults, manifest, origin  # noqa: E402
from keepsake.known import changed_defaults  # noqa: E402
from keepsake.selection import wants_group, wants_key  # noqa: E402

PLASMA = ("kwin", "plasma-workspace", "plasma-desktop", "breeze")


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True, check=True
    ).stdout


def index(source: Path, versions: dict[str, str]) -> defaults.Index:
    """The defaults of these versions, as an installed system would have them."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder, "config.kcfg")
        target.mkdir()
        for name, version in versions.items():
            for path in git(source / name, "ls-tree", "-r", "--name-only", version).splitlines():
                if ".kcfg" in Path(path).name and not path.endswith(".kcfgc"):
                    text = git(source / name, "show", f"{version}:{path}")
                    stem = Path(path).name.split(".kcfg")[0]
                    (target / f"{name}-{stem}.kcfg").write_text(text)
        return defaults.load([Path(folder)])


def main() -> int:
    if len(sys.argv) != 6:
        print(__doc__, file=sys.stderr)
        return 2
    source = Path(sys.argv[1])
    old_plasma, new_plasma, old_dolphin, new_dolphin = sys.argv[2:]
    old = index(source, {**dict.fromkeys(PLASMA, old_plasma), "dolphin": old_dolphin})
    new = index(source, {**dict.fromkeys(PLASMA, new_plasma), "dolphin": new_dolphin})
    saved = manifest.load_builtin(6)
    entries = [entry for category in saved.categories for entry in category.config]
    changed = missing = 0
    for file, groups in sorted(old.items()):
        for group, keys in sorted(groups.items()):
            for key, before in sorted(keys.items()):
                now = new.get(file, {}).get(group, {}).get(key)
                if before is None or now is None or origin.same(before.value, now.value, now.type):
                    continue
                if not any(
                    entry.file == file
                    and wants_group(entry, (group,), saved.never_groups)
                    and wants_key(entry, key)
                    for entry in entries
                ):
                    continue
                changed += 1
                values = (before.value, now.value)
                if changed_defaults.is_settled(file, group, key, *values):
                    continue
                setting = changed_defaults.find(file, group, key)
                if setting is not None and all(value in setting.values for value in values):
                    continue
                missing += 1
                print(f"{file} [{group}] {key}: {before.value} -> {now.value}  ({now.label})")
    print(f"{changed} changed defaults, {missing} without an explanation")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
