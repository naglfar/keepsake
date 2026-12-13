"""Restoring a panel layout onto a machine with its own default layout, another activity id
and fewer screens."""

import json
from pathlib import Path

import pytest

from keepsake import cli, layout, plasma
from keepsake.kconfig import KConfigFile

A = "aaaaaaaa-0000-0000-0000-000000000000"
B = "bbbbbbbb-0000-0000-0000-000000000000"

OLD_LAYOUT = f"""\
[ActionPlugins][0]
RightButton;NoModifier=org.kde.contextmenu

[Containments][1]
activityId={A}
formfactor=0
lastScreen=0
location=0
plugin=org.kde.plasma.folder
wallpaperplugin=org.kde.image

[Containments][1][Applets][40]
plugin=org.kde.plasma.weather

[Containments][2]
activityId=
formfactor=2
lastScreen=0
location=4
plugin=org.kde.panel

[Containments][2][Applets][3]
plugin=org.kde.plasma.kickoff

[Containments][2][Applets][7]
plugin=org.kde.plasma.systemtray

[Containments][2][Applets][7][Configuration]
lastScreen=0
location=4

[Containments][2][General]
AppletOrder=3;7

[Containments][25]
activityId={A}
formfactor=0
lastScreen=1
location=0
plugin=org.kde.plasma.folder

[Containments][26]
activityId=
formfactor=2
lastScreen=1
location=3
plugin=org.kde.panel

[Containments][26][Applets][27]
plugin=org.kde.plasma.taskmanager
"""

OLD_SHELL = """\
[PlasmaViews][Panel 2][Defaults]
thickness=24

[PlasmaViews][Panel 26][Defaults]
thickness=32
"""

# What a fresh installation writes at first login: same numbers, other content.
NEW_LAYOUT = f"""\
[Containments][1]
activityId={B}
formfactor=0
lastScreen=0
location=0
plugin=org.kde.desktopcontainment

[Containments][2]
activityId=
formfactor=2
lastScreen=0
location=4
plugin=org.kde.panel

[Containments][2][Applets][3]
plugin=org.kde.plasma.icontasks

[Containments][2][Applets][5]
plugin=org.kde.plasma.pager

[Containments][2][General]
AppletOrder=5;3

[ScreenMapping]
itemsOnDisabledScreens=
"""

NEW_SHELL = """\
[General]
Number of Actions=7

[PlasmaViews][Panel 2]
floating=1
"""


def screens(count: int) -> list[dict]:
    return [
        {"name": f"DP-{i + 1}", "width": 1920, "height": 1080, "scale": 1} for i in range(count)
    ]


def point(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(home / "nothing"))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old, new = tmp_path / "old", tmp_path / "new"
    for home, files in (
        (
            old,
            {
                "plasma-org.kde.plasma.desktop-appletsrc": OLD_LAYOUT,
                "plasmashellrc": OLD_SHELL,
                "kactivitymanagerdrc": f"[activities]\n{A}=Default\n",
            },
        ),
        (
            new,
            {
                "plasma-org.kde.plasma.desktop-appletsrc": NEW_LAYOUT,
                "plasmashellrc": NEW_SHELL,
                "kactivitymanagerdrc": f"[activities]\n{B}=Default\n",
            },
        ),
    ):
        (home / ".config").mkdir(parents=True)
        for name, text in files.items():
            (home / ".config" / name).write_text(text)

    point(monkeypatch, old)
    monkeypatch.setattr(plasma, "screens", lambda: screens(2))
    assert cli.main(["save", "-c", "panels", str(tmp_path / "backup")]) == cli.EXIT_OK
    point(monkeypatch, new)
    monkeypatch.setattr(plasma, "screens", lambda: screens(1))
    return new / ".config", tmp_path / "backup.keepsake.tar.gz"


def restore(archive: Path, *args: str) -> int:
    return cli.main(["restore", str(archive), "--yes", "--no-reload", *args])


def read(config: Path, name: str) -> KConfigFile:
    return KConfigFile.read(config / name)


def test_archive_records_screens_and_activities(setup):
    import tarfile

    _config, archive = setup
    with tarfile.open(archive) as tar:
        meta = json.load(tar.extractfile("keepsake.json"))
    assert [s["name"] for s in meta["screens"]] == ["DP-1", "DP-2"]
    assert meta["activities"]["ids"] == {A: "Default"}


def test_layout_is_replaced_not_mixed(setup):
    config, archive = setup
    assert restore(archive) == cli.EXIT_OK
    result = read(config, "plasma-org.kde.plasma.desktop-appletsrc")
    # Nothing of the fresh default panel survives under the shared numbers ...
    assert result.get(("Containments", "2", "Applets", "3"), "plugin") == "org.kde.plasma.kickoff"
    assert ("Containments", "2", "Applets", "5") not in result.groups()
    assert result.get(("Containments", "2", "General"), "AppletOrder") == "3;7"
    assert result.get(("Containments", "1"), "plugin") == "org.kde.plasma.folder"
    # ... while groups outside the restored scope stay.
    assert ("ScreenMapping",) in result.groups()


def test_activity_is_mapped(setup):
    config, archive = setup
    assert restore(archive) == cli.EXIT_OK
    result = read(config, "plasma-org.kde.plasma.desktop-appletsrc")
    assert result.get(("Containments", "1"), "activityId") == B
    assert A not in result.dump().decode()


def test_shell_views_are_replaced(setup):
    config, archive = setup
    assert restore(archive) == cli.EXIT_OK
    shell = read(config, "plasmashellrc")
    assert shell.get(("General",), "Number of Actions") == "7"
    assert shell.get(("PlasmaViews", "Panel 2"), "floating") is None
    assert shell.get(("PlasmaViews", "Panel 2", "Defaults"), "thickness") == "24"


def test_missing_screen_kept_by_default(setup, capsys):
    config, archive = setup
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "--dry-run", "--json"]) == cli.EXIT_OK
    notes = json.loads(capsys.readouterr().out)["notes"]
    assert any("panel #26 on screen 1 (DP-2): kept" in n for n in notes)
    assert any("desktop #25 on screen 1 (DP-2): kept" in n for n in notes)
    assert restore(archive) == cli.EXIT_OK
    result = read(config, "plasma-org.kde.plasma.desktop-appletsrc")
    assert ("Containments", "26", "Applets", "27") in result.groups()
    assert read(config, "plasmashellrc").get(("PlasmaViews", "Panel 26", "Defaults"), "thickness")


def test_missing_screen_dropped(setup):
    config, archive = setup
    assert restore(archive, "--missing-screens", "drop") == cli.EXIT_OK
    result = read(config, "plasma-org.kde.plasma.desktop-appletsrc")
    assert not any(
        g[:2] in (("Containments", "25"), ("Containments", "26")) for g in result.groups()
    )
    assert ("Containments", "2", "Applets", "7", "Configuration") in result.groups()
    shell = read(config, "plasmashellrc")
    assert ("PlasmaViews", "Panel 26", "Defaults") not in shell.groups()


def test_unknown_screens_keep_everything(setup, monkeypatch, capsys):
    config, archive = setup
    monkeypatch.setattr(plasma, "screens", lambda: None)
    assert restore(archive, "--missing-screens", "drop") == cli.EXIT_OK
    assert "screens of this system are unknown" in capsys.readouterr().out
    result = read(config, "plasma-org.kde.plasma.desktop-appletsrc")
    assert ("Containments", "26") in result.groups()


def test_previous_layout_is_backed_up(setup):
    config, archive = setup
    assert restore(archive) == cli.EXIT_OK
    [backup] = (config.parent / ".local/state/keepsake/backups").iterdir()
    saved = backup / "files" / (config / "plasma-org.kde.plasma.desktop-appletsrc").relative_to("/")
    assert saved.read_text() == NEW_LAYOUT


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ({"ids": {A: "Default"}}, {"ids": {B: "Default"}}, {A: B}),
        ({"ids": {A: "Work"}}, {"ids": {B: "Default"}}, {A: B}),  # the only one on each side
        ({"ids": {A: "Default"}}, {"ids": {A: "Default"}}, {}),
        ({"ids": {A: "Work", "c": "Home"}}, {"ids": {B: "Home", "d": "Play"}}, {"c": B}),
        (
            {"ids": {A: "Work", "c": "Old"}, "current": A},
            {"ids": {B: "New", "d": "Play"}, "current": "d"},
            {A: "d"},
        ),
        ({"ids": {A: "Default"}}, {"ids": {}}, {}),
    ],
)
def test_activity_map(old, new, expected):
    assert layout.activity_map(old, new) == expected
