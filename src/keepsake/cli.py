"""Command line interface.

Exit codes: 0 success, 1 error, 2 invalid usage (argparse).
"""

import argparse
import json
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from keepsake import (
    __version__,
    apply,
    archive,
    defaults,
    favourites,
    layout,
    layout_edit,
    manifest,
    paths,
    plasma,
    store,
)
from keepsake import plan as planning
from keepsake.kconfig import KConfigFile
from keepsake.selection import Selection, UnknownCategoryError, select

EXIT_OK = 0
EXIT_ERROR = 1

DEFAULT_PLASMA = 6


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except (
        manifest.ManifestError,
        archive.ArchiveError,
        layout_edit.LayoutEditError,
        UnknownCategoryError,
        OSError,
    ) as error:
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
        "--no-reload",
        action="store_true",
        help="only write files; do not stop the Plasma shell or notify running applications",
    )
    cmd.set_defaults(handler=_restore)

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
    from_store = store.installed(paths.data_home(), Path.home())
    store_paths = frozenset(store.data_paths(from_store, paths.data_home(), Path.home()))
    bundles, unbundled = _bundles(from_store) if args.bundle_store else ([], [])
    selection = select(loaded, paths.config_home(), paths.data_home(), args.category, store_paths)

    target = Path(args.archive)
    if not target.name.endswith(".tar.gz"):
        target = target.with_name(target.name + archive.SUFFIX)

    if not selection.config and not selection.data:
        print("keepsake: nothing to save", file=sys.stderr)
        return EXIT_ERROR

    # Launcher favourites go with the panels; None when there is no database to read.
    saved_favourites = (
        favourites.read(paths.data_home())
        if any(c.file == layout.LAYOUT for c in selection.config)
        else None
    )
    old_defaults = defaults.relevant(defaults.load(paths.data_dirs()), selection)
    default_count = sum(len(keys) for groups in old_defaults.values() for keys in groups.values())

    if not args.dry_run:
        meta = archive.metadata(
            selection,
            manifest_plasma=manifest_version,
            plasma=detected,
            screens=plasma.screens(),
            activities=plasma.activities(paths.config_home()),
        )
        archive.write(
            target,
            selection,
            meta,
            old_defaults,
            store=[item.to_json() for item in from_store],
            bundles=bundles,
            favourites=None
            if saved_favourites is None
            else [link.to_json() for link in saved_favourites],
            force=args.force,
        )

    report = _save_report(selection)
    if args.json:
        payload = {
            "archive": None if args.dry_run else str(target),
            "dry_run": args.dry_run,
            "plasma": detected,
            "manifest": manifest_version,
            "defaults": default_count,
            "favourites": None if saved_favourites is None else len(saved_favourites),
            "store": [
                {
                    "name": i.name,
                    "url": i.url,
                    "web": i.web_url,
                    "bundled": any(b is i for b, _ in bundles),
                }
                for i in from_store
            ],
            "store_not_bundled": {i.name: reason for i, reason in unbundled},
            "categories": report,
        }
        print(json.dumps(payload, indent=2))
    else:
        _print_save_report(report)
        print(f"Defaults recorded for {_plural(default_count, 'key')} in scope.")
        if saved_favourites:
            print(f"Launcher favourites: {len(saved_favourites)} saved.")
        if from_store and not args.bundle_store:
            left_out = sum(d.referenced for d in selection.data)
            files = f" ({_plural(left_out, 'file')} left out)" if left_out else ""
            print(
                f"KDE Store: {_plural(len(from_store), 'entry', 'entries')} "
                f"saved as references{files}."
            )
        elif from_store:
            print(
                f"KDE Store: {_plural(len(bundles), 'entry', 'entries')} saved with their files"
                + (f", {len(unbundled)} as references only:" if unbundled else ".")
            )
            for item, reason in unbundled:
                print(f"  {item.name}: {reason}")
        if args.dry_run:
            print("Dry run: nothing was written.")
        else:
            print(f"Saved to {target} ({_size(target.stat().st_size)}).")
    return EXIT_OK


def _bundles(
    items: list[store.StoreItem],
) -> tuple[list[tuple[store.StoreItem, list[Path]]], list[tuple[store.StoreItem, str]]]:
    """Which store entries can be bundled: those a restore can install by copying."""
    home, data_home, data_dirs = Path.home(), paths.data_home(), paths.data_dirs()
    bundles, unbundled = [], []
    for item in items:
        root, reason = store.install_root(item.knsrc, data_dirs, data_home, home)
        if root is not None and not all(store.inside(p, root, home) for p in item.installed):
            reason = "installed outside its usual folder"
        if root is None or reason:
            unbundled.append((item, reason))
        else:
            bundles.append((item, store.bundle_sources(item, home)))
    return bundles, unbundled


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


def _plural(count: int, word: str, plural: str | None = None) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {plural or word + 's'}"


def _size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


# -- diff and restore ---------------------------------------------------------------------


def _compute_plan(args: argparse.Namespace, source: archive.Archive) -> planning.Plan:
    detected = plasma.version()
    loaded = manifest.load_builtin(_manifest_version(args, detected))
    plan = planning.compute(
        source,
        loaded,
        paths.config_home(),
        paths.data_home(),
        defaults.load(paths.data_dirs()),
        args.category,
        system=layout.System(
            screens=plasma.screens(), activities=plasma.activities(paths.config_home())
        ),
        missing_screens=args.missing_screens,
        installed_store=store.installed(paths.data_home(), Path.home()),
        data_dirs=paths.data_dirs(),
    )
    args.detected_plasma = detected
    return plan


def _diff(args: argparse.Namespace) -> int:
    with archive.Archive(Path(args.archive)) as source:
        plan = _compute_plan(args, source)
        if args.json:
            print(json.dumps(_plan_json(plan, source, args), indent=2))
        else:
            _print_plan(plan, source, args, detail=True)
    return EXIT_OK


def _restore(args: argparse.Namespace) -> int:
    interactive = sys.stdin.isatty() and not args.json
    with archive.Archive(Path(args.archive)) as source:
        plan = _compute_plan(args, source)
        if args.changed_defaults != "ask":
            for decision in plan.decisions:
                decision.choice = args.changed_defaults

        if args.dry_run:
            if args.json:
                print(json.dumps(_plan_json(plan, source, args), indent=2))
            else:
                _print_plan(plan, source, args, detail=False)
                print("Dry run: nothing was changed.")
            return EXIT_OK

        if plan.is_empty():
            print("Nothing to restore: this system already matches the archive.")
            return EXIT_OK

        if not args.json:
            _print_plan(plan, source, args, detail=False)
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
                install=install,
                data_home=paths.data_home(),
            )
            if plan.writes_files() or install
            else None
        )

    if result is not None:
        if args.json:
            print(json.dumps(_result_json(result), indent=2))
        else:
            _print_result(result)
    _store_step(plan, mode, args.json, declined)
    return EXIT_OK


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


def _ask_decisions(plan: planning.Plan) -> None:
    print()
    print("Some defaults differ on this system. You used the old default for these keys:")
    for decision in plan.open_decisions:
        print(f"  {decision.file} [{decision.group}] {decision.key}")
        print(f"    old default: {decision.old_default!r}   new default: {decision.new_default!r}")
        while True:
            answer = input("    [k]eep the old behaviour or [a]dopt the new default? ").strip()
            if answer.lower() in ("k", "keep"):
                decision.choice = "keep"
                break
            if answer.lower() in ("a", "adopt"):
                decision.choice = "adopt"
                break


def _plan_json(plan: planning.Plan, source: archive.Archive, args: argparse.Namespace) -> dict:
    return {
        "archive": {
            "plasma": source.meta.get("plasma"),
            "created": source.meta.get("created"),
        },
        "plasma": args.detected_plasma,
        "config": [
            {
                "category": c.category,
                "file": c.file,
                "unchanged": c.unchanged,
                "home_rewritten": c.home_rewritten,
                "changes": [
                    {
                        "group": list(k.group),
                        "key": k.key,
                        "locale": k.locale,
                        "from": k.current,
                        "to": k.target,
                    }
                    for k in c.changes
                ],
            }
            for c in plan.config
        ],
        "decisions": [
            {
                "category": d.category,
                "file": d.file,
                "group": d.group,
                "key": d.key,
                "current": d.current,
                "old_default": d.old_default,
                "new_default": d.new_default,
                "choice": d.choice,
            }
            for d in plan.decisions
        ],
        "data": [
            {
                "category": d.category,
                "path": d.path,
                "new": sum(w.status == "new" for w in d.writes),
                "changed": sum(w.status == "changed" for w in d.writes),
                "unchanged": d.unchanged,
            }
            for d in plan.data
        ],
        "notes": plan.notes,
        "favourites": None
        if plan.favourites is None
        else {
            "add": [link.to_json() for link in plan.favourites.add],
            "remove": [link.to_json() for link in plan.favourites.remove],
            "unchanged": plan.favourites.unchanged,
        },
        "missing_apps": [
            {"app": m.app, "reason": m.reason, "places": m.places} for m in plan.missing_apps
        ],
        "store": [
            {
                "name": e.item.name,
                "url": e.item.url,
                "web": e.item.web_url,
                "status": e.status,
                "reason": e.reason,
                "files": len(e.writes),
                "installer": e.command,
            }
            for e in plan.store
        ],
        "skipped": [
            {"category": s.category, "path": s.path, "reason": s.reason} for s in plan.skipped
        ],
    }


def _print_plan(
    plan: planning.Plan, source: archive.Archive, args: argparse.Namespace, *, detail: bool
) -> None:
    saved = source.meta.get("plasma") or "unknown"
    print(
        f"Archive from {source.meta.get('created', '?')}, Plasma {saved}; "
        f"this system: Plasma {args.detected_plasma or 'unknown'}"
    )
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
            print(
                f"  data    {data.path}: {new} new, {changed} changed, {data.unchanged} unchanged"
            )
    if plan.decisions:
        print("Changed defaults (you used the default before):")
        for d in plan.decisions:
            choice = f"  -> {d.choice}" if d.choice else ""
            print(f"  {d.file} [{d.group}] {d.key}: {d.old_default!r} -> {d.new_default!r}{choice}")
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
    if plan.notes:
        print("Layout:")
        for note in plan.notes:
            print(f"  {note}")
    if plan.missing_apps:
        print("Launchers that will not work here:")
        for missing in plan.missing_apps:
            print(f"  {missing.app} ({missing.reason}): {', '.join(missing.places)}")
    if plan.skipped:
        print("Skipped:")
        for s in plan.skipped:
            print(f"  {s.category}: {s.path or '(all)'}: {s.reason}")


def _show(value: str | None) -> str:
    return "(not set)" if value is None else repr(value)


def _result_json(result: apply.Result) -> dict:
    return {
        "backup": str(result.backup),
        "config_files": result.config_files,
        "data_files": result.data_files,
        "store_installed": result.store_installed,
        "installers_started": result.installers_started,
        "favourites_changed": result.favourites_changed,
        "plasmashell_restarted": result.plasmashell_restarted,
        "kwin_reconfigured": result.kwin_reconfigured,
        "notified": result.notified,
        "warnings": result.warnings,
    }


def _print_result(result: apply.Result) -> None:
    print(
        f"Restored {_plural(len(result.config_files), 'config file')} and "
        f"{_plural(result.data_files, 'asset file')}."
    )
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
    print("Some changes only take effect after logging out and back in.")


# -- layout -------------------------------------------------------------------------------


def _saved_layout(source: archive.Archive) -> tuple[KConfigFile, KConfigFile]:
    found = {m.file: m.document for m in source.config}
    if layout.LAYOUT not in found:
        raise archive.ArchiveError("the archive has no panel layout (category panels)")
    return found[layout.LAYOUT], found.get(layout.SHELL, KConfigFile())


def _current(name: str) -> KConfigFile:
    path = paths.config_home() / name
    return KConfigFile.read(path) if path.is_file() else KConfigFile()


def _layout_show(args: argparse.Namespace) -> int:
    current_screens = plasma.screens()
    if args.archive:
        with archive.Archive(Path(args.archive)) as source:
            document, _ = _saved_layout(source)
            entries = layout.describe(
                document, source.meta.get("screens"), source.meta.get("activities")
            )
        for entry in entries:
            screen = entry["screen"]
            entry["screen_present"] = (
                None
                if current_screens is None or screen is None
                else 0 <= screen < len(current_screens)
            )
    else:
        entries = layout.describe(
            _current(layout.LAYOUT), current_screens, plasma.activities(paths.config_home())
        )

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
        saved_layout, saved_shell = _saved_layout(source)
    screens = plasma.screens()
    activities = plasma.activities(paths.config_home())
    activity = activities.get("current") or (
        next(iter(activities["ids"])) if len(activities["ids"]) == 1 else None
    )

    def build() -> layout_edit.Edit:
        current_layout, current_shell = _current(layout.LAYOUT), _current(layout.SHELL)
        if args.panel:
            return layout_edit.restore_panel(
                saved_layout,
                saved_shell,
                current_layout,
                current_shell,
                args.panel,
                args.screen,
                args.edge,
                None if screens is None else len(screens),
            )
        return layout_edit.restore_widget(
            saved_layout,
            current_layout,
            current_shell,
            args.widget,
            to_panel=args.to_panel,
            to_desktop=args.to_desktop,
            activity=activity,
        )

    preview = build()  # checks the request before anything is touched
    if args.dry_run:
        print(
            f"Would add: {preview.summary}."
            if not args.json
            else json.dumps({"summary": preview.summary, "dry_run": True})
        )
        return EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty() or args.json:
            print("keepsake: use --yes to change the layout without confirmation", file=sys.stderr)
            return EXIT_ERROR
        print(f"About to add: {preview.summary}.")
        if input("Apply? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing was changed.")
            return EXIT_OK

    targets = [paths.config_home() / layout.LAYOUT, paths.config_home() / layout.SHELL]
    summary: list[str] = []

    def write() -> dict[Path, bytes]:
        edit = build()  # again, on the files as the stopped shell left them
        summary.append(edit.summary)
        return {targets[0]: edit.layout.dump(), targets[1]: edit.shell.dump()}

    result = apply.edit_files(
        targets, write, paths.state_home(), reload=not args.no_reload, log={"edit": summary}
    )
    if args.json:
        print(json.dumps({"summary": summary[0], **_result_json(result)}, indent=2))
    else:
        print(f"Added: {summary[0]}.")
        print(f"Previous layout: {result.backup}")
        for warning in result.warnings:
            print(f"Warning: {warning}")
    return EXIT_OK
