"""Settings of the power management: those of Plasma 5 for Plasma 6, and names to show.

Plasma 5 has the profiles (on AC power, on battery, on low battery) in
``powermanagementprofilesrc``, where a missing group means "never". Plasma 6 has them in
``powerdevilrc`` under other names and takes the old file over only once, at the first login: on
a system where that has happened, a restored old file would do nothing. So its contents are
translated here, just as PowerDevil does it (``powerdevilmigrateconfig.cpp``), and the plan
shows what will really be set."""

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile
from keepsake.manifest import Manifest
from keepsake.named_files import Shown

if TYPE_CHECKING:
    from keepsake.archive import ConfigMember

OLD, NEW = "powermanagementprofilesrc", "powerdevilrc"
LOCKER = "kscreenlockerrc"
PROFILES = ("AC", "Battery", "LowBattery")
COMMANDS = ("ProfileLoadCommand", "ProfileUnloadCommand", "IdleTimeoutCommand")

NOTHING, SLEEP, OLD_HYBRID, LOCK = 0, 1, 4, 32
HYBRID, THEN_HIBERNATE = "2", "3"


def modernized(members: list["ConfigMember"], manifest: Manifest) -> list["ConfigMember"]:
    """The settings of a backup as the Plasma of ``manifest`` keeps them."""
    old = next((m for m in members if m.file == OLD), None)
    if old is None or any(e.file == OLD for c in manifest.categories for e in c.config):
        return members
    files = {m.file: m.document for m in members if m.category == old.category}
    files[NEW], files[LOCKER] = translate(old.document, files.get(NEW), files.get(LOCKER))
    others = [m for m in members if m.category != old.category]
    return others + [
        replace(old, file=file, document=document)
        for file, document in files.items()
        if file != OLD and document.groups()
    ]


def translate(
    old: KConfigFile, new: KConfigFile | None, locker: KConfigFile | None
) -> tuple[KConfigFile, KConfigFile]:
    """``new`` and ``locker``: the other files of the same system, which are not changed."""
    found = KConfigFile.parse(new.dump() if new else b"")
    screen = KConfigFile.parse(locker.dump() if locker else b"")
    groups = old.groups()
    for profile in PROFILES:
        if any(group[:1] == (profile,) for group in groups):
            _profile(old, found, screen, profile)
    for group in groups:
        if len(group) == 3 and group[0] == "Activities" and group[2] == "SpecialBehavior":
            if old.get(group[:2], "mode") != "SpecialBehavior":
                continue
            for before, now in (
                ("noScreenManagement", "InhibitScreenManagement"),
                ("noSuspend", "InhibitSuspend"),
            ):
                if _is_on(old.get(group, before)):
                    found.set(group[:2], now, "true")
    return found, screen


def _profile(old: KConfigFile, new: KConfigFile, screen: KConfigFile, profile: str) -> None:
    groups = old.groups()
    modes: set[int] = set()

    def has(name: str) -> bool:
        return (profile, name) in groups

    def take(
        source: tuple[str, str], target: tuple[str, str], change: Callable[[str], str] = str
    ) -> None:
        value = old.get((profile, source[0]), source[1])
        if value is not None:
            new.set((profile, target[0]), target[1], change(value))

    def put(group: str, key: str, value: bool | int) -> None:
        new.set((profile, group), key, str(value).lower())

    def action(value: str) -> str:
        number = _number(value)
        modes.add(number)
        return str(SLEEP if number == OLD_HYBRID else number)

    for before, group, name in (
        ("KeyboardBrightnessControl", "Keyboard", "KeyboardBrightness"),
        ("BrightnessControl", "Display", "DisplayBrightness"),
    ):
        put(group, f"UseProfileSpecific{name}", has(before))
        take((before, "value"), (group, name))

    put("Display", "DimDisplayWhenIdle", has("DimDisplay"))
    take(("DimDisplay", "idleTime"), ("Display", "DimDisplayIdleTimeoutSec"), _seconds)

    put("Display", "TurnOffDisplayWhenIdle", has("DPMSControl"))
    for before, name, change in (
        ("idleTime", "TurnOffDisplayIdleTimeoutSec", str),  # in seconds already
        ("idleTimeoutWhenLocked", "TurnOffDisplayIdleTimeoutWhenLockedSec", str),
        ("lockBeforeTurnOff", "LockBeforeTurnOffDisplay", _switch),
    ):
        take(("DPMSControl", before), ("Display", name), change)

    session = "SuspendAndShutdown"
    take(("SuspendSession", "suspendType"), (session, "AutoSuspendAction"), action)
    take(("SuspendSession", "idleTime"), (session, "AutoSuspendIdleTimeoutSec"), _seconds)
    if not has("SuspendSession"):
        put(session, "AutoSuspendAction", NOTHING)
    elif new.get((profile, session), "AutoSuspendAction") == str(LOCK):
        # Two settings for the same: only the one of the screen locker is left.
        put(session, "AutoSuspendAction", NOTHING)
        _lock_after(screen, _number(new.get((profile, session), "AutoSuspendIdleTimeoutSec")))

    for before, name in (
        ("powerButtonAction", "PowerButtonAction"),
        ("powerDownAction", "PowerDownAction"),
        ("lidAction", "LidAction"),
    ):
        if has("HandleButtonEvents"):
            take(("HandleButtonEvents", before), (session, name), action)
        else:
            put(session, name, NOTHING)
    take(
        ("HandleButtonEvents", "triggerLidActionWhenExternalMonitorPresent"),
        (session, "InhibitLidActionWhenExternalMonitorPresent"),
        lambda value: _switch("false" if _is_on(value) else "true"),
    )
    if _is_on(old.get((profile, "SuspendSession"), "suspendThenHibernate")):
        new.set((profile, session), "SleepMode", THEN_HIBERNATE)
    elif OLD_HYBRID in modes:
        new.set((profile, session), "SleepMode", HYBRID)

    take(("PowerProfile", "profile"), ("Performance", "PowerProfile"))
    phase = _number(old.get((profile, "RunScript"), "scriptPhase"))
    if phase < len(COMMANDS):
        take(("RunScript", "scriptCommand"), ("RunScript", COMMANDS[phase]))
    take(("RunScript", "idleTime"), ("RunScript", "RunScriptIdleTimeoutSec"), _seconds)


def _lock_after(screen: KConfigFile, seconds: int) -> None:
    group = ("Daemon",)
    if screen.get(group, "Autolock") == "false":
        screen.remove(group, "Autolock")
        minutes = min(_number(screen.get(group, "Timeout") or "5"), seconds // 60)
        screen.set(group, "Timeout", str(max(1, minutes)))


def _number(value: str | None) -> int:
    try:
        return max(0, int(float(value or 0)))
    except (ValueError, OverflowError):
        return 0


def _seconds(milliseconds: str) -> str:
    return str(_number(milliseconds) // 1000)


def _is_on(value: str | None) -> bool:
    return (value or "").strip().lower() in ("true", "1", "yes", "on")


def _switch(value: str) -> str:
    return "true" if _is_on(value) else "false"


# -- names --------------------------------------------------------------------------------


def shown(file: str, group: tuple[str, ...], key: str, value: str | None = None) -> Shown:
    """The state a setting is for, and what a number means."""
    if file != NEW or not group:
        return Shown()
    names = {
        "AC": i18nc("a state of the power management", "On AC power"),
        "Battery": i18nc("a state of the power management", "On battery"),
        "LowBattery": i18nc("a state of the power management", "On low battery"),
    }
    text = None
    if key.endswith("Action"):
        text = {
            "0": i18nc("what the power management does", "nothing"),
            "1": i18nc("what the power management does", "sleep"),
            "2": i18nc("what the power management does", "hibernate"),
            "8": i18nc("what the power management does", "shut down"),
            "16": i18nc("what the power management does", "show the logout screen"),
            "32": i18nc("what the power management does", "lock the screen"),
            "64": i18nc("what the power management does", "turn off the screen"),
            "128": i18nc("what the power management does", "turn the screen on or off"),
        }.get(value or "")
    elif key == "SleepMode":
        text = {
            "1": i18nc("a way to sleep", "standby"),
            "2": i18nc("a way to sleep", "hybrid sleep"),
            "3": i18nc("a way to sleep", "standby, then hibernate"),
        }.get(value or "")
    return Shown(names.get(group[0]), None, text)


def place() -> str:
    """Where a command is used, in the list of what does not work here."""
    return i18n("power management")
