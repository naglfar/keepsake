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
    notes = [n["text"] for n in json.loads(capsys.readouterr().out)["notes"]]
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


@pytest.mark.parametrize(
    ("ids", "current", "here", "expected"),
    [
        # The current one is not here, and the one here is that of another.
        ({"a": "Default", "b": "Work"}, "b", {"n": "Default"}, {"a": "n"}),
        ({"n": "Home", "b": "Work"}, "b", {"n": "Home"}, {}),
        # One here has the name of a second one, but the id of the first.
        ({"n": "Home", "b": "Work"}, "n", {"n": "Work"}, {}),
        ({"a": "Same", "b": "Same"}, "b", {"n": "Same"}, {"b": "n"}),
        # Still free, so that the desktop in use is the one that is seen.
        ({"a": "Home", "b": "Work"}, "b", {"n": "Default"}, {"b": "n"}),
    ],
)
def test_no_two_activities_become_one(ids, current, here, expected):
    old, new = {"ids": ids, "current": current}, {"ids": here, "current": "n"}
    assert layout.activity_map(old, new) == expected


# -- which monitor is which ---------------------------------------------------------------

BENQ = {"name": "DP-1", "model": "BNQ 32740", "label": "BenQ EX321UX"}
ASUS = {"name": "DP-2", "model": "AUS 10417", "label": "ASUS VP28U"}


def at(screen: dict, connector: str) -> dict:
    return {**screen, "name": connector}


def texts(notes: list[layout.Note]) -> list[str]:
    return [n.text for n in notes]


def test_new_connectors_same_order():
    notes = texts(layout.screen_notes([BENQ, ASUS], [at(BENQ, "HDMI-A-1"), at(ASUS, "HDMI-A-2")]))
    assert notes == [
        "screen 0: DP-1 (BenQ EX321UX) -> HDMI-A-1 (BenQ EX321UX)",
        "screen 1: DP-2 (ASUS VP28U) -> HDMI-A-2 (ASUS VP28U)",
    ]


def test_swapped_monitors_are_pointed_out():
    notes = texts(layout.screen_notes([BENQ, ASUS], [at(ASUS, "HDMI-A-1"), at(BENQ, "HDMI-A-2")]))
    assert any(
        n.startswith("BenQ EX321UX was the primary screen and is screen 1 here") for n in notes
    )
    assert any(n.startswith("ASUS VP28U is screen 0 here instead of 1.") for n in notes)


def test_identical_setup_needs_no_note():
    assert layout.screen_notes([BENQ, ASUS], [BENQ, ASUS]) == []


def test_twin_monitors_cannot_be_told_apart():
    twins_old = [BENQ, at(BENQ, "DP-2")]
    twins_new = [at(BENQ, "HDMI-A-1"), at(BENQ, "HDMI-A-2")]
    notes = texts(layout.screen_notes(twins_old, twins_new))
    assert not any("was the primary" in n for n in notes)


def test_without_models_only_connectors_are_shown():
    notes = texts(layout.screen_notes([{"name": "DP-1"}], [{"name": "HDMI-A-1"}]))
    assert notes == ["screen 0: DP-1 -> HDMI-A-1"]


def _edid(vendor: str, product: int, name: str | None) -> bytes:
    data = bytearray(128)
    data[:8] = bytes([0, 255, 255, 255, 255, 255, 255, 0])
    packed = sum((ord(c) - 64) << shift for c, shift in zip(vendor, (10, 5, 0), strict=True))
    data[8:10] = packed.to_bytes(2, "big")
    data[10:12] = product.to_bytes(2, "little")
    data[12:16] = (123456).to_bytes(4, "little")  # serial number: must not show up
    if name:
        data[72:77] = bytes([0, 0, 0, 0xFC, 0])
        data[77:90] = (name + "\n").encode().ljust(13, b" ")
    return bytes(data)


def test_monitor_from_edid(tmp_path, monkeypatch):
    monkeypatch.setattr(plasma, "SYSFS_DRM", tmp_path)
    for connector, edid in (
        ("DP-1", _edid("BNQ", 32740, "BenQ EX321UX")),
        ("DP-2", _edid("AUS", 10417, None)),
        ("DP-3", b"garbage"),
    ):
        (tmp_path / f"card1-{connector}").mkdir()
        (tmp_path / f"card1-{connector}" / "edid").write_bytes(edid)
    assert plasma.monitor("DP-1") == {"model": "BNQ 32740", "label": "BenQ EX321UX"}
    assert plasma.monitor("DP-2") == {"model": "AUS 10417"}
    assert plasma.monitor("DP-3") == {}
    assert plasma.monitor("HDMI-A-9") == {}
    assert "123456" not in json.dumps(plasma.monitor("DP-1"))


def test_activities_that_are_missing_here_are_warnings():
    document = KConfigFile.parse(
        b"[Containments][1]\nactivityId=old-work\n[Containments][2]\nactivityId=old-home\n"
    )
    old = {"ids": {"old-work": "Work", "old-home": "Home"}, "current": "old-home"}
    same = {"ids": {"new-home": "Home", "new-play": "Play"}, "current": "new-home"}
    assert [
        n.warning
        for n in layout._map_activities(document, old, same, layout.activity_map(old, same))
    ] == [True]
    new = {"ids": {"new-home": "Default", "new-play": "Play"}, "current": "new-home"}
    document.set(("Containments", "2"), "activityId", "old-home")
    notes = layout._map_activities(document, old, new, layout.activity_map(old, new))
    moved = [n for n in notes if not n.warning]
    missing = [n for n in notes if n.warning]
    assert [n.text for n in moved] == ["activity “Home”: desktops moved to this system's “Default”"]
    assert [n.text for n in missing] == [
        "activity “Work” does not exist here, so the Plasma shell removes its desktops"
    ]
    assert {n.about for n in notes} == {"activity"}
    none_yet = layout._map_activities(document, old, {"ids": {}, "current": None}, {})
    assert [(n.warning, n.text.endswith("Log in once before restoring")) for n in none_yet] == [
        (True, True)
    ]


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("2", 2),
        ("-1", -1),
        ("--1", None),
        ("\u00b2", None),
        ("9" * 5000, None),
        ("", None),
        (None, None),
    ],
)
def test_screen_numbers_of_a_damaged_layout(text, number):
    assert layout.number(text) == number


def test_size_counts_a_system_tray_once():
    document = KConfigFile.parse(b"""[Containments][1]
plugin=org.kde.plasma.folder
location=0
[Containments][1][Applets][2]
plugin=org.kde.plasma.weather
[Containments][3]
plugin=org.kde.panel
location=4
[Containments][3][Applets][4]
plugin=org.kde.plasma.systemtray
[Containments][3][Applets][4][Applets][9]
plugin=org.kde.plasma.volume
[Containments][5]
plugin=org.kde.plasma.private.systemtray
location=4
[Containments][5][Applets][6]
plugin=org.kde.plasma.clipboard
""")
    assert layout.size(document) == {"panels": 1, "widgets": 2}
