"""Commands the user gave a global shortcut: the key is in ``kglobalshortcutsrc``, the command in
a desktop file among those of all applications."""

import json
from pathlib import Path

import pytest
from shortcut_service import ShortcutService

from keepsake import archive, cli, commands, views
from keepsake.kconfig import KConfigFile

ID = "net.local.python3.desktop"
KEY = f"[services][{ID}]\n_launch=Meta+L\n"
ACTION = (ID, "_launch")


def desktop_file(command: str, name: str = "Light", mark: bool = True) -> str:
    marked = f"{commands.MARK}=true\n" if mark else ""
    return f"[Desktop Entry]\nExec={command}\nName={name}\nType=Application\n{marked}"


def add(home: Path, text: str, name: str = ID, folder: str = "applications") -> Path:
    path = home / ".local/share" / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.fixture
def backup(tmp_path, activate) -> Path:
    old = activate(tmp_path / "old")
    (old / ".config/kglobalshortcutsrc").write_text(KEY)
    script = old / "light.sh"
    script.write_text("true\n")
    add(old, desktop_file(f"sh {script} 50%%"))
    add(old, desktop_file("true", "Taken over"), "{1-2}.desktop", "kglobalaccel")
    add(old, desktop_file("true", "An application", mark=False), "game.desktop")
    path = tmp_path / f"b{archive.SUFFIX}"
    # The script itself is for test_home_files.py.
    assert cli.main(["save", "--no-files", str(path)]) == cli.EXIT_OK
    return path


def plan(backup: Path, capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["diff", "--json", str(backup)]) == cli.EXIT_OK
    return json.loads(capsys.readouterr().out)


def test_a_new_system_gets_the_command_and_its_key_works_at_once(
    backup, tmp_path, activate, monkeypatch, capsys
):
    new = activate(tmp_path / "new")
    service = ShortcutService(monkeypatch, new / ".config", {})
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    applications = new / ".local/share/applications"
    # The home folder is adjusted, and an application of the user's own is not taken along.
    assert f"Exec=sh {new}/light.sh 50%%\n" in (applications / ID).read_text()
    assert not (applications / "game.desktop").exists()
    assert (new / ".local/share/kglobalaccel/{1-2}.desktop").exists()
    assert service.now(*ACTION) == "Meta+L"

    assert "already matches" not in capsys.readouterr().out
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out

    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not (applications / ID).exists()
    assert service.now(*ACTION) == "none"
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (applications / ID).exists() and service.now(*ACTION) == "Meta+L"


def test_a_command_kde_does_not_find_yet_waits_for_the_next_login(
    backup, tmp_path, activate, monkeypatch, capsys
):
    new = activate(tmp_path / "new")
    service = ShortcutService(monkeypatch, new / ".config", {})
    monkeypatch.setattr(service, "new_commands", set)
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert "not in use here yet" in capsys.readouterr().out
    assert "Meta+L" in (new / ".config/kglobalshortcutsrc").read_text()


def test_the_plan_names_the_command_and_a_missing_script(backup, tmp_path, activate, capsys):
    new = activate(tmp_path / "new")
    report = plan(backup, capsys)
    light = next(c for c in report["commands"] if c["file"] == ID)
    assert (light["name"], light["command"]) == ("Light", f"sh {new}/light.sh 50%")
    missing = next(m for m in report["missing_apps"] if m["app"] == "Light")
    assert missing["reason"] == f"its script {new}/light.sh is missing"
    views.name_shortcuts(report, [])
    change = next(c for f in report["config"] for c in f["changes"] if c["key"] == "_launch")
    assert (change["group_name"], change["label"]) == ("Light", light["command"])

    (new / "light.sh").write_text("true\n")
    assert not plan(backup, capsys)["missing_apps"]


def test_nothing_but_a_command_is_written_or_replaced(
    backup, tmp_path, activate, monkeypatch, capsys
):
    new = activate(tmp_path / "new")
    mine = add(new, desktop_file("true", mark=False))
    system = tmp_path / "system"
    (system / "kglobalaccel").mkdir(parents=True)
    (system / "kglobalaccel/{1-2}.desktop").write_text(desktop_file("true"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(system))
    before = mine.read_text()
    reasons = {s["path"]: s["reason"] for s in plan(backup, capsys)["skipped"]}
    assert "not the command" in reasons[f"applications/{ID}"]
    assert "same name" in reasons["kglobalaccel/{1-2}.desktop"]
    assert cli.main(["restore", "--yes", "--no-reload", str(backup)]) == cli.EXIT_OK
    assert mine.read_text() == before


def test_an_archive_cannot_bring_an_application(tmp_path, activate, monkeypatch, capsys):
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nA=1\n")
    add(old, desktop_file("true", mark=False), "firefox.desktop")
    path = tmp_path / f"b{archive.SUFFIX}"
    with monkeypatch.context() as patched:
        marked = commands.Command("firefox.desktop", "x", "true")
        patched.setattr(commands, "read", lambda _: marked)
        assert cli.main(["save", str(path)]) == cli.EXIT_OK
    activate(tmp_path / "new")
    found = plan(path, capsys)
    assert not found["commands"]
    assert {"applications/firefox.desktop"} <= {s["path"] for s in found["skipped"]}


@pytest.mark.parametrize(
    ("command", "problem"),
    [
        ("true --option /nowhere", None),
        ("/nowhere/tool", "its program /nowhere/tool is missing"),
        ("sh /nowhere/x.sh", "its script /nowhere/x.sh is missing"),
        ("sh -c 'echo /nowhere'", None),
        ("sh 'unbalanced", None),
        ("", None),
    ],
)
def test_what_is_missing(command, problem):
    assert commands.Command("a.desktop", "A", command).problem() == problem


def test_the_mark_decides():
    def parsed(text: str):
        return commands.parse("a.desktop", KConfigFile.parse(text.encode()))

    assert parsed(desktop_file("true 100%%")).command == "true 100%"
    assert parsed(desktop_file("true", mark=False)) is None
    assert parsed(desktop_file("true").replace("=true\n", "=false\n")) is None
