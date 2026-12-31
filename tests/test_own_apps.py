"""Applications the user has made or changed, files of which only some are taken (Fcitx, KDE
Connect, Flatpak), and the trash."""

import json
from pathlib import Path

import pytest

from keepsake import (
    archive,
    cli,
    commands,
    host,
    input_methods,
    operations,
    origin,
    own_apps,
    session,
    small_names,
    views,
)
from keepsake.kconfig import KConfigFile
from keepsake.manifest import Category, load_builtin

APPS = ".local/share/applications"
OPEN_WITH = "[Desktop Entry]\nExec={0} %u\nName={0}\nNoDisplay=true\nType=Application\n"
SYSTEM = "[Desktop Entry]\nExec=sh\nName=Shell\nType=Application\n"
EDITED = SYSTEM + "TerminalOptions=\nX-KDE-SubstituteUID=false\nX-KDE-Username=\n"
PROFILE = """[Groups/0]
Name="My \\"own\\""
Default Layout=de
DefaultIM=mozc

[Groups/0/Items/0]
Name=keyboard-de
Layout=

[Groups/0/Items/1]
Name=mozc
Layout=us

[GroupOrder]
0="My \\"own\\""
"""


@pytest.fixture
def old(tmp_path, activate) -> Path:
    return activate(tmp_path / "old")


def write(home: Path, name: str, text: str) -> Path:
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def save(home: Path, *options: str) -> Path:
    path = home.parent / "one.keepsake.tar.gz"
    assert cli.main(["save", "--force", *options, str(path)]) == cli.EXIT_OK
    return path


def restore(path: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(path)]) == cli.EXIT_OK


def undo() -> None:
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK


def plan_of(backup: Path, capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["restore", "--dry-run", "--json", str(backup)]) == cli.EXIT_OK
    return json.loads(capsys.readouterr().out)


def saved(backup: Path) -> dict[str, str]:
    with archive.Archive(backup) as opened:
        return {m.path: m.category for m in opened.data if m.info.isfile()}


def is_own(text: str) -> bool:
    return own_apps.is_own(KConfigFile.parse(text.encode()))


# -- which ones are the user's --------------------------------------------------------------


def test_what_kde_writes_for_the_user():
    assert is_own(OPEN_WITH.format("mine"))
    assert is_own(OPEN_WITH.format("mine") + "MimeType=a/b;\nTerminal=true\n")
    assert is_own(EDITED)


@pytest.mark.parametrize(
    "text",
    [
        "",
        SYSTEM,
        SYSTEM + "NoDisplay=true\n",  # not named like its command
        OPEN_WITH.format("mine") + "Icon=x\n",
        OPEN_WITH.format("mine") + "\n[Desktop Action a]\nExec=b\n",
        OPEN_WITH.format("mine").replace("Application", "Link"),
        '[Desktop Entry]\nExec="\nName="\nNoDisplay=true\nType=Application\n',
    ],
)
def test_what_programs_write(text):
    assert not is_own(text)


def test_only_those_are_saved(old):
    write(old, "system/applications/changed.desktop", SYSTEM)
    write(old, "system/applications/same.desktop", SYSTEM)
    write(old, f"{APPS}/changed.desktop", SYSTEM.replace("Shell", "Mine"))
    write(old, f"{APPS}/same.desktop", SYSTEM)
    write(old, f"{APPS}/game.desktop", SYSTEM)
    write(old, f"{APPS}/typed.desktop", OPEN_WITH.format("sh"))
    write(old, f"{APPS}/key.desktop", EDITED + f"{commands.MARK}=true\n")
    write(old, ".local/share/desktop-directories/mine.directory", "[Desktop Entry]\nName=M\n")
    write(old, ".local/share/desktop-directories/wine.directory", "[Desktop Entry]\nName=W\n")
    menu = "<Menu><Directory>mine.directory</Directory><Directory>../x.directory</Directory></Menu>"
    write(old, ".config/menus/applications-kmenuedit.menu", menu)
    write(old, ".config/menus/other.menu", "<Menu/>")
    assert saved(save(old)) == {
        "applications/changed.desktop": "programs",
        "applications/typed.desktop": "programs",
        "applications/key.desktop": "shortcuts",
        "~/.config/menus/applications-kmenuedit.menu": "programs",
        "desktop-directories/mine.directory": "programs",
    }


# -- restoring them -------------------------------------------------------------------------


def test_a_typed_command_comes_back_with_its_script(old, tmp_path, activate, monkeypatch, capsys):
    write(old, "bin/open.sh", "#!/bin/sh\n").chmod(0o755)
    text = OPEN_WITH.format("open.sh").replace("Exec=", f"Exec={old}/bin/")
    write(old, f"{APPS}/open.sh.desktop", text)
    write(old, ".config/mimeapps.list", "[Default Applications]\na/b=open.sh.desktop;\n")
    backup = save(old)
    new = activate(tmp_path / "new")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    write(new, "system/applications/here.desktop", SYSTEM)
    write(new, ".config/mimeapps.list", "[Default Applications]\na/b=here.desktop;\n")
    assert plan_of(backup, capsys)["missing_apps"] == []
    restore(backup)
    found = KConfigFile.read(new / f"{APPS}/open.sh.desktop")
    assert found.get(commands.GROUP, "Exec") == f"{new}/bin/open.sh %u"
    assert (new / "bin/open.sh").is_file()
    defaults = KConfigFile.read(new / ".config/mimeapps.list")
    assert defaults.get(("Default Applications",), "a/b") == "open.sh.desktop;"
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    undo()
    assert not (new / f"{APPS}/open.sh.desktop").exists()


def test_a_changed_application_needs_the_one_of_the_system(old, tmp_path, activate, capsys):
    for name in ("one", "two"):
        write(old, f"system/applications/{name}.desktop", SYSTEM)
        write(old, f"{APPS}/{name}.desktop", SYSTEM.replace("Shell", "Mine"))
    backup = save(old)
    new = activate(tmp_path / "new")
    write(new, "system/applications/one.desktop", SYSTEM)
    skipped = {s["path"]: s["reason"] for s in plan_of(backup, capsys)["skipped"]}
    assert "not installed" in skipped["applications/two.desktop"]
    restore(backup)
    assert "Name=Mine" in (new / f"{APPS}/one.desktop").read_text()
    assert not (new / f"{APPS}/two.desktop").exists()


def test_from_another_system_an_application_is_only_replaced_if_wanted(
    old, tmp_path, activate, monkeypatch, capsys
):
    """By a changed copy, also by one with the marks of the menu editor, and with its script."""
    write(old, "bin/start.sh", "#!/bin/sh\n").chmod(0o755)
    write(old, "system/applications/one.desktop", SYSTEM)
    write(old, f"{APPS}/one.desktop", SYSTEM.replace("Exec=sh", f"Exec={old}/bin/start.sh"))
    write(old, f"{APPS}/two.desktop", EDITED.replace("Exec=sh", "Exec=gone-program"))
    write(old, f"{APPS}/typed.desktop", OPEN_WITH.format("sh"))
    backup = save(old)
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    new = activate(tmp_path / "new")
    for name in ("one", "two"):
        write(new, f"system/applications/{name}.desktop", SYSTEM)
    plan = plan_of(backup, capsys)
    left = {d["path"] for d in plan["data"] if d["system_specific"]}
    assert left == {"applications/one.desktop", "applications/two.desktop", "~/bin/start.sh"}
    assert "replaces" in next(d["about"] for d in plan["data"] if d["path"].endswith("one.desktop"))
    capsys.readouterr()
    restore(backup)
    assert "gone-program" not in capsys.readouterr().out
    assert [p.name for p in (new / APPS).iterdir()] == ["typed.desktop"]
    assert not (new / "bin/start.sh").exists()
    restore(backup, "--system-specific")
    assert "gone-program" in capsys.readouterr().out
    assert f"Exec={new}/bin/start.sh" in (new / f"{APPS}/one.desktop").read_text()
    assert (new / "bin/start.sh").is_file()
    undo()
    assert [p.name for p in (new / APPS).iterdir()] == ["typed.desktop"]


def test_what_a_program_has_put_there_stays(old, tmp_path, activate, capsys):
    write(old, f"{APPS}/mine.desktop", EDITED)
    backup = save(old)
    new = activate(tmp_path / "new")
    here = write(new, f"{APPS}/mine.desktop", SYSTEM)
    assert [s["path"] for s in plan_of(backup, capsys)["skipped"]] == ["applications/mine.desktop"]
    restore(backup)
    assert here.read_text() == SYSTEM


def test_a_missing_program_is_named(old, tmp_path, activate, capsys):
    write(old, f"{APPS}/gone.desktop", OPEN_WITH.format("gone-program"))
    backup = save(old)
    activate(tmp_path / "new")
    [missing] = plan_of(backup, capsys)["missing_apps"]
    assert (missing["app"], missing["places"]) == ("gone-program", ["one of your own applications"])


def test_the_menu_comes_back(old, tmp_path, activate):
    menu = "<Menu><Directory>mine.directory</Directory></Menu>"
    write(old, ".config/menus/applications-kmenuedit.menu", menu)
    write(old, ".local/share/desktop-directories/mine.directory", "[Desktop Entry]\nName=Mine\n")
    backup = save(old)
    new = activate(tmp_path / "new")
    before = write(new, ".config/menus/applications-kmenuedit.menu", "<Menu/>")
    restore(backup)
    assert before.read_text() == menu
    assert (new / ".local/share/desktop-directories/mine.directory").is_file()
    undo()
    assert before.read_text() == "<Menu/>"
    assert not (new / ".local/share/desktop-directories/mine.directory").exists()


def test_how_they_are_shown(old):
    assert own_apps.title(own_apps.MENU, None) == "Application menu"
    write(old, f"{APPS}/typed.desktop", OPEN_WITH.format("sh"))
    assert views.own_app_here("applications/typed.desktop") == {
        "about": "sh",
        "where": f"Your own application\n~/{APPS}/typed.desktop",
    }


# -- only some files of a folder ------------------------------------------------------------


def test_patterns_of_files():
    category = Category("a", "A", "", (), ("~/x",), only={"~/x": ("one", "*/two", "c/*.conf")})
    taken = ("one", "a/two", "c/a.conf")
    left = ("two", "a/one", "a/b/two", "c/a.conf_x", "c/d/a.conf", "")
    assert all(category.takes("~/x", f"~/x/{path}") for path in taken)
    assert not any(category.takes("~/x", f"~/x/{path}") for path in left)
    assert category.takes("~/y", "~/y/anything")


def test_no_keys_and_no_state(old):
    connect, fcitx = ".config/kdeconnect", ".config/fcitx5"
    wanted = (
        f"{connect}/an_id/config",
        f"{connect}/an_id/kdeconnect_runcommand/config",
        f"{fcitx}/config",
        f"{fcitx}/profile",
        f"{fcitx}/conf/mozc.conf",
    )
    unwanted = (
        f"{connect}/config",
        f"{connect}/privateKey.pem",
        f"{connect}/certificate.pem",
        f"{connect}/trusted_devices",
        f"{connect}/an_id/kdeconnect_sms/messages",
        f"{fcitx}/crash.log",
        f"{fcitx}/conf/cached_layouts",
        f"{fcitx}/conf/mozc.conf_AbCdEf",
    )
    for name in (*wanted, *unwanted):
        write(old, name, "[General]\na=b\n")
    assert set(saved(save(old))) == {"~/" + name for name in wanted}


def test_such_files_are_not_written_anew(old, tmp_path, activate, capsys):
    """Their quotes would be lost if they were taken for settings of KDE."""
    name = ".config/kdeconnect/an_id/kdeconnect_runcommand/config"
    text = '[General]\ncommands="@ByteArray({\\"_1\\":{\\"command\\":\\"HOME/a.sh\\"}})"\nb=HOME\n'
    write(old, name, text.replace("HOME", str(old)))
    override = ".local/share/flatpak/overrides/org.x.App"
    write(old, override, f"[Context]\nfilesystems={old}/a;{old};!home;\n")
    backup = save(old)
    new = activate(tmp_path / "new")
    restore(backup)
    assert (new / name).read_text() == text.replace("HOME", str(new))
    assert (new / override).read_text() == f"[Context]\nfilesystems={new}/a;{new};!home;\n"
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out


def test_a_backup_cannot_bring_other_files(old, tmp_path, activate, monkeypatch, capsys):
    write(old, ".config/kdeconnect/trusted_devices", "[x]\na=b\n")
    write(old, ".config/kdeconnect/an_id/config", "[x]\na=b\n")
    with monkeypatch.context() as patch:
        patch.setattr(Category, "takes", lambda *_: True)
        backup = save(old)
    assert "~/.config/kdeconnect/trusted_devices" in saved(backup)
    new = activate(tmp_path / "new")
    [skipped] = plan_of(backup, capsys)["skipped"]
    assert skipped["path"] == "~/.config/kdeconnect/trusted_devices"
    restore(backup)
    assert [p.name for p in (new / ".config/kdeconnect").iterdir()] == ["an_id"]


# -- Fcitx ------------------------------------------------------------------------------------


def test_the_input_methods_of_a_profile():
    assert input_methods.groups(KConfigFile.parse(PROFILE.encode())) == {
        'My "own"': ("de", [("keyboard-de", ""), ("mozc", "us")])
    }


def test_a_running_fcitx_takes_them_over(old, monkeypatch):
    told = []
    monkeypatch.setattr(session, "query", lambda *_: ["Default"])
    monkeypatch.setattr(session, "call", lambda *args: bool(told.append(args[3:])) or True)
    folder = old / ".config/fcitx5"
    write(folder, "profile", PROFILE)
    changed = [folder / "profile", folder / "config", folder / "conf/mozc.conf", old / "x"]
    assert input_methods.update(old, changed)
    name = 'My "own"'
    info = (name, "de", "2", "keyboard-de", "", "mozc", "us")
    assert told == [
        ("AddInputMethodGroup", "s", name),
        ("SetInputMethodGroupInfo", "ssa(ss)", *info),
        ("SwitchInputMethodGroup", "s", name),
        ("RemoveInputMethodGroup", "s", "Default"),
        ("SetInputMethodGroupInfo", "ssa(ss)", *info),  # only this writes that it is gone
        ("ReloadConfig", ""),
        ("ReloadAddonConfig", "s", "mozc"),
    ]


def test_an_undo_that_takes_the_folder_away_gives_fcitx_the_layouts(
    old, tmp_path, activate, monkeypatch
):
    write(old, ".config/fcitx5/profile", PROFILE)
    backup = save(old)
    new = activate(tmp_path / "new")
    told = []
    write(new, ".config/kxkbrc", "[Layout]\nLayoutList=us,de,xx\nVariantList=,nodeadkeys\n")
    here = ["Default"]
    methods = [[f"keyboard-{name}", ""] for name in ("us", "de", "de-nodeadkeys")]

    def query(*args):
        return {"InputMethodGroups": here, "AvailableInputMethods": methods}.get(args[3])

    monkeypatch.setattr(session, "query", query)
    monkeypatch.setattr(session, "call", lambda *args: bool(told.append(args[3:])) or True)
    restore(backup)
    assert "SetInputMethodGroupInfo" in {method for method, *_ in told}
    told.clear()
    here[:] = ['My "own"']
    undo()
    assert not (new / ".config/fcitx5").exists()
    info = ("Default", "us", "2", "keyboard-us", "", "keyboard-de-nodeadkeys", "")
    assert told == [  # never ResetIMList, which can crash it
        ("AddInputMethodGroup", "s", "Default"),
        ("SetInputMethodGroupInfo", "ssa(ss)", *info),
        ("SwitchInputMethodGroup", "s", "Default"),
        ("RemoveInputMethodGroup", "s", 'My "own"'),
        ("SetInputMethodGroupInfo", "ssa(ss)", *info),
        ("ReloadConfig", ""),
    ]


def test_without_known_layouts_fcitx_gets_that_of_the_us(old, monkeypatch):
    monkeypatch.setattr(session, "query", lambda *_: [["keyboard-us", ""]])
    assert input_methods._first_groups(old) == {"Default": ("us", [("keyboard-us", "")])}
    monkeypatch.setattr(session, "query", lambda *_: None)
    assert input_methods._first_groups(old) == {}


def test_fcitx_is_only_told_what_concerns_it(old, monkeypatch):
    def refuse(*_):
        raise AssertionError

    monkeypatch.setattr(session, "call", refuse)
    assert not input_methods.update(old, [old / ".config/fcitx5/config"])  # does not run
    monkeypatch.setattr(session, "query", refuse)
    assert not input_methods.update(old, [old / ".config/kwinrc"])


# -- settings -----------------------------------------------------------------------------------


def test_the_trash_is_that_of_the_home_folder_here(old, tmp_path, activate, capsys):
    text = "[{}/.local/share/Trash]\nDays=30\n\n[/media/x/.Trash-1000]\nDays=5\n"
    write(old, ".config/ktrashrc", text.format(old))
    backup = save(old)
    new = activate(tmp_path / "new")
    restore(backup)
    found = KConfigFile.read(new / ".config/ktrashrc")
    assert set(found.groups()) == {(f"{new}/.local/share/Trash",), ("/media/x/.Trash-1000",)}
    assert found.get((f"{new}/.local/share/Trash",), "Days") == "30"
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out


def test_the_trash_of_other_disks_is_for_one_system(old, monkeypatch):
    file = write(old, ".config/ktrashrc", "[/media/x/.Trash-1000]\nDays=5\n")
    backup = save(old)
    file.unlink()
    restore(backup)
    assert "Days=5" in file.read_text()
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    here = "[/media/y/.Trash/1000]\nDays=9\n"
    file.write_text(here)
    restore(backup)
    assert file.read_text() == here
    restore(backup, "--system-specific")
    assert "[/media/x/.Trash-1000]" in file.read_text()


def test_defaults_that_are_always_written():
    classifier = origin.Classifier({}, None, lambda *_: None)

    def of(key, value):
        return classifier.classify("ktrashrc", ("/a/.Trash-1000",), key, None, value).origin

    assert [of("Days", "7"), of("Percent", "10"), of("UseSizeLimit", "true")] == ["default"] * 3
    assert (of("Days", "8"), of("Other", "1")) == ("changed", "unknown")


def test_the_disk_of_a_trash_is_named():
    for folder in ("/a b/.Trash-1000", "/a b/.Trash/1000"):
        found = small_names.SmallNames().find("ktrashrc", (folder,), "Days", "7")
        assert found.group == "Trash in /a b"


def test_remote_access_is_not_opened_on_another_system(old, monkeypatch, capsys):
    text = "[General]\nAutostart=true\nCertificateKey=/x\nSystemUserEnabled=true\n"
    file = write(old, ".config/krdpserverrc", text)
    backup = save(old)
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    file.unlink()
    restore(backup)
    assert not file.exists()
    restore(backup, "--system-specific")
    assert file.read_text().split() == ["[General]", "SystemUserEnabled=true"]


def test_the_file_dialog_without_its_state(old):
    file = write(
        old,
        ".config/kdeglobals",
        "[KFileDialog Settings]\nRecent URLs=x\nShow hidden files=true\nSpeedbar Width=1\n"
        "detailViewIconSize=32\n",
    )
    backup = save(old)
    file.unlink()
    restore(backup)
    keys = {k for k, _ in KConfigFile.read(file).entries(("KFileDialog Settings",))}
    assert keys == {"Show hidden files", "detailViewIconSize"}


@pytest.mark.parametrize("plasma", [5, 6])
def test_both_versions_have_them(plasma):
    manifest = load_builtin(plasma)
    assert manifest.category("programs").own_apps
    assert "~/.config/fcitx5" in manifest.category("input").only


def test_the_plan_says_where_they_are(old, capsys):
    write(old, f"{APPS}/typed.desktop", OPEN_WITH.format("sh"))
    backup = save(old)
    with archive.Archive(backup) as opened:
        plan, here = operations.compute_plan(opened)
        view = views.plan_view(operations.plan_report(plan, opened, here), plan, backup, None)
    [shown] = [d for d in view["data"] if d["title"]]
    assert shown["where"].endswith(f"\n~/{APPS}/typed.desktop")
