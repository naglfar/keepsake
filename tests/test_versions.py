import json
from pathlib import Path

import pytest

from keepsake import cli, plasma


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


def use(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    for folder in (".config", ".local/share", ".local/state"):
        (home / folder).mkdir(parents=True, exist_ok=True)
    for key, value in (
        ("HOME", home),
        ("XDG_CONFIG_HOME", home / ".config"),
        ("XDG_DATA_HOME", home / ".local/share"),
        ("XDG_STATE_HOME", home / ".local/state"),
        ("XDG_DATA_DIRS", home / "system"),
    ):
        monkeypatch.setenv(key, str(value))


@pytest.fixture
def backup_from(tmp_path, monkeypatch):
    """A backup saved with the given Plasma, and a fresh home made the active one."""

    def make(version: str) -> Path:
        monkeypatch.setattr(plasma, "version", lambda: version)
        old = tmp_path / "old"
        use(monkeypatch, old)
        (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
        assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
        use(monkeypatch, tmp_path / "new")
        return tmp_path / "b.keepsake.tar.gz"

    return make


def test_an_older_backup_is_brought_up_to_date(backup_from, monkeypatch, capsys):
    archive = backup_from("6.4.5")
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "-n"]) == cli.EXIT_OK
    assert "Saved with an older Plasma (6.4.5)" in capsys.readouterr().out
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
    assert "Warning: this backup comes from a newer Plasma (6.8.4)" in out
    assert "another major version" in out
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
