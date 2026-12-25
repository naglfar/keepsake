"""Two backups compared: what restoring one would change on a system set up like the other.

A restore plan already is a comparison, of a backup with the running system. Comparing
backups uses the same plan with another base: the base backup's settings are written to
a scratch folder that stands in for the config folder, and its favorites, data files,
store entries, screens, activities and defaults stand in for this system's. What only
concerns a live system (launchers of missing applications, migrations, moving desktops
of missing screens) is left out.

``newer`` is the backup looked at, ``base`` the one it is compared with: a change reads
"from" the base's value "to" the newer one's.
"""

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from keepsake import defaults, layout, manifest, paths, power, store
from keepsake import plan as planning
from keepsake.archive import Archive


@dataclass
class Comparison:
    plan: planning.Plan
    only_in_base: list[str] = field(default_factory=list)
    """Categories the base backup has and the newer one has not."""
    store_only_in_base: list[store.StoreItem] = field(default_factory=list)


def compare(newer: Archive, base: Archive, categories: list[str] | None = None) -> Comparison:
    loaded = manifest.load_builtin(base.meta.get("manifest") or manifest.DEFAULT_PLASMA)
    with tempfile.TemporaryDirectory(prefix="keepsake-compare-") as folder:
        root = Path(folder)
        config_home, data_home = root / "config", root / "data"
        _write_config(base, loaded, config_home)
        data_home.mkdir()
        there = planning.Target(
            config_home=config_home,
            data_home=data_home,
            data_dirs=[data_home],
            home=Path(base.meta.get("home") or root),
            new_defaults=defaults.from_json(base.defaults),
            # No screens: the layouts are compared as saved, not fitted to the base's.
            system=layout.System(
                screens=None,
                activities=base.meta.get("activities") or {"ids": {}, "current": None},
            ),
            installed_store=base.store,
            baseline=base,
        )
        plan = planning.compute(newer, loaded, there, categories)
    # Screens are left out on purpose, so the note that they are unknown says nothing.
    plan.notes = [n for n in plan.notes if n.about != "screens unknown"]
    ours = planning.known_categories(newer, loaded)
    theirs = planning.archive_categories(base, loaded)
    newer_store = {(i.knsrc, i.id) for i in newer.store}
    return Comparison(
        plan,
        only_in_base=[c for c in theirs if c not in ours and (not categories or c in categories)],
        store_only_in_base=[i for i in base.store if (i.knsrc, i.id) not in newer_store],
    )


def _write_config(archive: Archive, loaded: manifest.Manifest, folder: Path) -> None:
    """The backup's settings as files. Categories that share a file (kdeglobals) hold
    different groups of it; KConfig reads their contents one after the other as one."""
    merged: dict[str, bytes] = {}
    for member in power.modernized(archive.config, loaded):
        merged[member.file] = merged.get(member.file, b"") + member.document.dump() + b"\n"
    for file, content in merged.items():
        path = folder / file
        if not paths.inside(path, folder):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
