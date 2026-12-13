"""Command line interface.

Exit codes: 0 success, 1 error, 2 invalid usage (argparse).
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from keepsake import __version__, archive, defaults, manifest, paths, plasma
from keepsake.selection import Selection, UnknownCategoryError, select

EXIT_OK = 0
EXIT_ERROR = 1

DEFAULT_PLASMA = 6


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except (manifest.ManifestError, UnknownCategoryError, OSError) as error:
        print(f"keepsake: {error}", file=sys.stderr)
        return EXIT_ERROR


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keepsake",
        description="Back up and restore your KDE Plasma settings.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument(
        "--plasma",
        type=int,
        metavar="N",
        help="Plasma major version of the manifest (default: the installed one, "
        f"or {DEFAULT_PLASMA})",
    )

    commands = parser.add_subparsers(title="commands", metavar="<command>", required=True)

    cmd = commands.add_parser("categories", parents=[common], help="list known categories")
    cmd.set_defaults(handler=_categories)

    cmd = commands.add_parser("save", parents=[common], help="save current settings to an archive")
    cmd.add_argument(
        "archive",
        help=f"archive file to write ({archive.SUFFIX} is appended unless it ends in .tar.gz)",
    )
    cmd.add_argument("-c", "--category", action="append", help="only this category (repeatable)")
    cmd.add_argument("-n", "--dry-run", action="store_true", help="only show what would be saved")
    cmd.add_argument("-f", "--force", action="store_true", help="overwrite an existing archive")
    cmd.set_defaults(handler=_save)

    cmd = commands.add_parser("diff", parents=[common], help="show what a restore would change")
    cmd.add_argument("archive", help="archive file to compare against")
    cmd.add_argument("-c", "--category", action="append", help="only this category (repeatable)")
    cmd.set_defaults(handler=_not_implemented)

    cmd = commands.add_parser("restore", parents=[common], help="restore settings from an archive")
    cmd.add_argument("archive", help="archive file to restore from")
    cmd.add_argument("-c", "--category", action="append", help="only this category (repeatable)")
    cmd.add_argument("-n", "--dry-run", action="store_true", help="only print the restore plan")
    cmd.set_defaults(handler=_not_implemented)

    return parser


def _manifest_version(args: argparse.Namespace, detected: str | None) -> int:
    return args.plasma or plasma.major(detected) or DEFAULT_PLASMA


def _categories(args: argparse.Namespace) -> int:
    loaded = manifest.load_builtin(_manifest_version(args, plasma.version()))
    if args.json:
        payload = [
            {
                "id": c.id,
                "title": c.title,
                "description": c.description,
                "config": [e.file for e in c.config],
                "data": list(c.data),
            }
            for c in loaded.categories
        ]
        print(json.dumps(payload, indent=2))
    else:
        width = max(len(c.id) for c in loaded.categories)
        for c in loaded.categories:
            print(f"{c.id:<{width}}  {c.description or c.title}")
    return EXIT_OK


def _save(args: argparse.Namespace) -> int:
    detected = plasma.version()
    manifest_version = _manifest_version(args, detected)
    loaded = manifest.load_builtin(manifest_version)
    selection = select(loaded, paths.config_home(), paths.data_home(), args.category)

    target = Path(args.archive)
    if not target.name.endswith(".tar.gz"):
        target = target.with_name(target.name + archive.SUFFIX)

    if not selection.config and not selection.data:
        print("keepsake: nothing to save", file=sys.stderr)
        return EXIT_ERROR

    old_defaults = defaults.relevant(defaults.load(paths.data_dirs()), selection)
    default_count = sum(len(keys) for groups in old_defaults.values() for keys in groups.values())

    if not args.dry_run:
        meta = archive.metadata(selection, manifest_plasma=manifest_version, plasma=detected)
        archive.write(target, selection, meta, old_defaults, force=args.force)

    report = _save_report(selection)
    if args.json:
        payload = {
            "archive": None if args.dry_run else str(target),
            "dry_run": args.dry_run,
            "plasma": detected,
            "manifest": manifest_version,
            "defaults": default_count,
            "categories": report,
        }
        print(json.dumps(payload, indent=2))
    else:
        _print_save_report(report)
        print(f"Known defaults recorded for {_plural(default_count, 'saved key')}.")
        if args.dry_run:
            print("Dry run: nothing was written.")
        else:
            print(f"Saved to {target} ({_size(target.stat().st_size)}).")
    return EXIT_OK


def _save_report(selection: Selection) -> dict[str, Any]:
    report: dict[str, dict[str, Any]] = {}

    def category(name: str) -> dict[str, Any]:
        return report.setdefault(name, {"config": {}, "data": {}, "skipped": {}})

    for item in selection.config:
        category(item.category)["config"][item.file] = ["][".join(g) for g in item.groups]
    for item in selection.data:
        category(item.category)["data"][item.path] = {"files": item.files, "size": item.size}
    for item in selection.skipped:
        category(item.category)["skipped"][item.path] = item.reason
    return report


def _print_save_report(report: dict[str, Any]) -> None:
    for name, content in report.items():
        print(name)
        rows: list[tuple[str, str, str]] = []
        for file, groups in content["config"].items():
            rows.append(("config", file, _plural(len(groups), "group")))
        for path, info in content["data"].items():
            details = f"{_plural(info['files'], 'file')}, {_size(info['size'])}"
            rows.append(("data", path, details))
        for path, reason in content["skipped"].items():
            rows.append(("skipped", path, reason))
        width = max(len(row[1]) for row in rows)
        for kind, path, details in rows:
            print(f"  {kind:<8}{path:<{width}}  {details}")


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


def _not_implemented(args: argparse.Namespace) -> int:
    print("keepsake: this command is not implemented yet", file=sys.stderr)
    return EXIT_ERROR
