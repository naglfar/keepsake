"""Names of applications, services and events with settings for their notifications.

``plasmanotifyrc`` has a group for each application (by the name of its desktop file) and
service, and ``<program>.notifyrc`` one for each event. The names to show are in the desktop
file and in the ``.notifyrc`` file the program has installed under ``knotifications6``."""

from dataclasses import dataclass
from pathlib import Path

from keepsake.i18n import i18nc
from keepsake.kconfig import GroupPath
from keepsake.launchers import desktop_ids
from keepsake.named_files import NamedFiles, files_in
from keepsake.origin import NOTIFICATIONS

SUFFIX = ".notifyrc"
EVENT = "Event/"


@dataclass(frozen=True)
class Shown:
    """What to show for a setting; None where nothing better is known."""

    group: str | None = None
    key: str | None = None
    value: str | None = None


class NotificationNames:
    def __init__(self, data_dirs: list[Path]) -> None:
        self._applications = NamedFiles(desktop_ids(data_dirs))
        self._programs = NamedFiles(
            files_in("knotifications5", "*" + SUFFIX, data_dirs)
            | files_in("knotifications6", "*" + SUFFIX, data_dirs)
        )

    def find(self, file: str, group: GroupPath, key: str, value: str | None = None) -> Shown:
        if file == NOTIFICATIONS and len(group) == 2:
            return Shown(self._sender(*group))
        if not file.endswith(SUFFIX) or not group or not group[0].startswith(EVENT):
            return Shown()
        program = self._programs.name(file, "Global")
        event = self._programs.name(file, group[0]) or group[0].removeprefix(EVENT)
        return Shown(f"{program}: {event}" if program else None, _key(key), _value(key, value))

    def _sender(self, kind: str, name: str) -> str | None:
        if name == "@other":
            return i18nc("those whose notifications do not say who they are", "Other applications")
        if kind == "Applications":
            return self._applications.name(name + ".desktop", "Desktop Entry")
        return self._programs.name(name + SUFFIX, "Global") if kind == "Services" else None


def _key(key: str) -> str | None:
    if key == "Action":
        return i18nc("a setting of a notification: with a popup, a sound", "Notifies with")
    return i18nc("a setting of a notification: its file", "Sound") if key == "Sound" else None


def _value(key: str, value: str | None) -> str | None:
    """Such as ``Popup|Sound``, with nothing or "None" for neither."""
    if key != "Action" or value is None:
        return None
    names = {
        "Popup": i18nc("a notification comes with a", "popup"),
        "Sound": i18nc("a notification comes with a", "sound"),
    }
    parts = [names.get(p, p) for p in value.split("|") if p not in ("", "None")]
    return ", ".join(parts) or i18nc("a notification comes with", "nothing")
