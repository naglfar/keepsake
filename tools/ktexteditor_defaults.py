#!/usr/bin/env python3
"""Generate the defaults of KTextEditor's settings from its sources, per version.

KTextEditor writes every one of its settings to the config file (KateConfig::
writeConfigEntries), and defines their defaults in C++ rather than in a .kcfg file, so
Keepsake cannot tell a user's change from a default without this table. Defaults are
read from the addConfigEntry(ConfigEntry(<enum>, "<key>", <command>, <default>…)) calls in
src/utils/kateconfig.cpp, for every KF6 release tag and the checkout itself; only the
versions in which a default changes are kept.

Usage: tools/ktexteditor_defaults.py <ktexteditor checkout> [output.json]
"""

import json
import re
import subprocess
import sys
from pathlib import Path

SOURCE = "src/utils/kateconfig.cpp"
# Constructor of each config class → the group it reads and writes.
GROUPS = {
    "KateGlobalConfig::KateGlobalConfig()": "KTextEditor Editor",
    "KateDocumentConfig::KateDocumentConfig()": "KTextEditor Document",
    "KateViewConfig::KateViewConfig()": "KTextEditor View",
    "KateRendererConfig::KateRendererConfig()": "KTextEditor Renderer",
}
DEFAULT_OUTPUT = Path(__file__).parent.parent / "src/keepsake/known/ktexteditor.json"


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True, check=True
    ).stdout


def versions(checkout: Path) -> list[tuple[str, str]]:
    """(version, git revision) for every KF6 release tag, then the checkout itself."""
    tags = [t for t in git(checkout, "tag").split() if re.fullmatch(r"v6\.\d+\.0", t)]
    tags.sort(key=lambda t: tuple(int(p) for p in t[1:].split(".")))
    found = [(t[1:], t) for t in tags]
    cmake = (checkout / "CMakeLists.txt").read_text()
    head = re.search(r'set\(KF_VERSION "([\d.]+)"\)', cmake)
    if head and (not found or head.group(1) != found[-1][0]):
        found.append((head.group(1), "HEAD"))
    return found


def arguments(text: str, start: int) -> list[str]:
    """The top-level arguments of the call whose "(" is at ``start``."""
    depth, current, result, i = 0, [], [], start
    quote = None
    while i < len(text):
        char = text[i]
        if quote:
            current.append(char)
            if char == "\\":
                current.append(text[i + 1])
                i += 1
            elif char == quote:
                quote = None
        elif char in "\"'":
            quote = char
            current.append(char)
        elif char in "([{":
            depth += 1
            if depth > 1:
                current.append(char)
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                result.append("".join(current).strip())
                return result
            current.append(char)
        elif char == "," and depth == 1:
            result.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        i += 1
    return result


def value(expression: str) -> tuple[str, str] | None:
    """A C++ default as KConfig writes it, with its KConfigXT-like type; None if it is
    not a plain literal (an enum, a function call)."""
    expression = expression.strip()
    if expression in ("true", "false"):
        return expression, "Bool"
    if re.fullmatch(r"-?\d+", expression):
        return expression, "Int"
    if re.fullmatch(r"-?\d+\.\d*f?", expression):
        return expression.rstrip("f"), "Double"
    if expression == "QString()":
        return "", "String"
    literal = re.fullmatch(r'QStringLiteral\("((?:[^"\\]|\\.)*)"\)', expression)
    if literal:
        return literal.group(1).encode().decode("unicode_escape"), "String"
    return None


def defaults(source: str) -> dict[str, dict[str, tuple[str, str]]]:
    positions = sorted((source.find(c), g) for c, g in GROUPS.items() if c in source)
    result: dict[str, dict[str, tuple[str, str]]] = {}
    for index, (begin, group) in enumerate(positions):
        end = positions[index + 1][0] if index + 1 < len(positions) else len(source)
        part = source[begin:end]
        for match in re.finditer(r"addConfigEntry\(ConfigEntry\(", part):
            args = arguments(part, match.end() - 1)
            if len(args) < 4 or not args[1].startswith('"'):
                continue
            parsed = value(args[3])
            if parsed is not None:
                result.setdefault(group, {})[args[1].strip('"')] = parsed
    return result


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    checkout = Path(sys.argv[1])
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUTPUT
    table: dict[str, dict[str, list[list[str]]]] = {}
    found = versions(checkout)
    for version, revision in found:
        source = (
            (checkout / SOURCE).read_text()
            if revision == "HEAD"
            else git(checkout, "show", f"{revision}:{SOURCE}")
        )
        for group, keys in defaults(source).items():
            for key, (default, kind) in keys.items():
                history = table.setdefault(group, {}).setdefault(key, [])
                if not history or history[-1][1:] != [default, kind]:
                    history.append([version, default, kind])
    data = {
        "component": "KTextEditor",
        "library": "KF6TextEditor",
        "source": f"{SOURCE}, KF {found[0][0]} to {found[-1][0]}",
        "groups": table,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    keys = sum(len(k) for k in table.values())
    print(f"{output}: {keys} keys in {len(table)} groups, versions {found[0][0]} to {found[-1][0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
