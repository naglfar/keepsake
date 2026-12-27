#!/usr/bin/env python3
"""Generate the defaults and names of the settings of KWin's built-in effects.

Effects that are scripts install the definition of their settings and the dialog for them,
which Keepsake reads there. Those built into KWin install neither. This takes both from
KWin's sources: the defaults (``*.kcfg``) of every release tag from Plasma 5.27 on and of the
checkout itself, of which only the versions that change one are kept, and the names from the
dialogs (``*.ui``) of the checkout.

Usage: tools/kwin_effects.py <kwin checkout> [output.json]
"""

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from keepsake import defaults, settings_forms  # noqa: E402

FOLDERS = ("src/plugins", "src/effects")
"""Plasma 5 has them in the second one."""
FILE = "kwinrc"
DEFAULT_OUTPUT = ROOT / "src/keepsake/known/kwin_effects.json"


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True, check=True
    ).stdout


def versions(checkout: Path) -> list[tuple[str, str]]:
    """(version, git revision) for every release from 5.27 on, then the checkout itself."""
    tags = [t for t in git(checkout, "tag").split() if re.fullmatch(r"v(5\.27|6\.\d+)\.0", t)]
    tags.sort(key=lambda t: tuple(int(p) for p in t[1:].split(".")))
    head = re.search(
        r'set\(PROJECT_VERSION "([\d.]+)"\)', git(checkout, "show", "HEAD:CMakeLists.txt")
    )
    found = [(t[1:], t) for t in tags]
    return [*found, (head.group(1), "HEAD")] if head else found


def sources(checkout: Path, revision: str, ending: str) -> dict[str, str]:
    names = git(checkout, "ls-tree", "-r", "--name-only", revision, *FOLDERS).splitlines()
    return {n: git(checkout, "show", f"{revision}:{n}") for n in names if n.endswith(ending)}


def effects(definitions: dict[str, str]) -> dict[str, dict[str, defaults.Default]]:
    """Group → key → default, from the text of the .kcfg files."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder, "config.kcfg")
        target.mkdir()
        for name, text in definitions.items():
            # The effects name no file: KWin gives them its own.
            (target / Path(name).name).write_text(
                re.sub(r'<kcfgfile arg="true"\s*/>', f'<kcfgfile name="{FILE}"/>', text)
            )
        index = defaults.load([Path(folder)])
    return {
        group: {key: default for key, default in sorted(keys.items()) if default and plain(default)}
        for group, keys in sorted(index.get(FILE, {}).items())
        if group.startswith("Effect-")
    }


def plain(default: defaults.Default) -> bool:
    """Not a C++ name, as ``ElectricTopLeft`` in a list of numbers."""
    return default.type != "IntList" or not re.search(r"[A-Za-z]", default.value)


def names(dialogs: dict[str, str], groups: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """Group → key → what the dialog calls it. The folder is named like the effect."""
    found = {}
    for path, text in sorted(dialogs.items()):
        group = f"Effect-{Path(path).parent.name}"
        controls = settings_forms.read(text)
        known = {k: asdict(c) for k, c in controls.items() if k in groups.get(group, {})}
        if known:
            found[group] = known
    return found


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    checkout = Path(sys.argv[1])
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUTPUT
    table: dict[str, dict[str, list[list[str]]]] = {}
    found = versions(checkout)
    for version, revision in found:
        for group, keys in effects(sources(checkout, revision, ".kcfg")).items():
            for key, default in keys.items():
                history = table.setdefault(group, {}).setdefault(key, [])
                if not history or history[-1][1:] != [default.value, default.type]:
                    history.append([version, default.value, default.type])
    data = {
        "component": "KWin",
        "library": "kwin",
        "source": f"{FOLDERS[0]}, Plasma {found[0][0]} to {found[-1][0]}",
        "only_changes": True,
        "groups": dict(sorted(table.items())),
        "names": names(sources(checkout, "HEAD", ".ui"), table),
    }
    output.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    keys, named = (sum(len(k) for k in data[part].values()) for part in ("groups", "names"))
    print(f"{output}: {keys} keys in {len(table)} effects, {named} with a name")
    return 0


if __name__ == "__main__":
    sys.exit(main())
