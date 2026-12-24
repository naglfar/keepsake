import json
from pathlib import Path

import pytest

from keepsake import archive, cli, operations, plasma


@pytest.mark.parametrize(
    ("saved", "current", "expected"),
    [
        ("5.27.12", "6.8.4", "older"),
        ("6.4.5", "6.8.0", "older"),
        ("6.8.4", "6.8.1", "same"),  # bugfix releases change no format
        ("6.8.4", "6.4.5", "newer"),
        ("6.8.4", "5.27.12", "newer"),
        (None, "6.8.4", "unknown"),
        ("6.8.4", "something", "unknown"),
    ],
)
def test_relation(saved, current, expected):
    assert plasma.relation(saved, current) == expected


@pytest.fixture
def backup_from(tmp_path, monkeypatch, activate):
    """A backup saved with the given Plasma, and a fresh home made the active one."""

    def make(version: str) -> Path:
        monkeypatch.setattr(plasma, "version", lambda: version)
        old = tmp_path / "old"
        activate(old)
        (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
        assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
        activate(tmp_path / "new")
        return tmp_path / "b.keepsake.tar.gz"

    return make


def test_an_older_backup_is_brought_up_to_date(backup_from, monkeypatch, capsys):
    archive = backup_from("6.4.5")
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "-n"]) == cli.EXIT_OK
    assert "from Plasma 6.4.5, while this system has Plasma 6.8.4." in capsys.readouterr().out
    assert cli.main(["restore", str(archive), "-n", "--json"]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert (report["version"], report["major_step"]) == ("older", False)
    assert cli.main(["restore", str(archive), "--yes", "--no-reload"]) == cli.EXIT_OK


def test_a_newer_backup_warns_and_needs_allow_newer(backup_from, monkeypatch, capsys):
    archive = backup_from("6.8.4")
    monkeypatch.setattr(plasma, "version", lambda: "5.27.12")
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "-n"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Warning: This backup is from Plasma 6.8.4, but this system has 5.27.12." in out
    kwinrc = Path.home() / ".config/kwinrc"
    assert cli.main(["restore", str(archive), "--yes", "--no-reload"]) == cli.EXIT_ERROR
    assert "--allow-newer" in capsys.readouterr().err
    assert not kwinrc.exists()
    args = ["restore", str(archive), "--yes", "--allow-newer", "--no-reload"]
    assert cli.main(args) == cli.EXIT_OK
    assert "FocusFollowsMouse" in kwinrc.read_text()


def test_the_same_feature_release_says_nothing(backup_from, monkeypatch, capsys):
    archive = backup_from("6.8.1")
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "-n"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "older Plasma" not in out and "Warning" not in out


LAYOUT = "plasma-org.kde.plasma.desktop-appletsrc"


@pytest.fixture
def with_panel(tmp_path, activate, monkeypatch) -> str:
    """A backup of Plasma 6.8 with a panel, and a launcher in it that is missing here."""
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    (old / f".config/{LAYOUT}").write_text(
        "[Containments][2]\nlastScreen=0\nlocation=4\nplugin=org.kde.panel\n\n"
        "[Containments][2][Applets][5]\nplugin=org.kde.plasma.icontasks\n\n"
        "[Containments][2][Applets][5][Configuration][General]\n"
        "launchers=applications:gone.desktop\n"
    )
    file = str(tmp_path / "b.tar.gz")
    assert cli.main(["save", file]) == cli.EXIT_OK
    activate(tmp_path / "new")
    return file


@pytest.mark.parametrize(
    ("here", "left_out"), [("5.27.12", ["panels"]), ("6.4.5", []), ("6.8.4", []), (None, [])]
)
def test_panels_of_a_newer_major_version_are_left_out(
    with_panel, monkeypatch, capsys, here, left_out
):
    monkeypatch.setattr(plasma, "version", lambda: here)
    capsys.readouterr()
    assert cli.main(["restore", with_panel, "-n", "--json"]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["left_out"] == dict.fromkeys(left_out, "newer-plasma")
    assert (LAYOUT in {c["file"] for c in report["config"]}) is not bool(left_out)
    # What only concerns the panel goes with it.
    assert bool(report["missing_apps"]) is not bool(left_out)
    args = ["restore", with_panel, "--yes", "--allow-newer", "--no-reload"]
    assert cli.main([*args, "--changed-defaults=keep"]) == cli.EXIT_OK
    assert ("--category panels" in capsys.readouterr().out) is bool(left_out)
    assert (Path.home() / f".config/{LAYOUT}").exists() is not bool(left_out)
    assert (Path.home() / ".config/kwinrc").exists()


def test_they_are_restored_if_asked_for(with_panel, monkeypatch, capsys):
    monkeypatch.setattr(plasma, "version", lambda: "5.27.12")
    args = ["restore", with_panel, "--yes", "--allow-newer", "--no-reload", "-c", "panels"]
    assert cli.main(args) == cli.EXIT_OK
    assert "Left out:" not in capsys.readouterr().out
    assert (Path.home() / f".config/{LAYOUT}").exists()


def test_the_gui_gets_them_to_switch_on(with_panel, monkeypatch):
    monkeypatch.setattr(plasma, "version", lambda: "5.27.12")
    with archive.Archive(Path(with_panel)) as source:
        plan, _here = operations.compute_plan(source)
    assert plan.left_out == {"panels": "newer-plasma"}
    assert any(c.file == LAYOUT for c in plan.config)
