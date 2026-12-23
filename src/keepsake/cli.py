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
from typing import Any

from keepsake import (
    __version__,
    apply,
    archive,
    i18n,
    layout_edit,
    manifest,
    operations,
    paths,
    plasma,
    running,
    store,
    undo,
)
from keepsake import compare as comparing
from keepsake import plan as planning
from keepsake.kconfig.escape import PRINTABLE_ERRORS
from keepsake.selection import UnknownCategoryError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130  # as shells report Ctrl+C


def main(argv: Sequence[str] | None = None) -> int:
    i18n.start()  # before the parser, as it has the help texts
    args = _parser().parse_args(argv)
    if getattr(args, "json", False):
        i18n.use([])  # for programs, so the same in every language
    # Settings may hold bytes that are not UTF-8; they are printed as \xNN, not a crash.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors=PRINTABLE_ERRORS)
    try:
        return args.handler(args)
    except running.RestoreError as error:
        if getattr(args, "json", False):
            print(json.dumps(operations.result_report(error.result), indent=2))
        _print_stopped(error, args.command)
        return EXIT_INTERRUPTED if error.interrupted else EXIT_ERROR
    except (
        manifest.ManifestError,
        archive.ArchiveError,
        layout_edit.LayoutEditError,
        UnknownCategoryError,
        OSError,
    ) as error:
        print(f"keepsake: {running.describe(error)}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("keepsake: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keepsake",
        description="A keepsake box for your Plasma desktop. Back up your settings, compare "
        "them, and restore them when you need to.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument(
        "--plasma",
        type=int,
        metavar="N",
        help="Plasma major version of the manifest (default: the installed one, "
        f"or {manifest.DEFAULT_PLASMA})",
    )

    commands = parser.add_subparsers(
        title="commands", dest="command", metavar="<command>", required=True
    )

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
    cmd.add_argument(
        "--bundle-store",
        action="store_true",
        help="also store the files of things installed from the KDE Store, so a restore "
        "can install them without the store (by default they are saved as references)",
    )
    cmd.set_defaults(handler=_save)

    cmd = commands.add_parser(
        "diff", parents=[common], help="show key by key what a restore would change"
    )
    cmd.add_argument("archive", help="archive file to compare against")
    cmd.add_argument(
        "--base",
        metavar="ARCHIVE",
        help="compare with this other backup instead of the running system: what differs "
        "from it in ARCHIVE",
    )
    cmd.add_argument("-c", "--category", action="append", help="only this category (repeatable)")
    _add_missing_screens(cmd)
    cmd.set_defaults(handler=_diff)

    cmd = commands.add_parser("restore", parents=[common], help="restore settings from an archive")
    cmd.add_argument("archive", help="archive file to restore from")
    cmd.add_argument("-c", "--category", action="append", help="only this category (repeatable)")
    cmd.add_argument("-n", "--dry-run", action="store_true", help="only print the restore plan")
    cmd.add_argument(
        "--changed-defaults",
        choices=["ask", "keep", "adopt"],
        default="ask",
        help="where you used a default that differs on this system: keep the old "
        "behaviour, adopt the new default, or ask for each (default)",
    )
    _add_missing_screens(cmd)
    cmd.add_argument(
        "--store",
        choices=["ask", "install", "list", "skip"],
        help="things from the KDE Store this system lacks: ask whether to install those "
        "bundled in the archive and to open the others in Discover (default in a "
        "terminal); install the bundled ones without asking; only list them (default "
        "otherwise); or leave them out",
    )
    cmd.add_argument("-y", "--yes", action="store_true", help="apply without asking")
    cmd.add_argument(
        "--allow-newer",
        action="store_true",
        help="with --yes: restore a backup from a newer Plasma than this system's, whose "
        "settings Plasma cannot convert back",
    )
    cmd.add_argument(
        "--no-reload",
        action="store_true",
        help="only write files; do not stop the Plasma shell or notify running applications",
    )
    cmd.set_defaults(handler=_restore)

    cmd = commands.add_parser(
        "undo",
        parents=[common],
        help="undo a restore, a layout change or an undo: put back what it changed",
    )
    cmd.add_argument(
        "backup",
        nargs="?",
        help="its backup folder in ~/.local/state/keepsake/backups (default: the latest)",
    )
    cmd.add_argument("-n", "--dry-run", action="store_true", help="only show what would change")
    cmd.add_argument("-y", "--yes", action="store_true", help="undo without asking")
    cmd.add_argument(
        "--no-reload",
        action="store_true",
        help="only write files; do not stop the Plasma shell or notify running applications",
    )
    cmd.set_defaults(handler=_undo)

    cmd = commands.add_parser("layout", help="show desktops and panels, restore single ones")
    actions = cmd.add_subparsers(title="actions", metavar="<action>", required=True)

    show = actions.add_parser(
        "show", parents=[common], help="list desktops, panels and their widgets"
    )
    show.add_argument("archive", nargs="?", help="an archive (default: the current layout)")
    show.set_defaults(handler=_layout_show)

    take = actions.add_parser(
        "restore", parents=[common], help="add one panel or widget from an archive"
    )
    take.add_argument("archive", help="archive file to take it from")
    what = take.add_mutually_exclusive_group(required=True)
    what.add_argument("--panel", metavar="ID", help="a panel, with all its widgets")
    what.add_argument("--widget", metavar="ID", help="a single widget")
    take.add_argument("--screen", type=int, metavar="N", help="screen for --panel")
    take.add_argument("--edge", choices=list(layout_edit.EDGES), help="edge for --panel")
    take.add_argument("--to-panel", metavar="ID", help="current panel for --widget")
    take.add_argument("--to-desktop", type=int, metavar="N", help="desktop of screen N")
    take.add_argument("-n", "--dry-run", action="store_true", help="only say what would happen")
    take.add_argument("-y", "--yes", action="store_true", help="apply without asking")
    take.add_argument(
        "--no-reload", action="store_true", help="only write; do not stop the Plasma shell"
    )
    take.set_defaults(handler=_layout_restore)

    return parser


def _add_missing_screens(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "--missing-screens",
        choices=["keep", "drop"],
        default="keep",
        help="desktops and panels of screens this system does not have: keep them for when "
        "such a screen is connected (default), or drop them",
    )


def _categories(args: argparse.Namespace) -> int:
    loaded = manifest.load_builtin(operations.manifest_version(args.plasma, plasma.version()))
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
    job = operations.prepare_save(
        args.category, bundle_store=args.bundle_store, plasma_major=args.plasma
    )
    target = operations.archive_path(args.archive)
    if job.empty:
        print("keepsake: nothing to save", file=sys.stderr)
        return EXIT_ERROR
    if not args.dry_run:
        operations.write_save(job, target, force=args.force)

    summary = operations.save_summary(job)
    if args.json:
        payload = {"archive": None if args.dry_run else str(target), "dry_run": args.dry_run}
        print(json.dumps({**payload, **summary}, indent=2))
        return EXIT_OK
    _print_save_report(summary["categories"])
    print(f"Defaults recorded for {_plural(job.default_count, 'key')} in scope.")
    if job.favourites:
        print(f"Launcher favourites: {len(job.favourites)} saved.")
    if job.from_store and not args.bundle_store:
        left_out = summary["store_files_left_out"]
        files = f" ({_plural(left_out, 'file')} left out)" if left_out else ""
        print(
            f"KDE Store: {_plural(len(job.from_store), 'entry', 'entries')} "
            f"saved as references{files}."
        )
    elif job.from_store:
        print(
            f"KDE Store: {_plural(len(job.bundles), 'entry', 'entries')} saved with their files"
            + (f", {len(job.unbundled)} as references only:" if job.unbundled else ".")
        )
        for item, reason in job.unbundled:
            print(f"  {item.name}: {reason}")
    if job.designs_outside:
        print("In use, but not in the backup, as they are not among your own files:")
        for design in job.designs_outside:
            print(f"  {design.kind} “{design.name}” ({design.path})")
        print(
            "  On a new system, install them before restoring, usually from the packages "
            "of your distribution."
        )
    if args.dry_run:
        print("Dry run: nothing was written.")
    else:
        print(f"Saved to {target} ({operations.size_text(target.stat().st_size)}).")
    return EXIT_OK


def _print_save_report(report: dict[str, Any]) -> None:
    for name, content in report.items():
        print(name)
        rows: list[tuple[str, str, str]] = []
        for file, groups in content["config"].items():
            rows.append(("config", file, _plural(len(groups), "group")))
        for path, info in content["data"].items():
            details = f"{_plural(info['files'], 'file')}, {operations.size_text(info['size'])}"
            rows.append(("data", path, details))
        for path, reason in content["skipped"].items():
            rows.append(("skipped", path, reason))
        width = max(len(row[1]) for row in rows)
        for kind, path, details in rows:
            print(f"  {kind:<8}{path:<{width}}  {details}")


def _plural(count: int, word: str, plural: str | None = None) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {plural or word + 's'}"


# -- diff and restore ---------------------------------------------------------------------


def _compute_plan(
    args: argparse.Namespace, source: archive.Archive
) -> tuple[planning.Plan, str | None]:
    """The restore plan, and the Plasma version of this system."""
    return operations.compute_plan(
        source,
        categories=args.category,
        missing_screens=args.missing_screens,
        plasma_major=args.plasma,
    )


def _diff(args: argparse.Namespace) -> int:
    if args.base:
        return _diff_archives(args)
    with archive.Archive(Path(args.archive)) as source:
        plan, here = _compute_plan(args, source)
        if args.json:
            print(json.dumps(operations.plan_report(plan, source, here), indent=2))
        else:
            _print_plan(plan, source, detail=True, here=here)
    return EXIT_OK


def _diff_archives(args: argparse.Namespace) -> int:
    with archive.Archive(Path(args.archive)) as source, archive.Archive(Path(args.base)) as base:
        found = comparing.compare(source, base, args.category)
        if args.json:
            print(json.dumps(operations.comparison_report(found, source, base), indent=2))
            return EXIT_OK
        _print_plan(found.plan, source, detail=True, base=base)
        if found.only_in_base:
            print(f"Only in the base backup: {', '.join(found.only_in_base)}")
        if found.store_only_in_base:
            names = ", ".join(i.name for i in found.store_only_in_base)
            print(f"KDE Store, only in the base backup: {names}")
    return EXIT_OK


def _restore(args: argparse.Namespace) -> int:
    interactive = sys.stdin.isatty() and not args.json
    with archive.Archive(Path(args.archive)) as source:
        plan, here = _compute_plan(args, source)
        if args.changed_defaults != "ask":
            for decision in plan.decisions:
                decision.choice = args.changed_defaults

        if args.dry_run:
            if args.json:
                print(json.dumps(operations.plan_report(plan, source, here), indent=2))
            else:
                _print_plan(plan, source, detail=False, here=here)
                print("Dry run: nothing was changed.")
            return EXIT_OK

        if plan.is_empty():
            print("Nothing to restore: this system already matches the archive.")
            return EXIT_OK

        if not args.json:
            _print_plan(plan, source, detail=False, here=here)
        newer = plasma.relation(source.meta.get("plasma"), here) == "newer"
        if newer and args.yes and not args.allow_newer:
            print(
                "keepsake: the backup comes from a newer Plasma than this system; "
                "use --allow-newer to restore it anyway",
                file=sys.stderr,
            )
            return EXIT_ERROR
        if plan.open_decisions:
            if not interactive:
                print(
                    f"keepsake: {_plural(len(plan.open_decisions), 'changed default')} "
                    "need a decision; use --changed-defaults=keep or =adopt",
                    file=sys.stderr,
                )
                return EXIT_ERROR
            _ask_decisions(plan)
        mode = args.store or ("ask" if interactive else "list")
        install, declined = _store_install(plan, mode, as_json=args.json)
        for entry in install:
            entry.install = True
        if not args.yes and (plan.writes_files() or install):
            if not interactive:
                print("keepsake: use --yes to restore without confirmation", file=sys.stderr)
                return EXIT_ERROR
            if input("Apply these changes? [y/N] ").strip().lower() not in ("y", "yes"):
                print("Nothing was changed.")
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

    if result is not None:
        if args.json:
            print(json.dumps(operations.result_report(result), indent=2))
        else:
            _print_result(result)
    _store_step(plan, mode, args.json, declined)
    return EXIT_OK


def _undo(args: argparse.Namespace) -> int:
    if args.backup:
        folder = Path(args.backup)
        if not folder.is_dir():
            print(f"keepsake: {folder}: not a backup folder", file=sys.stderr)
            return EXIT_ERROR
        plan = undo.plan_undo(folder, Path.home())
    else:
        plan = undo.plan_latest_undo(paths.state_home(), Path.home())
        if plan is None:
            print("keepsake: nothing to undo: no restore was made here", file=sys.stderr)
            return EXIT_ERROR
    if args.json and (args.dry_run or plan.empty()):
        print(json.dumps(operations.undo_report(plan), indent=2))
        return EXIT_OK
    if not args.json:
        _print_undo(plan)
    if plan.empty():
        if not args.json:
            print("Nothing to undo: what it changed is gone or was never written.")
        return EXIT_OK
    if args.dry_run:
        print("Dry run: nothing was changed.")
        return EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty() or args.json:
            print("keepsake: use --yes to undo without confirmation", file=sys.stderr)
            return EXIT_ERROR
        question = "Bring it back?" if undo.about(plan.folder)[1] else "Undo it?"
        if input(f"{question} [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing was changed.")
            return EXIT_OK
    result = undo.undo(
        plan,
        paths.state_home(),
        data_home=paths.data_home(),
        reload=not args.no_reload,
        progress=_progress(sys.stdout.isatty() and not args.json),
    )
    if args.json:
        print(json.dumps(operations.result_report(result), indent=2))
        return EXIT_OK
    print(
        f"Put back {_plural(len(result.config_files), 'file')}"
        + (
            f", took away {_plural(len(result.removed), 'file or folder', 'files or folders')}."
            if result.removed
            else "."
        )
    )
    if result.favourites_changed:
        print(f"Launcher favourites changed back: {result.favourites_changed}")
    print(f"The state before this undo: {result.backup} (keepsake undo takes it back)")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    print(operations.login_note(result))
    return EXIT_OK


UNDO_LISTED = 20
"""Paths of each kind that undo lists before it only counts the rest."""


def _print_undo(plan: undo.UndoPlan) -> None:
    def title(folder: Path) -> str:
        made = operations.backup_time(folder)
        when = made.strftime("%Y-%m-%d %H:%M:%S") if made else folder.name
        return f"{operations.undo_kind(folder)} {when}"

    about, brings_back = undo.about(plan.folder)
    if brings_back:
        print(f"Bringing back {title(about)}, by undoing {title(plan.folder)}")
    else:
        print(f"Undoing {title(about)}")
    print(f"Its backup: {plan.folder}")
    home = Path.home()

    def shown(path: Path) -> str:
        return "~/" + str(path.relative_to(home)) if path.is_relative_to(home) else str(path)

    for heading, found in (
        ("Put back as it was", [target for _, target in plan.put_back]),
        ("Taken away again (moved into the new backup)", plan.remove),
        ("Left in place, added since the restore", plan.left),
    ):
        if found:
            print(f"{heading}:")
            for path in found[:UNDO_LISTED]:
                print(f"  {shown(path)}")
            if len(found) > UNDO_LISTED:
                print(f"  … and {len(found) - UNDO_LISTED} more")
    if plan.favourites and (plan.favourites["added"] or plan.favourites["removed"]):
        added, removed = len(plan.favourites["added"]), len(plan.favourites["removed"])
        print(f"Launcher favourites: {added} unlinked again, {removed} linked again")
    if plan.outside:
        print("Cannot be put back, their folders outside your home folder are gone:")
        for path in plan.outside:
            print(f"  {path}")
    later = undo.later_changes(plan, paths.state_home())
    if later:
        print("Some of these files were changed again since; that goes as well, from:")
        for folder in later:
            print(f"  {title(folder)}")
    for warning in plan.warnings:
        print(f"Warning: {warning}")


def _progress(visible: bool) -> running.Progress:
    """Print each step once; in a terminal, count written files on one line."""
    last = [""]

    def show(step: running.Step, done: int, total: int, detail: str = "") -> None:
        if not visible:
            return
        text = f"{step.label} {detail}".strip()
        if total and step is running.Step.FILES:
            end = "\n" if done + 250 >= total else ""
            print(f"\r{text}: {done} of {total}", end=end, flush=True)
        elif text != last[0]:
            print(f"{text} …", flush=True)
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
        print("The archive contains these things from the KDE Store, missing here:")
        for entry in plain:
            code = " (contains code)" if entry.executables else ""
            print(f"  {entry.item.name}{code}")
        if input("Install them from the archive? [y/N] ").strip().lower() in ("y", "yes"):
            chosen += plain
        else:
            declined += [e.item for e in plain]
    for entry in scripted:
        assert entry.command is not None
        print()
        print(f"{entry.item.name!r} is installed by running its installer on the saved files:")
        print(f"  {shlex.join(entry.command)}")
        if input("Install it this way? [y/N] ").strip().lower() in ("y", "yes"):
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
        how = (
            "in Discover (plasma-discover <url>) or on the web"
            if store.discover()
            else "on the web"
        )
        print(f"Install these from the KDE Store, {how}:")
        for item in missing:
            print(f"  {item.name}: {item.url}  {item.web_url}")
        return
    print(f"{_plural(len(missing), 'entry', 'entries')} from the KDE Store not installed here.")
    for item in missing:
        answer = input(f"Show {item.name!r} in Discover? [Y/n/q] ").strip().lower()
        if answer in ("q", "quit"):
            break
        if answer in ("", "y", "yes") and not store.open_in_discover(item):
            print(f"  could not open Discover; install it from {item.web_url}")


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
    print("Some defaults have changed. You had left these settings at the old one:")
    for decision in plan.open_decisions:
        title, old, new = _in_words(decision)
        print(f"\n  {title}")
        print(f"    as before:   {old}")
        print(f"    new default: {new}")
        while True:
            answer = input("    [k]eep it as before or [a]dopt the new default? ").strip()
            if answer.lower() in ("k", "keep"):
                decision.choice = "keep"
                break
            if answer.lower() in ("a", "adopt"):
                decision.choice = "adopt"
                break


def _print_plan(
    plan: planning.Plan,
    source: archive.Archive,
    *,
    detail: bool,
    here: str | None = None,
    base: archive.Archive | None = None,
) -> None:
    """Print a restore plan, or with ``base`` the comparison of two backups.

    ``here`` is the Plasma version of this system; it is not needed when comparing.
    """
    saved = source.meta.get("plasma") or "unknown"
    other = (
        f"base: archive from {base.meta.get('created', '?')}, "
        f"Plasma {base.meta.get('plasma') or 'unknown'}"
        if base is not None
        else f"this system: Plasma {here or 'unknown'}"
    )
    print(f"Archive from {source.meta.get('created', '?')}, Plasma {saved}; {other}")
    # Which Plasma the archive comes from only matters for restoring it on this system.
    if base is None and (note := operations.version_note(source.meta.get("plasma"), here)):
        warning = plasma.relation(source.meta.get("plasma"), here) == "newer"
        print(f"{'Warning: ' if warning else ''}{note}")
    categories = dict.fromkeys([c.category for c in plan.config] + [d.category for d in plan.data])
    for category in categories:
        print(category)
        for config in (c for c in plan.config if c.category == category):
            summary = f"{_plural(len(config.changes), 'change')}, {config.unchanged} unchanged"
            if config.replacement is not None:
                summary += ", replaced as a whole"
            if config.home_rewritten:
                summary += f", {config.home_rewritten} home paths adjusted"
            print(f"  config  {config.file}: {summary}")
            if detail:
                for change in config.changes:
                    name = change.key + (f"[{change.locale}]" if change.locale else "")
                    print(
                        f"      [{']['.join(change.group)}] {name}: "
                        f"{_show(change.current)} -> {_show(change.target)}"
                    )
        for data in (d for d in plan.data if d.category == category):
            new = sum(w.status == "new" for w in data.writes)
            changed = len(data.writes) - new
            removed = f", {len(data.removed)} only in the base" if base is not None else ""
            print(
                f"  data    {data.path}: {new} new, {changed} changed, "
                f"{data.unchanged} unchanged{removed}"
            )
    if plan.decisions and base is not None:
        print("Left at the default in this archive; the base has another default:")
        for d in plan.decisions:
            old, new = _repr(d.old_default), _repr(d.new_default)
            print(f"  {d.file} [{d.group}] {d.key}: {old} (base: {new})")
    elif plan.decisions:
        print("Changed defaults of settings you had left as they were:")
        for d in plan.decisions:
            title, old, new = _in_words(d)
            chosen = {"keep": "as before: ", "adopt": "new default: "}
            print(f"  {title}")
            if d.choice:
                print(f"    {chosen[d.choice]}{old if d.choice == 'keep' else new}")
            else:
                print(f"    as before:   {old}")
                print(f"    new default: {new}")
            if detail:
                values = f"{_repr(d.old_default)} -> {_repr(d.new_default)}"
                print(f"    ({d.file} [{d.group}] {d.key}: {values})")
    if plan.favourites is not None:
        f = plan.favourites
        print(
            f"Launcher favourites: {len(f.add)} to add, {len(f.remove)} to remove, "
            f"{f.unchanged} unchanged"
        )
        if detail:
            for link in f.add:
                print(f"      + {link.resource}")
            for link in f.remove:
                print(f"      - {link.resource}")
    if plan.store:
        print("KDE Store:")
        for entry in plan.store:
            if base is not None:
                state = "in both" if entry.status == "installed" else "only in this archive"
                print(f"  {entry.item.name}: {state}")
                continue
            state = {
                "installed": "already installed",
                "bundled": f"in the archive ({_plural(len(entry.writes), 'file')} to write)",
                "missing": f"to install from {entry.item.url}",
            }[entry.status]
            if entry.command:
                state += f", then runs {Path(entry.command[0]).name}"
            print(f"  {entry.item.name}: {state}")
            if entry.reason:
                print(f"    files in the archive not used: {entry.reason}")
    if plan.migrations is not None and plan.migrations.count:
        m = plan.migrations
        parts = [f"{len(ids)} from {name}" for name, ids in m.kconf_update.items()]
        if m.shell:
            parts.append(f"{len(m.shell)} layout scripts of the Plasma shell")
        print(f"Migrations the backup missed, run again: {', '.join(parts)}")
    if plan.notes:
        print("Layout:")
        for note in plan.notes:
            print(f"  {'Warning: ' if note.warning else ''}{note.text}")
    if plan.missing_apps:
        print("Launchers that will not work here:")
        for missing in plan.missing_apps:
            print(f"  {missing.app} ({missing.reason}): {', '.join(missing.places)}")
    if plan.missing_designs:
        print("Designs missing on this system (best install them before restoring):")
        for design in plan.missing_designs:
            print(f"  {design.kind} “{design.name}”, used by {' and '.join(design.used_by)}")
            print(f"    {design.effect}")
            if design.store:
                print(f"    It is part of the KDE Store entry “{design.store}” of this backup.")
    if plan.skipped:
        print("Skipped:")
        for s in plan.skipped:
            print(f"  {s.category}: {s.path or '(all)'}: {s.reason}")


def _show(value: str | None) -> str:
    return "(not set)" if value is None else _repr(value)


def _print_result(result: running.Result) -> None:
    print(
        f"Restored {_plural(len(result.config_files), 'config file')} and "
        f"{_plural(result.data_files, 'asset file')}."
    )
    if result.migrations_run:
        print(f"Migrations run again on the restored settings: {result.migrations_run}")
    if result.favourites_changed:
        print(f"Launcher favourites changed: {result.favourites_changed}")
    files_only = [n for n in result.store_installed if n not in result.installers_started]
    if files_only:
        print(f"Installed from the archive: {', '.join(files_only)}")
    if result.installers_started:
        print(f"Installers started for: {', '.join(result.installers_started)}")
        print(
            "  They run in windows of their own, which can take a moment to appear; "
            "follow and close each one."
        )
    print(f"Previous versions of changed files: {result.backup}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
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

    what = "layout change" if command == "layout" else command
    say(f"keepsake: the {what} stopped: {error}")
    written = result.config_files
    if not (written or result.data_files or result.removed or result.favourites_changed):
        say("Nothing was changed.")
    else:
        files = f", {result.data_files} of {result.planned_data_files} other files"
        # An undo does not tell settings and other files apart.
        kind = "files" if command == "undo" else "config files"
        say(
            f"Written until then: {len(written)} of {result.planned_config_files} {kind}"
            + (f" ({', '.join(written)})" if written else "")
            + (files if result.planned_data_files else "")
            + "."
        )
        if result.favourites_changed:
            say(f"Launcher favourites changed: {result.favourites_changed}")
        say(f"Their previous versions: {result.backup}")
        if command == "undo":
            say("  (keepsake undo finishes it; keepsake undo with this folder takes it back)")
        else:
            say("  (keepsake undo puts them back; stopped.json lists what was written)")
    for warning in result.warnings:
        say(f"Warning: {warning}")


# -- layout -------------------------------------------------------------------------------


def _layout_show(args: argparse.Namespace) -> int:
    if args.archive:
        with archive.Archive(Path(args.archive)) as source:
            entries = operations.layout_entries(source)
    else:
        entries = operations.layout_entries(None)

    if args.json:
        print(json.dumps(entries, indent=2))
        return EXIT_OK
    last = object()
    for entry in entries:
        if entry["screen"] != last:
            last = entry["screen"]
            name = f": {entry['screen_name']}" if entry.get("screen_name") else ""
            missing = "  (not present on this system)" if entry["screen_present"] is False else ""
            print(f"screen {entry['screen']}{name}{missing}")
        widgets = ", ".join(f"{_short(w['plugin'])} #{w['id']}" for w in entry["widgets"])
        if entry["kind"] == "panel":
            print(f"  panel   #{entry['id']:<4} {entry['edge'] or '':<7} {widgets or '(empty)'}")
        else:
            details = []
            if entry.get("activity"):
                details.append(f"activity {entry['activity']}")
            if entry.get("wallpaper"):
                details.append(f"wallpaper {entry['wallpaper']}")
            print(f"  desktop #{entry['id']:<4} {', '.join(details)}")
            if widgets:
                print(f"               widgets: {widgets}")
    return EXIT_OK


def _short(plugin: str | None) -> str:
    return (plugin or "?").removeprefix("org.kde.plasma.")


def _layout_restore(args: argparse.Namespace) -> int:
    if args.panel and args.screen is None:
        print("keepsake: --panel needs --screen", file=sys.stderr)
        return EXIT_ERROR
    if args.widget and args.to_panel is None and args.to_desktop is None:
        print("keepsake: --widget needs --to-panel or --to-desktop", file=sys.stderr)
        return EXIT_ERROR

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
        print(
            f"Would add {preview.summary}."
            if not args.json
            else json.dumps({"summary": preview.summary, "dry_run": True})
        )
        return EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty() or args.json:
            print("keepsake: use --yes to change the layout without confirmation", file=sys.stderr)
            return EXIT_ERROR
        print(f"About to add {preview.summary}.")
        if input("Apply? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing was changed.")
            return EXIT_OK

    summary, result = operations.apply_layout_change(change, reload=not args.no_reload)
    if args.json:
        print(json.dumps({"summary": summary, **operations.result_report(result)}, indent=2))
    else:
        print(f"Added {summary}.")
        print(f"The layout before: {result.backup} (keepsake undo puts it back)")
        for warning in result.warnings:
            print(f"Warning: {warning}")
    return EXIT_OK
