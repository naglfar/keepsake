"""Settings that only fit the system a backup is from are not restored on another one unless
the user wants it."""

import json
from pathlib import Path

import pytest

from keepsake import archive, cli, host, manifest, operations, views
from keepsake.kconfig import KConfigFile

BACKEND, POLICY = (("Compositing",), "Backend"), (("Windows",), "FocusPolicy")


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return activate(tmp_path / "home")


def write(home: Path, text: str, file: str = "kwinrc") -> None:
    (home / ".config").mkdir(parents=True, exist_ok=True)
    (home / ".config" / file).write_text(text)


def value(home: Path, group: tuple[str, ...], key: str) -> str | None:
    return KConfigFile.read(home / ".config/kwinrc").get(group, key)


@pytest.fixture
def backup(home, tmp_path) -> Path:
    """One of this system, whose settings have changed since."""
    write(home, "[Compositing]\nBackend=QPainter\n\n[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    path = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    write(home, "[Compositing]\nBackend=OpenGL\n\n[Wayland]\nInputMethod=/mine.desktop\n")
    return path


@pytest.fixture
def elsewhere(monkeypatch):
    monkeypatch.setattr(host, "identity", lambda: "another-system")


def restore(path: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(path)]) == cli.EXIT_OK


def test_the_same_system_gets_all_of_it(home, backup, capsys):
    restore(backup)
    assert "system it was made" not in (said := capsys.readouterr().out) and "another" not in said
    assert value(home, *BACKEND) == "QPainter"
    assert value(home, *POLICY) == "FocusFollowsMouse"
    assert value(home, ("Wayland",), "InputMethod") is None


def test_another_system_keeps_its_own(home, backup, elsewhere, capsys):
    restore(backup)
    assert value(home, *BACKEND) == "OpenGL"
    assert value(home, *POLICY) == "FocusFollowsMouse"
    assert value(home, ("Wayland",), "InputMethod") == "/mine.desktop"
    said = capsys.readouterr().out
    assert "made on another system" in said
    assert "--system-specific" in said
    assert "kwinrc [Compositing] Backend" in said
    restore(backup)
    said = capsys.readouterr().out
    assert "Nothing else to restore" in said
    assert "kwinrc [Compositing] Backend" in said


def test_another_system_can_get_them_too(home, backup, elsewhere, capsys):
    restore(backup, "--system-specific")
    assert value(home, *BACKEND) == "QPainter"
    assert value(home, ("Wayland",), "InputMethod") is None
    assert "--system-specific" not in capsys.readouterr().out


@pytest.mark.parametrize("here", [None, "this-system"])
def test_an_unknown_system_counts_as_another(home, tmp_path, monkeypatch, capsys, here):
    write(home, "[Compositing]\nBackend=QPainter\n")
    monkeypatch.setattr(host, "identity", lambda: None)
    path = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    monkeypatch.setattr(host, "identity", lambda: here)
    write(home, "[Compositing]\nBackend=OpenGL\n")
    restore(path, "--dry-run")
    assert "does not say which system" in capsys.readouterr().out
    restore(path)
    assert value(home, *BACKEND) == "OpenGL"


def test_json_names_them(home, backup, elsewhere, capsys):
    capsys.readouterr()
    restore(backup, "--json")
    said = json.loads(capsys.readouterr().out)
    assert "kwinrc [Compositing] Backend" in json.dumps(said)


def test_the_page_can_switch_them_on(home, backup, elsewhere):
    with archive.Archive(backup) as opened:
        plan, here = operations.compute_plan(opened)
        report = operations.plan_report(plan, opened, here)
        assert report["archive"]["system"] == "another"
        found = views.plan_view(report, plan, backup, None)["by_category"]["window-management"]
        specific = [row["raw"] for row in found["rows"] if row.get("system_specific")]
        assert sorted(specific) == ["Backend", "InputMethod"]
        assert (found["changes"], found["system_specific"]) == (1, 2)

        kwin = next(c for c in plan.config if c.category == "window-management")
        assert [c.key for c in plan.resolved_changes(kwin)] == ["FocusPolicy"]
        plan.take_system_specific(True, "appearance")
        assert len(plan.resolved_changes(kwin)) == 1
        plan.take_system_specific(True, "window-management")
        assert len(plan.resolved_changes(kwin)) == 3


def test_only_such_settings_still_leave_something_to_offer(home, backup, elsewhere):
    write(home, "[Compositing]\nBackend=OpenGL\n\n[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
    assert not plan.writes_files()
    assert not plan.is_empty()
    plan.take_system_specific(True)
    assert plan.writes_files()


def test_comparing_backups_shows_them_like_all_others(home, backup, elsewhere, tmp_path, capsys):
    other = tmp_path / "other.keepsake.tar.gz"
    assert cli.main(["save", str(other)]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["diff", str(backup), "--base", str(other)]) == cli.EXIT_OK
    said = capsys.readouterr().out
    assert "Backend" in said
    assert "--system-specific" not in said


@pytest.mark.parametrize(
    "entry",
    ['system_specific = ["General"]', 'system_specific = ["General/A"], replace = true'],
)
def test_a_manifest_that_makes_no_sense(tmp_path, entry):
    path = tmp_path / "plasma6.toml"
    path.write_text(
        'format = 1\nplasma = 6\n[[category]]\nid = "a"\ntitle = "A"\n'
        f'config = [{{ file = "arc", {entry} }}]\n'
    )
    with pytest.raises(manifest.ManifestError):
        manifest.load(path)
