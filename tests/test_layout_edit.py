import pytest

from keepsake import cli, layout, layout_edit, plasma
from keepsake.kconfig import KConfigFile

SAVED = """\
[Containments][1]
activityId=old
lastScreen=0
location=0
plugin=org.kde.plasma.folder
ItemGeometries-1920x1080=Applet-40:32,96,288,336,0;Applet-41:400,96,200,200,0;
ItemGeometriesHorizontal=Applet-40:32,96,288,336,0;

[Containments][1][Applets][40]
plugin=org.kde.plasma.weather

[Containments][1][Applets][40][Configuration][General]
location=Berlin

[Containments][26]
lastScreen=1
location=3
plugin=org.kde.panel

[Containments][26][Applets][27]
plugin=org.kde.plasma.kickoff

[Containments][26][Applets][31]
lastScreen=1
location=3
plugin=org.kde.plasma.systemtray

[Containments][26][Applets][31][Applets][33]
plugin=org.kde.plasma.volume

[Containments][26][Applets][31][General]
extraItems=org.kde.plasma.volume

[Containments][26][General]
AppletOrder=27;31
"""

SAVED_SHELL = """\
[PlasmaViews][Panel 26][Defaults]
thickness=32
"""

CURRENT = """\
[Containments][1]
activityId=new
lastScreen=0
location=0
plugin=org.kde.plasma.folder
ItemGeometries-1920x1080=Applet-5:0,0,100,100,0;

[Containments][1][Applets][5]
plugin=org.kde.plasma.notes

[Containments][2]
lastScreen=0
location=4
plugin=org.kde.panel

[Containments][2][Applets][3]
plugin=org.kde.plasma.icontasks

[Containments][2][General]
AppletOrder=3
"""


@pytest.fixture
def docs():
    return (
        KConfigFile.parse(SAVED.encode()),
        KConfigFile.parse(SAVED_SHELL.encode()),
        KConfigFile.parse(CURRENT.encode()),
        KConfigFile(),
    )


def test_panel_is_copied_with_new_numbers(docs):
    saved, saved_shell, current, shell = docs
    edit = layout_edit.restore_panel(saved, saved_shell, current, shell, "26", 0, None, 1)
    # Highest number in the current layout is 5, so the panel becomes #6 and its widgets
    # (including the one inside the system tray) follow.
    assert edit.summary == "panel #26 as #6 on screen 0, edge: top"
    groups = current.groups()
    assert ("Containments", "6", "Applets", "7") in groups
    assert ("Containments", "6", "Applets", "8", "Applets", "9") in groups
    assert current.get(("Containments", "6"), "lastScreen") == "0"
    assert current.get(("Containments", "6", "Applets", "8"), "lastScreen") == "0"
    assert current.get(("Containments", "6", "General"), "AppletOrder") == "7;8"
    assert current.get(("Containments", "6", "Applets", "8", "General"), "extraItems") == (
        "org.kde.plasma.volume"
    )
    assert shell.get(("PlasmaViews", "Panel 6", "Defaults"), "thickness") == "32"
    # The existing panel is untouched.
    assert current.get(("Containments", "2", "General"), "AppletOrder") == "3"


def test_panel_edge_can_be_chosen(docs):
    saved, saved_shell, current, shell = docs
    layout_edit.restore_panel(saved, saved_shell, current, shell, "26", 0, "left", 1)
    assert current.get(("Containments", "6"), "location") == "5"
    assert current.get(("Containments", "6", "Applets", "8"), "location") == "5"


def test_occupied_edge_is_refused(docs):
    saved, saved_shell, current, shell = docs
    with pytest.raises(
        layout_edit.LayoutEditError, match="already has a panel at this edge: bottom"
    ):
        layout_edit.restore_panel(saved, saved_shell, current, shell, "26", 0, "bottom", 1)


def test_missing_screen_is_refused(docs):
    saved, saved_shell, current, shell = docs
    with pytest.raises(layout_edit.LayoutEditError, match="no screen 1"):
        layout_edit.restore_panel(saved, saved_shell, current, shell, "26", 1, None, 1)


def test_desktop_is_no_panel(docs):
    saved, saved_shell, current, shell = docs
    with pytest.raises(layout_edit.LayoutEditError, match="is not a panel"):
        layout_edit.restore_panel(saved, saved_shell, current, shell, "1", 0, None, 1)


def test_widget_to_panel(docs):
    saved, _, current, shell = docs
    edit = layout_edit.restore_widget(saved, current, shell, "27", to_panel="2")
    assert edit.summary == "org.kde.plasma.kickoff #27 as #6 to the end of panel #2"
    assert current.get(("Containments", "2", "Applets", "6"), "plugin") == "org.kde.plasma.kickoff"
    assert current.get(("Containments", "2", "General"), "AppletOrder") == "3;6"


def test_widget_to_desktop_keeps_its_position(docs):
    saved, _, current, shell = docs
    layout_edit.restore_widget(saved, current, shell, "40", to_desktop=0, activity="new")
    desktop = ("Containments", "1")
    assert current.get((*desktop, "Applets", "6", "Configuration", "General"), "location") == (
        "Berlin"
    )
    # Plasma moves it to the nearest free spot if Applet-5 is in the way.
    assert current.get(desktop, "ItemGeometries-1920x1080") == (
        "Applet-5:0,0,100,100,0;Applet-6:32,96,288,336,0;"
    )
    assert current.get(desktop, "ItemGeometriesHorizontal") == "Applet-6:32,96,288,336,0;"


def test_widget_in_system_tray_is_refused(docs):
    saved, _, current, shell = docs
    with pytest.raises(layout_edit.LayoutEditError, match="inside another widget"):
        layout_edit.restore_widget(saved, current, shell, "33", to_panel="2")


def test_widget_target_must_be_a_panel(docs):
    saved, _, current, shell = docs
    with pytest.raises(layout_edit.LayoutEditError, match="not a panel"):
        layout_edit.restore_widget(saved, current, shell, "27", to_panel="1")


# -- command line -------------------------------------------------------------------------


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    monkeypatch.setattr(plasma, "screens", lambda: [{"name": "DP-1"}, {"name": "DP-2"}])
    for root in (tmp_path / "old", tmp_path / "new"):
        (root / ".config").mkdir(parents=True)
    (tmp_path / "old/.config/plasma-org.kde.plasma.desktop-appletsrc").write_text(SAVED)
    (tmp_path / "old/.config/plasmashellrc").write_text(SAVED_SHELL)
    (tmp_path / "new/.config/plasma-org.kde.plasma.desktop-appletsrc").write_text(CURRENT)
    for variable, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_STATE_HOME", ".state")):
        monkeypatch.setenv(variable, str(tmp_path / "old" / sub))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "old/data"))
    assert cli.main(["save", "-c", "panels", str(tmp_path / "backup")]) == cli.EXIT_OK
    for variable, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_STATE_HOME", ".state")):
        monkeypatch.setenv(variable, str(tmp_path / "new" / sub))
    return tmp_path


def test_cli_show_archive(home, capsys):
    capsys.readouterr()
    assert cli.main(["layout", "show", str(home / "backup.keepsake.tar.gz")]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "panel   #26   top    kickoff #27, systemtray #31" in out
    assert "weather #40" in out


def test_cli_restore_panel(home, capsys):
    archive = str(home / "backup.keepsake.tar.gz")
    args = ["layout", "restore", archive, "--panel", "26", "--screen", "1", "--no-reload"]
    assert cli.main([*args, "--dry-run"]) == cli.EXIT_OK
    layout_file = home / "new/.config/plasma-org.kde.plasma.desktop-appletsrc"
    assert layout_file.read_text() == CURRENT
    assert cli.main([*args, "--yes"]) == cli.EXIT_OK
    result = KConfigFile.read(layout_file)
    assert result.get(("Containments", "6"), "lastScreen") == "1"
    assert (
        KConfigFile.read(home / "new/.config/plasmashellrc").get(
            ("PlasmaViews", "Panel 6", "Defaults"), "thickness"
        )
        == "32"
    )
    [backup] = (home / "new/.state/keepsake/backups").iterdir()
    assert (backup / "files" / layout_file.relative_to("/")).read_text() == CURRENT


def test_cli_refusal_changes_nothing(home, capsys):
    archive = str(home / "backup.keepsake.tar.gz")
    capsys.readouterr()
    code = cli.main(
        ["layout", "restore", archive, "--panel", "26", "--screen", "0", "--edge", "bottom", "-y"]
    )
    assert code == cli.EXIT_ERROR
    assert "already has a panel" in capsys.readouterr().err
    layout_file = home / "new/.config/plasma-org.kde.plasma.desktop-appletsrc"
    assert layout_file.read_text() == CURRENT
    assert not (home / "new/.state").exists()


PLASMA5 = """\
[Containments][25]
lastScreen=0
location=3
plugin=org.kde.panel

[Containments][25][Applets][30]
plugin=org.kde.plasma.systemtray

[Containments][25][Applets][30][Configuration]
SystrayContainmentId=2

[Containments][2]
lastScreen=0
location=3
plugin=org.kde.plasma.private.systemtray

[Containments][2][Applets][33]
plugin=org.kde.plasma.volume

[Containments][2][General]
extraItems=org.kde.plasma.volume

[Containments][8]
lastScreen=0
location=4
plugin=org.kde.plasma.private.systemtray
"""
"""A panel whose system tray is a containment of its own, and the tray of a panel that is
gone. #2 is the panel in ``CURRENT``."""


def parsed(text: str) -> KConfigFile:
    return KConfigFile.parse(text.encode())


def test_a_plasma5_system_tray_comes_with_its_panel():
    current = parsed(CURRENT)
    edit = layout_edit.restore_panel(
        parsed(PLASMA5), KConfigFile(), current, KConfigFile(), "25", 0, "left", 1
    )
    added = edit.layout
    [tray] = [c.id for c in layout.containments(added) if c.kind == "system tray"]
    [panel] = [c.id for c in layout.containments(added) if c.kind == "panel" and c.id != "2"]
    [holder] = [g for g in added.groups() if added.get(g, "SystrayContainmentId") is not None]
    # Plasma 6 deletes the containment with this number, so it must not be that of #2.
    assert added.get(holder, "SystrayContainmentId") == tray != "2" and holder[1] == panel
    assert added.get(("Containments", tray, "General"), "extraItems") == "org.kde.plasma.volume"
    for containment in (panel, tray):
        assert added.get(("Containments", containment), "location") == "5"
    assert added.get(("Containments", "2"), "plugin") == "org.kde.panel"
    numbers = [g[i + 1] for g in added.groups() for i in (0, 2) if len(g) == i + 2]
    assert len(numbers) == len(set(numbers))


def test_a_plasma5_system_tray_comes_with_its_widget():
    edit = layout_edit.restore_widget(
        parsed(PLASMA5), parsed(CURRENT), KConfigFile(), "30", to_panel="2"
    )
    [tray] = [c for c in layout.containments(edit.layout) if c.kind == "system tray"]
    assert (tray.screen, tray.location) == (0, "4")
    [holder] = [g for g in edit.layout.groups() if edit.layout.get(g, "SystrayContainmentId")]
    assert edit.layout.get(holder, "SystrayContainmentId") == tray.id


def test_a_tray_that_is_not_in_the_backup_is_not_named():
    text = PLASMA5.replace("SystrayContainmentId=2", "SystrayContainmentId=99")
    edit = layout_edit.restore_widget(
        parsed(text), parsed(CURRENT), KConfigFile(), "30", to_panel="2"
    )
    assert not [g for g in edit.layout.groups() if edit.layout.get(g, "SystrayContainmentId")]


def test_system_trays_are_no_panels():
    saved = parsed(PLASMA5)
    assert [e["id"] for e in layout.describe(saved, None)] == ["25"]
    with pytest.raises(layout_edit.LayoutEditError, match="#8 is not a panel"):
        layout_edit.restore_panel(
            saved, KConfigFile(), parsed(CURRENT), KConfigFile(), "8", 0, "left", 1
        )
    # Nor does one that is left over here take up an edge.
    layout_edit.restore_panel(saved, KConfigFile(), saved, KConfigFile(), "25", 0, "bottom", 1)
