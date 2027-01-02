"""Talking to the running Plasma session. Everything here is best effort: when a tool or
service is missing, the change still lands on disk and applies at the next login."""

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Any, Literal

from keepsake import host, paths
from keepsake.kconfig import KConfigFile

PLASMASHELL = "plasma-plasmashell.service"
ACTIVITIES = "plasma-kactivitymanagerd.service"

Shell = Literal["systemd", "process"]
"""How the Plasma shell runs: as a systemd service, or as a process of its own."""

STOP_TIMEOUT = 15
"""Seconds to wait for a shell process to end after asking it to."""
STOP_TIMEOUT_SYSTEMD = 100
"""For systemctl, which waits until the shell has stopped or started; systemd has limits of
its own for both, and gives up before this."""
START_CHECK = 1.5
"""Seconds a shell started here is watched for ending at once, as it does without a display."""
CALL_TIMEOUT = 5
"""Seconds for a method call on the session bus; its services answer at once or not."""


def _run(*command: str, timeout: float = 30) -> bool:
    if shutil.which(command[0]) is None:
        return False
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            timeout=timeout,
            check=False,
            env=host.environment(),
            # Ctrl+C or closing the terminal would end the command as well, such as the one
            # that starts the shell again.
            start_new_session=True,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def plasmashell() -> Shell | None:
    """How the Plasma shell runs now; None when it does not run."""
    if _run("systemctl", "--user", "--quiet", "is-active", PLASMASHELL):
        return "systemd"
    return "process" if _shell_processes() else None


def stop_plasmashell(how: Shell) -> bool:
    """Stop the shell so it cannot write its old state over the restored files. A shell
    outside systemd gets SIGTERM, as systemd would send it; True once it has ended."""
    if how == "systemd":
        # systemd itself gives a shell 90 s before it kills it; waiting less would leave it
        # stopping after Keepsake has gone on.
        return _run("systemctl", "--user", "stop", PLASMASHELL, timeout=STOP_TIMEOUT_SYSTEMD)
    for pid in _shell_processes():
        with contextlib.suppress(OSError):  # already gone
            os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + STOP_TIMEOUT
    while _shell_processes():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def start_command(how: Shell) -> str:
    """What the user can run to start the shell, should Keepsake fail to."""
    return f"systemctl --user restart {PLASMASHELL}" if how == "systemd" else "plasmashell"


def start_plasmashell(how: Shell) -> bool:
    """Start Plasmashell after it was stopped by Keepsake the same way it ran before.
    Without systemd it is started on its own, so it keeps running after Keepsake ends.
    If the old shell is still running (the stop timed out or was interrupted), wait
    up to STOP_TIMEOUT seconds for it to end. No second shell is started if it is still
    running after the timeout."""
    if how == "systemd":
        # systemd starts the shell three times a minute at most, meant for one that keeps
        # crashing. A restore, its undo and another try can reach that: forget the earlier
        # starts first. The result does not matter: there may be nothing to forget.
        _run("systemctl", "--user", "reset-failed", PLASMASHELL)
        # A start of a running unit does nothing; one still stopping comes back after. It
        # returns once the shell is up, which systemd itself gives 40 s.
        return _run("systemctl", "--user", "start", PLASMASHELL, timeout=STOP_TIMEOUT_SYSTEMD)
    deadline = time.monotonic() + STOP_TIMEOUT
    while _shell_processes():
        if time.monotonic() > deadline:
            return True
        time.sleep(0.1)
    if shutil.which("plasmashell") is None:
        return False
    try:
        started = subprocess.Popen(
            ["plasmashell"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=host.environment(),
        )
    except OSError:
        return False
    try:
        code = started.wait(timeout=START_CHECK)
    except subprocess.TimeoutExpired:
        return True
    # It has ended at once: with an error, or as it has handed over to one that runs.
    return code == 0 and bool(_shell_processes())


def restart_activities(ids: Collection[str]) -> bool:
    """The activities service only reads its settings on start. Called while the
    Plasma shell is stopped. Deletes the desktops of activities the service does not
    know. ``ids``: those there are now. True if it does not run, as it then reads them anyway."""
    service = ("org.kde.ActivityManager", "/ActivityManager/Activities")
    interface = "org.kde.ActivityManager.Activities"
    current = query(*service, interface, "CurrentActivity")
    if _run("systemctl", "--user", "--quiet", "is-active", ACTIVITIES):
        if not _run("systemctl", "--user", "restart", ACTIVITIES, timeout=STOP_TIMEOUT_SYSTEMD):
            return False
    else:
        # Without systemd, the session bus starts it again with the call below.
        running = _processes("kactivitymanagerd")
        if not running:
            return True
        for pid in running:
            with contextlib.suppress(OSError):  # already gone
                os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + STOP_TIMEOUT
        while _processes("kactivitymanagerd"):
            if time.monotonic() > deadline:
                return False
            time.sleep(0.1)
    if ids:
        # It begins without any if the one it has noted is gone.
        wanted = current if current in ids else next(iter(ids))
        call(*service, interface, "SetCurrentActivity", "s", wanted)
    return True


def _shell_processes(proc: Path = Path("/proc")) -> list[int]:
    """Process ids of this user's running ``plasmashell``."""
    return _processes("plasmashell", proc)


def _processes(program: str, proc: Path = Path("/proc")) -> list[int]:
    """Process ids of this user's running ``program``."""
    found = []
    uid = os.getuid()
    try:
        entries = list(os.scandir(proc))
    except OSError:
        return []
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            stat = Path(entry.path, "stat").read_text()
        except OSError:
            continue
        # "pid (name) state ...": the name may hold spaces and parentheses itself.
        name = stat[stat.find("(") + 1 : stat.rfind(")")]
        state = stat[stat.rfind(")") + 2 : stat.rfind(")") + 3]
        if name == program[:15] and state != "Z":  # the system keeps no more of a name
            found.append(int(entry.name))
    return found


KWIN = frozenset({"kwinrc", "kwinrulesrc", "breezerc", "auroraerc", "oxygenrc"})
"""Settings files that KWin reads again when told to: its own, and those of window decorations."""


def reconfigure_kwin() -> bool:
    return _run(
        "dbus-send",
        "--session",
        "--type=method_call",
        "--dest=org.kde.KWin",
        "/KWin",
        "org.kde.KWin.reconfigure",
    )


_POWER = (
    "org.kde.Solid.PowerManagement",
    "/org/kde/Solid/PowerManagement",
    "org.kde.Solid.PowerManagement",
    "refreshStatus",
)
REREAD = {
    "powerdevilrc": _POWER,
    "powermanagementprofilesrc": _POWER,
    "kscreenlockerrc": (
        "org.kde.screensaver",
        "/ScreenSaver",
        "org.kde.screensaver",
        "configure",
    ),
    # Since Plasma 6.3; before, the clipboard has the settings at the next login.
    "klipperrc": ("org.kde.klipper", "/klipper", "org.kde.klipper.klipper", "reloadConfig"),
    # Starts services that have been switched on; the others end with the session. So does the
    # file search, or it starts with the next one.
    "kded5rc": ("org.kde.kded6", "/kded", "org.kde.kded6", "reconfigure"),
    "kwalletrc": (
        "org.kde.kwalletd6",
        "/modules/kwalletd6",
        "org.kde.KWallet",
        "reconfigure",
    ),
    "baloofilerc": ("org.kde.baloo", "/", "org.kde.baloo.main", "updateConfig"),
}
"""Settings files that a service reads again only when told to: its name, path, interface and
method."""


def update_file_types(data_home: Path) -> bool:
    """Make the file types in ``mime/packages`` known, as System Settings does: applications only
    read what this program makes of them."""
    folder = data_home / "mime"
    if not folder.is_dir():
        return False
    (folder / "packages").mkdir(exist_ok=True)  # fails without it, and an undo may take it away
    return _run("update-mime-database", str(folder))


GTK = "gtk-3.0/settings.ini"


def reread(files: Iterable[str]) -> None:
    """Tell those services about the files that have changed; none is started for it."""
    files = list(files)
    targets = list(dict.fromkeys(REREAD[f] for f in files if f in REREAD))
    if GTK in files:
        targets.append(_gtk_theme())
    for target in targets:
        _run("busctl", "--user", "--auto-start=no", "call", *target)


def _gtk_theme() -> tuple[str, ...]:
    """Has Plasma's service for GTK set the theme that the file now has: GTK 2 and 4 and the
    applications that run have it from elsewhere."""
    document = KConfigFile.read_or_empty(paths.config_home() / GTK)
    theme = document.get(("Settings",), "gtk-theme-name") or "Breeze"
    service = "org.kde.GtkConfig"
    return (service, "/GtkConfig", service, "setGtkTheme", "s", theme)


def notify(file: str, changes: dict[str, list[str]]) -> bool:
    """Tell running applications that keys of a file have changed: group → keys, nested
    groups joined by ``\\x1d``.

    Mirrors ``KConfigPrivate::notifyClients``: signal ``org.kde.kconfig.notify.ConfigChanged``
    with an ``a{saay}`` of group → keys, on the sanitised object path ``/<file>``. Colors,
    fonts, icons, style and cursor have signals of their own; applications that are running
    take them over at once, as when System Settings changes them."""
    if not changes:
        return True
    arguments = [str(len(changes))]
    for group, keys in changes.items():
        arguments += [group, str(len(keys))]
        for key in keys:
            data = key.encode("utf-8", "surrogateescape")  # the key's bytes as in the file
            arguments += [str(len(data)), *(str(b) for b in data)]
    told = _emit(dbus_path(file), "org.kde.kconfig.notify", "ConfigChanged", "a{saay}", *arguments)
    for signal_arguments in _look_signals(file, changes):
        _emit(*signal_arguments)
    return told


def _emit(path: str, interface: str, name: str, *arguments: str) -> bool:
    return _run("busctl", "--user", "emit", path, interface, name, *arguments)


def _look_signals(file: str, changes: dict[str, list[str]]) -> list[tuple[str, ...]]:
    """The signals for what applications look like, the web search keywords and the
    proxy: path, interface, name, arguments."""

    def changed(kind: str) -> tuple[str, ...]:
        # The numbers are KHintsSettings::ChangeType in plasma-integration.
        number = {"palette": "0", "style": "2", "cursor": "5"}[kind]
        return ("/KGlobalSettings", "org.kde.KGlobalSettings", "notifyChange", "ii", number, "0")

    names = {(group.split("\x1d")[0], key) for group, keys in changes.items() for key in keys}
    signals = []
    if file == "kdeglobals":
        if ("KDE", "widgetStyle") in names:
            signals.append(changed("style"))
        # After the style, which would otherwise come up with the old colors.
        if any(group.startswith(("Colors:", "ColorEffects:")) for group, _ in names) or names & {
            ("General", "ColorScheme"),
            ("General", "AccentColor"),
            ("KDE", "contrast"),
            ("KDE", "frameContrast"),
        }:
            signals.append(changed("palette"))
        if any(group in ("General", "WM") and "font" in key.lower() for group, key in names) or (
            ("General", "fixed") in names
        ):
            signals.append(("/KDEPlatformTheme", "org.kde.KDEPlatformTheme", "refreshFonts"))
        if ("Icons", "Theme") in names:
            # For each of KIconLoader's groups: desktop, toolbars, small, panel, dialog.
            signals += [
                ("/KIconLoader", "org.kde.KIconLoader", "iconChanged", "i", str(number))
                for number in range(6)
            ]
    elif file == "kcminputrc" and names & {("Mouse", "cursorTheme"), ("Mouse", "cursorSize")}:
        signals.append(changed("cursor"))
    elif file == "kuriikwsfilterrc":
        signals.append(("/", "org.kde.KUriFilterPlugin", "configure"))
    elif file == "kioslaverc":
        scheduler = ("/KIO/Scheduler", "org.kde.KIO.Scheduler", "reparseSlaveConfiguration")
        signals.append((*scheduler, "s", ""))
    return signals


def dbus_path(file: str) -> str:
    """``kconfigDBusSanitizePath`` from KConfig."""
    return re.sub(r"[^A-Za-z0-9_/]", "_", "/" + file)


def query(service: str, path: str, interface: str, method: str, *args: str) -> Any:
    """Call a method on the session bus and return its first result; None if that fails.
    ``args``: signature and arguments. Does not start the service."""
    if shutil.which("busctl") is None:
        return None
    options = ["--user", "--json=short", "--auto-start=no"]
    try:
        result = subprocess.run(
            ["busctl", *options, "call", service, path, interface, method, *args],
            capture_output=True,
            timeout=CALL_TIMEOUT,
            check=True,
            env=host.environment(),
        )
        return json.loads(result.stdout)["data"][0]
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError):
        return None


def call(service: str, path: str, interface: str, method: str, signature: str, *args: str) -> bool:
    """Call a method on the session bus."""
    return _run(
        "busctl",
        "--user",
        "call",
        service,
        path,
        interface,
        method,
        signature,
        *args,
        timeout=CALL_TIMEOUT,
    )
