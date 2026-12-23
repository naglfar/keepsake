"""A restore that fails part-way says what it changed and where the earlier versions are."""

import json
from pathlib import Path

import pytest

from keepsake import apply, backup_folder, cli, operations, running, undo


@pytest.fixture
def backup(tmp_path, monkeypatch, activate) -> Path:
    """Settings and two colour schemes, restored onto a home that has its own kwinrc."""
    activate(tmp_path / "old")
    (tmp_path / "old/.config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    schemes = tmp_path / "old/.local/share/color-schemes"
    schemes.mkdir()
    for name in ("A", "B"):
        (schemes / f"{name}.colors").write_text(f"[General]\nName={name}\n")
    args = ["save", "-c", "window-management", "-c", "appearance", str(tmp_path / "b")]
    assert cli.main(args) == cli.EXIT_OK
    activate(tmp_path / "new")
    (tmp_path / "new/.config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    return tmp_path / "b.keepsake.tar.gz"


def full_disk_after(monkeypatch, files: int) -> None:
    """Writing other files fails once ``files`` of them are written."""
    write = apply._write_data
    written = [0]

    def failing(*args, **kwargs):
        if written[0] == files:
            raise OSError(28, "No space left on device")
        write(*args, **kwargs)
        written[0] += 1

    monkeypatch.setattr(apply, "_write_data", failing)


def backups() -> list[Path]:
    return list((Path.home() / ".local/state/keepsake/backups").iterdir())


def test_a_failure_part_way_tells_what_was_written(backup, shell, monkeypatch, capsys):
    full_disk_after(monkeypatch, 1)
    capsys.readouterr()
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_ERROR
    err = capsys.readouterr().err
    assert "the restore stopped: No space left on device" in err
    assert "1 of 3 other files" in err  # the folder and its two schemes
    [folder] = backups()
    assert f"Their previous versions: {folder}" in err
    assert shell == ["stop", "start"]

    # The log holds what was written, for undoing it by hand.
    stopped = json.loads((folder / "stopped.json").read_text())
    assert stopped["error"] == "No space left on device"
    assert (stopped["data_files_written"], stopped["data_files_planned"]) == (1, 3)
    assert "kwinrc" in stopped["config_files_written"]
    logged = {f["file"] for f in json.loads((folder / "restore.json").read_text())}
    assert logged == set(stopped["config_files_written"])
    previous = folder / "files" / (Path.home() / ".config/kwinrc").relative_to("/")
    assert "ClickToFocus" in previous.read_text()


def test_a_failure_before_writing_says_nothing_changed(backup, monkeypatch, capsys):
    def no_backup(backup, *_args):
        raise PermissionError(13, "Permission denied", str(backup.folder))

    monkeypatch.setattr(backup_folder.Backup, "copy", no_backup)
    capsys.readouterr()
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_ERROR
    err = capsys.readouterr().err
    assert "the restore stopped: Permission denied" in err
    assert "Nothing was changed." in err
    assert "ClickToFocus" in (Path.home() / ".config/kwinrc").read_text()


def test_json_reports_the_stopped_restore(backup, monkeypatch, capsys):
    full_disk_after(monkeypatch, 0)
    capsys.readouterr()
    assert cli.main(["restore", str(backup), "--yes", "--json"]) == cli.EXIT_ERROR
    report = json.loads(capsys.readouterr().out)
    assert report["error"] == "No space left on device"
    assert (report["data_files"], report["planned_data_files"]) == (0, 3)


def test_a_complete_restore_has_no_error(backup, capsys):
    capsys.readouterr()
    assert cli.main(["restore", str(backup), "--yes", "--json"]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["error"] is None
    [folder] = backups()
    assert not (folder / "stopped.json").exists()


def test_two_restores_in_one_second_keep_their_own_backups(backup, monkeypatch):
    """Each backup keeps the versions from before its own restore, also when two restores
    get the same time stamp (from a script, say)."""
    monkeypatch.setattr(
        backup_folder, "named_now", lambda state: state / "keepsake/backups/20261218-120000"
    )
    kwinrc = Path.home() / ".config/kwinrc"
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
    kwinrc.write_text("[Windows]\nFocusPolicy=FocusStrictlyUnderMouse\n")
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK

    first, second = sorted(backups(), key=lambda p: p.name)
    assert (first.name, second.name) == ("20261218-120000", "20261218-120000-2")
    saved = Path("files") / kwinrc.relative_to("/")
    assert "ClickToFocus" in (first / saved).read_text()
    assert "FocusStrictlyUnderMouse" in (second / saved).read_text()
    log = json.loads((first / "restore.json").read_text())
    [change] = [c for f in log if f["file"] == "kwinrc" for c in f["changes"]]
    assert change["from"] == "ClickToFocus"


def test_an_undo_that_stops_says_so(backup, monkeypatch, capsys):
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK

    def full_disk(*_args, **_options):
        raise OSError(28, "No space left on device")

    # The settings are put back; taking away the colour schemes fails.
    monkeypatch.setattr(undo, "_move_into", full_disk)
    capsys.readouterr()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_ERROR
    err = capsys.readouterr().err
    assert "the undo stopped: No space left on device" in err
    assert "Written until then: 1 of 1 files" in err


def test_a_layout_change_that_stops_is_known_as_one(tmp_path, activate):
    target = activate(tmp_path / "home") / ".config/plasmashellrc"

    def fails():
        raise OSError(28, "No space left on device")

    with pytest.raises(running.RestoreError) as stopped:
        apply.edit_files([target], fails, tmp_path / "home/.local/state")
    assert operations.undo_kind(stopped.value.result.backup) == "the layout change of"


def test_errors_in_words():
    copying = OSError(28, "No space left on device", "/home/me/a", None, "/backup/a")
    assert running.describe(copying) == "No space left on device: /backup/a"
    assert (
        running.describe(PermissionError(13, "Permission denied", "/a")) == "Permission denied: /a"
    )
    assert running.describe(OSError("made up")) == "made up"
    assert running.describe(ValueError()) == "ValueError"
