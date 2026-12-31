"""Command line interface.

Exit codes: 0 success, 1 error, 2 invalid usage (argparse), 130 interrupted (Ctrl+C).
"""

import argparse
import io
import json
import re
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from keepsake import (
    __version__,
    added_files,
    apply,
    archive,
    designs,
    host,
    layout,
    layout_edit,
    manifest,
    operations,
    paths,
    plasma,
    running,
    store,
    style,
    suggestions,
    undo,
)
from keepsake import compare as comparing
from keepsake import i18n as language
from keepsake import plan as planning
from keepsake.i18n import i18n, i18nc, i18ncp, i18np
from keepsake.kconfig.escape import PRINTABLE_ERRORS
from keepsake.selection import UnknownCategoryError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130  # as shells report Ctrl+C


def main(argv: Sequence[str] | None = None) -> int:
    language.start()  # before the parser, as it has the help texts
    args = _parser().parse_args(argv)
    if getattr(args, "json", False):
        language.use([])  # for programs, so the same in every language
    # Settings may hold bytes that are not UTF-8; they are printed as \xNN, not a crash.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors=PRINTABLE_ERRORS)
    try:
        return args.handler(args)
    except running.RestoreError as error:
        if args.json:
            _print_result_json(args, error.result)
        _print_stopped(error, args.command)
        return EXIT_INTERRUPTED if error.interrupted else EXIT_ERROR
    except (
        manifest.ManifestError,
        archive.ArchiveError,
        layout_edit.LayoutEditError,
        added_files.AddedFilesError,
        UnknownCategoryError,
        OSError,
    ) as error:
        return _fail(args, running.describe(error))
    except _NoAnswerError:
        return _fail(args, i18n("no answer, so nothing was changed"))
    except KeyboardInterrupt:
        _fail(args, i18n("interrupted"))
        return EXIT_INTERRUPTED


class _Formatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None) -> None:
        prefix = i18nc("before how a command is called", "usage: ") if prefix is None else prefix
        super().add_usage(usage, actions, groups, prefix)


class _Parser(argparse.ArgumentParser):
    """argparse has no translations. The texts of its help are given to it here; its errors
    about wrong arguments stay English."""

    def __init__(self, *, add_help: bool = True, **options: Any) -> None:
        super().__init__(add_help=False, formatter_class=_Formatter, **options)
        self._positionals.title = i18n("arguments")
        self._optionals.title = i18n("options")
        if add_help:
            self.add_argument(
                "-h", "--help", action="help", help=i18n("show this help message and exit")
            )


def _error(text: str) -> None:
    print(style.error(f"keepsake: {text}"), file=sys.stderr)


def _fail(args: argparse.Namespace, text: str) -> int:
    """Say why nothing was done, with ``--json`` also as JSON. Returns the exit code."""
    if args.json:
        _print_json("error", {"error": text})
    _error(text)
    return EXIT_ERROR


def _print_json(report: str, content: dict[str, Any]) -> None:
    """With ``--json``, a command prints one object, whatever comes of it. ``report`` says what
    it is, as some commands have more than one outcome (docs/details.md lists them)."""
    print(json.dumps({"report": report, **content}, indent=2))


def _print_result_json(args: argparse.Namespace, result: running.Result | None) -> None:
    """What a restore, an undo or a layout change did; None if there was nothing to do."""
    content = operations.result_report(result)
    _print_json("result", {**content, **getattr(args, "beside_result", {})})


def _warning(text: str, stream: TextIO | None = None) -> str:
    return style.warning(i18n("Warning: {text}", text=text), stream)


def _named(design: designs.OutsideDesign | designs.MissingDesign) -> str:
    return i18nc(
        "a kind of thing and its name, such as Icon theme “Papirus”",
        "{kind} “{name}”",
        kind=design.kind,
        name=design.name,
    )


def _agreed(question: str, *, unless_no: bool = False) -> bool:
    """Ask for a yes; just Enter means no, or yes with ``unless_no``."""
    choices = (
        i18nc("yes or no; the capital letter is what Enter means", "[Y/n]")
        if unless_no
        else i18nc("yes or no; the capital letter is what Enter means", "[y/N]")
    )
    return _is_yes(_answer(f"{style.headline(question)} {choices} "), unless_no)


class _NoAnswerError(Exception):
    """Ctrl+D at a question, or the end of what is piped in."""


def _answer(question: str) -> str:
    try:
        return input(question)
    except EOFError:
        print()  # what comes next would stand behind the question
        raise _NoAnswerError from None


def _is_yes(answer: str, by_default: bool = False) -> bool:
    answer = answer.strip()
    return (
        by_default
        if not answer
        else _is(
            answer, "y", "yes", i18nc("answers accepted: a letter, a comma and a word", "y,yes")
        )
    )


def _is(answer: str, *accepted: str) -> bool:
    """Whether an answer is one of these; the last one is the translated list. The English
    answers count in every language, as many type them from habit."""
    *english, translated = accepted
    return answer.strip().lower() in (*english, *translated.lower().split(","))


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="keepsake",
        description=i18n(
            "A keepsake box for your Plasma desktop. Back up your settings, compare them, and "
            "restore them when you need to."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help=i18n("show the version and exit"),
    )

    # Not a _Parser: its options join those of a command only under argparse's own heading.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help=i18n("machine-readable output"))
    common.add_argument(
        "--plasma",
        type=int,
        metavar="N",
        help=i18n(
            "Plasma major version of the manifest (default: the installed one, or {n})",
            n=manifest.DEFAULT_PLASMA,
        ),
    )

    commands = parser.add_subparsers(
        title=i18n("commands"), dest="command", metavar="<command>", required=True
    )

    cmd = commands.add_parser("categories", parents=[common], help=i18n("list known categories"))
    cmd.set_defaults(handler=_categories)

    cmd = commands.add_parser(
        "save", parents=[common], help=i18n("save current settings to an archive")
    )
    cmd.add_argument(
        "archive",
        help=i18n(
            "archive file to write ({suffix} is appended unless it ends in .tar.gz)",
            suffix=archive.SUFFIX,
        ),
    )
    cmd.add_argument(
        "-c", "--category", action="append", help=i18n("only this category (repeatable)")
    )
    cmd.add_argument(
        "-n", "--dry-run", action="store_true", help=i18n("only show what would be saved")
    )
    cmd.add_argument(
        "-f", "--force", action="store_true", help=i18n("overwrite an existing archive")
    )
    cmd.add_argument(
        "--no-files",
        action="store_true",
        help=i18n(
            "leave out your own fonts, sounds and wallpapers, the scripts, sounds and wallpapers "
            "that the settings use, and the files you have added"
        ),
    )
    cmd.add_argument(
        "--leave-out",
        action="append",
        default=[],
        choices=[*operations.FILE_SORTS, operations.ADDED],
        help=i18n("leave out only this kind of file (repeatable)"),
    )
    cmd.add_argument(
        "--bundle-store",
        action="store_true",
        help=i18n(
            "also store the files of things installed from the KDE Store, so a restore "
            "can install them without the store (by default they are saved as references)"
        ),
    )
    cmd.set_defaults(handler=_save)

    cmd = commands.add_parser(
        "files", help=i18n("choose further files and folders to save, of any program")
    )
    actions = cmd.add_subparsers(title=i18n("actions"), metavar="<action>", required=True)
    listing = actions.add_parser(
        "list", parents=[common], help=i18n("list what you have added, and what it holds")
    )
    listing.set_defaults(handler=_files_list)
    add = actions.add_parser(
        "add",
        parents=[common],
        help=i18n("add files or folders of your home folder, to be saved with each backup"),
    )
    add.add_argument("path", nargs="+", help=i18n("a file or folder"))
    add.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help=i18n("do not ask, also for keys, passwords and large folders"),
    )
    add.set_defaults(handler=_files_add)
    remove = actions.add_parser(
        "remove",
        parents=[common],
        help=i18n("no longer save these. The files themselves stay"),
    )
    remove.add_argument("path", nargs="+", help=i18n("a file or folder"))
    remove.set_defaults(handler=_files_remove)

    cmd = commands.add_parser(
        "diff", parents=[common], help=i18n("show key by key what a restore would change")
    )
    cmd.add_argument("archive", help=i18n("archive file to compare against"))
    cmd.add_argument(
        "--base",
        metavar="ARCHIVE",
        help=i18n(
            "compare with this other backup instead of the running system: what differs "
            "from it in ARCHIVE"
        ),
    )
    cmd.add_argument(
        "-c", "--category", action="append", help=i18n("only this category (repeatable)")
    )
    _add_missing_screens(cmd)
    cmd.set_defaults(handler=_diff)

    cmd = commands.add_parser(
        "restore", parents=[common], help=i18n("restore settings from an archive")
    )
    cmd.add_argument("archive", help=i18n("archive file to restore from"))
    cmd.add_argument(
        "-c", "--category", action="append", help=i18n("only this category (repeatable)")
    )
    cmd.add_argument(
        "-n", "--dry-run", action="store_true", help=i18n("only print the restore plan")
    )
    cmd.add_argument(
        "--changed-defaults",
        choices=["ask", "keep", "adopt"],
        default="ask",
        help=i18n(
            "where you used a default that differs on this system: keep it as in the backup, "
            "adopt this system's default, or ask for each (default)"
        ),
    )
    _add_missing_screens(cmd)
    cmd.add_argument(
        "--replace-files",
        action="store_true",
        help=i18n(
            "scripts, sounds and wallpapers of which this system has another version: take the "
            "one from the backup (default: leave them as they are)"
        ),
    )
    cmd.add_argument(
        "--system-specific",
        action="store_true",
        help=i18n(
            "with a backup of another system: also restore settings that are meant only for that "
            "one (default: leave them as they are)"
        ),
    )
    cmd.add_argument(
        "--create-folders",
        action="store_true",
        help=i18n(
            "create folders for documents and the like that are missing in the home folder "
            "(default: leave the setting as it is)"
        ),
    )
    cmd.add_argument(
        "--allow-same-name",
        action="store_true",
        help=i18n(
            "also restore programs that have the same name as one of this system and may then run "
            "in its place (default: leave them out)"
        ),
    )
    cmd.add_argument(
        "--allow-hidden",
        action="store_true",
        help=i18n(
            "with a backup of another system: also restore scripts in hidden folders, where some "
            "programs run files by themselves (default: leave them out)"
        ),
    )
    cmd.add_argument(
        "--added",
        action="append",
        default=[],
        metavar="PATH",
        help=i18n(
            "restore this file or folder that you had added to the backup (repeatable). Needed "
            "with --yes for a backup of another system, if files are different here, and for "
            "files that hold keys or are run by themselves"
        ),
    )
    cmd.add_argument(
        "--all-added",
        action="store_true",
        help=i18n(
            "restore all you had added, also in place of files that are different here, but not "
            "files that hold keys or are run by themselves"
        ),
    )
    cmd.add_argument(
        "--no-added", action="store_true", help=i18n("restore nothing of what you had added")
    )
    cmd.add_argument(
        "--store",
        choices=["ask", "install", "list", "skip"],
        help=i18n(
            "things from the KDE Store this system lacks: ask whether to install those bundled "
            "in the archive and to open the others in Discover (default in a terminal), install "
            "the bundled ones without asking, only list them (default otherwise), or leave them "
            "out"
        ),
    )
    cmd.add_argument("-y", "--yes", action="store_true", help=i18n("apply without asking"))
    cmd.add_argument(
        "--allow-newer",
        action="store_true",
        help=i18n(
            "with --yes: restore a backup from a newer Plasma than this system's, whose "
            "settings Plasma cannot convert back"
        ),
    )
    cmd.add_argument(
        "--no-reload",
        action="store_true",
        help=i18n(
            "only write files, without stopping the Plasma shell or notifying running applications"
        ),
    )
    cmd.set_defaults(handler=_restore)

    cmd = commands.add_parser(
        "undo",
        parents=[common],
        help=i18n("undo a restore, a layout change or an undo: put back what it changed"),
    )
    cmd.add_argument(
        "backup",
        nargs="?",
        help=i18n("its backup folder in ~/.local/state/keepsake/backups (default: the latest)"),
    )
    cmd.add_argument(
        "-n", "--dry-run", action="store_true", help=i18n("only show what would change")
    )
    cmd.add_argument("-y", "--yes", action="store_true", help=i18n("undo without asking"))
    cmd.add_argument(
        "--no-reload",
        action="store_true",
        help=i18n(
            "only write files, without stopping the Plasma shell or notifying running applications"
        ),
    )
    cmd.set_defaults(handler=_undo)

    cmd = commands.add_parser("layout", help=i18n("show desktops and panels, restore single ones"))
    actions = cmd.add_subparsers(title=i18n("actions"), metavar="<action>", required=True)

    show = actions.add_parser(
        "show", parents=[common], help=i18n("list desktops, panels and their widgets")
    )
    show.add_argument("archive", nargs="?", help=i18n("an archive (default: the current layout)"))
    show.set_defaults(handler=_layout_show)

    take = actions.add_parser(
        "restore", parents=[common], help=i18n("add one panel or widget from an archive")
    )
    take.add_argument("archive", help=i18n("archive file to take it from"))
    what = take.add_mutually_exclusive_group(required=True)
    what.add_argument("--panel", metavar="ID", help=i18n("a panel, with all its widgets"))
    what.add_argument("--widget", metavar="ID", help=i18n("a single widget"))
    take.add_argument("--screen", type=int, metavar="N", help=i18n("screen for --panel"))
    take.add_argument("--edge", choices=list(layout_edit.EDGES), help=i18n("edge for --panel"))
    take.add_argument("--to-panel", metavar="ID", help=i18n("current panel for --widget"))
    take.add_argument("--to-desktop", type=int, metavar="N", help=i18n("desktop of screen N"))
    take.add_argument(
        "-n", "--dry-run", action="store_true", help=i18n("only say what would happen")
    )
    take.add_argument("-y", "--yes", action="store_true", help=i18n("apply without asking"))
    take.add_argument(
        "--no-reload",
        action="store_true",
        help=i18n("only write, without stopping the Plasma shell"),
    )
    take.set_defaults(handler=_layout_restore)

    return parser


def _add_missing_screens(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "--missing-screens",
        choices=["keep", "drop"],
        default="keep",
        help=i18n(
            "desktops and panels of screens this system does not have: keep them for when "
            "such a screen is connected (default), or drop them"
        ),
    )


def _categories(args: argparse.Namespace) -> int:
    loaded = manifest.load_builtin(operations.manifest_version(args.plasma, plasma.version()))
    if args.json:
        categories = [
            {
                "id": c.id,
                "title": c.name(),
                "description": c.about(),
                "config": [e.file for e in c.config],
                "data": list(c.data),
            }
            for c in loaded.categories
        ]
        _print_json("categories", {"categories": categories})
    else:
        width = max(len(c.id) for c in loaded.categories)
        for c in loaded.categories:
            print(f"{c.id:<{width}}  {c.about() or c.name()}")
    return EXIT_OK


def _save(args: argparse.Namespace) -> int:
    leave_out = [*operations.FILE_SORTS, operations.ADDED] if args.no_files else args.leave_out
    if args.category:  # only these
        leave_out = [*leave_out, operations.ADDED]
    job = operations.prepare_save(
        args.category,
        bundle_store=args.bundle_store,
        leave_out=leave_out,
        plasma_major=args.plasma,
    )
    target = operations.archive_path(args.archive)
    if job.empty:
        return _fail(args, i18n("nothing to save"))
    if not args.dry_run:
        operations.write_save(job, target, force=args.force)

    summary = operations.save_summary(job)
    if args.json:
        payload = {"archive": None if args.dry_run else str(target), "dry_run": args.dry_run}
        _print_json("save", {**payload, **summary})
        return EXIT_OK
    _print_save_report(summary["categories"])
    print(
        i18np(
            "Defaults recorded for {n} key in scope.",
            "Defaults recorded for {n} keys in scope.",
            job.default_count,
        )
    )
    if job.favorites:
        count = len(job.favorites)
        print(i18np("{n} launcher favorite saved.", "{n} launcher favorites saved.", count))
    if job.from_store and not args.bundle_store:
        print(
            i18np(
                "KDE Store: {n} entry saved as a reference.",
                "KDE Store: {n} entries saved as references.",
                len(job.from_store),
            )
        )
        if left_out := summary["store_files_left_out"]:
            print("  " + i18np("{n} file left out.", "{n} files left out.", left_out))
    elif job.from_store:
        print(
            i18np(
                "KDE Store: {n} entry saved with its files.",
                "KDE Store: {n} entries saved with their files.",
                len(job.bundles),
            )
        )
        if job.unbundled:
            print(style.headline(i18n("As references only:")))
        for item, reason in job.unbundled:
            print(f"  {item.name}: {reason}")
    if job.home_files:
        print(style.headline(i18n("Files that the settings use:")))
        for file in job.home_files:
            print(f"  {file.shown} ({operations.size_text(file.size)})")
    if job.home_files_left_out:
        print(_warning(i18n("The settings use these files, but they are not in the backup:")))
        for left in job.home_files_left_out:
            print(f"  {left.shown}: {left.reason}")
    _print_saved_added(job.added)
    if job.designs_outside:
        print(
            style.headline(
                i18n("In use, but not in the backup, as they are not among your own files:")
            )
        )
        for design in job.designs_outside:
            print(f"  {_named(design)} ({design.path})")
        print(
            "  "
            + i18n(
                "On a new system, install them before restoring, usually from the packages of "
                "your distribution."
            )
        )
    for _category, file in operations.passwords(job):
        print(
            _warning(
                i18n(
                    "{path} contains a password for a proxy in plain text, and so does the backup. "
                    "Keep it private",
                    path=paths.short(paths.config_home() / file),
                )
            )
        )
    if unreadable := job.selection.unreadable + [
        p for f in job.added if not f.problem for p in f.unreadable
    ]:
        said = i18np(
            "{n} file or folder cannot be read and is not in the backup:",
            "{n} files or folders cannot be read and are not in the backup:",
            len(unreadable),
        )
        print(_warning(said))
        for path in unreadable[:LISTED]:
            print(f"  {paths.short(path)}")
        if (more := len(unreadable) - LISTED) > 0:
            print("  " + i18np("… and {n} more", "… and {n} more", more))
    if args.dry_run:
        print(style.headline(i18n("Dry run: nothing was written.")))
    else:
        size = operations.size_text(target.stat().st_size)
        print(style.headline(i18n("Saved to {path} ({size}).", path=target, size=size)))
    return EXIT_OK


def _print_saved_added(added: list[added_files.Found]) -> None:
    if saved := [f for f in added if not f.problem]:
        print(style.headline(i18n("Files you have added:")))
        for file in saved:
            print(f"  {file.shown} ({_files(file.files)}, {operations.size_text(file.size)})")
            if file.sort == "keys":
                print("    " + _warning(added_files.warning(file.sort)))
    if missing := [f for f in added if f.problem]:
        print(_warning(i18n("You have added these, but they are not in the backup:")))
        for file in missing:
            print(f"  {file.shown}: {file.problem}")


# -- files the user has added ---------------------------------------------------------------


def _manifest(args: argparse.Namespace) -> manifest.Manifest:
    return operations.load_manifest(args.plasma)


def _files_list(args: argparse.Namespace) -> int:
    found = operations.look_at_added(added_files.listed(paths.config_home()), _manifest(args))
    listed = [f.path for f in found]
    suggested = [
        (s, f)
        for s, f in operations.suggested(_manifest(args))
        if added_files.around(f.path, listed) is None
    ]
    if args.json:
        more = [operations.added_report(f) | {"reason": s.reason} for s, f in suggested]
        report = [operations.added_report(f) for f in found]
        _print_json("files", {"files": report, "suggested": more})
        return EXIT_OK
    if not found:
        print(i18n("You have not added any files. To do so, use keepsake files add."))
    for file in found:
        _print_added_file(file)
    if suggested:
        print(style.headline(i18n("Not saved, but you may want to add:")))
        for suggestion, file in suggested:
            size = operations.size_text(file.size)
            print(f"  {file.shown}: {_files(file.files)}, {size}. {suggestion.reason}")
    return EXIT_OK


def _print_added_file(file: added_files.Found) -> None:
    if file.problem:
        print(f"{file.shown}: {file.problem}")
    else:
        print(f"{file.shown}: {_files(file.files)}, {operations.size_text(file.size)}")
    if text := added_files.warning(file.sort):
        print("  " + _warning(text))
    if text := added_files.not_installed(suggestions.missing_program(file.path)):
        print("  " + _warning(text))
    if file.covered and file.folder:
        count = len(file.covered)
        print(
            "  "
            + i18np(
                "{n} file is left out, as Keepsake saves it anyway or it is a backup:",
                "{n} files are left out, as Keepsake saves them anyway or they are backups:",
                count,
            )
        )
        _print_some([f"{path} ({by})" for path, by in file.covered])
    if file.unreadable and not file.problem:
        count = len(file.unreadable)
        print("  " + _warning(i18np("{n} cannot be read:", "{n} cannot be read:", count)))
        _print_some([paths.short(p) for p in file.unreadable])


def _print_some(lines: list[str]) -> None:
    for line in lines[:LISTED]:
        print(f"    {line}")
    if (more := len(lines) - LISTED) > 0:
        print("    " + i18np("… and {n} more", "… and {n} more", more))


def _files_add(args: argparse.Namespace) -> int:
    found, already, refused = operations.look_at_new(args.path, _manifest(args))
    if refused and not found:
        return _fail(args, "\n".join(refused))
    for text in refused:  # the others are added all the same
        _error(text)
    if not args.json:
        for text in already:
            print(text)
    accepted = []
    for file in found:
        if not args.json:
            _print_added_file(file)
        question = (
            i18n("Add it anyway?")
            if file.sort != "plain"
            else i18n("It is large, and saved anew with each backup. Add it?")
            if file.large
            else ""
        )
        if question and not args.yes:
            if args.json or not sys.stdin.isatty():
                return _fail(args, i18n("use --yes to add it without confirmation"))
            if not _agreed(question):
                continue
        accepted.append(file)
    if accepted:
        operations.add_files(accepted)
    if args.json:
        report = [operations.added_report(f) for f in accepted]
        _print_json("files", {"files": report, "refused": refused})
    elif accepted:
        print(
            style.headline(
                i18np(
                    "Added. It is part of each backup from now on.",
                    "Added. They are part of each backup from now on.",
                    len(accepted),
                )
            )
        )
        if any(f.sort == "plain" for f in accepted):
            print(i18n("Such files can hold passwords as well, so keep your backups private."))
    else:
        print(style.headline(i18n("Nothing was changed.")))
    return EXIT_ERROR if refused else EXIT_OK


def _files_remove(args: argparse.Namespace) -> int:
    known = added_files.listed(paths.config_home())
    gone = []
    for typed in args.path:
        path = added_files.relative(typed, Path.home())
        if path not in known:
            return _fail(args, i18n("{path} is not among the files you have added", path=typed))
        gone.append(path)
    operations.drop_files(gone)
    if args.json:
        _print_json("files", {"removed": gone})
    else:
        print(style.headline(i18n("Removed from the list. The files themselves stay.")))
    return EXIT_OK


def _print_save_report(report: dict[str, Any]) -> None:
    config = i18nc("a settings file, in the first column", "config")
    data = i18nc("a folder with other files, in the first column", "data")
    skipped = i18nc("something left out, in the first column", "skipped")
    kinds = max(len(kind) for kind in (config, data, skipped))
    for name, content in report.items():
        print(style.headline(name))
        rows: list[tuple[str, str, str]] = []
        for file, groups in content["config"].items():
            rows.append((config, file, i18np("{n} group", "{n} groups", len(groups))))
        for path, info in content["data"].items():
            details = f"{_files(info['files'])}, {operations.size_text(info['size'])}"
            rows.append((data, path, details))
        for path, reason in content["skipped"].items():
            rows.append((skipped, path, reason))
        width = max(len(row[1]) for row in rows)
        for kind, path, details in rows:
            line = f"  {kind:<{kinds}} {path:<{width}}  {details}"
            print(style.faint(line) if kind == skipped else line)


def _files(count: int) -> str:
    return i18np("{n} file", "{n} files", count)


# -- diff and restore ---------------------------------------------------------------------


def _compute_plan(
    args: argparse.Namespace, source: archive.Archive
) -> tuple[planning.Plan, str | None]:
    """The restore plan, and the Plasma version of this system."""
    plan, here = operations.compute_plan(
        source,
        categories=args.category,
        missing_screens=args.missing_screens,
        plasma_major=args.plasma,
    )
    if args.category and not getattr(args, "all_added", False):  # only these, and what is named
        named = _named_added(args, plan)
        plan.added = [a for a in plan.added if a.path in named]
    return plan.without(plan.left_out) if plan.left_out else plan, here


def _named_added(args: argparse.Namespace, plan: planning.Plan) -> set[str]:
    """The files and folders named with ``--added``."""
    named = {added_files.relative(p, Path.home()) for p in getattr(args, "added", ())}
    if missing := named - {a.path for a in plan.added}:
        raise added_files.AddedFilesError(
            i18n(
                "not among the added files in the backup: {paths}",
                paths=", ".join(f"~/{p}" for p in sorted(missing)),
            )
        )
    return named


def _take_added(args: argparse.Namespace, plan: planning.Plan) -> None:
    named = _named_added(args, plan)
    for added in plan.added:
        added.take = added.path in named or (
            not args.no_added and added.sort == "plain" and (args.all_added or not added.asks)
        )


def _ask_added(plan: planning.Plan) -> None:
    """Those that are only from another system in one question, but each that would replace
    files, holds keys or is run by itself in one of its own."""
    left = plan.left_added
    if plain := [a for a in left if a.sort == "plain" and not a.changed]:
        print()
        print(style.headline(i18n("You had added these files to the backup of another system:")))
        for added in plain:
            print(f"  {_added_row(added)}")
        print("  " + i18n("Settings of programs can hold commands that these then run."))
        if _agreed(i18n("Restore them as well?")):
            for added in plain:
                added.take = True
    for added in left:
        if added in plain:
            continue
        print()
        if added.other_system:
            print(style.headline(i18n("You had added this to the backup of another system:")))
        else:
            print(style.headline(i18n("You had added this to the backup:")))
        print(f"  {_added_row(added)}")
        if text := added_files.warning(added.sort):
            print("  " + _warning(text))
        elif added.other_system:
            print("  " + i18n("Settings of programs can hold commands that these then run."))
        if added.changed:
            added.take = _agreed(i18n("Restore it, and replace what is different here?"))
        else:
            added.take = _agreed(i18n("Restore it as well?"))


def _added_row(added: planning.AddedPlan, *, comparing: bool = False) -> str:
    parts = _file_counts(added.data, comparing=comparing)
    if added.newer:
        parts.insert(2, _newer_here(added))
    if added.old_home:
        parts.append(
            i18np(
                "{n} names the home folder of the old system",
                "{n} name the home folder of the old system",
                added.old_home,
            )
        )
    return f"{added.shown}: {', '.join(parts)}"


def _newer_here(added: planning.AddedPlan) -> str:
    return i18np("{n} of them newer here", "{n} of them newer here", added.newer)


def _why_left(added: planning.AddedPlan) -> str:
    reasons = [added_files.warning(added.sort)]
    if added.other_system:
        reasons.append(i18n("from another system"))
    if added.changed:
        reasons.append(
            i18np("{n} file is different here", "{n} files are different here", added.changed)
        )
    if added.newer:
        reasons.append(_newer_here(added))
    return ", ".join(r for r in reasons if r)


def _print_added(plan: planning.Plan, *, comparing: bool, asks: bool) -> None:
    if not plan.added:
        return
    print(style.headline(i18n("Added files:")))
    for added in plan.added:
        line = f"  {_added_row(added, comparing=comparing)}"
        print(line if added.data.writes or added.data.removed else style.faint(line))
        missing = "" if comparing else suggestions.missing_program(added.path)
        if text := added_files.not_installed(missing):
            print("    " + _warning(text))
    if not (comparing or asks):
        _print_left_added(plan)


def _print_left_added(plan: planning.Plan) -> None:
    if left := plan.left_added:
        print(
            i18np(
                "{n} of what you had added is only restored if you want it. Use --added with its "
                "path:",
                "{n} of what you had added are only restored if you want them. Use --added with "
                "the path of each:",
                len(left),
            )
        )
        for added in left:
            print(f"  {added.shown} ({_why_left(added)})")
        if sum(a.sort == "plain" for a in left) > 1:
            print(
                "  "
                + i18n(
                    "--all-added restores all but those that hold keys or are run by themselves."
                )
            )


def _diff(args: argparse.Namespace) -> int:
    if args.base:
        return _diff_archives(args)
    with archive.Archive(Path(args.archive)) as source:
        plan, here = _compute_plan(args, source)
        plan.take_added()
        if args.json:
            _print_json("plan", operations.plan_report(plan, source, here))
        else:
            _print_plan(plan, source, detail=True, here=here)
    return EXIT_OK


def _diff_archives(args: argparse.Namespace) -> int:
    with archive.Archive(Path(args.archive)) as source, archive.Archive(Path(args.base)) as base:
        found = comparing.compare(source, base, args.category)
        if args.json:
            _print_json("comparison", operations.comparison_report(found, source, base))
            return EXIT_OK
        _print_plan(found.plan, source, detail=True, base=base)
        if found.only_in_base:
            print(i18n("Only in the base backup: {names}", names=", ".join(found.only_in_base)))
        if found.store_only_in_base:
            names = ", ".join(i.name for i in found.store_only_in_base)
            print(i18n("KDE Store, only in the base backup: {names}", names=names))
    return EXIT_OK


def _restore(args: argparse.Namespace) -> int:
    interactive = sys.stdin.isatty() and not args.json
    with archive.Archive(Path(args.archive)) as source:
        plan, here = _compute_plan(args, source)
        if args.changed_defaults != "ask":
            for decision in plan.decisions:
                decision.choice = args.changed_defaults
        wanted = {
            "differs": args.replace_files,
            "same-name": args.allow_same_name,
            "hidden": args.allow_hidden,
        }
        for file in plan.kept_files:
            file.take_file(wanted[file.kept_for])
        plan.take_system_specific(args.system_specific)
        plan.make_folders(args.create_folders)
        _take_added(args, plan)

        if args.dry_run:
            if args.json:
                _print_json("plan", operations.plan_report(plan, source, here))
            else:
                _print_plan(plan, source, detail=False, here=here)
                print(style.headline(i18n("Dry run: nothing was changed.")))
            return EXIT_OK

        # What the user may still want to do, beside what the restore does.
        args.beside_result = {
            "left_out": plan.left_out,
            "kept_files": _kept(plan),
            "system_specific": _system_specific(plan),
            "folders": [paths.short(f) for f in plan.left_folders],
            "added": [a.path for a in plan.left_added],
            "store_missing": [
                {"name": i.name, "url": i.url, "web": i.web_url} for i in plan.missing_store
            ],
        }
        asks = interactive and not args.yes and not args.no_added and bool(plan.left_added)
        if not (plan.writes_files() or plan.missing_store or plan.bundled_store or asks):
            if args.json:
                _print_result_json(args, None)
                return EXIT_OK
            _print_left_out(plan)
            _print_kept(plan)
            _print_system_specific(plan)
            _print_folders(plan)
            _print_left_added(plan)
            missed = [n.text for n in _notes(plan) if n.about in layout.INCOMPLETE]
            for text in missed:
                print(_warning(text))
            nothing = (
                i18n("Nothing else to restore.")
                if plan.left_out
                or missed
                or _kept(plan)
                or _system_specific(plan)
                or plan.left_folders
                or plan.left_added
                else i18n("Nothing to restore: this system already matches the archive.")
            )
            print(style.headline(nothing))
            return EXIT_OK

        if not args.json:
            _print_plan(plan, source, detail=False, here=here, asks=asks)
        newer = plasma.relation(source.meta.get("plasma"), here) == "newer"
        if newer and args.yes and not args.allow_newer:
            return _fail(
                args,
                i18n(
                    "the backup comes from a newer Plasma than this system. Use --allow-newer to "
                    "restore it anyway"
                ),
            )
        if plan.open_decisions:
            if not interactive:
                return _fail(
                    args,
                    i18np(
                        "{n} differing default needs a decision: use --changed-defaults=keep or "
                        "=adopt",
                        "{n} differing defaults need a decision: use --changed-defaults=keep or "
                        "=adopt",
                        len(plan.open_decisions),
                    ),
                )
            _ask_decisions(plan)
        if asks:
            _ask_added(plan)
        mode = args.store or ("ask" if interactive else "list")
        install, declined = _store_install(plan, mode, as_json=args.json)
        for entry in install:
            entry.install = True
        if not args.yes and (plan.writes_files() or install):
            if not interactive:
                return _fail(args, i18n("use --yes to restore without confirmation"))
            if not _agreed(i18n("Apply these changes?")):
                print(style.headline(i18n("Nothing was changed.")))
                return EXIT_OK

        result = (
            apply.execute(
                plan,
                source,
                paths.state_home(),
                reload=not args.no_reload,
                data_home=paths.data_home(),
                progress=_progress(sys.stdout.isatty() and not args.json),
            )
            if plan.writes_files() or install
            else None
        )

    if args.json:
        _print_result_json(args, result)
    elif result is not None:
        _print_result(result)
    elif asks and not (plan.missing_store or plan.bundled_store):
        print(style.headline(i18n("Nothing was changed.")))
    _store_step(plan, mode, args.json, declined)
    return EXIT_OK


def _undo(args: argparse.Namespace) -> int:
    if args.backup:
        folder = Path(args.backup)
        if not folder.is_dir():
            return _fail(args, i18n("{path}: not a backup folder", path=folder))
        plan = undo.plan_undo(folder, Path.home())
    else:
        plan = undo.plan_latest_undo(paths.state_home(), Path.home())
        if plan is None:
            return _fail(args, i18n("nothing to undo: no restore was made here"))
    if args.json and args.dry_run:
        _print_json("undo-plan", operations.undo_report(plan))
        return EXIT_OK
    if args.json and plan.empty():
        _print_result_json(args, None)
        return EXIT_OK
    if not args.json:
        _print_undo(plan)
    if plan.empty():
        if not args.json:
            print(
                style.headline(
                    i18n("Nothing to undo: what it changed is gone or was never written.")
                )
            )
        return EXIT_OK
    if args.dry_run:
        print(style.headline(i18n("Dry run: nothing was changed.")))
        return EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty() or args.json:
            return _fail(args, i18n("use --yes to undo without confirmation"))
        brings_back = undo.about(plan.folder)[1]
        if not _agreed(i18n("Bring it back?") if brings_back else i18n("Undo it?")):
            print(style.headline(i18n("Nothing was changed.")))
            return EXIT_OK
    result = undo.undo(
        plan,
        paths.state_home(),
        data_home=paths.data_home(),
        reload=not args.no_reload,
        progress=_progress(sys.stdout.isatty() and not args.json),
    )
    if args.json:
        _print_result_json(args, result)
        return EXIT_OK
    if result.config_files or not result.removed:
        count = len(result.config_files)
        print(style.headline(i18np("Restored {n} file.", "Restored {n} files.", count)))
    if count := len(result.removed):
        said = i18np("Removed {n} file or folder.", "Removed {n} files or folders.", count)
        print(style.headline(said))
    if count := result.favorites_changed:
        print(
            i18np(
                "Changed back {n} launcher favorite.",
                "Changed back {n} launcher favorites.",
                count,
            )
        )
    print(
        i18n("The state before this undo: {path} (keepsake undo takes it back)", path=result.backup)
    )
    for warning in result.warnings:
        print(_warning(warning))
    print(operations.login_note(result))
    return EXIT_OK


LISTED = 20
"""Paths of each kind that are listed before the rest is only counted."""


def _print_undo(plan: undo.UndoPlan) -> None:
    def title(folder: Path) -> str:
        return operations.change_title(folder, seconds=True)

    about, brings_back = undo.about(plan.folder)
    said = (
        i18nc(
            "both are changes, such as Restore of 2026-12-23 16:45:00",
            "Bringing back: {change} (by undoing: {undo})",
            change=title(about),
            undo=title(plan.folder),
        )
        if brings_back
        else i18nc(
            "a change, such as Restore of 2026-12-23 16:45:00",
            "Undoing: {change}",
            change=title(about),
        )
    )
    print(style.headline(said))
    print(i18n("Its backup: {path}", path=plan.folder))
    for heading, found in (
        (i18n("To restore"), [target for _, target in plan.put_back]),
        (i18n("To remove"), plan.remove),
        (i18n("To keep (added since)"), plan.left),
    ):
        if found:
            print(style.headline(heading))
            for path in found[:LISTED]:
                print(f"  {paths.short(path)}")
            if (more := len(found) - LISTED) > 0:
                print("  " + i18np("… and {n} more", "… and {n} more", more))
    if plan.favorites and (plan.favorites["added"] or plan.favorites["removed"]):
        print(
            i18n(
                "Launcher favorites: unlinked again: {added}, linked again: {removed}",
                added=len(plan.favorites["added"]),
                removed=len(plan.favorites["removed"]),
            )
        )
    if plan.outside:
        print(style.headline(i18n("Cannot be restored (folder is missing)")))
        for path in plan.outside:
            print(f"  {path}")
    later = undo.later_changes(plan, paths.state_home())
    if later:
        print(
            style.headline(
                i18n(
                    "Some of these files were changed again later. "
                    "Those changes will be undone too:"
                )
            )
        )
        for folder in later:
            print(f"  {title(folder)}")
    for warning in plan.warnings:
        print(_warning(warning))


def _progress(visible: bool) -> running.Progress:
    """Print each step once; in a terminal, count written files on one line. If the terminal
    is gone, nothing is printed any more, but the work goes on."""
    last = [""]

    def show(step: running.Step, done: int, total: int, detail: str = "") -> None:
        nonlocal visible
        if visible:
            try:
                write(step, done, total, detail)
            except OSError:
                visible = False

    def write(step: running.Step, done: int, total: int, detail: str) -> None:
        text = step.text(detail)
        if total and step is running.Step.FILES:
            end = "\n" if done + 250 >= total else ""
            count = i18nc("numbers of files", "{done} of {total}", done=done, total=total)
            print(f"\r{text}: {count}", end=end, flush=True)
        elif text != last[0]:
            print(style.faint(f"{text} …"), flush=True)
        last[0] = text

    return show


def _store_install(
    plan: planning.Plan, mode: str, *, as_json: bool
) -> tuple[list[planning.StoreEntry], list[store.StoreItem]]:
    """The bundled store entries to install, and those the user declined. Store content is
    third-party code, so in a terminal this is asked apart from the settings, and every
    entry with an installer on its own, showing the command."""
    bundled = plan.bundled_store
    if not bundled or mode in ("skip", "list"):
        return [], []
    if mode == "install" or as_json:
        return (bundled, []) if mode == "install" else ([], [])
    plain = [e for e in bundled if e.command is None]
    scripted = [e for e in bundled if e.command is not None]
    chosen: list[planning.StoreEntry] = []
    declined: list[store.StoreItem] = []
    if plain:
        print()
        print(
            style.headline(
                i18n("The archive contains these things from the KDE Store, missing here:")
            )
        )
        for entry in plain:
            code = i18n("contains code") if entry.executables else ""
            print(f"  {entry.item.name}" + (f" ({code})" if code else ""))
        if _agreed(i18n("Install them from the archive?")):
            chosen += plain
        else:
            declined += [e.item for e in plain]
    for entry in scripted:
        assert entry.command is not None
        print()
        print(
            i18n(
                "“{name}” is installed by running its installer on the saved files:",
                name=entry.item.name,
            )
        )
        print(f"  {shlex.join(entry.command)}")
        if _agreed(i18n("Install it this way?")):
            chosen.append(entry)
        else:
            declined.append(entry.item)
    return chosen, declined


def _store_step(
    plan: planning.Plan, mode: str, as_json: bool, declined: list[store.StoreItem]
) -> None:
    """Store entries without files in the archive are installed by the user in Discover,
    never by Keepsake."""
    missing = plan.missing_store + declined
    if mode == "list":
        missing += [e.item for e in plan.bundled_store]
    if not missing or mode == "skip" or as_json:
        return
    print()
    if mode != "ask" or store.discover() is None:
        print(
            i18n(
                "Install these from the KDE Store, in Discover (plasma-discover <url>) or on "
                "the web:"
            )
            if store.discover()
            else i18n("Install these from the KDE Store, on the web:")
        )
        for item in missing:
            print(f"  {item.name}: {item.url}  {item.web_url}")
        return
    print(
        i18np(
            "{n} entry from the KDE Store is not installed here.",
            "{n} entries from the KDE Store are not installed here.",
            len(missing),
        )
    )
    choices = i18nc("yes, no or quit; the capital letter is what Enter means", "[Y/n/q]")
    for item in missing:
        try:
            answer = _answer(f"{i18n('Show “{name}” in Discover?', name=item.name)} {choices} ")
        except _NoAnswerError:  # the restore is done by now
            break
        if _is(
            answer, "q", "quit", i18nc("answers accepted: a letter, a comma and a word", "q,quit")
        ):
            break
        if _is_yes(answer, by_default=True) and not store.open_in_discover(item):
            print("  " + i18n("could not open Discover. Install it from {url}", url=item.web_url))


def _in_words(decision: planning.DefaultDecision) -> tuple[str, str, str]:
    """What a changed default is about, and what one notices of the old and the new one; the
    key and the values where nobody has explained them yet."""
    found = decision.explained
    where = f"{decision.file} [{decision.group}] {decision.key}"
    title = found.title or decision.label or where
    if found.title is None and decision.label:
        title += f" ({where})"
    elif found.where:
        title += f" ({found.where})"
    old, new = (
        found.values.get(value) or _repr(value)
        for value in (decision.old_default, decision.new_default)
    )
    return title, old, new


def _ask_decisions(plan: planning.Plan) -> None:
    print()
    print(
        style.headline(
            i18n(
                "These settings have another default on this system. You had not changed them when "
                "the backup was made:"
            )
        )
    )
    question = i18nc(
        "the letters in brackets are the answers",
        "[k]eep it as in the backup or [a]dopt this system's default?",
    )
    for decision in plan.open_decisions:
        title, old, new = _in_words(decision)
        print(f"\n  {style.headline(title)}")
        print("    " + i18n("as in the backup: {text}", text=old))
        print("    " + i18n("this system's default: {text}", text=new))
        while decision.choice is None:
            answer = _answer(f"    {question} ")
            if _is(
                answer,
                "k",
                "keep",
                i18nc("answers accepted: a letter, a comma and a word", "k,keep"),
            ):
                decision.choice = "keep"
            elif _is(
                answer,
                "a",
                "adopt",
                i18nc("answers accepted: a letter, a comma and a word", "a,adopt"),
            ):
                decision.choice = "adopt"


def _print_plan(
    plan: planning.Plan,
    source: archive.Archive,
    *,
    detail: bool,
    here: str | None = None,
    base: archive.Archive | None = None,
    asks: bool = False,
) -> None:
    """Print a restore plan, or with ``base`` the comparison of two backups.

    ``here`` is the Plasma version of this system; it is not needed when comparing. ``asks``:
    the user is asked about added files right after this.
    """
    unknown = i18nc("a version is", "unknown")
    created, saved = (
        operations.local_time(source.meta.get("created")),
        source.meta.get("plasma") or unknown,
    )
    if base is not None:
        print(
            i18n(
                "Archive from {created}, Plasma {saved} (base: archive from {base_created}, "
                "Plasma {base})",
                created=created,
                saved=saved,
                base_created=operations.local_time(base.meta.get("created")),
                base=base.meta.get("plasma") or unknown,
            )
        )
    else:
        print(
            i18n(
                "Archive from {created}, Plasma {saved} (this system: Plasma {here})",
                created=created,
                saved=saved,
                here=here or unknown,
            )
        )
        made_on = planning.made_on(source, host.identity())
        if made_on == "another":
            print(i18n("It was made on another system."))
        elif made_on == "unknown":
            print(i18n("It does not say which system it was made on."))
        # Which Plasma the archive comes from only matters for restoring it on this system.
        if note := operations.version_note(source.meta.get("plasma"), here):
            newer = plasma.relation(source.meta.get("plasma"), here) == "newer"
            print(_warning(note) if newer else note)
    _print_left_out(plan)
    if base is None:
        _print_kept(plan)
        _print_system_specific(plan)
        _print_folders(plan)
    _print_changes(plan, detail=detail, comparing=base is not None)
    _print_added(plan, comparing=base is not None, asks=asks)
    if plan.decisions and base is not None:
        print(
            style.headline(
                i18n("Left at the default in this archive, but the base has another default:")
            )
        )
        for d in plan.decisions:
            old, new = _repr(d.old_default), _repr(d.new_default)
            other = i18nc("the backup compared with", "base: {value}", value=new)
            print(f"  {d.file} [{d.group}] {d.key}: {old} ({other})")
    elif plan.decisions:
        print(
            style.headline(
                i18n("Settings you had not changed, with another default on this system:")
            )
        )
        for d in plan.decisions:
            title, old, new = _in_words(d)
            print(f"  {title}")
            if d.choice != "adopt":
                print("    " + i18n("as in the backup: {text}", text=old))
            if d.choice != "keep":
                print("    " + i18n("this system's default: {text}", text=new))
            if d.set_here is not None:
                print("    " + i18n("set here now: {text}", text=d.set_here))
            if detail:
                values = f"{_repr(d.old_default)} -> {_repr(d.new_default)}"
                print(style.faint(f"    ({d.file} [{d.group}] {d.key}: {values})"))
    if plan.favorites is not None:
        f = plan.favorites
        print(
            i18n(
                "Launcher favorites: {add} to add, {remove} to remove, {unchanged} unchanged",
                add=len(f.add),
                remove=len(f.remove),
                unchanged=f.unchanged,
            )
        )
        if detail:
            for link in f.add:
                print(f"      + {link.resource}")
            for link in f.remove:
                print(f"      - {link.resource}")
    if plan.store:
        print(style.headline(i18n("KDE Store:")))
        for entry in plan.store:
            print(f"  {entry.item.name}: {_store_state(entry, comparing=base is not None)}")
            if entry.reason and base is None:
                print("    " + i18n("files in the archive not used: {reason}", reason=entry.reason))
    if plan.migrations is not None and plan.migrations.count:
        m = plan.migrations
        parts = [
            i18nc("a number of updates and their file", "{count} from {file}", count=len(i), file=f)
            for f, i in m.kconf_update.items()
        ]
        if m.shell:
            parts.append(
                i18np(
                    "{n} layout script of the Plasma shell",
                    "{n} layout scripts of the Plasma shell",
                    len(m.shell),
                )
            )
        print(i18n("Migrations the backup missed, run again: {list}", list=", ".join(parts)))
    if notes := _notes(plan):
        print(style.headline(i18n("Good to know:")))
        # A wallpaper may be used by two categories.
        for note in {n.text: n for n in notes}.values():
            print(f"  {_warning(note.text) if note.warning else note.text}")
    left = {d.category for d in plan.left_system_specific_files}
    missing_apps = [m for m in plan.missing_apps if not (m.system_specific and m.command in left)]
    if missing_apps:
        print(style.headline(i18n("Applications and commands that will not work here:")))
        for missing in missing_apps:
            print(f"  {missing.app} ({missing.reason}): {', '.join(missing.places)}")
    if plan.missing_designs:
        print(
            style.headline(
                i18n("Designs and fonts missing here (best install them before restoring):")
            )
        )
        for design in plan.missing_designs:
            used_by = i18nc("a list", "used by: {users}", users=", ".join(design.used_by))
            print(f"  {_named(design)}, {used_by}")
            print(f"    {design.effect}")
            if design.store:
                print(
                    "    "
                    + i18n(
                        "It is part of the KDE Store entry “{name}” of this backup.",
                        name=design.store,
                    )
                )
    if plan.skipped:
        print(style.headline(i18n("Skipped:")))
        for s in plan.skipped:
            path = s.path or i18nc("everything in a category", "(all)")
            where = f"{s.category}: {path}" if s.category else path  # added by the user
            print(style.faint(f"  {where}: {s.reason}"))


def _print_left_out(plan: planning.Plan) -> None:
    for category, reason in plan.left_out.items():
        print(
            i18n(
                "Left out: {category}, as it had no settings when the backup was made. To reset "
                "those made since, use --category {category}.",
                category=category,
            )
            if reason == "no-settings-then"
            else i18n(
                "Left out: {category}. To restore it anyway, use --category {category}.",
                category=category,
            )
        )


def _kept(plan: planning.Plan, reason: planning.KeptFor | None = None) -> list[str]:
    """The files in the backup that are only restored if the user wants it, and are not now."""
    files = [d for d in plan.kept_files if d.asks and not d.writes and reason in (None, d.kept_for)]
    return list(dict.fromkeys(d.path for d in files))


def _print_kept(plan: planning.Plan) -> None:
    if same_name := _kept(plan, "same-name"):
        said = i18np(
            "{n} program has the same name as one of this system and is left out. To restore it "
            "anyway, use --allow-same-name:",
            "{n} programs have the same names as some of this system and are left out. To restore "
            "them anyway, use --allow-same-name:",
            len(same_name),
        )
        print(said)
        for path in same_name:
            print(f"  {path}")
    if hidden := _kept(plan, "hidden"):
        said = i18np(
            "{n} script is in a hidden folder, where some programs run files by themselves, and "
            "is left out. To restore it anyway, use --allow-hidden:",
            "{n} scripts are in hidden folders, where some programs run files by themselves, and "
            "are left out. To restore them anyway, use --allow-hidden:",
            len(hidden),
        )
        print(said)
        for path in hidden:
            print(f"  {path}")
    kept = _kept(plan, "differs")
    if kept:
        said = i18np(
            "{n} file has another version here and stays as it is. To replace it, use "
            "--replace-files:",
            "{n} files have another version here and stay as they are. To replace them, use "
            "--replace-files:",
            len(kept),
        )
        print(said)
        for path in kept:
            print(f"  {path}")


def _system_specific(plan: planning.Plan) -> list[str]:
    """The settings and files that are not restored as they only fit another system."""
    settings = [f"{c.file} [{']['.join(k.group)}] {k.key}" for c, k in plan.left_system_specific]
    return settings + list(dict.fromkeys(d.path for d in plan.left_system_specific_files))


def _print_system_specific(plan: planning.Plan) -> None:
    if left := _system_specific(plan):
        print(
            i18np(
                "{n} entry is meant for another system and is left out. To restore it anyway, "
                "use --system-specific:",
                "{n} entries are meant for another system and are left out. To restore them "
                "anyway, use --system-specific:",
                len(left),
            )
        )
        for setting in left:
            print(f"  {setting}")


def _notes(plan: planning.Plan) -> list[layout.Note]:
    """Those on folders that can be made are said by ``_print_folders``."""
    return [n for n in plan.notes if n.about != "folder"]


def _print_folders(plan: planning.Plan) -> None:
    if left := plan.left_folders:
        print(
            i18np(
                "{n} folder does not exist here, so the setting for it stays as it is. To create "
                "it, use --create-folders:",
                "{n} folders do not exist here, so the settings for them stay as they are. To "
                "create them, use --create-folders:",
                len(left),
            )
        )
    elif left := [f for c in plan.config for f in c.missing_folders]:
        print(i18np("{n} folder is created:", "{n} folders are created:", len(left)))
    for folder in left:
        print(f"  {paths.short(folder)}")


def _print_changes(plan: planning.Plan, *, detail: bool, comparing: bool) -> None:
    """The settings and files that change, by category."""
    config_kind = i18nc("a settings file, in the first column", "config")
    data_kind = i18nc("a folder with other files, in the first column", "data")
    width = max(len(config_kind), len(data_kind))
    categories = dict.fromkeys([c.category for c in plan.config] + [d.category for d in plan.data])
    for category in categories:
        print(style.headline(category))
        for config in (c for c in plan.config if c.category == category):
            summary = [
                i18np("{n} change", "{n} changes", len(config.chosen)),
                i18np("{n} unchanged", "{n} unchanged", config.unchanged),
            ]
            if config.replacement is not None:
                summary.append(i18nc("the settings are", "replaced as a whole"))
            if count := config.home_rewritten:
                summary.append(i18np("{n} home path adjusted", "{n} home paths adjusted", count))
            line = f"  {config_kind:<{width}}  {config.file}: {', '.join(summary)}"
            print(line if config.chosen else style.faint(line))
            if detail:
                for change in config.chosen:
                    name = change.key + (f"[{change.locale}]" if change.locale else "")
                    note = f" ({change.note})" if change.reason == "reset" else ""
                    print(
                        f"      [{']['.join(change.group)}] {name}: "
                        f"{_show(change.current)} -> {_show(change.target)}{note}"
                    )
        for data in (d for d in plan.data if d.category == category):
            summary = _file_counts(data, comparing=comparing)
            if data.kept is not None and not data.writes:
                reasons = {
                    "differs": i18nc("a file", "another version here, stays"),
                    "same-name": i18nc("a file", "same name as a program here, left out"),
                    "hidden": i18nc("a file", "in a hidden folder, left out"),
                }
                summary = [reasons[data.kept_for]]
            line = f"  {data_kind:<{width}}  {data.path}: {', '.join(summary)}"
            print(line if data.writes or data.removed else style.faint(line))


def _file_counts(data: planning.DataPlan, *, comparing: bool) -> list[str]:
    new = planning.count_files(data.writes, "new")
    changed = planning.count_files(data.writes, "changed")
    parts = [
        i18ncp("files", "{n} new", "{n} new", new),
        i18ncp("files", "{n} changed", "{n} changed", changed),
        i18np("{n} unchanged", "{n} unchanged", data.unchanged),
    ]
    if comparing:
        removed = len(data.removed)
        parts.append(i18ncp("files", "{n} only in the base", "{n} only in the base", removed))
    return parts


def _store_state(entry: planning.StoreEntry, *, comparing: bool) -> str:
    if comparing:
        both = entry.status == "installed"
        return i18n("in both") if both else i18n("only in this archive")
    if entry.status == "installed":
        return i18n("already installed")
    if entry.status == "missing":
        return i18n("to install from {url}", url=entry.item.url)
    parts = [
        i18np(
            "in the archive ({n} file to write)",
            "in the archive ({n} files to write)",
            len(entry.writes),
        )
    ]
    if entry.command:
        parts.append(i18n("then runs {program}", program=Path(entry.command[0]).name))
    return ", ".join(parts)


def _show(value: str | None) -> str:
    return i18n("(not set)") if value is None else _repr(value)


def _print_result(result: running.Result) -> None:
    count = len(result.config_files)
    said = i18np("Restored {n} settings file.", "Restored {n} settings files.", count)
    print(style.headline(said))
    if count := result.data_files:
        print(i18np("Restored {n} other file.", "Restored {n} other files.", count))
    if count := result.migrations_run:
        print(i18n("Migrations run again on the restored settings: {count}", count=count))
    if count := result.favorites_changed:
        print(i18n("Launcher favorites changed: {count}", count=count))
    files_only = [n for n in result.store_installed if n not in result.installers_started]
    if files_only:
        print(i18n("Installed from the archive: {names}", names=", ".join(files_only)))
    if result.installers_started:
        names = ", ".join(result.installers_started)
        print(i18n("Installers started for: {names}", names=names))
        print(
            "  "
            + i18n(
                "They run in windows of their own, which can take a moment to appear. "
                "Follow and close each one."
            )
        )
    print(i18n("Previous versions of changed files: {path}", path=result.backup))
    for warning in result.warnings:
        print(_warning(warning))
    print(operations.login_note(result))


def _repr(value: object) -> str:
    """``repr()``, but a byte that is not UTF-8 as ``\\xNN`` instead of the ``\\udcNN`` it
    is carried as."""
    return re.sub(r"\\udc([89a-f][0-9a-f])", r"\\x\1", repr(value))


def _print_stopped(error: running.RestoreError, command: str) -> None:
    """A restore, undo or layout change (``command``) that stopped part-way: what it
    changed by then, and where the earlier versions are. On stderr, as an error."""
    result = error.result

    def say(line: str) -> None:
        print(line, file=sys.stderr)

    if command == "layout":
        _error(i18n("the layout change stopped: {reason}", reason=error))
    elif command == "undo":
        _error(i18n("the undo stopped: {reason}", reason=error))
    else:
        _error(i18n("the restore stopped: {reason}", reason=error))
    written = result.config_files
    if not (written or result.data_files or result.removed or result.favorites_changed):
        say(i18n("Nothing was changed."))
    else:
        said = (
            # An undo does not tell settings and other files apart.
            i18np(
                "Written until then: {done} of {n} file",
                "Written until then: {done} of {n} files",
                result.planned_config_files,
                done=len(written),
            )
            if command == "undo"
            else i18np(
                "Written until then: {done} of {n} settings file",
                "Written until then: {done} of {n} settings files",
                result.planned_config_files,
                done=len(written),
            )
        )
        say(said + (f" ({', '.join(written)})" if written else ""))
        if result.planned_data_files:
            say(
                i18np(
                    "Of the other files: {done} of {n}",
                    "Of the other files: {done} of {n}",
                    result.planned_data_files,
                    done=result.data_files,
                )
            )
        if count := result.favorites_changed:
            say(i18n("Launcher favorites changed: {count}", count=count))
        say(i18n("Their previous versions: {path}", path=result.backup))
        say(
            "  "
            + (
                i18n("(keepsake undo finishes it, keepsake undo with this folder takes it back)")
                if command == "undo"
                else i18n("(keepsake undo puts them back, stopped.json lists what was written)")
            )
        )
    for warning in result.warnings:
        say(_warning(warning, sys.stderr))


# -- layout -------------------------------------------------------------------------------


def _layout_show(args: argparse.Namespace) -> int:
    if args.archive:
        with archive.Archive(Path(args.archive)) as source:
            entries = operations.layout_entries(source)
    else:
        entries = operations.layout_entries(None)

    if args.json:
        _print_json("layout", {"entries": entries})
        return EXIT_OK
    panel, desktop = i18nc("on a screen", "panel"), i18nc("on a screen", "desktop")
    width = max(len(panel), len(desktop))
    edges = max(len(layout_edit.edge_name(edge)) for edge in layout_edit.EDGES)
    last = object()
    for entry in entries:
        if entry["screen"] != last:
            last = entry["screen"]
            screen = i18n("screen {number}", number=entry["screen"])
            name = f": {entry['screen_name']}" if entry.get("screen_name") else ""
            missing = f"  ({i18n('not present on this system')})"
            line = style.headline(f"{screen}{name}")
            print(line + (style.faint(missing) if entry["screen_present"] is False else ""))
        widgets = ", ".join(f"{_short(w['plugin'])} #{w['id']}" for w in entry["widgets"])
        if entry["kind"] == "panel":
            edge = layout_edit.edge_name(entry["edge"] or "")
            print(
                f"  {panel:<{width}} #{entry['id']:<4} {edge:<{edges}} {widgets or i18n('(empty)')}"
            )
        else:
            details = []
            if entry.get("activity"):
                details.append(i18n("activity {name}", name=entry["activity"]))
            if entry.get("wallpaper"):
                details.append(i18n("wallpaper {name}", name=entry["wallpaper"]))
            print(f"  {desktop:<{width}} #{entry['id']:<4} {', '.join(details)}")
            if widgets:
                print(" " * (width + 9) + i18n("widgets: {names}", names=widgets))
    return EXIT_OK


def _short(plugin: str | None) -> str:
    return (plugin or "?").removeprefix("org.kde.plasma.")


def _layout_restore(args: argparse.Namespace) -> int:
    if args.panel and args.screen is None:
        return _fail(args, i18n("--panel needs --screen"))
    if args.widget and args.to_panel is None and args.to_desktop is None:
        return _fail(args, i18n("--widget needs --to-panel or --to-desktop"))

    with archive.Archive(Path(args.archive)) as source:
        change = operations.prepare_layout_change(
            source,
            panel=args.panel,
            screen=args.screen,
            edge=args.edge,
            widget=args.widget,
            to_panel=args.to_panel,
            to_desktop=args.to_desktop,
        )

    preview = change.build()  # checks the request before anything is touched
    if args.dry_run:
        if args.json:
            _print_json("layout-plan", {"summary": preview.summary})
        else:
            print(i18n("Would add: {what}", what=preview.summary))
        return EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty() or args.json:
            return _fail(args, i18n("use --yes to change the layout without confirmation"))
        print(style.headline(i18n("About to add: {what}", what=preview.summary)))
        if not _agreed(i18n("Apply?")):
            print(style.headline(i18n("Nothing was changed.")))
            return EXIT_OK

    summary, result = operations.apply_layout_change(change, reload=not args.no_reload)
    if args.json:
        args.beside_result = {"summary": summary}
        _print_result_json(args, result)
    else:
        print(style.headline(i18n("Added: {what}", what=summary)))
        print(i18n("The layout before: {path} (keepsake undo puts it back)", path=result.backup))
        for warning in result.warnings:
            print(_warning(warning))
    return EXIT_OK
