"""Default applications, the user's own file types, the terminal, and what starts at login."""

import json
from pathlib import Path

import pytest

from keepsake import (
    archive,
    autostart,
    cli,
    default_apps,
    file_types,
    home_files,
    host,
    operations,
    session,
    views,
)
from keepsake.kconfig import KConfigFile
from keepsake.manifest import load_builtin

ENTRY = "[Desktop Entry]\nType=Application\nName={name}\nExec={exec}\n"
MIME = '<?xml version="1.0"?>\n<mime-info xmlns="x">{}</mime-info>\n'
TYPE = '<mime-type type="{}"><glob-deleteall/><glob pattern="*.mine"/></mime-type>'
DEFAULTS, ADDED = ("Default Applications",), ("Added Associations",)
START, ENV, LOGOUT = (f"{folder[2:]}/" for folder in autostart.FOLDERS)


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return activate(tmp_path / "home")


@pytest.fixture
def elsewhere(monkeypatch):
    """Call it to be on another system from then on."""
    return lambda: monkeypatch.setattr(host, "identity", lambda: "another-system")


def write(home: Path, name: str, text: str, mode: int = 0o644) -> Path:
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    return path


def install(home: Path, *apps: str) -> None:
    for app in apps:
        write(home, f"system/applications/{app}.desktop", ENTRY.format(name=app.title(), exec="sh"))


def save(home: Path, *options: str) -> Path:
    path = home.parent / "one.keepsake.tar.gz"
    assert cli.main(["save", "--force", *options, str(path)]) == cli.EXIT_OK
    return path


def restore(path: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(path)]) == cli.EXIT_OK


def associations(home: Path) -> KConfigFile:
    return KConfigFile.read(home / ".config/mimeapps.list")


def plan_of(backup: Path, capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["restore", "--dry-run", "--json", str(backup)]) == cli.EXIT_OK
    return json.loads(capsys.readouterr().out)


# -- default applications -------------------------------------------------------------------


def test_default_applications_come_back(home, elsewhere):
    install(home, "mine", "other")
    text = "[Default Applications]\ntext/plain=mine.desktop;\n\n[Removed Associations]\na/b=x;\n"
    file = write(home, ".config/mimeapps.list", text)
    backup = save(home)
    elsewhere()
    file.write_text("[Default Applications]\ntext/plain=other.desktop\nimage/png=other.desktop\n")
    restore(backup)
    now = associations(home)
    assert now.get(DEFAULTS, "text/plain") == "mine.desktop;"
    assert now.get(("Removed Associations",), "a/b") == "x;"
    # Not in the backup, but an application of this system may have set it.
    assert now.get(DEFAULTS, "image/png") == "other.desktop"


def test_on_the_same_system_others_go_back_to_none(home):
    install(home, "mine")
    file = write(home, ".config/mimeapps.list", "[Default Applications]\na/b=mine.desktop;\n")
    backup = save(home)
    file.write_text("[Default Applications]\na/b=mine.desktop;\nc/d=mine.desktop;\n")
    restore(backup)
    assert associations(home).get(DEFAULTS, "c/d") is None


def test_a_missing_application_leaves_the_one_here_in_use(home, elsewhere, capsys):
    install(home, "here")
    file = write(home, ".config/mimeapps.list", "[Default Applications]\na/b=gone.desktop;\n")
    backup = save(home)
    elsewhere()
    file.write_text("[Default Applications]\na/b=here.desktop;\n")
    [missing] = plan_of(backup, capsys)["missing_apps"]
    assert (missing["app"], missing["places"]) == ("gone.desktop", ["default applications"])
    restore(backup)
    assert associations(home).get(DEFAULTS, "a/b") == "gone.desktop;here.desktop;"
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out


def test_only_written_in_another_way_is_no_change():
    saved = KConfigFile.parse(b"[Added Associations]\na/b=one.desktop;two.desktop\n")
    here = KConfigFile.parse(b"[Added Associations]\na/b=one.desktop;two.desktop;\n")
    default_apps.keep_working(saved, here, {"one.desktop"})
    assert saved.get(ADDED, "a/b") == "one.desktop;two.desktop;"


def test_terminal_and_browser_are_with_the_programs(home, elsewhere, capsys):
    text = "[General]\nColorScheme=Mine\nTerminalApplication=term\nTerminalService=term.desktop\n"
    file = write(home, ".config/kdeglobals", text)
    backup = save(home)
    with archive.Archive(backup) as opened:
        found = {m.category: m.document.entries(("General",)) for m in opened.config}
    assert {k for k, _ in found["appearance"]} == {"ColorScheme"}
    assert {k for k, _ in found["programs"]} == {"TerminalApplication", "TerminalService"}
    file.unlink()
    elsewhere()
    assert [m["app"] for m in plan_of(backup, capsys)["missing_apps"]] == ["term.desktop"]


def test_names(home):
    install(home, "mine")
    comments = '<comment>Mine</comment><comment xml:lang="de">Meins</comment>'
    write(home, "system/mime/a/b.xml", f'<mime-type xmlns="x" type="a/b">{comments}</mime-type>')
    text = "a/b=mine.desktop;gone.desktop;\nx-scheme-handler/https=mine.desktop;\n../c=x.desktop\n"
    write(home, ".config/mimeapps.list", f"[Default Applications]\n{text}")
    job = operations.prepare_save(["programs"])
    rows = views.system_entries(job, None, None, "programs")["rows"]
    assert [(r["key"], r["value"]) for r in rows] == [
        ("Mine", "Mine, gone.desktop"),
        ("Links with “https:”", "Mine"),
        ("../c", "x.desktop"),
    ]
    assert rows[0]["section"].startswith("Default applications")


# -- file types -----------------------------------------------------------------------------


def test_only_the_file_types_of_the_user():
    one = MIME.format(TYPE.format("text/x-mine")).encode()
    two = MIME.format(TYPE.format("text/x-mine") + TYPE.format("text/x-two")).encode()
    ending = MIME.format(TYPE.format("application/x-extension-a")).encode()
    assert file_types.is_own("text-x-mine.xml", one)
    assert file_types.is_own("user-extension-a.xml", ending)
    assert not file_types.is_own("program.xml", one)
    assert not file_types.is_own("text-x-mine.xml", two)
    assert not file_types.is_own("text-x-mine.xml", b"")


def test_file_types_come_back_and_are_made_known(home, monkeypatch, capsys):
    packages = ".local/share/mime/packages"
    own = write(home, f"{packages}/text-x-mine.xml", MIME.format(TYPE.format("text/x-mine")))
    other = write(home, f"{packages}/program.xml", MIME.format(TYPE.format("text/x-program")))
    backup = save(home)
    own.unlink()
    other.unlink()
    told = []
    monkeypatch.setattr(session, "update_file_types", lambda folder: told.append(folder))
    restore(backup)
    assert own.is_file() and not other.exists()
    assert told == [home / ".local/share"]
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not own.exists()
    assert len(told) == 2
    restore(backup, "--no-reload")
    assert own.is_file() and len(told) == 2


def test_the_update_needs_a_folder(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(session, "_run", lambda *command: calls.append(command) or True)
    assert not REAL_UPDATE(tmp_path)
    (tmp_path / "mime").mkdir()
    assert REAL_UPDATE(tmp_path)
    assert calls == [("update-mime-database", str(tmp_path / "mime"))]
    assert (tmp_path / "mime/packages").is_dir()


REAL_UPDATE = session.update_file_types
"""Before the tests replace it."""


# -- autostart ------------------------------------------------------------------------------


@pytest.fixture
def started(home) -> dict[str, str]:
    """Something of each kind, and what is none."""
    write(home, "bin/login.sh", "#!/bin/sh\necho login\n", 0o755)
    write(home, "scripts/bye.sh", "#!/bin/sh\necho bye\n", 0o755)
    files = {
        f"{START}app.desktop": ENTRY.format(name="App", exec="sh -c true"),
        f"{START}script.desktop": ENTRY.format(name="login.sh", exec=home / "bin/login.sh"),
        f"{START}off.desktop": ENTRY.format(name="Off", exec="no-such-one") + "Hidden=true\n",
        f"{ENV}path.sh": "export A=b\n",
    }
    for name, text in files.items():
        write(home, name, text)
    write(home, f"{START}notes.txt", "none")
    write(home, f"{ENV}path.sh.bak", "none")
    (home / LOGOUT).mkdir(parents=True)
    (home / LOGOUT / "bye.sh").symlink_to(home / "scripts/bye.sh")
    return files


def clear(home: Path) -> None:
    for folder in (START, ENV, LOGOUT):
        for path in (home / folder).iterdir():
            path.unlink()
    (home / "bin/login.sh").unlink()


def test_autostart_comes_back_on_the_same_system(home, started, capsys):
    backup = save(home)
    with archive.Archive(backup) as opened:
        assert {m.path for m in opened.data} == {f"~/{p}" for p in (*started, f"{LOGOUT}bye.sh")}
        assert [m.path for m in opened.files] == ["bin/login.sh"]
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out  # the link leads to the same content
    clear(home)
    restore(backup)
    for name, text in started.items():
        assert (home / name).read_text() == text, name
    bye = home / LOGOUT / "bye.sh"
    assert bye.read_text().endswith("echo bye\n") and bye.stat().st_mode & 0o100
    assert (home / "bin/login.sh").stat().st_mode & 0o100


def test_on_another_system_nothing_starts_unasked(home, started, elsewhere, capsys):
    backup = save(home)
    clear(home)
    elsewhere()
    capsys.readouterr()
    restore(backup)
    said = capsys.readouterr().out
    assert f"~/{START}app.desktop" in said and "--system-specific" in said
    assert not list((home / START).iterdir()) and not (home / "bin/login.sh").exists()
    restore(backup, "--system-specific")
    assert (home / START / "app.desktop").is_file() and (home / "bin/login.sh").is_file()
    assert (home / LOGOUT / "bye.sh").is_file()


def test_a_script_of_the_autostart_is_only_replaced_with_it(home, started, elsewhere, capsys):
    backup = save(home)
    clear(home)
    script = write(home, "bin/login.sh", "here\n", 0o755)
    elsewhere()
    capsys.readouterr()
    restore(backup, "--replace-files")
    assert "--replace-files" not in capsys.readouterr().out
    assert script.read_text() == "here\n"
    assert cli.main(["restore", "--dry-run", "--system-specific", str(backup)]) == cli.EXIT_OK
    assert "--replace-files" in capsys.readouterr().out
    restore(backup, "--replace-files", "--system-specific")
    assert "echo login" in script.read_text()


def test_a_script_that_something_else_names_comes_along(home, started, elsewhere):
    write(
        home, ".config/powerdevilrc", f"[AC][RunScript]\nIdleTimeoutCommand={home}/bin/login.sh\n"
    )
    backup = save(home)
    clear(home)
    elsewhere()
    restore(backup)
    assert (home / "bin/login.sh").is_file()


def test_the_home_folder_is_adjusted_and_missing_programs_are_named(tmp_path, activate, capsys):
    old = activate(tmp_path / "old")
    write(old, "bin/mine.sh", "#!/bin/sh\n", 0o755)
    write(old, f"{START}mine.desktop", ENTRY.format(name="Mine", exec=old / "bin/mine.sh"))
    write(old, f"{START}gone.desktop", ENTRY.format(name="Gone", exec="no-such-program %U"))
    write(old, f"{START}off.desktop", ENTRY.format(name="Off", exec="nothing") + "Hidden=true\n")
    backup = save(old)
    new = activate(tmp_path / "new")
    [missing] = plan_of(backup, capsys)["missing_apps"]
    assert (missing["app"], missing["places"]) == ("Gone", ["autostart"])
    restore(backup)
    assert f"Exec={new}/bin/mine.sh" in (new / START / "mine.desktop").read_text()
    restore(backup)


def test_missing_programs_of_the_autostart_are_only_named_if_it_is_restored(
    home, elsewhere, capsys
):
    write(home, f"{START}gone.desktop", ENTRY.format(name="Gone", exec="no-such-program"))
    backup = save(home)
    (home / START / "gone.desktop").unlink()
    elsewhere()
    capsys.readouterr()
    assert cli.main(["restore", "--dry-run", str(backup)]) == cli.EXIT_OK
    assert "no-such-program" not in capsys.readouterr().out
    assert cli.main(["restore", "--dry-run", "--system-specific", str(backup)]) == cli.EXIT_OK
    assert "no-such-program" in capsys.readouterr().out


def test_another_version_is_replaced_but_not_a_link(home, capsys):
    path = write(home, f"{START}one.desktop", ENTRY.format(name="One", exec="sh"))
    backup = save(home)
    path.write_text(ENTRY.format(name="Two", exec="sh"))
    restore(backup)
    assert "Name=One" in path.read_text()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert "Name=Two" in path.read_text()
    kept = write(home, "dotfiles/one.desktop", ENTRY.format(name="Two", exec="sh"))
    path.unlink()
    path.symlink_to(kept)
    restore(backup)
    assert path.is_symlink() and "Name=Two" in kept.read_text()


def test_only_files_that_are_run_count():
    assert autostart.is_one("~/.config/autostart/a.desktop")
    assert autostart.is_one("~/.config/plasma-workspace/shutdown/a")
    for path in (
        "~/.config/autostart/a.sh",
        "~/.config/autostart/b/a.desktop",
        "~/.config/autostart/.a.desktop",
        "~/.config/plasma-workspace/env/a",
        ".config/autostart/a.desktop",
    ):
        assert not autostart.is_one(path), path


def test_no_setting_brings_a_script_into_the_autostart():
    assert home_files.refusal(".config/autostart/a.desktop", "command")
    assert home_files.refusal(".config/plasma-workspace/env/a.sh", "command")


def test_the_page_names_what_starts_and_when(home, started):
    job = operations.prepare_save(["programs"])
    rows = views.system_entries(job, None, None, "programs")["data"]
    shown = {r["about"]: r["where"].split("\n")[0] for r in rows}
    assert shown["App"] == "Starts at login"
    assert shown["Off"] == "Switched off, does not start"
    assert shown["path.sh"] == "Runs before the session starts"
    assert shown["bye.sh"] == "Runs at logout"


def test_the_plan_counts_what_is_left_out(home, started, elsewhere, capsys):
    backup = save(home)
    clear(home)
    elsewhere()
    report = plan_of(backup, capsys)
    # Four that start, one at logout, and the script of one of them.
    assert sum(d["system_specific"] for d in report["data"]) == 6
    assert not any(d["new"] or d["changed"] for d in report["data"])


def test_both_versions_of_plasma_have_them():
    for plasma in (5, 6):
        category = load_builtin(plasma).category("programs")
        assert category.autostart and category.file_types
