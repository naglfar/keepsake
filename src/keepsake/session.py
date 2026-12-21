"""Talking to the running Plasma session. Everything here is best effort: when a tool or
service is missing, the change still lands on disk and applies at the next login."""

import re
import shutil
import subprocess

from keepsake import host

PLASMASHELL = "plasma-plasmashell.service"


def _run(*command: str) -> bool:
    if shutil.which(command[0]) is None:
        return False
    try:
        result = subprocess.run(
            command, capture_output=True, timeout=30, check=False, env=host.environment()
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def plasmashell_running() -> bool:
    return _run("systemctl", "--user", "--quiet", "is-active", PLASMASHELL)


def stop_plasmashell() -> bool:
    """Stop the shell so it cannot write its old state over the restored files."""
    return _run("systemctl", "--user", "stop", PLASMASHELL)


def start_plasmashell() -> bool:
    return _run("systemctl", "--user", "start", PLASMASHELL)


def reconfigure_kwin() -> bool:
    return _run(
        "dbus-send",
        "--session",
        "--type=method_call",
        "--dest=org.kde.KWin",
        "/KWin",
        "org.kde.KWin.reconfigure",
    )


def notify(file: str, changes: dict[str, list[str]]) -> bool:
    """Emit KConfig's change notification, so running applications reload those keys.

    Mirrors ``KConfigPrivate::notifyClients``: signal ``org.kde.kconfig.notify.ConfigChanged``
    with an ``a{saay}`` of group → keys, on the sanitised object path ``/<file>``.
    """
    if not changes:
        return True
    arguments = [str(len(changes))]
    for group, keys in changes.items():
        arguments += [group, str(len(keys))]
        for key in keys:
            data = key.encode("utf-8", "surrogateescape")  # the key's bytes as in the file
            arguments += [str(len(data)), *(str(b) for b in data)]
    return _run(
        "busctl",
        "--user",
        "emit",
        dbus_path(file),
        "org.kde.kconfig.notify",
        "ConfigChanged",
        "a{saay}",
        *arguments,
    )


def dbus_path(file: str) -> str:
    """``kconfigDBusSanitizePath`` from KConfig."""
    return re.sub(r"[^A-Za-z0-9_/]", "_", "/" + file)


def call(service: str, path: str, interface: str, method: str, signature: str, *args: str) -> bool:
    """Call a method on the session bus."""
    return _run("busctl", "--user", "call", service, path, interface, method, signature, *args)
