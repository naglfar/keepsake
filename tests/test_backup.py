"""The backup of a restore holds what it takes to undo it."""

import json
import os
from pathlib import Path

import pytest

from keepsake import apply, cli, migrations, session


@pytest.fixture
def backup(tmp_path, activate) -> Path:
    """Settings and two colour schemes, for a home that has its own kwinrc but no schemes."""
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    schemes = old / ".local/share/color-schemes"
    schemes.mkdir()
    for name in ("A", "B"):
        (schemes / f"{name}.colors").write_text(f"[General]\nName={name}\n")
    args = ["save", "-c", "window-management", "-c", "appearance", str(tmp_path / "b")]
    assert cli.main(args) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    (new / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    return tmp_path / "b.keepsake.tar.gz"


def the_backup() -> Path:
    [folder] = (Path.home() / ".local/state/keepsake/backups").iterdir()
    return folder


def test_new_files_are_listed_to_be_removed_again(backup):
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
    absent = json.loads((the_backup() / "absent.json").read_text())
    schemes = Path.home() / ".local/share/color-schemes"
    assert (schemes / "A.colors").is_file()
    # The new folder stands for the files in it.
    assert str(schemes) in absent
    assert not any(a.startswith(f"{schemes}/") for a in absent)


def test_settings_are_backed_up_as_the_stopped_shell_left_them(backup, shell, monkeypatch):
    kwinrc = Path.home() / ".config/kwinrc"

    def stop_writing_state(_how: str) -> bool:
        shell.append("stop")
        kwinrc.write_text("[Windows]\nFocusPolicy=ClickToFocus\nWrittenOnExit=true\n")
        return True

    monkeypatch.setattr(session, "stop_plasmashell", stop_writing_state)
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
    saved = the_backup() / "files" / kwinrc.relative_to("/")
    assert "WrittenOnExit=true" in saved.read_text()


def test_files_a_migration_names_are_backed_up(tmp_path):
    config = tmp_path / "config"
    upd = tmp_path / "kwin.upd"
    upd.write_text(
        "Version=6\nId=one\nFile=kwinrc\nGroup=Windows\n"
        "Id=two\nFile=oldrc,kdeglobals\nScript=x.sh\nFile=../outside,/etc/passwd\n"
    )
    missed = migrations.Missed(
        kconf_update={"kwin.upd": ["one", "two"]},
        files={"kwin.upd": upd},
        kconf_updaterc=config / "kconf_updaterc",
    )
    names = [p.relative_to(config).as_posix() for p in migrations.targets(missed)]
    assert names == ["kwinrc", "oldrc", "kdeglobals"]


def test_a_link_that_leads_nowhere_is_kept_as_a_link(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    link = home / "kwinrc"
    link.symlink_to("missing-target")
    backup = apply._Backup(tmp_path / "backup")
    backup.copy([link])
    backup.save()
    copy = tmp_path / "backup/files" / link.relative_to("/")
    assert copy.is_symlink() and os.readlink(copy) == "missing-target"
    assert json.loads((tmp_path / "backup/absent.json").read_text()) == []
