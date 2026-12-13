"""Command line interface.

Exit codes: 0 success, 1 error, 2 invalid usage (argparse).
"""

import argparse
import json
import sys
from collections.abc import Sequence

from keepsake import __version__, manifest

EXIT_OK = 0
EXIT_ERROR = 1

DEFAULT_PLASMA = 6


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except manifest.ManifestError as error:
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
        default=DEFAULT_PLASMA,
        metavar="N",
        help=f"Plasma major version of the manifest (default: {DEFAULT_PLASMA})",
    )

    commands = parser.add_subparsers(title="commands", metavar="<command>", required=True)

    cmd = commands.add_parser("categories", parents=[common], help="list known categories")
    cmd.set_defaults(handler=_categories)

    cmd = commands.add_parser("save", parents=[common], help="save current settings to an archive")
    cmd.add_argument("archive", help="archive file to write")
    cmd.add_argument("-c", "--category", action="append", help="only this category (repeatable)")
    cmd.set_defaults(handler=_not_implemented)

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


def _categories(args: argparse.Namespace) -> int:
    loaded = manifest.load_builtin(args.plasma)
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


def _not_implemented(args: argparse.Namespace) -> int:
    print("keepsake: this command is not implemented yet", file=sys.stderr)
    return EXIT_ERROR
