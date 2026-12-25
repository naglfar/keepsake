"""Migrations a restored backup missed, run again.

Plasma brings old settings up to date in two ways, each run once per user:

- kconf_update scripts (``$XDG_DATA_DIRS/kconf_update/*.upd``), recorded per file in
  ``kconf_updaterc`` as ``[<file>.upd] done=<id>,<id>``;
- the Plasma shell's layout scripts (``…/contents/updates/*.js``), recorded in
  ``plasmashellrc`` as ``[Updates] performed=<path>,<path>``.

On a fresh system they have already run, on its default settings, by the time a backup
is restored. Settings from an older system then never get them: a Plasma 5 panel would
turn floating, because the migration that keeps it as it was ran before it arrived. So a
backup records what its system had done, and a restore runs again what the backup
missed: it takes those ids out of the records and runs ``kconf_update`` on their files
while the shell is stopped; the shell runs its layout scripts itself when it starts.

Only migrations of restored categories are run (the manifest names their files), as
many are written for old settings and would change fresh ones.
"""

import glob
import os
import shutil
import subprocess
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from keepsake import host
from keepsake.i18n import i18n
from keepsake.kconfig import KConfigFile
from keepsake.paths import through_links, to_disk

KCONF_UPDATERC = "kconf_updaterc"
SHELL = "plasmashellrc"
SHELL_UPDATES = ("Updates",)
BINARIES = (
    "/usr/lib/kf6/kconf_update",
    "/usr/lib64/kf6/kconf_update",
    "/usr/libexec/kf6/kconf_update",
    "/usr/lib/*/libexec/kf6/kconf_update",
    "/usr/lib/kf5/kconf_update",
    "/usr/lib64/kf5/kconf_update",
    "/usr/libexec/kf5/kconf_update",
    "/usr/lib/*/libexec/kf5/kconf_update",
)


def record(config_home: Path) -> dict[str, Any] | None:
    """What this system's migrations have done, for a backup's metadata; None if the files that
    say so cannot be read."""
    try:
        return _record(config_home)
    except OSError:
        return None


def _record(config_home: Path) -> dict[str, Any]:
    done: dict[str, list[str]] = {}
    path = config_home / KCONF_UPDATERC
    if path.is_file():
        document = KConfigFile.read(path)
        for group in document.groups():
            if len(group) == 1 and group[0].endswith(".upd"):
                ids = _list(document.get(group, "done"))
                if ids:
                    done[group[0]] = ids
    shell = config_home / SHELL
    performed = []
    if shell.is_file():
        performed = [
            os.path.basename(p)
            for p in _list(KConfigFile.read(shell).get(SHELL_UPDATES, "performed"))
        ]
    return {"kconf_update": done, "shell": performed}


@dataclass
class Missed:
    """Migrations a backup did not go through, among those of restored categories."""

    kconf_update: dict[str, list[str]] = field(default_factory=dict)
    """``.upd`` file name → ids."""
    files: dict[str, Path] = field(default_factory=dict)
    """``.upd`` file name → where it is installed."""
    shell: list[str] = field(default_factory=list)
    """File names of the shell's layout scripts."""
    unknown: bool = False
    """What the backup or this system went through is not known, as a file that says so could
    not be read."""
    owners: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    """``.upd`` file name and id → the categories it migrates, to drop it with them."""
    kconf_updaterc: Path | None = None
    plasmashellrc: Path | None = None

    @property
    def count(self) -> int:
        return sum(len(ids) for ids in self.kconf_update.values()) + len(self.shell)

    def without(self, excluded: Collection[str], *, layout: bool) -> "Missed":
        """A copy without the migrations of the categories the user switched off.
        ``layout`` says whether the panel layout is still restored."""
        dropped = {key for key, owners in self.owners.items() if owners <= set(excluded)}
        kept = {
            name: [i for i in ids if (name, i) not in dropped]
            for name, ids in self.kconf_update.items()
        }
        return replace(
            self,
            kconf_update={name: ids for name, ids in kept.items() if ids},
            files={n: path for n, path in self.files.items() if kept.get(n)},
            shell=list(self.shell) if layout else [],
        )


def missed(
    saved: dict[str, Any] | None,
    config_home: Path,
    data_dirs: list[Path],
    patterns: dict[str, tuple[str, ...]],
    layout_restored: bool,
) -> Missed:
    """``patterns``: restored category → the ``.upd`` files its manifest names, some with the
    ids that are meant: ``kwin.upd:*-shortcuts``."""
    now = record(config_home)
    if saved is None or now is None:
        return Missed(unknown=True)
    installed = {}
    for folder in reversed(data_dirs):  # earlier folders take precedence
        for path in sorted((folder / "kconf_update").glob("*.upd")):
            installed[path.name] = path
    result = Missed(kconf_updaterc=config_home / KCONF_UPDATERC, plasmashellrc=config_home / SHELL)
    old_done = saved.get("kconf_update") or {}
    for name, ids in now["kconf_update"].items():
        if name not in installed:
            continue
        before = set(old_done.get(name) or [])
        own = _ids(installed[name])
        missing = []
        for id_ in ids:
            owners = {
                c for c, globs in patterns.items() if any(_names(g, name, id_) for g in globs)
            }
            if owners and id_ not in before and id_ in own:
                missing.append(id_)
                result.owners[name, id_] = owners
        if missing:
            result.kconf_update[name] = missing
            result.files[name] = installed[name]
    if layout_restored:
        before = set(saved.get("shell") or [])
        result.shell = [s for s in now["shell"] if s not in before]
    return result


def _names(pattern: str, file: str, id_: str) -> bool:
    file_glob, _, id_glob = pattern.partition(":")
    return fnmatchcase(file, file_glob) and fnmatchcase(id_, id_glob or "*")


def _ids(path: Path) -> set[str]:
    """The ids in a ``.upd`` file. The records may have others too: kconf_update notes the
    last id of one file also for the next file it runs."""
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return set()
    return {line.strip()[3:] for line in lines if line.strip().startswith("Id=")}


def _lines(plan: Missed) -> list[tuple[str, str]]:
    """The ``key=value`` lines of the missed kconf_update files, in order."""
    found = []
    for name in plan.kconf_update:
        try:
            lines = plan.files[name].read_text(errors="replace").splitlines()
        except (KeyError, OSError):
            continue
        for line in lines:
            key, _, value = line.strip().partition("=")
            found.append((key.strip(), value))
    return found


def targets(plan: Missed) -> list[Path]:
    """The config files the missed kconf_update scripts may change, as their ``File=``
    lines name them (``File=old,new`` renames one into the other), so a restore backs
    them up before running them. What a ``Script=`` line touches besides is not named
    anywhere: see ``runs_scripts()``."""
    if plan.kconf_updaterc is None:
        return []
    config_home = plan.kconf_updaterc.parent
    found: dict[Path, None] = {}
    for key, value in _lines(plan):
        if key == "File":
            for file in (f.strip() for f in value.split(",")):
                if file and not Path(file).is_absolute() and ".." not in Path(file).parts:
                    found[config_home / file] = None
    return list(found)


def runs_scripts(plan: Missed) -> bool:
    """Whether a missed kconf_update file has a ``Script=`` line: a program that may
    change files no ``File=`` line names."""
    return any(key == "Script" for key, _ in _lines(plan))


def binary() -> str | None:
    for pattern in BINARIES:
        for found in sorted(glob.glob(pattern)):
            if os.access(found, os.X_OK):
                return found
    return shutil.which("kconf_update")


def replay(plan: Missed) -> list[str]:
    """Take the missed migrations out of the records and run kconf_update on their
    files; the shell runs its layout scripts when it starts. Returns warnings."""
    warnings = []
    if plan.kconf_update and plan.kconf_updaterc is not None:
        document = KConfigFile.read(plan.kconf_updaterc)
        for name, ids in plan.kconf_update.items():
            remaining = [i for i in _list(document.get((name,), "done")) if i not in ids]
            document.set((name,), "done", ",".join(remaining))
        _write(plan.kconf_updaterc, document)
        executable = binary()
        if executable is None:
            warnings.append(i18n("kconf_update not found, so the migrations run at the next login"))
        else:
            files = [str(plan.files[name]) for name in plan.kconf_update]
            try:
                done = subprocess.run(
                    [executable, *files],
                    capture_output=True,
                    timeout=120,
                    env=host.environment(),
                )
                if done.returncode != 0:
                    warnings.append(
                        i18n("kconf_update failed, so the migrations run at the next login")
                    )
            except (OSError, subprocess.SubprocessError):
                warnings.append(
                    i18n("kconf_update failed, so the migrations run at the next login")
                )
    if plan.shell and plan.plasmashellrc is not None and plan.plasmashellrc.is_file():
        document = KConfigFile.read(plan.plasmashellrc)
        performed = _list(document.get(SHELL_UPDATES, "performed"))
        kept = [p for p in performed if os.path.basename(p) not in plan.shell]
        document.set(SHELL_UPDATES, "performed", ",".join(kept))
        _write(plan.plasmashellrc, document)
    return warnings


def _list(value: str | None) -> list[str]:
    """A KConfig string list; the ids and paths here contain no commas."""
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def _write(path: Path, document: KConfigFile) -> None:
    path = through_links(path)
    temporary = path.with_name(f".{path.name}.keepsake")
    temporary.write_bytes(document.dump())
    os.chmod(temporary, path.stat().st_mode & 0o777 if path.exists() else 0o600)
    to_disk(temporary)
    os.replace(temporary, path)
