"""Where a saved value comes from: a change of the user's, a default, or derived.

Config files hold far more than what the user changed: KGlobalAccel writes every action
it knows to ``kglobalshortcutsrc``, and applying a color scheme copies all its colors
into ``kdeglobals``. Everything is saved anyway (a restore needs it); this is for showing
the user their own changes and leaving the rest one click away.

- ``changed``: differs from a known default, or exists only because the user made it
  (window rules, a shortcut whose active key differs from its default).
- ``default``: equal to the KConfigXT default, or a shortcut set to its default.
- ``derived``: copied from the color scheme or computed from the accent color, or
  bookkeeping (a shortcut component's display name, KWin's inverse actions).
- ``unknown``: nothing to compare with.
"""

import hashlib
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from keepsake import this_system
from keepsake.i18n import i18n, i18nc, mark
from keepsake.kconfig import GroupPath, KConfigFile

Origin = Literal["changed", "default", "derived", "unknown"]

SHORTCUTS = "kglobalshortcutsrc"
UNRECORDED = {
    (("plasmashell",), "next activity"): ({"Meta+Tab"}, {"Meta+A"}),
    (("plasmashell",), "previous activity"): ({"Meta+Shift+Tab"}, {"Meta+Shift+A"}),
}
"""Defaults of Plasma 5 and 6 that Plasma saves as if the user had set them, with "none" as
the default. Plasma 6 uses the older keys to switch windows."""
GLOBALS = "kdeglobals"
RULES = "kwinrulesrc"
NOTIFICATIONS = "plasmanotifyrc"
POWER = "powerdevilrc"
CLIPBOARD_ACTIONS = "plasmashellrc"
SEARCH = "krunnerrc"
EXCEPTIONS = ("breezerc", "Windeco Exception ")
"""Breeze's options for single windows: the file, and how the groups begin."""
COLOR_GROUPS = ("Colors:", "ColorEffects:")
MAIN_WINDOW = {
    "MenuBar": ("Enabled", mark("menu bar hidden by you")),
    "StatusBar": ("Enabled", mark("status bar hidden by you")),
    "ToolBarsMovable": ("Disabled", mark("toolbars unlocked by you")),
}
"""KMainWindow's keys → (the value it assumes when the key is missing, note)."""
WM_COLORS = {
    "activeBackground", "activeBlend", "activeForeground",
    "inactiveBackground", "inactiveBlend", "inactiveForeground",
}  # fmt: skip


@dataclass(frozen=True)
class Verdict:
    origin: Origin
    note: str = ""
    default: str | None = None
    """The default that ``note`` names, as it is in the file."""


def is_color(file: str, group: GroupPath, key: str) -> bool:
    """Whether it is one of the colors that a color scheme is copied to."""
    name = group[0] if group else ""
    return file == GLOBALS and (
        name.startswith(COLOR_GROUPS) or (name == "WM" and key in WM_COLORS)
    )


class Classifier:
    """Classifies the values of one system (this one, or the one a backup came from).

    ``defaults`` is in the archive's ``defaults.json`` form: file → group → key →
    {value, type}. ``scheme`` finds a color scheme file by name or by the SHA-1 that
    Plasma records as ``ColorSchemeHash``."""

    def __init__(
        self,
        defaults: dict[str, Any],
        globals_document: KConfigFile | None,
        scheme: Callable[[str | None, str | None], tuple[str, KConfigFile] | None],
        components: dict[str, dict[str, dict[str, str]]] | None = None,
    ) -> None:
        self.defaults = defaults
        self.components = components or {}
        """Group → key → default of components that write everything (known/)."""
        general = ("General",)
        self.accent = bool(globals_document and globals_document.get(general, "AccentColor"))
        found = None
        if globals_document is not None:
            found = scheme(
                globals_document.get(general, "ColorScheme"),
                globals_document.get(general, "ColorSchemeHash"),
            )
        self.scheme_name, self.scheme = found if found else (None, None)

    def classify(
        self, file: str, group: GroupPath, key: str, locale: str | None, value: str | None
    ) -> Verdict:
        if file == SHORTCUTS:
            return _shortcut(group, key, value)
        if key in MAIN_WINDOW:
            # KMainWindow mostly removes these at their default, but writes the default
            # too: when the system sets one (MenuBar on Kubuntu), and KF5 always wrote
            # ToolBarsMovable=Disabled. So only the other value is the user's choice.
            default, note = MAIN_WINDOW[key]
            if value == default:
                return Verdict("default")
            return Verdict("changed", i18n(note))
        if file == RULES:
            if group == ("General",):
                return Verdict("derived", _bookkeeping())
            return Verdict("changed", i18nc("a value in a window rule is", "set by you"))
        if file == NOTIFICATIONS and group and group[0] in ("Applications", "Services"):
            return Verdict("changed", i18nc("a value in a window rule is", "set by you"))
        if file == POWER:  # only written if it is not the default, which depends on the computer
            return Verdict("changed", i18nc("a value in a window rule is", "set by you"))
        if file == CLIPBOARD_ACTIONS and key in ("Number of Actions", "Number of commands"):
            return Verdict("derived", _bookkeeping())
        if (file == CLIPBOARD_ACTIONS and group and group[0].startswith("Action_")) or (
            file == SEARCH and group and group[0] in ("Plugins", "Runners")
        ):
            return Verdict("changed", i18nc("a value in a window rule is", "set by you"))
        if file == EXCEPTIONS[0] and group and group[0].startswith(EXCEPTIONS[1]):
            return Verdict("changed", i18nc("a value in a window rule is", "set by you"))
        if this_system.is_password(file, group, key, value):
            return Verdict("changed", i18n("contains a password in plain text"))
        if file == GLOBALS and group == ("General",) and key == "ColorSchemeHash":
            return Verdict("derived", i18n("identifies the color scheme"))
        if value is not None and is_color(file, group, key):
            return self._color(group, key, value)
        if locale is not None:
            return Verdict("unknown")
        known = self.defaults.get(file, {}).get("][".join(group), {}).get(key)
        if known is None and len(group) == 1:
            groups = (group[0], f"{file}/{group[0]}")  # the second one in a file of its own
            known = next(
                (g[key] for name in groups if key in (g := self.components.get(name, {}))), None
            )
        if known is None and file == this_system.TRASH and key in this_system.TRASH_DEFAULTS:
            known = dict(zip(("value", "type"), this_system.TRASH_DEFAULTS[key], strict=True))
        if known is None:
            return Verdict("unknown")
        kind = str(known.get("type", ""))
        if same(value, str(known["value"]), kind):
            return Verdict("default")
        for old, until in (known.get("earlier") or {}).items():
            if same(value, old, kind):
                return Verdict(
                    "default", i18n("the default before version {version}", version=until)
                )
        default = str(known["value"])
        return Verdict("changed", other_default(default), default)

    def _color(self, group: GroupPath, key: str, value: str) -> Verdict:
        if self.scheme is None:
            return Verdict("unknown")
        expected = self.scheme.get(group, key)
        if expected is None and group == ("Colors:Header",):  # Plasma falls back to Window
            expected = self.scheme.get(("Colors:Window",), key)
        if expected is None:  # the scheme does not have it: nothing to compare with
            return (
                Verdict("derived", i18nc("a color is", "empty"))
                if not value.strip()
                else Verdict("unknown")
            )
        if expected.strip() == value.strip():
            return Verdict("derived", i18n("from the color scheme {name}", name=self.scheme_name))
        if self.accent:
            return Verdict("derived", i18n("from the accent color"))
        return Verdict(
            "changed",
            i18n("the color scheme {name} has {value}", name=self.scheme_name, value=expected),
        )


def _shortcut(group: GroupPath, key: str, value: str | None) -> Verdict:
    """``kglobalshortcutsrc`` stores ``active,default,display name`` for every action."""
    if key == "_k_friendly_name":
        return Verdict("derived", _bookkeeping())
    if any(part.startswith("$") for part in group):  # KWin's $InverseAction and the like
        return Verdict("derived", _bookkeeping())
    if group and group[0] == "services":  # shortcuts the user gave applications and scripts
        if (value or "").strip() in ("", "none"):
            return Verdict("default", i18n("no shortcut"))
        return Verdict("changed", i18nc("a shortcut was", "added by you"))
    parts = shortcut_fields(value)
    if len(parts) < 3:
        return Verdict("unknown")
    if at_default(group, key, value):
        return Verdict("default")
    default = parts[1].strip().replace("\t", " / ")
    return Verdict("changed", other_default(default or i18nc("no shortcut", "none")))


def on_or_off(value: str) -> str:
    """The value of a switch in words, any other as it is."""
    if value == "true":
        return i18nc("a setting is", "on")
    return i18nc("a setting is", "off") if value == "false" else value


def other_default(value: str) -> str:
    """The note of a setting that is not at this default."""
    return i18nc("beside a changed setting", "default: {value}", value=on_or_off(value))


def _bookkeeping() -> str:
    return i18nc("a value a program writes for itself", "internal value")


def shortcut_fields(value: str | None) -> list[str]:
    """``active,default,display name`` as its three fields; a comma that is a key itself is
    written ``\\,`` and does not separate them. Fewer fields: not such an entry."""
    return re.split(r"(?<!\\),", value or "", maxsplit=2)


def key_names(field: str) -> frozenset[str]:
    """The keys in one field of a shortcut entry. Their order means nothing: Plasma 5 and 6
    sort them differently. No shortcut is "" in Plasma 5, "none" in 6."""
    names = (name.strip().replace("\\,", ",") for name in field.split("\t"))
    return frozenset(name for name in names if name not in ("", "none"))


def at_default(group: GroupPath, key: str, value: str | None) -> bool:
    """Whether a shortcut entry has its default keys."""
    parts = shortcut_fields(value)
    if len(parts) < 3:
        return False
    active, default = key_names(parts[0]), key_names(parts[1])
    return active == default or (not default and active in UNRECORDED.get((group, key), ()))


def restored_shortcut(group: GroupPath, key: str, current: str | None, saved: str) -> str | None:
    """The value a saved shortcut gets here; ``current`` if nothing has to change.

    Only the user's own shortcuts are taken over. One at its default gets the default of
    this system: a newer Plasma may have added keys, which the old default would take
    away. Default and display name are the application's, which writes them again when it
    registers, so differences in them do not count."""
    if key == "_k_friendly_name":
        return current
    parts, now = shortcut_fields(saved), shortcut_fields(current)
    if len(parts) < 3:
        return saved
    if at_default(group, key, saved):
        if len(now) < 3 or at_default(group, key, current):
            return current  # not registered here: the application brings its default
        if key_names(parts[0]) and not key_names(now[1]):
            return current  # it has a default, but which one is not recorded here
        return ",".join([now[1], *now[1:]])
    if len(now) == 3 and key_names(now[0]) == key_names(parts[0]):
        return current
    return saved


def reset_shortcut(
    group: GroupPath, key: str, current: str, taken: Collection[str] = ()
) -> str | None:
    """The value of a shortcut that the backup does not have, so it was at its default then:
    that default, or None to remove the entry, which means the same for the shortcuts users
    give applications and scripts. ``current`` if there is nothing to do.

    ``taken`` are the keys of the user's own shortcuts in the backup: those keep them, also
    from an action that has one by default."""
    if _shortcut(group, key, current).origin != "changed" or (group, key) in UNRECORDED:
        return current
    if group[:1] == ("services",):
        return None
    active, *rest = shortcut_fields(current)
    free = [name for name in rest[0].split("\t") if not key_names(name) & set(taken)]
    target = "\t".join(free) or "none"
    return current if key_names(target) == key_names(active) else ",".join([target, *rest])


def own_keys(document: KConfigFile) -> frozenset[str]:
    """The keys of the shortcuts in a ``kglobalshortcutsrc`` that the user has set."""
    return frozenset().union(
        *(
            key_names(shortcut_fields(entry.value)[0])
            for group in document.groups()
            for (key, _locale), entry in document.entries(group).items()
            if _shortcut(group, key, entry.value).origin == "changed"
        )
    )


def same(a: str | None, b: str | None, kind: str) -> bool:
    """Whether two KConfig values are equal for their KConfigXT type."""
    if a is None or b is None:
        return a is b
    a, b = a.strip(), b.strip()
    if kind == "Bool":
        return a.lower() == b.lower()
    if kind in ("Int", "UInt", "Int64", "UInt64", "Double"):
        try:
            return float(a) == float(b)
        except ValueError:
            return a == b
    return a == b


def scheme_finder(
    folders: list[Path], extra: dict[str, bytes] | None = None
) -> Callable[[str | None, str | None], tuple[str, KConfigFile] | None]:
    """Finds color schemes in ``<folder>/color-schemes`` and, for a backup, among its own
    files (``extra``: file name → content), by name first, then by hash."""

    def candidates() -> list[tuple[str, bytes]]:
        found = list((extra or {}).items())
        for folder in folders:
            for path in sorted((folder / "color-schemes").glob("*.colors")):
                try:
                    found.append((path.name, path.read_bytes()))
                except OSError:
                    continue
        return found

    def find(name: str | None, digest: str | None) -> tuple[str, KConfigFile] | None:
        files = candidates()
        for file_name, data in files:
            if name and file_name == f"{name}.colors":
                return name, KConfigFile.parse(data)
        for file_name, data in files:
            if digest and hashlib.sha1(data).hexdigest() == digest:
                return file_name.removesuffix(".colors"), KConfigFile.parse(data)
        return None

    return find
