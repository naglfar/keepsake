"""With ``--json``, a command prints exactly one JSON object that says what it is, whatever comes of
it; what it says besides goes to stderr."""

import json
import shutil
from pathlib import Path

import pytest

from keepsake import apply, cli, paths, plasma, session

REGISTRY = """\
<hotnewstuffregistry><stuff><name>Tela</name><providerid>api.kde-look.org</providerid><id>1</id>
<installedfile>{folder}/*</installedfile></stuff></hotnewstuffregistry>
"""
LAYOUT = "plasma-org.kde.plasma.desktop-appletsrc"
PANEL = "[Containments][2]\nplugin=org.kde.panel\nlocation=4\nlastScreen=0\nformfactor=2\n"


@pytest.fixture
def home(tmp_path, activate) -> Path:
    home = activate(tmp_path / "home")
    (home / ".config/kwinrc").write_text("[Desktops]\nNumber=2\n")
    return home


@pytest.fixture
def backup(home, tmp_path) -> str:
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    return str(tmp_path / "b.keepsake.tar.gz")


def change(home: Path) -> None:
    (home / ".config/kwinrc").write_text("[Desktops]\nNumber=3\n")


@pytest.fixture
def run(capsys):
    def run(*arguments: str, code: int = cli.EXIT_OK) -> dict:
        capsys.readouterr()
        assert cli.main([*arguments, "--json"]) == code
        printed = capsys.readouterr()
        found = json.loads(printed.out)  # nothing but one JSON text
        assert isinstance(found, dict) and next(iter(found)) == "report"
        if found["report"] == "error":
            assert found["error"] in printed.err
        return found

    return run


def test_what_does_not_change_anything(home, backup, run, tmp_path):
    assert run("categories")["report"] == "categories"
    found = run("save", str(tmp_path / "other"), "--dry-run")
    assert (found["report"], found["dry_run"], found["archive"]) == ("save", True, None)
    assert run("diff", backup)["report"] == "plan"
    assert run("diff", backup, "--base", backup)["report"] == "comparison"
    assert run("restore", backup, "-n")["report"] == "plan"
    found = run("layout", "show")
    assert (found["report"], found["entries"]) == ("layout", [])


def test_save(home, run, tmp_path):
    found = run("save", str(tmp_path / "other"))
    assert found["report"] == "save" and Path(found["archive"]).is_file()


def test_restore_and_undo(home, backup, run):
    change(home)
    found = run("restore", backup, "--yes")
    assert found["report"] == "result" and found["changed"] is True
    assert found["config_files"] == ["kwinrc"] and Path(found["backup"]).is_dir()
    found = run("undo", "-n")
    assert (found["report"], found["kind"], found["empty"]) == ("undo-plan", "restore", False)
    found = run("undo", "--yes")
    assert found["report"] == "result" and found["changed"] is True


def test_nothing_to_restore(home, backup, run):
    found = run("restore", backup, "--yes")
    assert (found["report"], found["changed"], found["backup"]) == ("result", False, None)
    assert found["config_files"] == [] and found["login_note"] == ""
    assert found["left_out"] == {} and found["store_missing"] == []


def test_nothing_left_to_undo(home, backup, run):
    change(home)
    assert run("restore", backup, "--yes", "--no-reload")["changed"]
    (folder,) = (home / ".local/state/keepsake/backups").iterdir()
    shutil.rmtree(folder / "files")
    assert run("undo", "-n")["empty"] is True
    found = run("undo", "--yes")
    assert (found["report"], found["changed"]) == ("result", False)


def test_only_store_entries_are_missing(home, run, tmp_path):
    folder = home / ".local/share/icons/Tela"
    folder.mkdir(parents=True)
    (folder / "index.theme").write_text("[Icon Theme]\n")
    registry = home / ".local/share/knewstuff3/icons.knsregistry"
    registry.parent.mkdir()
    registry.write_text(REGISTRY.format(folder=folder))
    assert cli.main(["save", str(tmp_path / "s")]) == cli.EXIT_OK
    shutil.rmtree(folder)
    registry.unlink()
    found = run("restore", str(tmp_path / "s.keepsake.tar.gz"), "--yes")
    assert (found["report"], found["changed"]) == ("result", False)
    assert [item["name"] for item in found["store_missing"]] == ["Tela"]


def test_applications_left_out_are_named(home, backup, run):
    (home / ".config/katerc").write_text("[General]\nShow Tabs=false\n")
    assert run("restore", backup, "--yes")["left_out"] == {"kate": "no-settings-then"}


def test_refusals(home, backup, run, tmp_path, monkeypatch):
    assert "no restore was made" in run("undo", code=cli.EXIT_ERROR)["error"]
    change(home)
    assert "--yes" in run("restore", backup, code=cli.EXIT_ERROR)["error"]
    assert run("restore", backup, "--yes")["changed"]
    assert "--yes" in run("undo", code=cli.EXIT_ERROR)["error"]
    assert "not a backup folder" in run("undo", "missing", code=cli.EXIT_ERROR)["error"]
    assert run("diff", str(tmp_path / "missing"), code=cli.EXIT_ERROR)["report"] == "error"
    assert "exists" in run("save", backup, code=cli.EXIT_ERROR)["error"]
    assert run("save", "x", "-c", "unknown", code=cli.EXIT_ERROR)["report"] == "error"
    change(home)
    monkeypatch.setattr(plasma, "version", lambda: "6.4.5")
    assert "--allow-newer" in run("restore", backup, "--yes", code=cli.EXIT_ERROR)["error"]


def test_nothing_to_save(tmp_path, activate, run):
    activate(tmp_path / "empty")
    assert run("save", str(tmp_path / "x"), code=cli.EXIT_ERROR)["report"] == "error"


def test_a_restore_that_stops(home, backup, run, monkeypatch):
    change(home)

    def full(*_arguments):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(apply, "_write_config", full)
    found = run("restore", backup, "--yes", code=cli.EXIT_ERROR)
    assert found["report"] == "result" and "No space left" in found["error"]
    assert found["left_out"] == {}  # the same fields as when it runs to the end


def test_interrupted(home, backup, run, monkeypatch):
    def interrupted(*_arguments, **_options):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_compute_plan", interrupted)
    assert run("diff", backup, code=cli.EXIT_INTERRUPTED)["error"] == "interrupted"


def test_a_single_panel(home, run, tmp_path, monkeypatch):
    (home / ".config" / LAYOUT).write_text(PANEL)
    assert cli.main(["save", str(tmp_path / "p")]) == cli.EXIT_OK
    (home / ".config" / LAYOUT).unlink()
    monkeypatch.setattr(session, "plasmashell", lambda: None)
    arguments = ["layout", "restore", str(tmp_path / "p.keepsake.tar.gz"), "--panel", "2"]
    assert run(*arguments, code=cli.EXIT_ERROR)["report"] == "error"  # which screen?
    arguments += ["--screen", "0"]
    found = run(*arguments, "-n")
    assert found["report"] == "layout-plan" and found["summary"]
    assert "--yes" in run(*arguments, code=cli.EXIT_ERROR)["error"]
    found = run(*arguments, "--yes")
    assert (found["report"], found["changed"]) == ("result", True) and found["summary"]
    assert (paths.config_home() / LAYOUT).is_file()
    assert run("undo", "-n")["kind"] == "layout"
