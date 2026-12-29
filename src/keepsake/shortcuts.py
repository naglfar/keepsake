"""Hand changed global shortcuts to the running session.

KDE's shortcut service, a part of KWin, reads ``kglobalshortcutsrc`` only at login. From
then on it keeps all shortcuts in memory, and whenever one changes it writes them all, also
over what a restore or an undo has just put into the file. So the changed ones are set in
the service as well, as System Settings does; then its memory and the file agree, and the
shortcuts work at once.

Shortcuts of applications the service does not know stay in the file, which it does not
touch for those, and work after the next login. Commands the user has given a shortcut are
made known to it, as System Settings does when one is added."""

import json
import time
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path
from types import MappingProxyType

from keepsake import commands, running, session
from keepsake.i18n import i18n
from keepsake.kconfig import GroupPath, KConfigFile
from keepsake.origin import SHORTCUTS, key_names, shortcut_fields

SERVICE = "org.kde.kglobalaccel"

Action = tuple[str, str]
"""Component and action, such as ("kwin", "Overview")."""

Keys = frozenset[tuple[int, ...]]
"""The key sequences of a shortcut, each up to four of Qt's key codes."""

MODIFIERS = {
    "shift+": 0x02000000,
    "ctrl+": 0x04000000,
    "alt+": 0x08000000,
    "meta+": 0x10000000,
    "num+": 0x20000000,
}
BACKTAB, TAB = 0x01000002, 0x01000001


@dataclass(frozen=True)
class Shortcut:
    """An action as the service has it now."""

    action: Action
    names: tuple[str, str]
    """Of component and action, to show."""
    keys: Keys
    default: Keys


def read(config_home: Path) -> KConfigFile:
    path = config_home / SHORTCUTS
    return KConfigFile.read(path) if path.is_file() else KConfigFile()


def changes(before: KConfigFile, after: KConfigFile) -> dict[Action, frozenset[str] | None]:
    """The actions whose keys differ between two versions of the file, with the names of
    their keys in ``after``; None if it has no entry: then the action has its default."""
    old, new = _in_file(before), _in_file(after)
    return {
        action: new.get(action)
        for action in sorted({*old, *new})
        if old.get(action) != new.get(action)
    }


def _in_file(document: KConfigFile) -> dict[Action, frozenset[str]]:
    found: dict[Action, frozenset[str]] = {}
    # Plasma 5 has the groups of applications at the top, 6 in "services". The service
    # moves the old ones at login, over the new: so they come last here.
    for group in sorted(document.groups(), key=lambda g: g[:1] != ("services",)):
        component = _component(group)
        if component is None:
            continue
        for (key, locale), entry in document.entries(group).items():
            if key == "_k_friendly_name" or locale is not None or entry.value is None:
                continue
            fields = shortcut_fields(entry.value)
            if len(fields) == 3 or group[0] == "services":
                found[component, key] = key_names(fields[0] if len(fields) == 3 else entry.value)
    return found


def _component(group: GroupPath) -> str | None:
    if len(group) == 2 and group[0] == "services":
        return group[1]
    # Longer ones are KWin's $InverseAction, or contexts, which nothing uses.
    return group[0] if len(group) == 1 and group[0] != "services" else None


def hand_over(
    wanted: dict[Action, frozenset[str] | None],
    result: running.Result,
    data_home: Path,
    brought_back: Mapping[Action, Keys] = MappingProxyType({}),
) -> None:
    """After a restore: set the shortcuts it has changed in the running session. ``result``
    gets what became of them. A key the user's own shortcut needs is taken from an action
    that has it here, such as a newer Plasma's default. ``brought_back``: see there."""
    if not wanted:
        return
    known = _with_commands(wanted, registered(), data_home)
    if known is None:
        result.shortcuts = "file"
        return
    targets = _targets(wanted, known, result)
    own = {a: keys for a, keys in targets.items() if keys != known[a].default}
    own |= {a: keys for a, keys in brought_back.items() if a in known}
    for action, shortcut in known.items():
        users = [a for a, keys in own.items() if a != action and keys & shortcut.keys]
        if users and action not in targets:
            _set(shortcut, shortcut.keys - frozenset().union(*(own[a] for a in users)))
            names = ", ".join(_title(known[a]) for a in users)
            result.warnings.append(
                i18n(
                    "{action} has lost a key to your shortcut {names}",
                    action=_title(shortcut),
                    names=names,
                )
            )
    _set_all(targets, known, result)
    late = brought_back or any(a not in known for a in wanted)
    result.shortcuts = "login" if late else "set"


def bring_back(
    document: KConfigFile, actions: Collection[Action] | None = None
) -> dict[Action, Keys]:
    """Add those shortcuts of the file again that the service does not know any more, and that are
    not at their default. KWin's update scripts for a backup of an older Plasma take some away as a
    whole, although they are in use here, and so also the keys the user has chosen. ``actions``:
    only these. They work after the next login, when their program finds them. Returns them with
    their keys."""
    known = registered()
    if known is None:
        return {}
    found: dict[Action, Keys] = {}
    for group in document.groups():
        component = _component(group)
        if component is None or component.endswith(".desktop"):
            continue
        title = document.get(group, "_k_friendly_name") or component
        for (name, locale), entry in document.entries(group).items():
            action = (component, name)
            fields = shortcut_fields(entry.value)
            if action in known or locale is not None or len(fields) < 3:
                continue
            keys, default = (_codes(key_names(field)) for field in fields[:2])
            if keys is None or keys == default or (actions is not None and action not in actions):
                continue
            shortcut = Shortcut(action, (title, fields[2]), keys, default or frozenset())
            ids = ("4", *action, *shortcut.names)
            place = (SERVICE, "/kglobalaccel", "org.kde.KGlobalAccel")
            if session.call(*place, "doRegister", "as", *ids) and _set(shortcut, keys):
                found[action] = keys
    return found


def put_back(
    before: KConfigFile, after: KConfigFile, result: running.Result, data_home: Path
) -> None:
    """After an undo: make the running session have the shortcuts of the file as it is now
    (``after``). All of them are compared, not only those that differ from the file as it
    was: an undo that stopped may have put the file back without coming this far."""
    changed = changes(before, after)
    at_login = bring_back(after)  # the restore may have taken them away
    known = _with_commands(changed, registered(), data_home)
    if known is None:
        result.shortcuts = "file" if changed else ""
        return
    in_file = _in_file(after)
    wanted = {**changed, **{a: names for a, names in in_file.items() if a in known}}
    for action in known:
        # An application without an entry has its default.
        if action not in in_file and action[0].endswith(".desktop"):
            wanted[action] = None
    _set_all(_targets(wanted, known, result), known, result)
    if changed or at_login:
        result.shortcuts = "login" if at_login or any(a not in known for a in changed) else "set"


def _targets(
    wanted: dict[Action, frozenset[str] | None],
    known: dict[Action, Shortcut],
    result: running.Result,
) -> dict[Action, Keys]:
    """The actions that have other keys now than wanted, and the wanted ones."""
    targets: dict[Action, Keys] = {}
    for action, names in wanted.items():
        if action not in known:
            continue
        keys = known[action].default if names is None else _codes(names)
        if keys is None:
            result.warnings.append(
                i18n(
                    "shortcut {action}: unknown key in {keys}. Set it again in System Settings",
                    action=_title(known[action]),
                    keys=" / ".join(sorted(names or ())),
                )
            )
        # The service tells only the first key of a sequence: set longer ones in any case.
        elif _first(keys) != _first(known[action].keys) or any(len(k) > 1 for k in keys):
            targets[action] = keys
    return targets


def _set_all(
    targets: dict[Action, Keys], known: dict[Action, Shortcut], result: running.Result
) -> None:
    # A key works for one action at a time: free those that move from one to another first.
    for action in targets:
        others = frozenset().union(*(keys for a, keys in targets.items() if a != action))
        if known[action].keys & others:
            _set(known[action], known[action].keys - others)
    for action, keys in targets.items():
        _set(known[action], keys)
    now = (registered() or {}) if targets else {}
    for action, keys in targets.items():
        if action not in now or _first(now[action].keys) != _first(keys):
            result.warnings.append(
                i18n(
                    "shortcut {action} could not be set. Set it again in System Settings",
                    action=_title(known[action]),
                )
            )


def _title(shortcut: Shortcut) -> str:
    return "“" + ": ".join(name for name in shortcut.names if name) + "”"


def _first(keys: Keys) -> frozenset[int]:
    """All the service tells of a key sequence is its first key."""
    return frozenset(key[0] for key in keys)


# -- the service --------------------------------------------------------------------------


def registered() -> dict[Action, Shortcut] | None:
    """All shortcuts in the service; None if it does not answer."""
    paths = session.query(SERVICE, "/kglobalaccel", "org.kde.KGlobalAccel", "allComponents")
    if paths is None:
        return None
    found = {}
    for path in paths:
        infos = session.query(
            SERVICE, path, f"{SERVICE}.Component", "allShortcutInfos", "s", "default"
        )
        if infos is None:
            return None
        for name, title, component, component_title, _context, _title, keys, default in infos:
            action = (component, name)
            found[action] = Shortcut(
                action, (component_title, title), _single(keys), _single(default)
            )
    return found


ATTEMPTS = 4
"""To make a new command known: KDE looks for new desktop files every 1.5 seconds at most."""


def _with_commands(
    wanted: dict[Action, frozenset[str] | None],
    known: dict[Action, Shortcut] | None,
    data_home: Path,
) -> dict[Action, Shortcut] | None:
    """``known``, with the commands in ``wanted`` that the service did not know until now."""
    if known is None:
        return None
    named = {c.file: c.name for c in commands.here(data_home).values()}
    new = {a for a, keys in wanted.items() if keys and a not in known and a[0] in named}
    for attempt in range(ATTEMPTS if new else 0):
        if attempt:
            time.sleep(1)
        for component, _ in sorted(new):
            # An action without a name makes the service read the desktop file.
            ids = ("4", component, named[component], "", "")
            path, interface = "/kglobalaccel", "org.kde.KGlobalAccel"
            if session.call(SERVICE, path, interface, "doRegister", "as", *ids):
                # It has another name in Plasma 5.
                session.call(
                    SERVICE, path, interface, "unregister", "ss", component, ""
                ) or session.call(SERVICE, path, interface, "unRegister", "as", *ids)
        known = registered() or known
        new -= known.keys()
        if not new:
            break
    return known


def _single(keys: Iterable[int]) -> Keys:
    return frozenset((key,) for key in keys if key)


def _set(shortcut: Shortcut, keys: Keys) -> bool:
    # Always four codes for a sequence: fewer can crash older versions of KWin.
    codes = [str(code) for key in sorted(keys) for code in ("4", *key, *[0] * (4 - len(key)))]
    return session.call(
        SERVICE,
        "/kglobalaccel",
        "org.kde.KGlobalAccel",
        "setForeignShortcutKeys",
        "asa(ai)",
        "4",
        *shortcut.action,
        *shortcut.names,
        str(len(keys)),
        *codes,
    )


# -- keys ---------------------------------------------------------------------------------


@cache
def _key_table() -> dict[str, int]:
    return json.loads((resources.files("keepsake.known") / "qt_keys.json").read_text())


def _codes(names: Iterable[str]) -> Keys | None:
    """Qt's codes for key names such as "Meta+Y"; None if one of them is unknown."""
    keys = set()
    for name in names:
        # "Meta+K, Meta+L": one after the other.
        sequence = tuple(_code(part) for part in name.split(", "))
        if not 1 <= len(sequence) <= 4 or None in sequence:
            return None
        keys.add(tuple(code for code in sequence if code is not None))
    return frozenset(keys)


def _code(name: str) -> int | None:
    modifiers, rest = 0, name.strip()
    while True:
        prefix = next((m for m in MODIFIERS if rest.lower().startswith(m)), None)
        if prefix is None or len(rest) == len(prefix):
            break
        modifiers |= MODIFIERS[prefix]
        rest = rest[len(prefix) :]
    key = _key_table().get(rest.lower())
    if key is None:
        upper = rest.upper()
        if len(rest) != 1 or len(upper) != 1:
            return None
        key = ord(upper)
    if key == BACKTAB:  # the service makes no difference between the two
        return modifiers | MODIFIERS["shift+"] | TAB
    return modifiers | key
