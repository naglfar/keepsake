"""A restore brings back the state of the backup: what was at its default then, and has been set
since, goes back to the default. A backup only holds what is set, so it also says what it looked
at; and some settings stay although the backup does not have them."""

import json
import tarfile
from io import BytesIO
from pathlib import Path

import pytest

from keepsake import archive, cli, host, manifest, operations, plasma
from keepsake import plan as planning
from keepsake.kconfig import KConfigFile

KCFG = """\
<?xml version="1.0" encoding="UTF-8"?>
<kcfg xmlns="http://www.kde.org/standards/kcfg/1.0">
  <kcfgfile arg="true"/>
  <group name="Windows">
    <entry name="Delay" type="Int"><default>{default}</default></entry>
  </group>
</kcfg>
"""


@pytest.fixture
def home(tmp_path, activate) -> Path:
    home = activate(tmp_path / "home")
    write(home, kwinrc="[Desktops]\nNumber=2\n")
    known_default(home, 300)
    return home


def known_default(home: Path, value: int) -> None:
    folder = home / "system/config.kcfg"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "kwin.kcfg").write_text(KCFG.format(default=value))


def write(home: Path, **files: str) -> None:
    for name, text in files.items():
        (home / ".config" / name).write_text(text)


def read(home: Path, name: str) -> str:
    return (home / ".config" / name).read_text()


def save(home: Path, *options: str) -> Path:
    target = home.parent / f"backup{archive.SUFFIX}"
    assert cli.main(["save", "--force", *options, str(target)]) == cli.EXIT_OK
    return target


def restore(backup: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(backup)]) == cli.EXIT_OK


def test_a_setting_made_since_goes_back_and_undo_brings_it_again(home, capsys):
    backup = save(home)
    mine = "[Desktops]\nNumber=2\n[Windows]\nDelay=5\nFocusPolicy=FocusFollowsMouse\n"
    write(home, kwinrc=mine)
    capsys.readouterr()
    assert cli.main(["diff", str(backup)]) == cli.EXIT_OK
    assert "FocusPolicy" in capsys.readouterr().out
    restore(backup)
    text = read(home, "kwinrc")
    assert "Number=2" in text and "Delay" not in text and "FocusPolicy" not in text
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert read(home, "kwinrc") == mine


def test_the_plan_says_why(home):
    backup = save(home)
    write(home, kwinrc="[Desktops]\nNumber=2\n[Windows]\nDelay=5\n")
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
    [change] = [k for c in plan.config for k in c.changes]
    assert (change.current, change.target, change.origin) == ("5", None, "changed")
    assert change.note == "at the default in the backup"


def test_a_category_without_any_setting_then(home):
    backup = save(home)  # no keyboard settings yet
    write(home, kxkbrc="[Layout]\nLayoutList=de\n")
    restore(backup, "--category", "input")
    assert "LayoutList" not in read(home, "kxkbrc")


def test_a_category_that_was_not_saved_stays(home):
    backup = save(home, "-c", "window-management")
    write(home, kxkbrc="[Layout]\nLayoutList=de\n")
    restore(backup)
    assert "LayoutList=de" in read(home, "kxkbrc")


def changed_scope(backup: Path, change) -> None:
    """The backup as if made by a Keepsake that looked at other things."""
    members = []
    with tarfile.open(backup) as tar:
        for info in tar:
            content = tar.extractfile(info).read() if info.isfile() else None
            if info.name == archive.METADATA_NAME:
                meta = json.loads(content)
                change(meta)
                content = json.dumps(meta).encode()
                info.size = len(content)
            members.append((info, content))
    with tarfile.open(backup, "w:gz") as tar:
        for info, content in members:
            tar.addfile(info, None if content is None else BytesIO(content))


def test_what_an_earlier_keepsake_did_not_look_at_stays(home):
    backup = save(home)

    def fewer(meta: dict) -> None:
        limits = meta["scope"]["window-management"]
        del limits["kwinrulesrc"]
        limits["kwinrc"]["exclude_groups"].append("Plugins")
        limits["kwinrc"]["exclude_keys"].append("New*")

    changed_scope(backup, fewer)
    write(
        home,
        kwinrc="[Plugins]\nsquashEnabled=true\n[Windows]\nNewOne=1\nOld=1\n",
        kwinrulesrc="[a]\nDescription=Kate\n",
    )
    restore(backup)
    text = read(home, "kwinrc")
    assert "squashEnabled" in text and "NewOne" in text and "Old=1" not in text
    assert "Description=Kate" in read(home, "kwinrulesrc")


def test_a_backup_that_does_not_say_takes_nothing_back(home):
    backup = save(home)
    changed_scope(backup, lambda meta: meta.pop("scope"))
    write(home, kwinrc="[Windows]\nDelay=5\n")
    restore(backup)
    assert "Delay=5" in read(home, "kwinrc")


@pytest.mark.parametrize("saved", ["5.27.12", None])
def test_from_another_plasma_only_what_is_known_to_have_been_there(home, monkeypatch, saved):
    here = plasma.version
    monkeypatch.setattr(plasma, "version", lambda: saved)
    backup = save(home, "--plasma", "6")
    monkeypatch.setattr(plasma, "version", here if saved is None else lambda: "6.8.4")
    write(home, kwinrc="[Desktops]\nNumber=2\n[Windows]\nDelay=5\nNewInPlasma6=true\n")
    restore(backup)
    text = read(home, "kwinrc")
    assert "NewInPlasma6=true" in text and "Delay" not in text


def test_a_new_mouse_keeps_its_settings(home, monkeypatch):
    known = [{"vendor": 1, "product": 2, "name": "Old mouse"}]
    monkeypatch.setattr(plasma, "input_devices", lambda: known)
    backup = save(home)
    groups = ("[Libinput][1][2][Old mouse]", "[Libinput][3][4][New mouse]")
    write(home, kcminputrc="".join(f"{g}\nPointerAcceleration=0.5\n" for g in groups))
    restore(backup)
    document = KConfigFile.parse(read(home, "kcminputrc").encode())
    assert document.get(("Libinput", "3", "4", "New mouse"), "PointerAcceleration") == "0.5"
    assert document.get(("Libinput", "1", "2", "Old mouse"), "PointerAcceleration") is None


def test_a_default_written_out_is_no_change(home, capsys):
    backup = save(home)
    write(home, kwinrc="[Desktops]\nNumber=2\n[Windows]\nDelay=300\n")
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    assert "Delay=300" in read(home, "kwinrc")


def test_shortcuts(home):
    write(home, kglobalshortcutsrc="[kwin]\nOverview=Meta+W,Meta+W,Overview\n")
    backup = save(home)
    write(
        home,
        kglobalshortcutsrc="[kwin]\n_k_friendly_name=KWin\nOverview=Meta+W,Meta+W,Overview\n"
        "Grid=Meta+G,Meta+G,Grid\nExpose=Meta+X,Ctrl+F9,Windows\n"
        "[services][org.kde.kate.desktop]\n_launch=Meta+K\n",
    )
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
    assert {k.key for c in plan.config for k in c.changes} == {"Expose", "_launch"}
    restore(backup, "--no-reload")
    document = KConfigFile.parse(read(home, "kglobalshortcutsrc").encode())
    assert document.get(("kwin",), "Grid") == "Meta+G,Meta+G,Grid"  # new, not set by the user
    assert document.get(("kwin",), "_k_friendly_name") == "KWin"
    assert document.get(("kwin",), "Expose") == "Ctrl+F9,Ctrl+F9,Windows"
    assert document.get(("services", "org.kde.kate.desktop"), "_launch") is None


def test_panels_are_never_taken_away(home):
    backup = save(home)  # without a panel layout
    layout = "[Containments][1]\nplugin=org.kde.panel\n"
    write(home, **{"plasma-org.kde.plasma.desktop-appletsrc": layout})
    restore(backup)
    assert read(home, "plasma-org.kde.plasma.desktop-appletsrc") == layout


def test_files_added_since_stay(home):
    schemes = home / ".local/share/color-schemes"
    schemes.mkdir()
    (schemes / "Old.colors").write_text("[General]\nName=Old\n")
    backup = save(home)
    (schemes / "New.colors").write_text("[General]\nName=New\n")
    restore(backup)
    assert (schemes / "New.colors").is_file()


@pytest.mark.parametrize(("choice", "delay"), [("keep", "300"), ("adopt", None)])
def test_a_differing_default_with_a_value_set_since(home, choice, delay):
    """ "This system's default" means that, not the value from in between."""
    backup = save(home)
    known_default(home, 150)
    write(home, kwinrc="[Desktops]\nNumber=2\n[Windows]\nDelay=5\n")
    restore(backup, "--changed-defaults", choice)
    document = KConfigFile.parse(read(home, "kwinrc").encode())
    assert document.get(("Windows",), "Delay") == delay


def test_a_group_is_listed_in_one_piece(home):
    write(home, kwinrc="[Windows]\nPlacement=Smart\n[Plugins]\ncubeEnabled=true\n")
    backup = save(home)
    write(home, kwinrc="[Plugins]\nsquashEnabled=true\n[Windows]\nDelay=5\n")
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
    [config] = plan.config
    assert [c.group for c in config.changes] == [("Windows",)] * 2 + [("Plugins",)] * 2


def test_the_users_shortcut_keeps_its_key(home):
    """An action the backup does not know has lost its default key to the user's shortcut."""
    mine = "Kill Window=Meta+W,Meta+Ctrl+Esc,Kill\n"
    write(home, kglobalshortcutsrc=f"[kwin]\n{mine}")
    backup = save(home)
    write(
        home,
        kglobalshortcutsrc=f"[kwin]\n{mine}Overview=none,Meta+W,Overview\n"
        "Grid=Meta+Z,Meta+W\tMeta+G,Grid\n",
    )
    restore(backup, "--no-reload")
    document = KConfigFile.parse(read(home, "kglobalshortcutsrc").encode())
    assert document.get(("kwin",), "Kill Window") == "Meta+W,Meta+Ctrl+Esc,Kill"
    assert document.get(("kwin",), "Overview") == "none,Meta+W,Overview"
    assert document.get(("kwin",), "Grid") == "Meta+G,Meta+W\tMeta+G,Grid"


def test_a_shortcut_whose_default_is_not_recorded_stays(home):
    backup = save(home)
    written = "[plasmashell]\nnext activity=Meta+Z,none,Next\n"
    write(home, kglobalshortcutsrc=written)
    restore(backup, "--no-reload")
    assert read(home, "kglobalshortcutsrc") == written


@pytest.mark.parametrize("devices", [[{"vendor": 1, "product": 2, "name": "Known"}], None])
def test_new_touchpads_and_tablets_keep_their_settings(home, monkeypatch, devices):
    """They are named without vendor and product; on X11, KWin does not list any devices."""
    monkeypatch.setattr(plasma, "input_devices", lambda: devices)
    backup = save(home)
    touchpads = "[Known]\ntapToClick=true\n[New]\ntapToClick=true\n"
    tablets = "".join(f"[ButtonRebinds][Tablet][{n}]\n1=Key,A\n" for n in ("Known", "New"))
    write(home, touchpadxlibinputrc=touchpads, kcminputrc=tablets)
    restore(backup)
    left = {
        group[-1]
        for file in ("touchpadxlibinputrc", "kcminputrc")
        for document in [KConfigFile.parse(read(home, file).encode())]
        for group in document.groups()
        if document.entries(group)
    }
    assert left == ({"New"} if devices else {"New", "Known"})


def test_a_file_that_could_not_be_read_then_stays(home, tmp_path, capsys):
    """A link into a folder that is not mounted looks as if there were no settings."""
    link = home / ".config/kxkbrc"
    link.symlink_to(tmp_path / "not mounted/kxkbrc")
    capsys.readouterr()
    backup = save(home)
    assert "kxkbrc" in capsys.readouterr().out
    link.unlink()
    write(home, kxkbrc="[Layout]\nLayoutList=de\n")
    restore(backup)
    assert "LayoutList=de" in read(home, "kxkbrc")


def test_the_version_an_application_notes_stays(home):
    """Without it, Dolphin takes its next start for the first one and changes its window."""
    backup = save(home)
    write(home, dolphinrc="[General]\nVersion=202\nShowFullPath=true\n")
    restore(backup, "--category", "dolphin")
    text = read(home, "dolphinrc")
    assert "Version=202" in text and "ShowFullPath" not in text


def test_the_fields_of_the_information_panel_go_back_with_their_version(home):
    """With the version alone, Dolphin would show all fields."""
    backup = save(home)
    write(home, baloofileinformationrc="[Misc]\nversion=13\n\n[Show]\nwidth=false\n")
    restore(backup, "--category", "dolphin")
    assert "=" not in read(home, "baloofileinformationrc")


def test_the_colors_of_a_scheme_applied_since_are_not_listed_one_by_one(home):
    backup = save(home)
    write(home, kdeglobals="[General]\nColorScheme=Mine\n[Colors:View]\nBackgroundNormal=1,2,3\n")
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
    origins = {k.key: k.origin for c in plan.config for k in c.changes}
    assert origins == {"ColorScheme": "changed", "BackgroundNormal": "derived"}


def test_what_the_user_is_told(home, capsys):
    backup = save(home)
    known_default(home, 150)
    write(home, kwinrc="[Desktops]\nNumber=2\n[Windows]\nDelay=5\nPlacement=Smart\n")
    capsys.readouterr()
    assert cli.main(["diff", str(backup)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Placement: 'Smart' -> (not set)" in out and "at the default in the backup" in out
    assert "set here now: 5" in out  # neither of the two defaults to choose from
    assert cli.main(["diff", "--json", str(backup)]) == cli.EXIT_OK
    [config] = [c for c in json.loads(capsys.readouterr().out)["config"] if c["changes"]]
    assert [c["reason"] for c in config["changes"]] == ["reset"]


def test_an_adopted_default_that_is_set_already_is_no_change(home):
    backup = save(home)
    known_default(home, 150)
    write(home, kwinrc="[Desktops]\nNumber=2\n[Windows]\nDelay=150\n")
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
        [decision] = plan.decisions
        assert all(k.key != "Delay" for c in plan.config for k in c.changes)  # decided there
        decision.choice = "adopt"
        assert [k for c in plan.config for k in plan.resolved_changes(c)] == []


def test_the_scope_leaves_out_what_is_never_saved(home):
    """Else a later Keepsake that saves it would take it for a default."""
    with archive.Archive(save(home)) as opened:
        limits = opened.meta["scope"]["window-management"]["kwinrc"]
    assert (
        "$Version" in limits["exclude_groups"]
        and "org.kde.kdecoration2" in limits["exclude_groups"]
    )


def test_no_update_scripts_for_a_category_without_settings_then(home, monkeypatch):
    """They bring restored settings up to date; of this one there are none."""
    seen = []
    real = planning._plan_migrations

    def noted(plan, opened, loaded, categories, *rest):
        seen.extend(categories)
        real(plan, opened, loaded, categories, *rest)

    monkeypatch.setattr(planning, "_plan_migrations", noted)
    with archive.Archive(save(home)) as opened:
        assert "shortcuts" in planning.known_categories(opened, manifest.load_builtin(6))
        operations.compute_plan(opened)
    assert seen == ["window-management"]


def test_an_application_without_settings_then_is_only_reset_if_chosen(home, capsys):
    backup = save(home)
    write(home, katerc="[General]\nShow Tabs=false\n", kwinrc="[Windows]\nPlacement=Smart\n")
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
    assert plan.left_out == {"kate": "no-settings-then"}  # listed, for the user to switch on
    assert any(c.file == "katerc" and c.changes for c in plan.config)
    capsys.readouterr()
    restore(backup)
    assert "--category kate" in capsys.readouterr().out
    assert "Show Tabs" in read(home, "katerc") and "Placement" not in read(home, "kwinrc")
    restore(backup, "--category", "kate")
    assert "Left out" not in capsys.readouterr().out
    assert "Show Tabs" not in read(home, "katerc")


def test_an_application_with_settings_then_is_not_left_out(home):
    write(home, katerc="[General]\nShow Tabs=false\n")
    backup = save(home)
    write(home, katerc="[General]\nShow Tabs=false\nStartup Session=new\n")
    with archive.Archive(backup) as opened:
        assert operations.compute_plan(opened)[0].left_out == {}
    restore(backup)
    assert "Startup Session" not in read(home, "katerc")


def test_no_questions_about_an_application_that_is_not_used(home):
    kcfg = home / "system/config.kcfg/dolphin.kcfg"
    text = KCFG.replace('<kcfgfile arg="true"/>', '<kcfgfile name="dolphinrc"/>')
    kcfg.write_text(text.format(default=1))
    backup = save(home)
    kcfg.write_text(text.format(default=2))
    with archive.Archive(backup) as opened:
        assert "dolphinrc" in opened.defaults
        plan, _ = operations.compute_plan(opened)
    assert plan.decisions == [] and plan.left_out == {}


def test_exceptions_of_breeze_go_back_to_those_of_the_backup(home):
    kept = "[Windeco Exception 0]\nEnabled=true\nExceptionPattern=kate\n"
    write(home, breezerc=kept)
    backup = save(home)
    write(home, breezerc=kept + "\n[Windeco Exception 1]\nExceptionPattern=dolphin\n")
    restore(backup)
    text = read(home, "breezerc")
    # Breeze reads the exceptions by number, up to the first group without a setting.
    assert "kate" in text and "dolphin" not in text


def test_the_place_for_night_light_comes_back(home):
    place = "[Location]\nAutomatic=false\nLatitude=12.5\n"
    write(home, knighttimerc=place)
    backup = save(home)
    write(home, knighttimerc="[General]\nSource=Times\n\n[Times]\nSunsetStart=21:00:00\n")
    restore(backup)
    text = read(home, "knighttimerc")
    assert "Latitude=12.5" in text and "Automatic=false" in text
    assert "Source" not in text and "SunsetStart" not in text


SINCE = {
    "mine.notifyrc": "[Event/a]\nAction=Sound\n",
    "krunnerplugins/minerc": "[General]\nkey=a\n",
}


@pytest.mark.parametrize("system", ["another-system", None])
def test_files_of_a_kind_that_only_this_system_has_stay(home, monkeypatch, capsys, system):
    backup = save(home)
    monkeypatch.setattr(host, "identity", lambda: system)
    (home / ".config/krunnerplugins").mkdir()
    write(home, **SINCE)
    restore(backup)
    assert {name: read(home, name) for name in SINCE} == SINCE
    assert "already matches" in capsys.readouterr().out


def test_on_the_same_system_they_go_back(home):
    write(home, **{"other.notifyrc": "[Event/a]\nAction=Popup\n"})
    backup = save(home)
    (home / ".config/krunnerplugins").mkdir()
    write(home, **SINCE)
    restore(backup)
    assert not any("=" in read(home, name) for name in SINCE)
    assert "Action=Popup" in read(home, "other.notifyrc")


def test_in_a_file_the_backup_has_settings_made_since_go_back(home, monkeypatch):
    write(home, **{"mine.notifyrc": "[Event/a]\nAction=Popup\n"})
    backup = save(home)
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    write(home, **{"mine.notifyrc": "[Event/a]\nAction=Sound\n\n[Event/b]\nAction=Sound\n"})
    restore(backup)
    text = read(home, "mine.notifyrc")
    assert "Action=Popup" in text and "Action=Sound" not in text
