"""The restore plan: what a restore would change, computed without touching anything.

Target locations come from the manifest of the *current* system. An archive item that
the manifest does not know is skipped, never written to a path taken from the archive.
"""

import copy
import os
import re
import stat
import tarfile
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Literal

from keepsake import (
    added_files,
    autostart,
    bookmarks,
    commands,
    default_apps,
    defaults,
    designs,
    favorites,
    file_types,
    folder_view,
    fonts,
    home_files,
    known,
    launchers,
    layout,
    migrations,
    moved_scheme,
    origin,
    own_apps,
    paths,
    places,
    plasma,
    power,
    search,
    store,
    system_files,
    this_system,
    xbel,
)
from keepsake.archive import (
    MAX_SETTINGS_FILE,
    MAX_SETTINGS_TOTAL,
    Archive,
    ConfigMember,
    DataMember,
)
from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import GroupPath, KConfigFile, by_qt
from keepsake.known import changed_defaults
from keepsake.manifest import Category, ConfigEntry, Manifest
from keepsake.migrations import Missed
from keepsake.origin import Origin
from keepsake.paths import below
from keepsake.selection import (
    UnknownCategoryError,
    filter_document,
    names_for,
    wants_group,
    wants_key,
    with_files,
)
from keepsake.store import StoreItem

Choice = Literal["keep", "adopt"]
KeptFor = Literal["differs", "same-name", "hidden"]
"""Why a file that a setting names is not written unless the user wants it: there is another
version of it here, or a program of the system has its name and might no longer be found."""
LeftOut = Literal["newer-plasma", "no-settings-then"]
"""Why a category is left out unless the user chooses it: see ``risky()`` and ``unused()``."""


@dataclass
class KeyChange:
    group: GroupPath
    key: str
    locale: str | None
    current: str | None
    """The value on this system; None if the key is not set."""
    target: str | None
    """The value to write; None removes the key."""
    reason: Literal["backup", "keep-old-default", "reset"]
    """``reset``: it is not in the backup, so it was at its default when that was made."""
    expand: bool = False
    origin: Origin = "unknown"
    """Where the value in the backup came from on the old system (see origin.py)."""
    note: str = ""
    default: str | None = None
    """The default that ``note`` names, as it is in the file."""
    needs: "StoreEntry | None" = None
    """The store entry with the design it names: only written if that is installed, too."""
    folder: Path | None = None
    """The folder it names, if that is missing: only written if the user wants it to be made."""


@dataclass
class ConfigPlan:
    category: str
    file: str
    path: Path
    entry: ConfigEntry
    changes: list[KeyChange] = field(default_factory=list)
    unchanged: int = 0
    home_rewritten: int = 0
    replacement: KConfigFile | None = None
    """For ``replace`` entries: the new content of the entry's scope. ``changes`` then only
    describes the difference, key by key."""
    system_specific: list[KeyChange] = field(default_factory=list)
    """Changes that only fit the other system the backup is from, see ``take_system_specific``."""
    takes_system_specific: bool = False
    makes_folders: bool = False
    """Whether to make the folders that are missing, see ``KeyChange.folder``."""

    @property
    def chosen(self) -> list[KeyChange]:
        """The changes to make, unless they wait for something else."""
        chosen = [c for c in self.changes if c.folder is None or self.makes_folders]
        return chosen + (self.system_specific if self.takes_system_specific else [])

    @property
    def missing_folders(self) -> list[Path]:
        """The folders to make, or to ask about."""
        return list(dict.fromkeys(c.folder for c in self.changes if c.folder is not None))


@dataclass
class DefaultDecision:
    """A key that was at its default before, whose default differs on this system."""

    category: str
    file: str
    group: str
    key: str
    type: str
    old_default: str
    new_default: str
    current: str | None
    choice: Choice | None = None
    label: str | None = None
    """What this system's .kcfg file calls the setting, if it does."""

    @property
    def set_here(self) -> str | None:
        """The value here if it is neither of the two to choose from: either choice replaces
        it, so the user has to see it."""
        both = (self.old_default, self.new_default)
        if self.current is None or any(origin.same(self.current, v, self.type) for v in both):
            return None
        return self.current

    @property
    def explained(self) -> changed_defaults.Setting:
        """What the setting and its defaults mean to the user, as far as we know (see
        ``known/changed_defaults.py``)."""
        found = changed_defaults.find(self.file, self.group, self.key)
        return found.translated() if found else changed_defaults.Setting()


@dataclass
class DataFile:
    member: DataMember
    target: Path
    status: Literal["new", "changed"]
    content: bytes | None = None
    """What to write if it is not just what the archive has: with the home folder adjusted."""
    at_last: Callable[[], bytes] | None = None
    """Makes the content once the settings are written, if it depends on them."""
    as_it_is: bool = False
    """What the user had added: a link may lead anywhere, and a folder keeps its permissions."""

    @property
    def is_file(self) -> bool:
        """Not a folder, which is made as well but means nothing to the user."""
        return not self.member.info.isdir()


def count_files(writes: Iterable[DataFile], status: str | None = None) -> int:
    return sum(w.is_file and status in (None, w.status) for w in writes)


@dataclass
class DataPlan:
    category: str
    path: str
    root: Path
    writes: list[DataFile] = field(default_factory=list)
    unchanged: int = 0
    removed: list[str] = field(default_factory=list)
    """Comparing backups only: paths the base backup has here and this one has not."""
    kind: home_files.Kind | None = None
    """For a single file that a setting names, such as a script; ``path`` begins with ``~/``
    then."""
    kept: DataFile | None = None
    """Of such a file, the saved version if it is only written when the user wants that, see
    ``take_file``."""
    kept_for: KeptFor | None = None
    adapted: list[tuple[DataFile | None, DataFile | None]] = field(default_factory=list)
    """Files with settings that only fit the other system the backup is from: what to write
    without those (as is planned at first), and as in the backup. None: nothing."""

    takes_system_specific: bool = False
    title: str = ""
    """What to call a single file that starts with the session, and in ``about`` when it does."""
    about: str = ""
    only_started: bool = False
    """Only something uses it that is itself left out for another system, such as what starts with
    the session."""
    _takes_file: bool = False

    @property
    def only_there(self) -> int:
        """How many files are not written without those settings, or only without a part."""
        return sum(whole is not None for _, whole in self.adapted)

    def take_system_specific(self, take: bool) -> None:
        self.takes_system_specific = take
        for fitting, whole in self.adapted:
            old, new = (fitting, whole) if take else (whole, fitting)
            self.writes = [w for w in self.writes if w is not old and w is not new]
            if new is not None:
                self.writes.append(new)
        self._write_kept()

    def take_file(self, take: bool) -> None:
        self._takes_file = take
        self._write_kept()

    @property
    def asks(self) -> bool:
        """Whether the user has to decide on ``kept``: not on a script while all that
        uses it is left out."""
        return self.kept is not None and (not self.only_started or self.takes_system_specific)

    def _write_kept(self) -> None:
        if self.kept is not None:
            self.writes = [self.kept] if self._takes_file and self.asks else []


@dataclass
class AddedPlan:
    """A file or folder the user had added to the backup (added_files.py). It comes with its path
    and may hold anything, so ``take`` is for the caller to set, with the user's consent where
    ``asks`` says so."""

    path: str
    """Relative to the home folder."""
    data: DataPlan
    sort: added_files.Sort
    other_system: bool = False
    changed: int = 0
    """How many of its files have another version here, such as one worked on since."""
    newer: int = 0
    """How many of those were changed here after the saved version."""
    take: bool = False
    old_home: int = 0
    """How many of its files name the home folder of the old system, which is another one here.
    They are not changed, as nothing is known of their form."""

    @property
    def asks(self) -> bool:
        """Not to be restored unasked: it is from another system, would replace files, runs by
        itself or holds keys. Always as a whole, so that no folder is a mix of old and new.
        With nothing to write, it is only about the list of added files."""
        if self.sort != "plain":
            return True
        return bool(self.data.writes) and (self.other_system or self.changed > 0)

    @property
    def shown(self) -> str:
        return "~/" + self.path


@dataclass
class StoreEntry:
    item: StoreItem
    status: Literal["installed", "bundled", "missing"]
    """``bundled``: the archive has the files and this system knows where they go."""
    reason: str = ""
    """For a missing entry whose files are in the archive: why they cannot be used."""
    root: Path | None = None
    writes: list[DataFile] = field(default_factory=list)
    executables: bool = False
    """The .knsrc warns that entries of this kind contain code."""
    command: list[str] | None = None
    """The installer KNewStuff runs after copying the files, from this system's .knsrc."""
    install: bool = False
    """The user's choice for a bundled entry: install it from the archive."""


@dataclass
class FavoritesPlan:
    """Launcher favorites to link and unlink, so this system ends up with the saved set."""

    add: list[favorites.Link] = field(default_factory=list)
    remove: list[favorites.Link] = field(default_factory=list)
    unchanged: int = 0
    category: str = ""
    """The category they belong to, to leave them out with it."""


@dataclass
class Skipped:
    category: str
    path: str
    reason: str


@dataclass
class Plan:
    config: list[ConfigPlan] = field(default_factory=list)
    data: list[DataPlan] = field(default_factory=list)
    added: list[AddedPlan] = field(default_factory=list)
    """What the user had added. In no category, so ``without()`` keeps it."""
    decisions: list[DefaultDecision] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    notes: list[layout.Note] = field(default_factory=list)
    never_groups: tuple[str, ...] = ()
    left_out: dict[str, LeftOut] = field(default_factory=dict)
    """Categories that are only restored if the user chooses them, and why."""
    store: list[StoreEntry] = field(default_factory=list)
    favorites: FavoritesPlan | None = None
    migrations: Missed | None = None
    """Migrations of restored categories that the backup missed (migrations.py)."""
    missing_apps: list[launchers.MissingApp] = field(default_factory=list)
    """Applications the restored layout launches that this system does not have."""
    shortcut_commands: list[commands.Command] = field(default_factory=list)
    """The commands of global shortcuts in the backup, as they will be here."""
    missing_designs: list[designs.MissingDesign] = field(default_factory=list)
    """Themes, icons and the like the restored settings name that this system does not
    have and the restore does not bring."""

    @property
    def missing_store(self) -> list[StoreItem]:
        return [e.item for e in self.store if e.status == "missing"]

    @property
    def bundled_store(self) -> list[StoreEntry]:
        return [e for e in self.store if e.status == "bundled"]

    @property
    def chosen_installs(self) -> list[StoreEntry]:
        return [e for e in self.bundled_store if e.install]

    @property
    def open_decisions(self) -> list[DefaultDecision]:
        return [d for d in self.decisions if d.choice is None]

    def take_system_specific(self, take: bool, category: str | None = None) -> None:
        """Whether to restore the settings that only fit the other system the backup is from, in
        one category or in all."""
        for config in self.config:
            if category in (None, config.category):
                config.takes_system_specific = take
        for data in self.data:
            if category in (None, data.category):
                data.take_system_specific(take)

    def make_folders(self, make: bool, category: str | None = None) -> None:
        """Whether to make the folders that settings name and that are missing here."""
        for config in self.config:
            if category in (None, config.category):
                config.makes_folders = make

    @property
    def left_folders(self) -> list[Path]:
        """Those that are not made, so that the settings stay as they are."""
        return [f for c in self.config if not c.makes_folders for f in c.missing_folders]

    @property
    def left_system_specific(self) -> list[tuple[ConfigPlan, KeyChange]]:
        """Those that are not restored."""
        return [
            (c, change)
            for c in self.config
            if not c.takes_system_specific
            for change in c.system_specific
        ]

    @property
    def left_system_specific_files(self) -> list[DataPlan]:
        """The same for files."""
        return [d for d in self.data if d.only_there and not d.takes_system_specific]

    def without(self, excluded: Collection[str]) -> "Plan":
        """A copy without the categories the user switched off, to be carried out. This
        plan stays as it is, so it can be shown again after a failed restore. The
        decisions in the copy are the same objects, so choices made here still count."""
        out = set(excluded)
        layouts = {c.category for c in self.config if c.file == layout.LAYOUT}
        migrations = self.migrations
        if migrations is not None:
            migrations = migrations.without(out, layout=not layouts or not layouts <= out)
        favorites = self.favorites
        if favorites is not None and favorites.category in out:
            favorites = None
        notes, missing_apps = self.notes, self.missing_apps
        notes = [n for n in notes if n.category not in out]
        if layouts and layouts <= out:
            notes = [n for n in notes if n.category or n.about in layout.ALWAYS]
            missing_apps = [
                replace(m, places=m.places[-1:]) for m in missing_apps if m.favorite or m.command
            ]
        missing_apps = [m for m in missing_apps if m.command not in out]
        return replace(
            self,
            notes=notes,
            missing_apps=missing_apps,
            config=[c for c in self.config if c.category not in out],
            data=[d for d in self.data if d.category not in out],
            decisions=[d for d in self.decisions if d.category not in out],
            favorites=favorites,
            migrations=migrations,
            missing_designs=[d for d in self.missing_designs if d.category not in out],
        )

    def resolved_changes(self, config: ConfigPlan) -> list[KeyChange]:
        """The changes of a file including those that follow from the decisions."""
        changes = [c for c in config.chosen if c.needs is None or c.needs.install]
        for decision in self.decisions:
            if (decision.category, decision.file) != (config.category, config.file):
                continue
            if decision.choice is None:
                raise ValueError(f"undecided: {decision.file} [{decision.group}] {decision.key}")
            if decision.choice == "keep" and not origin.same(
                decision.current, decision.old_default, decision.type
            ):
                changes.append(
                    KeyChange(
                        (decision.group,),
                        decision.key,
                        None,
                        decision.current,
                        decision.old_default,
                        "keep-old-default",
                    )
                )
            elif (
                decision.choice == "adopt"
                and decision.current is not None
                and not origin.same(decision.current, decision.new_default, decision.type)
            ):
                # Set here since: without the entry, this system's default applies.
                group = (decision.group,)
                changes.append(
                    KeyChange(group, decision.key, None, decision.current, None, "reset")
                )
        return changes

    def changes_favorites(self) -> bool:
        return self.favorites is not None and bool(self.favorites.add or self.favorites.remove)

    @property
    def taken(self) -> list[AddedPlan]:
        """What the user had added and that is to be written."""
        return [a for a in self.added if a.take and a.data.writes]

    @property
    def to_list(self) -> list[str]:
        """What is on the list of added files after the restore: also what is the same here
        already, as the next backup would lack it otherwise."""
        return [a.path for a in self.added if a.take]

    def take_added(self) -> None:
        """Take those that need no question, and no others."""
        for added in self.added:
            added.take = not added.asks

    @property
    def left_added(self) -> list[AddedPlan]:
        """The same that is left out."""
        return [a for a in self.added if a.data.writes and not a.take]

    @property
    def kept_files(self) -> list[DataPlan]:
        """Files that settings name and that are only written if the user wants it."""
        return [d for d in self.data if d.kept is not None]

    def writes_files(self) -> bool:
        return bool(
            self.changes_favorites()
            or any(c.chosen for c in self.config)
            or any(d.writes for d in self.data)
            or self.taken
            or self.decisions
        )

    def is_empty(self) -> bool:
        """True if the plan neither writes files nor has anything to offer: things from the KDE
        Store, another version of a file, files the user had added, or settings for another
        system."""
        return not (
            self.writes_files()
            or self.missing_store
            or self.bundled_store
            or self.kept_files
            or self.left_added
            or any(d.removed for d in self.data)  # comparing only, as the next one
            or any(a.data.removed for a in self.added)
            or any(c.system_specific or c.missing_folders for c in self.config)
            or any(d.only_there for d in self.data)
        )


def modernized(archive: Archive, manifest: Manifest) -> list[ConfigMember]:
    """The backup's settings under the names that the Plasma of ``manifest`` has for them, where
    Plasma itself would not take the old ones over from a restored backup."""
    saved = plasma.major(archive.meta.get("plasma"))
    return search.modernized(power.modernized(archive.config, manifest), saved, manifest)


def made_on(archive: Archive, identity: str | None) -> Literal["this", "another", "unknown"]:
    """Which system a backup is from, seen from the one with this ``host.identity()``. Those of
    1.0.0b2 and earlier do not say; what only fits one system is then treated as from another."""
    saved = archive.meta.get("system")
    if saved is None or identity is None:
        return "unknown"
    return "this" if saved == identity else "another"


def risky(archive: Archive, manifest: Manifest, here: str | None) -> list[str]:
    """The categories of the backup better left alone on this Plasma: the panel layout, if
    it comes from a newer major version. Tried with a backup of 6.8 on 5.27: the panel was
    gone afterwards."""
    saved = archive.meta.get("plasma")
    if plasma.relation(saved, here) != "newer" or plasma.major(saved) == plasma.major(here):
        return []
    held = archive_categories(archive, manifest)
    return [
        c.id
        for c in manifest.categories
        if c.id in held and any(e.file == layout.LAYOUT for e in c.config)
    ]


def unused(archive: Archive, manifest: Manifest, plan: Plan) -> list[str]:
    """The applications that had no settings when the backup was made, but have some here: most
    likely they were not used yet. Someone who wants the old look back does not expect Kate to
    be emptied, so that is only done if the user chooses it."""
    held = archive_categories(archive, manifest)
    here = {c.category for c in plan.config if c.changes}
    return [
        c.id
        for c in manifest.categories
        if c.section == "applications" and c.id in here and c.id not in held
    ]


def archive_categories(archive: Archive, manifest: Manifest) -> list[str]:
    """The categories a backup holds, in the order it holds them."""
    found = dict.fromkeys(m.category for m in [*archive.config, *archive.data, *archive.files])
    if archive.favorites is not None:  # not a file, so it has no member of its own
        found.update(dict.fromkeys(c.id for c in manifest.categories if c.favorites))
    return list(found)


def known_categories(archive: Archive, manifest: Manifest) -> list[str]:
    """The categories a backup says something about: those it holds, and those it looked at
    without finding a setting, as all were at their defaults."""
    looked_at = [c.id for c in manifest.categories if c.id in archive.looked_at]
    return list(dict.fromkeys([*archive_categories(archive, manifest), *looked_at]))


@dataclass
class Target:
    """What a backup is compared with: this system, or another backup (compare.py)."""

    config_home: Path
    data_home: Path
    data_dirs: list[Path]
    """Where applications and color schemes are found, ``data_home`` among them."""
    home: Path
    new_defaults: defaults.Index
    """The KConfigXT defaults there."""
    system: layout.System
    installed_store: list[StoreItem]
    components: dict[str, str] = field(default_factory=dict)
    """Versions of the components there whose defaults Keepsake knows (``known.installed()``)."""
    plasma: str | None = None
    """The Plasma version there; None if unknown."""
    identity: str | None = None
    """Which system it is (``host.identity()``); None if unknown."""
    installed_fonts: fonts.Families | None = None
    """The fonts there; None if unknown."""
    state_home: Path | None = None
    """Not needed for comparing two backups."""
    baseline: Archive | None = None
    """The other backup, when comparing. Its settings are in ``config_home``; its
    favorites and data files are read from it; what only concerns this system
    (launchers, migrations) is left out."""

    @property
    def system_dirs(self) -> list[Path]:
        return [d for d in self.data_dirs if d != self.data_home]


def compute(
    archive: Archive,
    manifest: Manifest,
    target: Target,
    categories: list[str] | None = None,
    missing_screens: layout.MissingScreens = "keep",
) -> Plan:
    """What restoring ``categories`` (all by default) of the backup would change at
    ``target``."""
    plan = Plan(never_groups=manifest.never_groups)
    config_home, data_home, data_dirs = target.config_home, target.data_home, target.data_dirs
    system, baseline = target.system, target.baseline
    old_home = archive.meta.get("home")
    new_home = str(target.home)
    held = archive_categories(archive, manifest)
    in_archive = known_categories(archive, manifest)
    same_system = made_on(archive, target.identity) == "this"
    resets = _Resets(archive, target, same_system) if baseline is None else None

    if categories:
        unknown = [c for c in categories if c not in in_archive]
        if unknown:
            raise UnknownCategoryError(
                i18n(
                    "not in the archive: {unknown} (archive has: {known})",
                    unknown=", ".join(unknown),
                    known=", ".join(in_archive),
                )
            )
    wanted = categories or list(in_archive)

    by_id = {c.id: c for c in manifest.categories}
    settings = modernized(archive, manifest)
    ours = _Members(search.moved(archive.data, manifest))
    theirs = _Members(search.moved(baseline.data, manifest)) if baseline is not None else None
    known = [c for c in wanted if c in by_id]
    own_files = _plan_files(plan, archive, manifest, target, known)
    others, moved = _plan_system_files(plan, archive, manifest, target, known)
    for category_id in wanted:
        # Only what comes with this category, as the others may be left out. Also what the user
        # is still asked about: that is said already.
        mine = [d for d in own_files if d.category == category_id]
        coming = {
            str(f.target)
            for d in mine
            for f in (*d.writes, d.kept, *(whole for _, whole in d.adapted))
            if f is not None
        }
        category = by_id.get(category_id)
        if category is not None and category.own_apps:
            coming |= {
                str(data_home / m.path)
                for m in ours.under(own_apps.APPS, category_id)
                if _own_app(archive, m, target) is not None
            }
        # Their scripts are often beside them.
        for folder in (commands.ACTIONS, commands.MENUS):
            if category is not None and folder in category.data:
                coming |= {str(data_home / m.path) for m in ours.under(folder, category_id)}
        if category is None:
            plan.skipped.append(Skipped(category_id, "", i18n("category unknown on this system")))
            continue
        _plan_config(
            plan,
            archive,
            settings,
            manifest,
            category,
            config_home,
            target.new_defaults,
            (old_home, new_home),
            system,
            missing_screens,
            resets,
            held,
            coming,
            moved.get(category_id, {}),
            same_system,
            data_dirs,
        )
        _plan_data(plan, archive, category, target, ours, theirs, coming, same_system)
    if theirs is None:
        for category in (by_id[c] for c in known if places.FILE in by_id[c].data):
            for member in ours.under(places.FILE, category.id):
                _plan_places(plan, archive, category.id, member, target, same_system)
    plan.data += own_files + others
    plan.added = _plan_added(plan, archive, target, same_system)
    chosen = [c.id for c in manifest.categories if c.favorites and c.id in wanted]
    if archive.favorites is not None and chosen:
        plan.favorites = _plan_favorites(archive, system, data_home, baseline)
        plan.favorites.category = chosen[0]
    # Launchers in the restored layout, and favorites, whose application is missing here.
    restored_layout = next(
        (c.replacement for c in plan.config if c.file == layout.LAYOUT and c.replacement),
        None,
    )
    apps = favorites.apps(plan.favorites.add) if plan.favorites is not None else []
    if baseline is None and (restored_layout is not None or apps):
        plan.missing_apps += launchers.missing(
            restored_layout or KConfigFile(), data_dirs, favorites=apps
        )
    own = {Path(d.path).name for d in plan.data if d.title and own_apps.is_app(d.path)}
    plan.missing_apps = [m for m in plan.missing_apps if m.app not in own]
    _classify(plan, archive, data_dirs)
    # Settings of a newer Plasma are past the migrations of this one. Those that fit its own
    # older settings (Plasma 5 still brings its first ones) would only damage them.
    newer = plasma.relation(archive.meta.get("plasma"), target.plasma) == "newer"
    if baseline is None and not newer:
        restored = [c for c in wanted if c in held]
        _plan_migrations(plan, archive, manifest, restored, config_home, data_dirs)
    _plan_store(
        plan,
        archive,
        manifest,
        wanted,
        categories,
        target.installed_store,
        (data_dirs, data_home, target.home),
    )
    if baseline is None:
        plan.missing_designs = _missing_designs(plan, archive, target)
        _leave_without_design(plan)
        _name_missing_files(plan, target)
        _name_missing_fonts(plan, archive, by_id, target)
    return plan


def _leave_without_design(plan: Plan) -> None:
    """Leave the icon theme and the window decoration as they are if those of the backup are
    not here: the panels would have no icons, or the windows no title bar."""
    entries = {e.item.name: e for e in plan.bundled_store}
    for config in plan.config:
        for group in dict.fromkeys(c.group for c in config.changes):
            for found in designs.staying(plan.missing_designs, config.file, group):
                changes = [c for c in config.changes if c.group == group]
                if not any(found.named_by(c.key, c.target) for c in changes):
                    continue
                keys = (found.setting.key, *(found.setting.goes_with or ()))
                waiting = [c for c in changes if c.key in keys]
                entry = entries.get(found.design.store)
                if entry is not None:
                    for change in waiting:
                        change.needs = entry
                    found.design.effect = i18n(designs.STAYS_UNLESS_INSTALLED)
                else:
                    config.changes = [c for c in config.changes if c not in waiting]
                    found.design.effect = i18n(designs.STAYS)


def _missing_designs(plan: Plan, archive: Archive, target: Target) -> list[designs.MissingDesign]:
    """The designs the restored settings name that will be neither here nor restored."""
    restored = {(c.category, c.file) for c in plan.config}
    saved = designs.settings(
        (m.category, m.file, m.document) for m in archive.config if (m.category, m.file) in restored
    )
    if not saved:
        return []
    written = {
        w.member.path: w.member
        for d in plan.data
        if d.kind in (None, "sound-theme")  # the others are not below the data folder
        for w in d.writes
    }

    def read(path: str) -> bytes | None:
        info = written[path].info
        if not info.isfile() or info.size > MAX_SETTINGS_FILE:
            return None
        return archive.read(info)

    def current(file: str) -> KConfigFile:
        return KConfigFile.read_or_empty(target.config_home / file)

    files = designs.Files(
        target.data_dirs,
        target.data_home,
        target.home,
        {path: member.info.issym() for path, member in written.items()},
        read,
        [e.item for e in plan.store if e.status != "installed"],
        archive.meta.get("global_themes") or {},
    )
    return designs.missing(saved, current, files)


def _plan_migrations(
    plan: Plan,
    archive: Archive,
    manifest: Manifest,
    wanted: list[str],
    config_home: Path,
    data_dirs: list[Path],
) -> None:
    restored = {c.category for c in plan.config if c.changes} | {d.category for d in plan.data}
    patterns = {
        c.id: c.migrations for c in manifest.categories if c.id in wanted and c.id in restored
    }
    layout_restored = any(c.file == layout.LAYOUT and c.changes for c in plan.config)
    plan.migrations = migrations.missed(
        archive.meta.get("migrations"), config_home, data_dirs, patterns, layout_restored
    )
    if plan.migrations.unknown and restored:
        text = i18n(
            "it is not known which migrations this backup has missed, so settings from an older "
            "Plasma may not be brought up to date"
        )
        plan.notes.append(layout.Note(text, "migrations"))


def _saved_schemes(archive: Archive) -> dict[str, bytes]:
    """The color schemes in the archive, file name → content. They are held in memory:
    kilobytes, unless the archive was made to harm. So one that is too large, alone or
    together with those before it, is left out. It is still restored; only the origin of
    the colors that came from it may then be unknown."""
    schemes: dict[str, bytes] = {}
    total = 0
    for member in archive.data:
        if not member.path.startswith("color-schemes/") or not member.info.isfile():
            continue
        size = member.info.size
        if size > MAX_SETTINGS_FILE or total + size > MAX_SETTINGS_TOTAL:
            continue
        total += size
        schemes[PurePosixPath(member.path).name] = archive.read(member.info)
    return schemes


def _classify(plan: Plan, archive: Archive, data_dirs: list[Path]) -> None:
    """Mark each change with the origin of the backup's value on the system it came from:
    its defaults are in the archive, and so is its color scheme if it was a custom one."""
    saved_globals = KConfigFile()
    for member in archive.config:
        if member.file == origin.GLOBALS:
            for group in member.document.groups():
                for (key, locale), entry in member.document.entries(group).items():
                    if not entry.deleted:
                        saved_globals.set(group, key, entry.value, locale)
    classifier = origin.Classifier(
        archive.defaults,
        saved_globals,
        origin.scheme_finder(data_dirs, _saved_schemes(archive)),
        known.defaults(archive.meta.get("components") or {}),
    )
    from_plasma_5 = any(member.file == power.OLD for member in archive.config)
    for config in plan.config:
        for change in (*config.changes, *config.system_specific):
            if change.reason == "reset":
                # The colors go with their scheme, which has a row of its own.
                is_color = origin.is_color(config.file, change.group, change.key)
                change.origin = "derived" if is_color else "changed"
                change.note = i18n("at the default in the backup")
                continue
            if change.target is None:
                change.origin, change.note = "changed", i18n("removed, as it is not in the backup")
                continue
            verdict = classifier.classify(
                config.file, change.group, change.key, change.locale, change.target
            )
            if config.file == power.NEW and from_plasma_5 and change.group[0] in power.PROFILES:
                verdict = origin.Verdict("unknown")  # Plasma 5 wrote the defaults as well
            change.origin, change.note = verdict.origin, verdict.note
            change.default = verdict.default


def _saved_favorites(archive: Archive) -> list[favorites.Link]:
    saved = []
    for raw in archive.favorites or []:
        try:
            link = favorites.Link.from_json(raw)
        except (KeyError, TypeError, AttributeError):
            continue
        if link.agent.startswith(favorites.AGENT_PREFIX):
            saved.append(link)
    return saved


def _plan_favorites(
    archive: Archive, system: layout.System, data_home: Path, baseline: Archive | None
) -> FavoritesPlan:
    """The saved favorites, with activity ids mapped like the desktops'."""
    mapping = layout.activity_map(archive.meta.get("activities") or {}, system.activities)
    wanted = set(favorites.map_activities(_saved_favorites(archive), mapping))
    if baseline is not None:
        current = set(_saved_favorites(baseline))
    else:
        current = set(favorites.read(data_home) or [])
    return FavoritesPlan(
        add=sorted(wanted - current),
        remove=sorted(current - wanted),
        unchanged=len(wanted & current),
    )


def _plan_store(
    plan: Plan,
    archive: Archive,
    manifest: Manifest,
    wanted: list[str],
    chosen: list[str] | None,
    installed: list[StoreItem],
    system: tuple[list[Path], Path, Path],
) -> None:
    """Store entries of the archive, whether this system has them, and for bundled ones
    where their files would go."""
    data_dirs, data_home, home = system
    have = {(i.knsrc, i.id) for i in installed}
    roots = [path for c in manifest.categories if c.id in wanted for path in c.data]
    for item in archive.store:
        data = [
            p.removeprefix(".local/share/") if p.startswith(".local/share/") else "~/" + p
            for p in item.installed
        ]
        if chosen and not any(p == r or p.startswith(r + "/") for p in data for r in roots):
            continue  # only some categories are restored, and this belongs to none of them
        if (item.knsrc, item.id) in have:
            plan.store.append(StoreEntry(item, "installed"))
            continue
        members = archive.bundled.get((item.knsrc, item.id))
        if not members:
            plan.store.append(StoreEntry(item, "missing"))
            continue
        plan.store.append(_plan_bundle(plan, archive, item, members, data_dirs, data_home, home))


def _plan_bundle(
    plan: Plan,
    archive: Archive,
    item: StoreItem,
    members: list[DataMember],
    data_dirs: list[Path],
    data_home: Path,
    home: Path,
) -> StoreEntry:
    root, reason = store.install_root(item.knsrc, data_dirs, data_home, home)
    if root is None:
        return StoreEntry(item, "missing", reason)
    # Strictly below: an entry that names the whole folder as its own would take every
    # other entry with it when Discover removes it. Its files lie within its own paths.
    outside = [p for p in item.installed if not paths.below(home / p, root)]
    outside += [
        m.path
        for m in members
        if not any(paths.inside(home / m.path, home / p) for p in item.installed)
    ]
    if outside or not item.installed:
        where = os.path.relpath(root, home)
        return StoreEntry(
            item, "missing", i18n("files outside ~/{folder}, where it belongs", folder=where)
        )
    entry = StoreEntry(
        item,
        "bundled",
        root=root,
        executables=store.content_warning(item.knsrc, data_dirs),
        command=store.installer(
            item,
            data_dirs,
            home,
            folder=any(m.path.startswith(item.installed[0] + "/") for m in members),
        ),
    )
    holder = DataPlan(f"store:{item.knsrc}", item.name, root)
    for member in members:
        _plan_member(plan, archive, holder, member, home / member.path, root)
    entry.writes = holder.writes
    return entry


# -- configuration ------------------------------------------------------------------------


def _plan_config(
    plan: Plan,
    archive: Archive,
    settings: list[ConfigMember],
    manifest: Manifest,
    category: Category,
    config_home: Path,
    new_defaults: defaults.Index,
    homes: tuple[str | None, str],
    system: layout.System,
    missing_screens: layout.MissingScreens,
    resets: "_Resets | None",
    held: list[str],
    coming: Collection[str],
    moved: Mapping[str, str],
    same_system: bool,
    data_dirs: list[Path],
) -> None:
    """``settings``: of the backup, as this Plasma keeps them. ``resets``: which settings go back
    to their default as the backup does not have them; None when the current files are another
    backup's. Then all of those are differences."""
    comparing = resets is None
    home = Path(homes[1])
    members = {m.file: m for m in settings if m.category == category.id}
    entries = {
        e.file: e
        for pattern in category.config
        for e in with_files(pattern, [*members, *names_for(pattern, config_home)])
        if e.file not in manifest.never
    }

    for file in members:
        if file not in entries:
            plan.skipped.append(Skipped(category.id, file, i18n("not restored on this system")))

    # The saved content per file, fitted to this system before anything is compared.
    backed: dict[str, KConfigFile] = {}
    rewritten: dict[str, int] = {}
    for file, entry in entries.items():
        member = members.get(file)
        if member is None:
            continue
        document = filter_document(member.document, entry, manifest.never_groups)
        rewritten[file] = _rewrite_homes(document, *homes)
        system_files.move(file, document, moved)
        backed[file] = document
    plan.notes += layout.adjust(backed, archive.meta, system, missing_screens)
    # An application without any settings, neither in the backup nor here: no questions about
    # its defaults either.
    not_used = category.section == "applications" and category.id not in held

    for file, entry in entries.items():
        path = config_home / file
        try:
            current = KConfigFile.read(path) if path.is_file() else KConfigFile()
        except OSError as error:
            # The rest can be restored; this file could not be backed up before, either.
            plan.skipped.append(Skipped(category.id, file, error.strerror or str(error)))
            if file in backed:
                text = i18n(
                    "{path} cannot be read ({reason}), so its settings are not restored",
                    path=paths.short(path),
                    reason=error.strerror or error,
                )
                plan.notes.append(layout.Note(text, "unreadable", warning=True))
            continue
        theme_scheme = moved_scheme.add_moved(file, current, config_home, data_dirs)
        saved = backed.get(file)
        if saved is not None and not comparing:
            for text, makes in this_system.fit(file, saved, current, home):
                if makes is not None:
                    plan.notes.append(
                        layout.Note(text, "folder", warning=True, category=category.id)
                    )
                elif entry.system_specific and not same_system:  # not asked for yet
                    plan.skipped.append(Skipped(category.id, file, text))
                else:
                    plan.notes.append(
                        layout.Note(text, "absent", warning=True, category=category.id)
                    )
        associations = file == default_apps.FILE and not comparing
        installed = launchers.desktop_ids(data_dirs) if associations else {}
        if associations:
            installed |= {Path(p).name: Path(p) for p in coming if p.endswith(".desktop")}
        if associations and saved is not None:
            default_apps.keep_working(saved, current, installed)
        decisions = _decisions(
            archive, category.id, entry, manifest, saved or KConfigFile(), current, new_defaults
        )
        if not (same_system or comparing):
            # At its default there: nothing to keep that would fit here.
            decisions = [d for d in decisions if not entry.is_system_specific((d.group,), d.key)]
        decided = {((d.group,), d.key) for d in decisions}
        reset = resets.of(current, saved, entry, manifest, decided) if resets else []
        for change in reset:
            if theme_scheme and (change.group, change.key) == moved_scheme.PLACE:
                change.target = theme_scheme  # to remove it would do nothing
        if associations and not same_system:
            reset = []  # applications that only this system has
        if saved is None and not_used and not reset:
            decisions.clear()
        if saved is None and not (decisions or reset) and not (comparing and path.is_file()):
            continue
        plan.decisions.extend(decisions)
        saved = saved or KConfigFile()

        config = ConfigPlan(category.id, file, path, entry, home_rewritten=rewritten.get(file, 0))
        for group in saved.groups():
            for (key, locale), item in saved.entries(group).items():
                if (group, key) in decided and locale is None:
                    continue
                now = current.get(group, key, locale)
                target = None if item.deleted else item.value
                if file == origin.SHORTCUTS and target is not None:
                    target = origin.restored_shortcut(group, key, now, target)
                same = now in (target, item.value)  # also a deleted entry that is not set here
                if saved.verbatim and now and target:  # Plasma 5 writes it in another way
                    same = by_qt.items(now) == by_qt.items(target)
                if same:
                    config.unchanged += 1
                else:
                    config.changes.append(
                        KeyChange(group, key, locale, now, target, "backup", item.expand)
                    )
        if not comparing:
            for change in config.changes:
                change.folder = this_system.to_make(file, change.target, home)
        if entry.replace:
            config.replacement = saved
        if entry.replace or comparing:
            config.changes += _removed(current, saved, entry, manifest, decided)
        config.changes += reset
        # Each group in one piece, as they are shown under its name.
        order = {group: n for n, group in enumerate(dict.fromkeys(c.group for c in config.changes))}
        config.changes.sort(key=lambda change: order[change.group])
        if entry.system_specific and not (same_system or comparing):
            fits: list[KeyChange] = []
            for change in config.changes:
                specific = entry.is_system_specific(change.group, change.key)
                (config.system_specific if specific else fits).append(change)
            config.changes = fits
        plan.config.append(config)
        if not comparing:
            _plan_commands(plan, config, coming)
            _name_missing_apps(plan, config, data_dirs)


def _name_missing_apps(plan: Plan, config: ConfigPlan, data_dirs: list[Path]) -> None:
    """Name the default applications, and the terminal, that are not here."""
    wanted: dict[str, None] = {}
    for change in config.changes:
        if config.file == default_apps.FILE and change.group == (default_apps.DEFAULTS,):
            before = default_apps.apps(change.current)
            wanted |= dict.fromkeys(a for a in default_apps.apps(change.target) if a not in before)
        elif change.key == default_apps.TERMINAL and change.target:
            wanted[change.target] = None
    installed = launchers.desktop_ids(data_dirs) if wanted else {}
    for app in wanted:
        if problem := launchers.problem(app, installed):
            plan.missing_apps.append(
                launchers.MissingApp(app, [default_apps.place()], problem, command=config.category)
            )


def _plan_commands(plan: Plan, config: ConfigPlan, coming: Collection[str]) -> None:
    """Name the commands of the power management and the clipboard that will not work here.
    ``coming``: files the restore brings."""
    if config.file == power.NEW:
        keys, place = power.COMMANDS, power.place()
    elif config.file == search.ACTIONS:
        keys, place = search.COMMANDS, search.place()
    else:
        return
    commanded = {c.target for c in config.changes if c.key in keys and c.target}
    for line in sorted(commanded):
        if problem := commands.Command("", line, line).problem(coming):
            plan.missing_apps.append(
                launchers.MissingApp(line, [place], problem, command=config.category)
            )


def _removed(
    current: KConfigFile,
    saved: KConfigFile,
    entry: ConfigEntry,
    manifest: Manifest,
    decided: set[tuple[GroupPath, str]],
) -> list[KeyChange]:
    """Keys in the replaced scope that exist here but not in the archive."""
    removed = []
    for group in current.groups():
        if not wants_group(entry, group, manifest.never_groups):
            continue
        kept = saved.entries(group)
        for (key, locale), item in current.entries(group).items():
            if (key, locale) in kept or item.deleted or not wants_key(entry, group, key):
                continue
            if (group, key) in decided:
                continue
            removed.append(KeyChange(group, key, locale, item.value, None, "backup"))
    return removed


class _Resets:
    """The settings here that go back to their default with a restore: a backup only has
    what is set, so one it looked at and does not have was at its default then."""

    def __init__(self, archive: Archive, target: Target, same_system: bool) -> None:
        self.same_system = same_system
        self.scope = archive.scope
        self.defaults = archive.defaults
        saved, here = plasma.major(archive.meta.get("plasma")), plasma.major(target.plasma)
        self.same_plasma = saved is not None and saved == here
        devices = archive.meta.get("input_devices") or []
        self.devices = {
            tuple(str(device.get(name)) for name in ("vendor", "product", "name"))
            for device in devices
        }
        self.device_names = {str(device.get("name")) for device in devices}
        self.here = origin.Classifier(
            defaults.to_json(target.new_defaults),
            None,
            lambda _name, _digest: None,
            known.defaults(target.components),
        )

    def of(
        self,
        current: KConfigFile,
        saved: KConfigFile | None,
        entry: ConfigEntry,
        manifest: Manifest,
        decided: set[tuple[GroupPath, str]],
    ) -> list[KeyChange]:
        looked_at = self.scope.get(entry.file, [])
        if not looked_at and self.same_system:
            # A file of a kind, such as for the notifications of one program, that was not there.
            # On another system, that program may not have been there either.
            looked_at = [
                e for entries in self.scope.values() for e in entries if e.matches(entry.file)
            ]
        # Panels and the like are replaced as a whole. Without any in the backup, nothing is
        # known about them, and taking them away would leave no panel.
        if not looked_at or entry.replace:
            return []
        found = []
        saved = saved or KConfigFile()
        own_keys = origin.own_keys(saved) if entry.file == origin.SHORTCUTS else frozenset()
        for change in _removed(current, saved, entry, manifest, decided):
            if not any(
                wants_group(e, change.group, ()) and wants_key(e, change.group, change.key)
                for e in looked_at
            ):
                continue
            if self._stays(entry.file, change):
                continue
            if entry.file == origin.SHORTCUTS and change.current is not None:
                change.target = origin.reset_shortcut(
                    change.group, change.key, change.current, own_keys
                )
                if change.target == change.current:
                    continue
            change.reason = "reset"
            found.append(change)
        return found

    def _stays(self, file: str, change: KeyChange) -> bool:
        """Whether a setting that is not in the backup is left as it is here."""
        group, key = change.group, change.key
        # Another Plasma may simply not have had it: only what is known to have been there.
        recorded = self.defaults.get(file, {}).get("][".join(group), {})
        if not self.same_plasma and key not in recorded:
            return True
        if self._of_new_device(file, group):
            return True
        # An activity made since, a folder for something that only this system has one for, and
        # the tiles that KWin has made for a screen or desktop since.
        if file in (layout.ACTIVITIES, this_system.FOLDERS) or (
            file == "kwinrc" and group[:1] == ("Tiling",)
        ):
            return True
        # Dolphin notes which version of its settings it has. Without that it would take its
        # next start for the first one and change its window.
        if key == "Version":
            return True
        # Written although it is the default, as some applications do: nothing would change.
        verdict = self.here.classify(file, group, key, change.locale, change.current)
        return file != origin.SHORTCUTS and verdict.origin == "default"

    def _of_new_device(self, file: str, group: GroupPath) -> bool:
        """Whether a group is for a mouse, touchpad or tablet that was not there when the
        backup was made, or may not have been: only KWin on Wayland lists them."""
        if file == "touchpadxlibinputrc":
            return bool(group) and group[0] not in self.device_names
        if len(group) == 4 and group[0] == "Libinput":
            return group[1:] not in self.devices
        if len(group) >= 3 and group[0] == "ButtonRebinds" and group[1].startswith("Tablet"):
            return group[2] not in self.device_names
        return False


def _rewrite_homes(document: KConfigFile, old_home: str | None, new_home: str) -> int:
    # With "/" as the home folder, every path would seem to be in it.
    if not old_home or old_home == new_home or not old_home.strip("/"):
        return 0
    count = 0
    for group in document.groups():  # some are named after a folder, such as that of the trash
        moved = tuple(_rewrite_home(part, old_home, new_home) for part in group)
        if moved != group:
            for (key, locale), item in document.entries(group).items():
                document.set(moved, key, item.value or "", locale, expand=item.expand)
                count += 1
            document.remove_group(group, subgroups=False)
    for group in document.groups():
        for (key, locale), item in document.entries(group).items():
            if item.value is None:
                continue
            value = _rewrite_home(item.value, old_home, new_home)
            if value != item.value:
                document.set(group, key, value, locale, expand=item.expand)
                count += 1
    return count


def _decisions(
    archive: Archive,
    category: str,
    entry: ConfigEntry,
    manifest: Manifest,
    backed: KConfigFile,
    current: KConfigFile,
    new_defaults: defaults.Index,
) -> list[DefaultDecision]:
    found = []
    for group, keys in archive.defaults.get(entry.file, {}).items():
        if not wants_group(entry, (group,), manifest.never_groups):
            continue
        for key, old in keys.items():
            if not wants_key(entry, (group,), key):
                continue
            new = new_defaults.get(entry.file, {}).get(group, {}).get(key)
            if new is None or origin.same(old["value"], new.value, new.type):
                continue
            value = backed.get((group,), key)
            if value is not None and not origin.same(value, old["value"], old["type"]):
                continue  # a deliberate setting, restored as it is
            if changed_defaults.is_settled(entry.file, group, key, old["value"], new.value):
                continue  # keeping the old one would do nothing, or harm
            found.append(
                DefaultDecision(
                    category=category,
                    file=entry.file,
                    group=group,
                    key=key,
                    type=new.type,
                    old_default=old["value"],
                    new_default=new.value,
                    current=current.get((group,), key),
                    label=new.label,
                )
            )
    return found


def _rewrite_home(value: str, old_home: str, new_home: str) -> str:
    pattern = re.escape(old_home.rstrip("/")) + r"(?=/|$|[;,\"'])"
    return re.sub(pattern, lambda _: new_home.rstrip("/"), value)


# -- data ---------------------------------------------------------------------------------


class _Members:
    """An archive's data members, sorted once into those of each category and first path
    part: a category's paths are looked up in a few hundred members, not all 84,000 of an
    archive with an icon theme each time."""

    def __init__(self, members: list[DataMember]) -> None:
        self.by_path = {m.path: m for m in members}
        self.by_category: dict[str, list[DataMember]] = {}
        self.groups: dict[tuple[str | None, str], list[DataMember]] = {}
        for member in members:
            top = member.path.split("/", 1)[0]
            self.groups.setdefault((member.category, top), []).append(member)
            self.by_category.setdefault(member.category, []).append(member)
        for member in self.by_path.values():  # each path once, in any category
            self.groups.setdefault((None, member.path.split("/", 1)[0]), []).append(member)

    def under(self, path: str, category: str | None = None) -> list[DataMember]:
        """The members at ``path`` or below it; of ``category``, or of any (each path once)."""
        found = self.groups.get((category, path.split("/", 1)[0]), [])
        return [m for m in found if m.path == path or m.path.startswith(path + "/")]


def _plan_data(
    plan: Plan,
    archive: Archive,
    category: Category,
    system: Target,
    ours: _Members,
    theirs: _Members | None,
    coming: Collection[str],
    same_system: bool,
) -> None:
    data_home, baseline = system.data_home, system.baseline
    claimed: set[str] = set()
    folders = commands.FOLDERS if category.commands else ()
    own_types = (file_types.FOLDER,) if category.file_types else ()
    started = tuple(autostart.FOLDERS) if category.autostart else ()
    own = own_apps.FOLDERS if category.own_apps else ()
    for path in (*category.data, *folders, *own_types, *started, *own):
        mine = ours.under(path, category.id)
        shared = category.id if path in commands.FOLDERS else None  # two categories use it
        others = theirs.under(path, shared) if theirs is not None else []
        if not mine and not others:
            continue
        claimed.update(m.path for m in mine)
        root = paths.place(path, data_home, system.home)
        if path in started and theirs is None:
            for member in mine:
                _plan_autostart(plan, archive, category.id, member, system, coming, same_system)
            continue
        if path in own and theirs is None:
            for member in mine:
                _plan_own_app(plan, archive, category.id, member, system, coming, same_system)
            continue
        if path == places.FILE and theirs is None:
            continue  # once all settings are known, see ``compute()``
        if path in bookmarks.FILES and theirs is None:
            for member in mine:
                _plan_bookmarks(plan, archive, category.id, member, system, ours)
            continue
        if path == folder_view.FILE and theirs is None:
            for member in mine:
                _plan_view(plan, archive, category.id, member, system)
            continue
        data = DataPlan(category.id, path, root)
        for member in mine:
            if baseline is not None and theirs is not None:
                _compare_member(archive, baseline, data, member, theirs.by_path.get(member.path))
            elif member.path in bookmarks.FILES and theirs is None:
                _plan_bookmarks(plan, archive, category.id, member, system, ours)
            elif path in folders:
                _plan_command(plan, archive, data, member, system, coming)
            elif path in own_types and not _is_file_type(archive, member):
                reason = i18n("not a file type of your own")
                plan.skipped.append(Skipped(category.id, member.path, reason))
            elif path in category.only and member.info.isdir():
                continue  # made for the files in it
            elif not category.takes(path, member.path):
                reason = i18n("not a file of this kind")
                plan.skipped.append(Skipped(category.id, member.path, reason))
            else:
                target = paths.place(member.path, data_home, system.home)
                _plan_member(plan, archive, data, member, target, root)
                if commands.is_action(member.path):
                    _plan_action(plan, archive, data, member, system, coming)
                elif fonts.is_rules(member.path):
                    _plan_font_rules(archive, data, member, target, system, same_system)
                elif path in category.only:
                    _adjust_home(archive, data, member, system)
        if theirs is not None:
            present = {m.path for m in mine}
            data.removed = sorted(
                m.path for m in others if m.path not in present and not m.info.isdir()
            )
        plan.data.append(data)

    for member in ours.by_category.get(category.id, []):
        if member.path not in claimed:
            plan.skipped.append(
                Skipped(category.id, member.path, i18n("not restored on this system"))
            )


def _is_file_type(archive: Archive, member: DataMember) -> bool:
    info = member.info
    folder, _, name = member.path.rpartition("/")
    return (
        folder == file_types.FOLDER
        and info.isfile()
        and info.size <= file_types.MAX_SIZE
        and file_types.is_own(name, archive.read(info))
    )


def _adjust_home(archive: Archive, data: DataPlan, member: DataMember, system: Target) -> None:
    """The home folder in a file that is written as it is: no line of it is made anew, as its
    format only looks like that of KDE's settings."""
    old_home, new_home, info = archive.meta.get("home"), str(system.home), member.info
    planned = [w for w in data.writes if w.member is member]
    if not planned or not info.isfile() or info.size > commands.MAX_SIZE:
        return
    if not old_home or old_home == new_home or not old_home.strip("/"):
        return
    saved = archive.read(info)
    lines = saved.decode("utf-8", "surrogateescape").split("\n")
    text = "\n".join(_rewrite_home(line, old_home, new_home) for line in lines)
    content = text.encode("utf-8", "surrogateescape")
    if content == saved:
        return
    for write in planned:
        write.content = content
        if write.status == "changed" and write.target.read_bytes() == content:
            data.writes.remove(write)
            data.unchanged += 1


def _own_app(archive: Archive, member: DataMember, system: Target) -> KConfigFile | None:
    """The desktop file of an application of the user's own; None if it is not one, or stands in
    for an application that is missing here."""
    info = member.info
    if not own_apps.is_app(member.path) or not info.isfile() or info.size > commands.MAX_SIZE:
        return None
    document = KConfigFile.parse(archive.read(info))
    name = PurePosixPath(member.path).name
    if not own_apps.is_own(document) and not own_apps.stands_in(name, system.system_dirs):
        return None
    return document


def _plan_own_app(
    plan: Plan,
    archive: Archive,
    category: str,
    member: DataMember,
    system: Target,
    coming: Collection[str],
    same_system: bool,
) -> None:
    """An application of the user's own, or a file of the menu editor. From another system, one that
    would replace an application of this system only if the user wants it: it has the command of
    the old one, which may not work here."""
    info = member.info
    target = paths.place(member.path, system.data_home, system.home)

    def skip(reason: str) -> None:
        plan.skipped.append(Skipped(category, member.path, reason))

    if not own_apps.is_one(member.path) or not info.isfile() or info.size > commands.MAX_SIZE:
        return skip(i18n("not a file of this kind"))
    is_app = own_apps.is_app(member.path)
    document = _own_app(archive, member, system) if is_app else None
    if is_app and document is None:
        return skip(i18n("the application you changed is not installed here"))
    saved, content = archive.read(info), None
    if document is not None and _rewrite_homes(
        document, archive.meta.get("home"), str(system.home)
    ):
        saved = content = document.dump()
    replaces = is_app and own_apps.stands_in(target.name, system.system_dirs)
    named = document if is_app or member.path == own_apps.MENU else KConfigFile.parse(saved)
    data = DataPlan(
        category,
        member.path,
        target.parent,
        title=own_apps.title(member.path, named),
        about=own_apps.about(member.path, replaces),
    )
    status: Literal["new", "changed"] = "new"
    if os.path.lexists(target):
        if target.is_symlink() or not target.is_file():
            return skip(i18n("exists and is not a regular file"))
        if not os.access(target, os.R_OK):
            return skip(i18n("cannot be read"))
        here = target.read_bytes()
        if (
            here != saved
            and is_app
            and not replaces
            and not own_apps.is_own(KConfigFile.parse(here))
        ):
            return skip(i18n("an application of this system has the same name"))
        status = "changed"
        if here == saved:
            data.unchanged = 1
            plan.data.append(data)
            return None
    write = DataFile(member, target, status, content)
    only_there = replaces and not same_system
    if only_there:
        data.adapted.append((None, write))
    else:
        data.writes.append(write)
    plan.data.append(data)
    if document is not None:
        wanted = own_apps.command(document, target.name)
        if problem := wanted.problem(coming):
            plan.missing_apps.append(
                launchers.MissingApp(
                    wanted.name,
                    [own_apps.place()],
                    problem,
                    command=category,
                    system_specific=only_there,
                )
            )
    return None


def _plan_autostart(
    plan: Plan,
    archive: Archive,
    category: str,
    member: DataMember,
    system: Target,
    coming: Collection[str],
    same_system: bool,
) -> None:
    """A file that starts with the session: from another system only if the user wants it. The home
    folder is adjusted in a desktop file, but not in a script."""
    info = member.info
    target = paths.place(member.path, system.data_home, system.home)

    def skip(reason: str) -> None:
        plan.skipped.append(Skipped(category, member.path, reason))

    if not autostart.is_one(member.path):
        return skip(i18n("not a file of this kind"))
    if not info.isfile() or info.size > autostart.MAX_SIZE:
        return skip(i18n("not a file of this kind"))
    saved, content, document = archive.read(info), None, None
    if autostart.is_entry(member.path):
        document = KConfigFile.parse(saved)
        if _rewrite_homes(document, archive.meta.get("home"), str(system.home)):
            saved = content = document.dump()
    data = DataPlan(
        category,
        member.path,
        target.parent,
        title=autostart.title(member.path, document),
        about=autostart.about(member.path, document),
    )
    status: Literal["new", "changed"] = "new"
    if os.path.lexists(target):
        if target.is_file() and not os.access(target, os.R_OK):
            return skip(i18n("cannot be read"))
        if target.is_file() and target.read_bytes() == saved:  # also where a link leads
            data.unchanged = 1
            plan.data.append(data)
            return None
        if target.is_symlink() or not target.is_file():
            return skip(i18n("exists and is not a regular file"))
        status = "changed"
    write = DataFile(member, target, status, content)
    if same_system:
        data.writes.append(write)
    else:
        data.adapted.append((None, write))
    plan.data.append(data)
    if document is not None and (problem := autostart.problem(member.path, document, coming)):
        plan.missing_apps.append(
            launchers.MissingApp(
                data.title,
                [autostart.place()],
                problem,
                command=category,
                system_specific=not same_system,
            )
        )
    return None


def _plan_action(
    plan: Plan,
    archive: Archive,
    data: DataPlan,
    member: DataMember,
    system: Target,
    coming: Collection[str],
) -> None:
    """The commands of an action for a device or files: with the home folder adjusted, and named
    if they will not work here."""
    info = member.info
    if not info.isfile() or info.size > commands.MAX_SIZE:
        return
    document = KConfigFile.parse(archive.read(info))
    if _rewrite_homes(document, archive.meta.get("home"), str(system.home)):
        content = document.dump()
        for write in [w for w in data.writes if w.member is member]:
            if write.status == "changed" and write.target.read_bytes() == content:
                data.writes.remove(write)
                data.unchanged += 1
            write.content = content
    for action in commands.actions(member.path, document):
        if problem := action.problem(coming):
            place = commands.actions_place(member.path)
            plan.missing_apps.append(
                launchers.MissingApp(action.name, [place], problem, command=data.category)
            )


def _plan_font_rules(
    archive: Archive,
    data: DataPlan,
    member: DataMember,
    target: Path,
    system: Target,
    same_system: bool,
) -> None:
    """The rules for drawing fonts, with the home folder adjusted. From another system without
    those that only fit its screen, unless the user wants them."""
    info = member.info
    if not info.isfile() or info.size > fonts.MAX_SIZE:
        return
    planned = [w for w in data.writes if w.member is member]
    here = None
    if os.path.lexists(target):
        if target.is_symlink() or not target.is_file() or not os.access(target, os.R_OK):
            return  # skipped
        here = target.read_bytes()
    saved = archive.read(info).decode("utf-8", "surrogateescape")
    old_home = archive.meta.get("home")
    if old_home and old_home.strip("/"):
        saved = _rewrite_home(saved, old_home, str(system.home))

    def write(text: str) -> DataFile | None:
        content = text.encode("utf-8", "surrogateescape")
        if content == here:
            return None
        return DataFile(member, target, "new" if here is None else "changed", content)

    whole = fitting = write(saved)
    if not same_system:
        ours = (here or b"").decode("utf-8", "surrogateescape")
        text = fonts.with_pixels_of(saved, ours)
        if text != saved:
            empty = here is None and not fonts.has_rules(text)
            fitting = None if empty else write(text)
            data.adapted.append((fitting, whole))
    if planned:
        data.writes = [w for w in data.writes if w.member is not member]
    else:
        data.unchanged -= 1
    if fitting is None:
        data.unchanged += 1
    else:
        data.writes.append(fitting)


def _plan_places(
    plan: Plan,
    archive: Archive,
    category: str,
    member: DataMember,
    system: Target,
    same_system: bool,
) -> None:
    """The places in Dolphin's sidebar, together with those that only this system has. From
    another system without those on a disk that is missing here, unless the user wants them.

    KDE's own places lead to the folders for documents and the like, which the same restore may
    change. So this plans with those it would set, and looks again once they are written: the user
    may leave them out."""
    info, target = member.info, system.data_home / places.FILE

    def skip(reason: str) -> None:
        plan.skipped.append(Skipped(category, member.path, reason))

    if member.path != places.FILE or not info.isfile() or info.size > xbel.MAX_SIZE:
        return skip(i18n("not a file of this kind"))
    content = archive.read(info)
    if places.Places.parse(content) is None:
        return skip(i18n("not a file of this kind"))
    here = None
    if os.path.lexists(target):
        if target.is_symlink() or not target.is_file():
            return skip(i18n("exists and is not a regular file"))
        if not os.access(target, os.R_OK):
            return skip(i18n("cannot be read"))
        here = places.Places.parse(target.read_bytes())
    old_home = archive.meta.get("home")
    planned = this_system.folders(system.config_home, system.home)
    coming = set()
    for config in plan.config:
        if config.file == this_system.FOLDERS:
            for change in (*config.changes, *config.system_specific):
                if folder := this_system.folder(change.target or "", system.home):
                    planned[change.key] = folder
                if change.folder:
                    coming.add(change.folder)

    def missing(path: str) -> bool:
        return not below(path, system.home) and not os.path.exists(path)

    def made(
        everything: bool, folders: Mapping[str, Path], coming: Collection[Path] = ()
    ) -> tuple[bool, places.Places]:
        """Whether something is left out, and the places."""
        saved = places.Places.parse(content)
        assert saved is not None
        if old_home and old_home.strip("/"):
            saved.move_home(old_home, str(system.home))
        left_out = False
        if not same_system:
            saved.use_folders(folders, coming)
            left_out = not everything and saved.leave_out(missing, here)
        if here is not None:
            saved.add_to(here, same_system)
        return left_out, saved

    def write(everything: bool) -> tuple[bool, DataFile | None]:
        """Whether something is left out, and what to write; None if nothing would change."""
        left_out, saved = made(everything, planned, coming)
        if here is not None and saved.same_as(here):
            return left_out, None

        def at_last() -> bytes:
            return made(everything, this_system.folders(system.config_home, system.home))[1].dump()

        status: Literal["new", "changed"] = "changed" if target.exists() else "new"
        return left_out, DataFile(member, target, status, saved.dump(), at_last)

    data = DataPlan(category, member.path, target.parent)
    left_out, fitting = write(everything=False)
    if left_out:
        whole = write(everything=True)[1]
        data.adapted.append((fitting, whole))
    if fitting is None:
        data.unchanged = 1
    else:
        data.writes.append(fitting)
    plan.data.append(data)
    return None


def _plan_bookmarks(
    plan: Plan,
    archive: Archive,
    category: str,
    member: DataMember,
    system: Target,
    ours: _Members,
) -> None:
    """Bookmarks, together with those that only this system has."""
    info = member.info
    shared, dolphins = (system.data_home / f for f in (bookmarks.SHARED, bookmarks.DOLPHIN))
    target = system.data_home / member.path
    # Dolphin only reads its own file as long as the shared one is missing. So its bookmarks go
    # where it will look for them, and those it has now go along into a new shared file.
    if target == dolphins and bookmarks.SHARED not in ours.by_path and shared.is_file():
        target = shared
    read_from = dolphins if target == shared and not os.path.lexists(shared) else target

    def skip(reason: str) -> None:
        plan.skipped.append(Skipped(category, member.path, reason))

    if member.path not in bookmarks.FILES or not info.isfile() or info.size > xbel.MAX_SIZE:
        return skip(i18n("not a file of this kind"))
    saved = bookmarks.Bookmarks.parse(archive.read(info))
    if saved is None:
        return skip(i18n("not a file of this kind"))
    if os.path.lexists(target) and (target.is_symlink() or not target.is_file()):
        return skip(i18n("exists and is not a regular file"))
    try:
        here = bookmarks.Bookmarks.parse(read_from.read_bytes()) if read_from.is_file() else None
    except OSError:
        return skip(i18n("cannot be read"))
    old_home = archive.meta.get("home")
    if old_home and old_home.strip("/"):
        saved.move_home(old_home, str(system.home))
    data = DataPlan(category, member.path, target.parent)
    if here is not None:
        saved.add(here)
    if here is not None and read_from == target and saved.same_as(here):
        data.unchanged = 1
    else:
        status: Literal["new", "changed"] = "changed" if target.exists() else "new"
        data.writes.append(DataFile(member, target, status, saved.dump()))
    plan.data.append(data)
    return None


def _plan_view(
    plan: Plan, archive: Archive, category: str, member: DataMember, system: Target
) -> None:
    """Dolphin's view for all folders. What applies now need not be in the file."""
    info, target = member.info, system.data_home / folder_view.FILE

    def skip(reason: str) -> None:
        plan.skipped.append(Skipped(category, member.path, reason))

    if member.path != folder_view.FILE or not info.isfile() or info.size > folder_view.MAX_SIZE:
        return skip(i18n("not a file of this kind"))
    content = archive.read(info)
    if not folder_view.has_view(content):
        return skip(i18n("not a file of this kind"))
    if os.path.lexists(target) and (target.is_symlink() or not target.is_file()):
        return skip(i18n("exists and is not a regular file"))
    try:
        here = folder_view.read(target)
    except OSError:
        return skip(i18n("cannot be read"))
    data = DataPlan(category, member.path, target.parent)
    if here is not None and folder_view.same(content, here):
        data.unchanged = 1
    else:
        status: Literal["new", "changed"] = "new" if here is None else "changed"
        data.writes.append(DataFile(member, target, status))
    plan.data.append(data)
    return None


def _plan_command(
    plan: Plan,
    archive: Archive,
    data: DataPlan,
    member: DataMember,
    system: Target,
    coming: Collection[str],
) -> None:
    """A command that has a global shortcut. It lies among the applications, so nothing but
    such a command is written there, and nothing else is replaced."""
    path = system.data_home / member.path
    info = member.info

    def skip(reason: str) -> None:
        plan.skipped.append(Skipped(data.category, member.path, reason))

    saved = None
    if info.isfile() and info.size <= commands.MAX_SIZE and path.parent == data.root:
        document = KConfigFile.parse(archive.read(info))
        saved = commands.parse(path.name, document)
    if saved is None or path.suffix != ".desktop":
        return skip(i18n("not the command of a shortcut"))
    others = [d / member.path for d in system.data_dirs if d != system.data_home]
    if any(os.path.lexists(other) for other in others):
        return skip(i18n("an application of this system has the same name"))
    content = None
    if _rewrite_homes(document, archive.meta.get("home"), str(system.home)):
        content = document.dump()
    command = commands.parse(path.name, document)
    assert command is not None
    if os.path.lexists(path):
        if path.is_symlink() or commands.read(path) is None:
            return skip(i18n("exists and is not the command of a shortcut"))
        if path.read_bytes() == (archive.read(info) if content is None else content):
            data.unchanged += 1
        else:
            data.writes.append(DataFile(member, path, "changed", content))
    else:
        data.writes.append(DataFile(member, path, "new", content))
    plan.shortcut_commands.append(command)
    if problem := command.problem(coming):
        plan.missing_apps.append(
            launchers.MissingApp(command.name, [commands.place()], problem, command=data.category)
        )
    return None


def _plan_files(
    plan: Plan, archive: Archive, manifest: Manifest, system: Target, wanted: list[str]
) -> list[DataPlan]:
    """The files that settings name, such as scripts. Their paths come from the backup, so only
    those are taken that a setting names which is restored too (see home_files.py). A file is in
    the backup once, but planned for each category that names it, as any may be left out."""
    named = home_files.named(_settings(archive, manifest), archive.meta.get("home") or "")
    uses: dict[str, list[tuple[str, home_files.Named]]] = {}
    for (category, path), what in named.items():
        uses.setdefault(path, []).append((category, what))
    baseline = system.baseline
    others = {m.path: m for m in baseline.files} if baseline is not None else {}
    same_system = made_on(archive, system.identity) == "this"

    def asked_for(file: str) -> bool:
        """Whether it is a desktop file that is left out for another system."""
        name = PurePosixPath(file).name
        return autostart.is_entry(file) or (
            own_apps.is_app(file) and own_apps.stands_in(name, system.system_dirs)
        )

    # Those that something else names as well.
    used = home_files.named(
        (s for s in _settings(archive, manifest) if not asked_for(s[1])),
        archive.meta.get("home") or "",
    )
    found = []
    for member in archive.files:
        place = "~/" + member.path
        if member.path not in uses:
            if member.category in wanted:
                reason = i18n("no setting uses it")
                plan.skipped.append(Skipped(member.category, place, reason))
            continue
        for category, what in uses[member.path]:
            if category not in wanted:
                continue
            data = DataPlan(category, place, system.home, kind=what.kind)
            if baseline is not None:
                _compare_member(archive, baseline, data, member, others.get(member.path))
            else:
                _plan_file(plan, archive, data, member, what, system, same_system)
                if not same_system and (category, member.path) not in used:
                    data.only_started = True
                    data.adapted, data.writes = [(None, w) for w in data.writes], []
            if data.writes or data.kept or data.unchanged or data.adapted:
                found.append(data)
    ours = {m.path for m in archive.files}
    for path, other in others.items():
        if path not in ours and other.category in wanted:
            kind = "command"  # nothing is made of it, only that it is one of these files
            found.append(
                DataPlan(other.category, "~/" + path, system.home, removed=[path], kind=kind)
            )
    return found


def _plan_file(
    plan: Plan,
    archive: Archive,
    data: DataPlan,
    member: DataMember,
    what: home_files.Named,
    system: Target,
    same_system: bool,
) -> None:
    target = system.home / member.path
    skipped = len(plan.skipped)
    reason = home_files.refusal_at(target, system.home, what.kind)
    if reason is None and what.kind == "command" and _is_looked_after(target, system):
        reason = i18n("not a place for scripts")
    if reason is not None:
        plan.skipped.append(Skipped(data.category, data.path, reason))
    else:
        if what.kind != "command":  # sounds and pictures are not run
            info = copy.copy(member.info)
            info.mode &= 0o644
            member = replace(member, info=info)
        _plan_member(plan, archive, data, member, target, system.home)
        if data.writes and data.writes[0].status == "changed":
            data.kept_for = "differs"
        elif data.writes and what.kind == "command" and home_files.hides_program(target):
            data.kept_for = "same-name"
        elif (
            data.writes
            and what.kind == "command"
            # One that only claims to be from this system would have to know its id.
            and not same_system
            and home_files.in_hidden_folder(target, system.home)
        ):
            data.kept_for = "hidden"
        if data.kept_for is not None:
            data.kept, data.writes = data.writes[0], []
    if len(plan.skipped) > skipped:
        text = i18n(
            "{path} is not restored: {reason}", path=data.path, reason=plan.skipped[-1].reason
        )
        note = layout.Note(text, "unreadable", warning=True)
        if note not in plan.notes:
            plan.notes.append(note)


MAX_LOOKED_AT = 1024 * 1024
"""Larger files are ignored."""


def _plan_added(plan: Plan, archive: Archive, system: Target, same_system: bool) -> list[AddedPlan]:
    """Manually added by the user. The same file is never written by two parts of a restore: what
    the backup has in one of its categories is restored with that, or not at all."""
    baseline = system.baseline
    if baseline is not None:
        return _compare_added(archive, baseline, system)
    if not archive.added:
        return []
    assert system.state_home is not None
    folders = (system.config_home, system.data_home, system.state_home)
    in_category = {str(system.config_home / m.file) for m in archive.config}
    in_category |= {str(paths.place(m.path, system.data_home, system.home)) for m in archive.data}
    in_category |= set(_real(in_category))  # one may be a link here
    old_home = archive.meta.get("home") or ""
    moved = bool(old_home.strip("/")) and old_home != str(system.home)
    found = []

    def skip(path: str, reason: str) -> None:
        plan.skipped.append(Skipped("", "~/" + path, reason))

    for entry in archive.added:
        place = system.home / entry.path
        if reason := added_files.refusal(entry.path, system.home, folders, system.state_home):
            skip(entry.path, reason)
            continue
        if not entry.folder:
            # Written where a link leads, as with settings; a folder may be one itself.
            place = paths.through_links(place)
            if place != system.home / entry.path and not place.parent.is_dir():
                skip(entry.path, i18n("a link to something missing"))
                continue
        root = place if entry.folder else place.parent
        data = DataPlan("", "~/" + entry.path, root)
        for member in entry.members:
            rest = os.path.relpath(member.path, entry.path)
            target = place if rest == "." else place / rest
            same = {str(system.home / member.path), str(target), os.path.realpath(target)}
            if same & in_category and not member.info.isdir():
                skip(member.path, i18n("is restored with its category"))
                continue
            _plan_added_member(archive, data, member, target, root, skip)
        for write in data.writes:
            write.as_it_is = True
        sort = _sort_added(entry.path, system, entry.folder)
        changed = [w for w in data.writes if w.is_file and w.status == "changed"]
        added = AddedPlan(
            entry.path,
            data,
            sort,
            other_system=not same_system,
            changed=len(changed),
            newer=sum(_is_newer_here(w) for w in changed),
        )
        if moved:
            added.old_home = sum(
                old_home.encode() in archive.read(w.member.info)
                for w in data.writes
                if w.member.info.isfile() and w.member.info.size <= MAX_LOOKED_AT
            )
        if data.writes or data.unchanged:
            found.append(added)
    return found


def _real(files: Iterable[str]) -> Iterator[str]:
    """Where they lead. Each folder is only looked up once: an icon theme has a hundred thousand
    files."""
    folders: dict[str, str] = {}
    for file in files:
        folder, name = os.path.split(file)
        if folder not in folders:
            folders[folder] = os.path.realpath(folder)
        there = os.path.join(folders[folder], name)
        yield os.path.realpath(there) if os.path.islink(there) else there


def _sort_added(path: str, system: Target, folder: bool) -> added_files.Sort:
    return added_files.sort_of(
        path, system.home, system.config_home, system.data_home, folder=folder
    )


def _is_newer_here(write: DataFile) -> bool:
    try:
        return int(os.lstat(write.target).st_mtime) > int(write.member.info.mtime)
    except OSError:  # gone in the meantime
        return False


def _plan_added_member(
    archive: Archive,
    data: DataPlan,
    member: DataMember,
    target: Path,
    root: Path,
    skip: Callable[[str, str], None],
) -> None:
    """As ``_plan_member``, but a link may lead anywhere, such as one of systemd to a service of
    the system: the folder is saved as it is. Nothing is ever written through one that leads out
    of the folder (``apply._write_data``)."""
    info = member.info
    if not info.issym():
        own = Plan()
        _plan_member(own, archive, data, member, target, root)
        for skipped in own.skipped:
            skip(member.path, skipped.reason)
    elif target.is_symlink():
        if os.readlink(target) == info.linkname:
            data.unchanged += 1
        else:
            data.writes.append(DataFile(member, target, "changed"))
    elif os.path.lexists(target):
        skip(member.path, i18n("exists and is not a symlink"))
    else:
        data.writes.append(DataFile(member, target, "new"))


def _compare_added(archive: Archive, baseline: Archive, system: Target) -> list[AddedPlan]:
    ours, theirs = ({a.path: a for a in b.added} for b in (archive, baseline))
    found = []
    for path in sorted({*ours, *theirs}):
        mine, others = (
            {m.path: m for m in side[path].members} if path in side else {}
            for side in (ours, theirs)
        )
        data = DataPlan("", "~/" + path, system.home)
        for member in mine.values():
            _compare_member(archive, baseline, data, member, others.get(member.path))
        data.removed = sorted(p for p, m in others.items() if p not in mine and not m.info.isdir())
        folder = (ours.get(path) or theirs[path]).folder
        sort = _sort_added(path, system, folder)
        found.append(AddedPlan(path, data, sort))
    return found


def _plan_system_files(
    plan: Plan, archive: Archive, manifest: Manifest, system: Target, wanted: list[str]
) -> tuple[list[DataPlan], dict[str, dict[str, str]]]:
    """The wallpapers and sounds of the old system (system_files.py), and for each category
    their old path → the new one. As with other files that settings name, only those are taken
    that a setting names which is restored too."""
    uses = system_files.named(_settings(archive, manifest), archive.meta.get("home") or "")
    baseline = system.baseline
    roots = archive.meta.get("system_files") or {}
    others = {m.path: m for m in baseline.system_files} if baseline is not None else {}
    members: dict[tuple[str, ...], list[DataMember]] = {}
    for member in archive.system_files:
        members.setdefault(tuple(member.path.split("/")[:2]), []).append(member)
    found: list[DataPlan] = []
    moved: dict[str, dict[str, str]] = {}
    for place, files in members.items():
        folder, name = place if len(place) == 2 else ("", place[0])
        sort = system_files.SORTS.get(folder)
        # A sound theme or sound may be named without a path.
        path = roots.get("/".join(place), "")
        root = path if (folder, path) in uses else name
        users = [c for c in uses.get((folder, root), ()) if c in wanted]
        if sort is None or (folder, root) not in uses:
            if files[0].category in wanted:
                plan.skipped.append(
                    Skipped(files[0].category, "/".join(place), i18n("no setting uses it"))
                )
            continue
        by_path = root.startswith("/")
        for category in users:
            if baseline is not None:
                kind = sort.kind if by_path else sort.package
                data = DataPlan(category, path, system.data_home, kind=kind)
                for member in files:
                    _compare_member(archive, baseline, data, member, others.get(member.path))
            elif by_path and os.path.exists(root) and _in_use(manifest, category, system, root):
                continue  # such as on the same system
            elif not by_path and system_files.by_name(root, system.data_dirs) is not None:
                continue
            else:
                data = _plan_system_file(plan, archive, category, sort, name, files, system)
            if not (data.writes or data.kept or data.unchanged):
                continue
            found.append(data)
            if baseline is not None:
                continue
            if by_path:
                moved.setdefault(category, {})[root] = str(system.data_home / folder / name)
            text = i18n(
                "{kind} “{name}”: came with the old system, and is copied to {folder}",
                kind=home_files.about(data.kind or sort.kind),
                name=name,
                folder=paths.short(system.data_home / folder),
            )
            plan.notes.append(layout.Note(text, "copied", category=category))
    return found, moved


def _in_use(manifest: Manifest, category: str, system: Target, root: str) -> bool:
    """Whether a setting of this category names the path here as well."""
    here = (
        (category, e.file, KConfigFile.read_or_empty(system.config_home / e.file))
        for c in manifest.categories
        if c.id == category
        for pattern in c.config
        for e in with_files(pattern, names_for(pattern, system.config_home))
    )
    return any(root == path for _, path in system_files.named(here, str(system.home)))


def _plan_system_file(
    plan: Plan,
    archive: Archive,
    category: str,
    sort: system_files.Sort,
    name: str,
    files: list[DataMember],
    system: Target,
) -> DataPlan:
    folder = system.data_home / sort.folder
    target = folder / name
    whole = f"{sort.folder}/{name}"
    package = files[0].path != whole
    kind = sort.package if package else sort.kind
    data = DataPlan(category, paths.short(target), folder, kind=kind)
    if package and system_files.is_package(sort, target):
        data.unchanged = len(files)  # one of that name is here
        return data
    skipped = len(plan.skipped)
    for member in files:
        rest = member.path.removeprefix(whole).lstrip("/")
        reason = None
        if not system_files.accepts(sort, name, rest):
            reason = i18n("not a file of this kind")
        elif not package:
            reason = home_files.refusal_at(target, system.home, sort.kind)
        if reason is not None:
            plan.skipped.append(Skipped(category, member.path, reason))
            continue
        info = copy.copy(member.info)
        info.mode &= 0o644
        member = replace(member, info=info)
        _plan_member(plan, archive, data, member, system.data_home / member.path, folder)
    if not package and data.writes and data.writes[0].status == "changed":
        data.kept_for, data.kept, data.writes = "differs", data.writes[0], []
    for skip in plan.skipped[skipped:][:1]:
        text = i18n("{path} is not restored: {reason}", path=data.path, reason=skip.reason)
        plan.notes.append(layout.Note(text, "unreadable", warning=True))
    return data


def _name_missing_files(plan: Plan, system: Target) -> None:
    """Name the wallpapers and sounds that restored settings lead to and that will not be
    there."""
    coming = [str(w.target) for d in plan.data for w in d.writes]
    users = {
        home_files.LAYOUT: i18nc("what uses a wallpaper", "the desktop"),
        home_files.LOCKER: i18nc("what uses a wallpaper", "the lock screen"),
    }
    for config in plan.config:
        for change in config.changes:
            path = system_files.path_in(config.file, change.group, change.key, change.target)
            if path and "/" not in path:
                if system_files.by_name(path, system.data_dirs) is not None:
                    continue
                path = str(system.data_home / system_files.SOUNDS.folder / path)
            if not path or os.path.exists(path) or any(paths.inside(c, path) for c in coming):
                continue
            wallpaper = config.file in users
            missing = designs.MissingDesign(
                kind=home_files.about("wallpaper" if wallpaper else "sound"),
                name=Path(path).name,
                effect=i18n("The default wallpaper of this system is shown instead.")
                if wallpaper
                else i18n("The notification makes no sound."),
                category=config.category,
                used_by=[users.get(config.file) or i18nc("what uses a sound", "a notification")],
            )
            if missing not in plan.missing_designs:
                plan.missing_designs.append(missing)


def _name_missing_fonts(
    plan: Plan, archive: Archive, categories: Mapping[str, Category], system: Target
) -> None:
    """Name the fonts that restored settings ask for, and that will not be there."""
    if system.installed_fonts is None:
        return
    have = set(system.installed_fonts)
    if any(d.path in fonts.FOLDERS and (d.writes or d.unchanged) for d in plan.data):
        have.update(archive.meta.get("fonts") or ())
    for name, category in _named_fonts(plan, archive):
        if name.lower() in have:
            continue
        missing = designs.MissingDesign(
            kind=i18n("Font"),
            name=name,
            effect=i18n("Another font is used until this one is installed."),
            category=category,
            used_by=[categories[category].name()],
        )
        if missing not in plan.missing_designs:
            plan.missing_designs.append(missing)


def _named_fonts(plan: Plan, archive: Archive) -> Iterator[tuple[str, str]]:
    """The fonts in what changes, with the category: in settings and in Konsole's profiles."""
    for config in plan.config:
        for change in config.changes:
            if name := fonts.named(change.key, change.target):
                yield name, config.category
    for data in plan.data:
        for write in data.writes:
            info = write.member.info
            if (
                fonts.PROFILES.fullmatch(write.member.path)
                and info.isfile()
                and info.size <= fonts.MAX_SIZE
            ):
                for name in fonts.in_document(KConfigFile.parse(archive.read(info))):
                    yield name, data.category


def _is_looked_after(target: Path, system: Target) -> bool:
    """Whether the settings or applications are there, as XDG variables may put them elsewhere
    than ``home_files.GUARDED`` has them."""
    folders = [system.data_home / folder for folder in commands.FOLDERS]
    return target.parent == system.config_home or any(paths.inside(target, f) for f in folders)


def _settings(archive: Archive, manifest: Manifest) -> Iterator[tuple[str, str, KConfigFile]]:
    """The settings in the backup by category and file, and the desktop files of commands and
    actions; only those that are restored on this system."""
    by_id = {c.id: c for c in manifest.categories}
    for saved in archive.config:
        category = by_id.get(saved.category)
        if category is not None and (
            saved.file == power.OLD
            or any(saved.file == e.file or e.matches(saved.file) for e in category.config)
        ):
            yield saved.category, saved.file, saved.document
    for member in archive.data:
        info = member.info
        category = by_id.get(member.category)
        folder, name = member.path.split("/")[0], PurePosixPath(member.path).name
        by_path = commands.is_action(member.path) or autostart.is_entry(member.path)
        own = category is not None and category.own_apps and own_apps.is_app(member.path)
        if category is not None and (by_path or own):
            name = member.path
        elif category is None or not category.commands or folder not in commands.FOLDERS:
            continue
        if info.isfile() and info.size <= commands.MAX_SIZE:
            yield member.category, name, KConfigFile.parse(archive.read(info))


def _plan_member(
    plan: Plan, archive: Archive, data: DataPlan, member: DataMember, target: Path, root: Path
) -> None:
    info = member.info

    def skip(reason: str) -> None:
        plan.skipped.append(Skipped(data.category, member.path, reason))

    if target == root and not info.isdir():
        return skip(i18n("takes the place of its folder"))
    try:
        # One look at what is there (not following a link): an icon theme has a hundred
        # thousand of these.
        found = os.lstat(target)
    except FileNotFoundError:
        found = None
    except OSError as error:  # such as a file where a folder should be
        return skip(error.strerror or str(error))
    is_link = found is not None and stat.S_ISLNK(found.st_mode)

    if info.issym():
        link = PurePosixPath(info.linkname)
        resolved = os.path.normpath(target.parent / link)
        if link.is_absolute() or not paths.inside(resolved, root):
            return skip(i18n("symlink pointing outside its directory"))
        if is_link and os.readlink(target) == info.linkname:
            data.unchanged += 1
            return None
        if found is not None and not is_link:
            return skip(i18n("exists and is not a symlink"))
        data.writes.append(DataFile(member, target, "changed" if is_link else "new"))
        return None

    if info.isdir():
        # The folder itself may be a link, such as into a repository of dotfiles.
        is_root = target == root and target.is_dir()
        if found is not None and (stat.S_ISDIR(found.st_mode) or is_root):
            pass  # it is there, and only files are counted
        elif found is not None:
            return skip(i18n("exists and is not a directory"))
        else:
            data.writes.append(DataFile(member, target, "new"))
        return None

    if found is not None and not stat.S_ISREG(found.st_mode):
        return skip(i18n("exists and is not a regular file"))
    if found is not None and not os.access(target, os.R_OK):
        return skip(i18n("cannot be read"))
    if found is None:
        data.writes.append(DataFile(member, target, "new"))
    elif found.st_size == info.size and (
        # Same size and time is the same file, as for rsync; a restore gives each file
        # the time it has in the archive. Only files whose time differs are read.
        int(found.st_mtime) == int(info.mtime) or _same_content(target, archive, info)
    ):
        data.unchanged += 1
    else:
        data.writes.append(DataFile(member, target, "changed"))
    return None


def _same_content(path: Path, archive: Archive, info: tarfile.TarInfo) -> bool:
    """Compared a piece at a time: a wallpaper need not be held in memory twice."""
    chunk = 1 << 20
    with path.open("rb") as mine, archive.open(info) as theirs:
        while True:
            ours = mine.read(chunk)
            if ours != theirs.read(chunk):
                return False
            if not ours:
                return True


def _compare_member(
    archive: Archive,
    baseline: Archive,
    data: DataPlan,
    member: DataMember,
    other: DataMember | None,
) -> None:
    """A data file of one backup against the same path in another: by kind, link target
    and content."""
    target = Path(member.path)  # nothing is written: the path only names the file
    info = member.info
    if other is None:
        data.writes.append(DataFile(member, target, "new"))
        return
    theirs = other.info
    if info.isdir() and theirs.isdir():
        same = True
    elif info.issym() and theirs.issym():
        same = info.linkname == theirs.linkname
    elif info.isfile() and theirs.isfile():
        # Same size and time is taken as the same file, as rsync does; only files whose
        # time differs are read.
        same = info.size == theirs.size and (
            int(info.mtime) == int(theirs.mtime) or archive.digest(info) == baseline.digest(theirs)
        )
    else:
        same = False
    if same:
        data.unchanged += not info.isdir()
    else:
        data.writes.append(DataFile(member, target, "changed"))
