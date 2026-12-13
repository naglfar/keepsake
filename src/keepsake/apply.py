"""Carry out a restore plan.

Order: back up everything that will be touched, stop the Plasma shell (it writes its
state on exit), re-read and change the config files, write the assets, then bring the
session back and tell running applications about the changes.
"""

import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from keepsake import session
from keepsake.archive import Archive
from keepsake.kconfig import KConfigFile
from keepsake.plan import DataFile, KeyChange, Plan


@dataclass
class Result:
    backup: Path
    config_files: list[str] = field(default_factory=list)
    data_files: int = 0
    plasmashell_restarted: bool = False
    kwin_reconfigured: bool = False
    notified: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def execute(plan: Plan, archive: Archive, state_home: Path, *, reload: bool = True) -> Result:
    if plan.open_decisions:
        raise ValueError("there are undecided changed defaults")

    config = [(c, plan.resolved_changes(c)) for c in plan.config]
    config = [(c, changes) for c, changes in config if changes]
    data = [w for d in plan.data for w in d.writes]

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    result = Result(backup=state_home / "keepsake" / "backups" / stamp)
    _back_up(
        result.backup,
        [c.path for c, _ in config],
        [w.target for w in data if w.status == "changed"],
    )

    stopped = reload and bool(config) and session.plasmashell_running()
    if stopped and not session.stop_plasmashell():
        stopped = False
        result.warnings.append("could not stop the Plasma shell; panels may need a re-login")
    try:
        for item, changes in config:
            _write_config(item.path, changes)
            result.config_files.append(item.file)
        for data_plan in plan.data:
            for write in data_plan.writes:
                _write_data(archive, write, data_plan.root)
                result.data_files += 1
    finally:
        if stopped:
            result.plasmashell_restarted = session.start_plasmashell()
            if not result.plasmashell_restarted:
                result.warnings.append("could not start the Plasma shell again")

    if reload and config:
        if any(item.file == "kwinrc" for item, _ in config):
            result.kwin_reconfigured = session.reconfigure_kwin()
        for item, changes in config:
            if session.notify(item.file, _groups(changes)):
                result.notified.append(item.file)

    _log(result, config)
    return result


def _back_up(folder: Path, config: list[Path], data: list[Path]) -> None:
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    absent = []
    for path in [*config, *data]:
        if not path.exists():
            absent.append(str(path))
            continue
        copy = folder / "files" / path.relative_to(path.anchor)
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, copy, follow_symlinks=False)
    (folder / "absent.json").write_text(json.dumps(absent, indent=2) + "\n")


def _write_config(path: Path, changes: list[KeyChange]) -> None:
    # Read again: the shell may have written the file while it was stopped.
    document = KConfigFile.read(path) if path.is_file() else KConfigFile()
    for change in changes:
        if change.target is None:
            document.remove(change.group, change.key, change.locale)
        else:
            document.set(
                change.group, change.key, change.target, change.locale, expand=change.expand
            )
    mode = path.stat().st_mode & 0o777 if path.exists() else _default_mode()
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, document.dump(), mode)


def _write_data(archive: Archive, write: DataFile, root: Path) -> None:
    info = write.member.info
    target = write.target
    if info.isdir():
        target.mkdir(parents=True, exist_ok=True)
        _check_inside(target, root)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    _check_inside(target.parent, root)
    if info.issym():
        if target.is_symlink():
            target.unlink()
        os.symlink(info.linkname, target)
        return
    _atomic_write(target, archive.read(info), info.mode & 0o777 or 0o644)


def _check_inside(path: Path, root: Path) -> None:
    """Refuse to write through a symlink that leads out of the asset's directory."""
    real, real_root = os.path.realpath(path), os.path.realpath(root)
    if real != real_root and not real.startswith(real_root + os.sep):
        raise OSError(f"{path} resolves outside {root}; not writing there")


def _atomic_write(path: Path, data: bytes, mode: int) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _default_mode() -> int:
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def _groups(changes: list[KeyChange]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for change in changes:
        if change.group:
            groups.setdefault("\x1d".join(change.group), []).append(change.key)
    return groups


def _log(result: Result, config: list) -> None:
    entries = [
        {
            "file": item.file,
            "changes": [
                {
                    "group": list(c.group),
                    "key": c.key,
                    "locale": c.locale,
                    "from": c.current,
                    "to": c.target,
                    "reason": c.reason,
                }
                for c in changes
            ],
        }
        for item, changes in config
    ]
    (result.backup / "restore.json").write_text(json.dumps(entries, indent=2) + "\n")
