"""Two backups compared: what restoring one would change on a system set up like the other.

A restore plan already is a comparison, of a backup with the running system. Comparing
backups uses the same plan with another base: the base backup's settings are written to
a scratch folder that stands in for the config folder, and its favourites, data files,
store entries, screens, activities and defaults stand in for this system's. What only
concerns a live system (launchers of missing applications, migrations, moving desktops
of missing screens) is left out.

``newer`` is the backup looked at, ``base`` the one it is compared with: a change reads
"from" the base's value "to" the newer one's.
"""

import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from keepsake import defaults, layout, manifest, store
from keepsake import plan as planning
from keepsake.archive import Archive

DEFAULT_PLASMA = 6


@dataclass
class Comparison:
    plan: planning.Plan
    only_in_base: list[str] = field(default_factory=list)
    """Categories the base backup has and the newer one has not."""
    store_only_in_base: list[store.StoreItem] = field(default_factory=list)


def compare(newer: Archive, base: Archive, categories: list[str] | None = None) -> Comparison:
    loaded = manifest.load_builtin(base.meta.get("manifest") or DEFAULT_PLASMA)
    with tempfile.TemporaryDirectory(prefix="keepsake-compare-") as folder:
        root = Path(folder)
        config_home, data_home = root / "config", root / "data"
        _write_config(base, config_home)
        data_home.mkdir()
        plan = planning.compute(
            newer,
            loaded,
            config_home,
            data_home,
            saved_defaults(base),
            categories,
            home=Path(base.meta.get("home") or root),
            # No screens: the layouts are compared as saved, not fitted to the base's.
            system=layout.System(
                screens=None,
                activities=base.meta.get("activities") or {"ids": {}, "current": None},
            ),
            installed_store=[_item(x) for x in base.store if _item(x) is not None],
            data_dirs=[],
            baseline=base,
        )
    # Screens are left out on purpose, so the note that they are unknown says nothing.
    plan.notes = [n for n in plan.notes if not n.startswith(layout.SCREENS_UNKNOWN)]
    ours = _categories(newer, loaded)
    theirs = _categories(base, loaded)
    newer_store = {(x.get("knsrc"), x.get("id")) for x in newer.store}
    return Comparison(
        plan,
        only_in_base=[c for c in theirs if c not in ours and (not categories or c in categories)],
        store_only_in_base=[
            item
            for raw in base.store
            if (item := _item(raw)) is not None and (item.knsrc, item.id) not in newer_store
        ],
    )


def saved_defaults(archive: Archive) -> defaults.Index:
    """The KConfigXT defaults a backup recorded, in the form of defaults.load()."""
    index: defaults.Index = {}
    for file, groups in (archive.defaults or {}).items():
        for group, keys in groups.items():
            for key, default in keys.items():
                if isinstance(default, dict) and "value" in default:
                    index.setdefault(file, {}).setdefault(group, {})[key] = defaults.Default(
                        str(default["value"]), str(default.get("type", "String"))
                    )
    return index


def _write_config(archive: Archive, folder: Path) -> None:
    """The backup's settings as files. Categories that share a file (kdeglobals) hold
    different groups of it; KConfig reads their contents one after the other as one."""
    merged: dict[str, bytes] = {}
    for member in archive.config:
        merged[member.file] = merged.get(member.file, b"") + member.document.dump() + b"\n"
    for file, content in merged.items():
        path = folder / file
        if not path.resolve().is_relative_to(folder.resolve()):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def _categories(archive: Archive, loaded: manifest.Manifest) -> list[str]:
    found = dict.fromkeys(m.category for m in [*archive.config, *archive.data])
    if archive.favourites is not None:
        found.update(dict.fromkeys(c.id for c in loaded.categories if c.favourites))
    return list(found)


def _item(raw: Any) -> store.StoreItem | None:
    try:
        return store.StoreItem.from_json(raw)
    except (KeyError, TypeError, ValueError):
        return None
