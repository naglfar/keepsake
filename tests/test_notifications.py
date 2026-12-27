"""Settings for notifications: one file for Plasma, and one for each program with events."""

import tarfile
from pathlib import Path

import pytest

from keepsake import archive, cli, views
from keepsake.kconfig import KConfigFile
from keepsake.manifest import ConfigEntry
from keepsake.named_files import Shown
from keepsake.notification_names import NotificationNames

PLASMA = """\
[Applications][firefox]
Seen=true
ShowPopups=false

[Applications][gimp]
Seen=true

[DoNotDisturb]
NotificationSoundsMuted=true
Until=2026,12,24,20,0,0
WhenFullscreen=false

[Notifications]
PopupPosition=TopRight
"""
EVENT = "[Event/beep]\nAction=Popup\n\n[Other]\nx=1\n"


def write(home: Path, **files: str) -> None:
    for name, text in files.items():
        (home / ".config" / name.replace("__", ".")).write_text(text)


def read(home: Path, name: str) -> KConfigFile:
    return KConfigFile.read_or_empty(home / ".config" / name)


@pytest.fixture
def backup(tmp_path, activate) -> Path:
    old = activate(tmp_path / "old")
    write(old, plasmanotifyrc=PLASMA, kde__notifyrc=EVENT)
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    return path


def restore(backup: Path) -> None:
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK


def test_settings_come_back_but_not_the_state(backup, tmp_path, activate):
    new = activate(tmp_path / "new")
    write(new, plasmanotifyrc="[DoNotDisturb]\nUntil=2030\n\n[Applications][kate]\nSeen=true\n")
    restore(backup)
    found = read(new, "plasmanotifyrc")
    assert found.get(("Applications", "firefox"), "ShowPopups") == "false"
    assert found.get(("DoNotDisturb",), "WhenFullscreen") == "false"
    assert found.get(("Notifications",), "PopupPosition") == "TopRight"
    # What this system has noted for itself stays, and that of the old one does not come.
    assert found.get(("DoNotDisturb",), "Until") == "2030"
    assert found.get(("DoNotDisturb",), "NotificationSoundsMuted") is None
    assert ("Applications", "gimp") not in found.groups()
    assert found.get(("Applications", "kate"), "Seen") == "true"
    events = read(new, "kde.notifyrc")
    assert events.get(("Event/beep",), "Action") == "Popup"
    assert ("Other",) not in events.groups()


def test_events_configured_since_go_back_and_undo_brings_them_again(backup, tmp_path, activate):
    new = activate(tmp_path / "new")
    since = "[Event/full]\nAction=Sound\n"
    write(new, disk__notifyrc=since)
    restore(backup)
    assert read(new, "disk.notifyrc").get(("Event/full",), "Action") is None
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (new / ".config/disk.notifyrc").read_text() == since
    assert not (new / ".config/kde.notifyrc").exists()


def test_a_backup_that_did_not_look_at_events_leaves_them(tmp_path, activate):
    home = activate(tmp_path / "home")
    write(home, kwinrc="[Windows]\nA=1\n", disk__notifyrc=EVENT)
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", "-c", "window-management", str(path)]) == cli.EXIT_OK
    restore(path)
    assert (home / ".config/disk.notifyrc").read_text() == EVENT


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("kde.notifyrc", True),
        ("sub/kde.notifyrc", False),
        ("../kde.notifyrc", False),
        (".notifyrc", False),
        ("kwinrc", False),
    ],
)
def test_a_pattern_stays_in_its_folder(name, expected):
    assert ConfigEntry("*.notifyrc").matches(name) is expected
    # The same for one with a folder.
    assert ConfigEntry("sub/*.notifyrc").matches(f"sub/{name}") is expected
    assert not ConfigEntry("sub/*.notifyrc").matches(name) or name.startswith("sub/")


def test_an_archive_cannot_choose_another_place(backup, tmp_path, activate):
    changed = tmp_path / f"c{archive.SUFFIX}"
    with tarfile.open(backup) as source, tarfile.open(changed, "w:gz") as target:
        for member in source.getmembers():
            content = source.extractfile(member)
            member.name = member.name.replace("kde.notifyrc", "autostart/kde.notifyrc")
            target.addfile(member, content)
    new = activate(tmp_path / "new")
    restore(changed)
    assert not (new / ".config/autostart").exists()


def test_names(tmp_path, monkeypatch):
    for folder, name, text in (
        ("applications", "firefox.desktop", "[Desktop Entry]\nName=Firefox\n"),
        (
            "knotifications6",
            "kde.notifyrc",
            "[Global]\nName=KDE\nName[de]=System\n\n[Event/beep]\nName=Beep\nName[de]=Ton\n",
        ),
    ):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_text(text)
    names = NotificationNames([tmp_path])
    settings, events = "plasmanotifyrc", "kde.notifyrc"
    assert names.find(settings, ("Applications", "firefox"), "ShowPopups").group == "Firefox"
    assert names.find(settings, ("Services", "kde"), "ShowPopups").group == "KDE"
    assert names.find(settings, ("Applications", "gone"), "ShowPopups") == Shown()
    assert names.find(settings, ("Notifications",), "PopupPosition") == Shown()
    beep = names.find(events, ("Event/beep",), "Action", "Popup|Sound")
    assert beep == Shown("KDE: Beep", "Notifies with", "popup, sound")
    assert names.find(events, ("Event/beep",), "Action", "None").value == "nothing"
    monkeypatch.setenv("LANGUAGE", "de")
    assert NotificationNames([tmp_path]).find(events, ("Event/beep",), "x").group == "System: Ton"


def test_the_plan_shows_the_names(backup, tmp_path, activate):
    new = activate(tmp_path / "new")
    applications = new / ".local/share/applications"
    applications.mkdir()
    (applications / "firefox.desktop").write_text("[Desktop Entry]\nName=Firefox\n")
    change = {"group": ["Applications", "firefox"], "key": "ShowPopups", "to": "false"}
    view = {"config": [{"file": "plasmanotifyrc", "changes": [{**change, "from": None}]}]}
    views.name_special(view, [new / ".local/share"])
    assert view["config"][0]["changes"][0]["group_name"] == "Firefox"
