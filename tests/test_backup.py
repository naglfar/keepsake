"""The backup of a restore holds what it takes to undo it."""

import json
import os
from pathlib import Path

import pytest

from keepsake import apply, backup_folder, cli, favourites, migrations, running, session
from keepsake.plan import FavouritesPlan, Plan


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
    # Each file too: undo has to tell them from what is added to the folder later.
    assert any(a.startswith(f"{schemes}/") for a in absent)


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
    backup = backup_folder.Backup(tmp_path / "backup")
    backup.copy([link])
    backup.save()
    copy = tmp_path / "backup/files" / link.relative_to("/")
    assert copy.is_symlink() and os.readlink(copy) == "missing-target"
    assert json.loads((tmp_path / "backup/absent.json").read_text()) == []


@pytest.mark.parametrize("how", ["systemd", "process"])
def test_a_shell_that_did_not_stop_in_time(backup, monkeypatch, capsys, how):
    events = []
    monkeypatch.setattr(session, "plasmashell", lambda: how)
    monkeypatch.setattr(session, "stop_plasmashell", lambda _how: events.append("stop") and False)
    monkeypatch.setattr(session, "start_plasmashell", lambda _how: events.append("start") or True)
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
    # Started again all the same: systemd may still be stopping it, and a shell of its own
    # is only started once it has ended (see test_session).
    assert events == ["stop", "start"]
    assert "could not stop the Plasma shell" in capsys.readouterr().out


def test_settings_reach_the_disk_but_data_files_go_without(backup, monkeypatch):
    synced = []
    real = os.fsync
    monkeypatch.setattr(
        os, "fsync", lambda fd: synced.append(os.readlink(f"/proc/self/fd/{fd}")) or real(fd)
    )
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
    names = [Path(p).name for p in synced]
    assert any(n.startswith(".kwinrc.") for n in names)
    assert not any(".colors" in n for n in names)


def test_favourites_stop_after_failures_in_a_row(monkeypatch, tmp_path):
    tried = []
    monkeypatch.setattr(favourites, "link", lambda link: tried.append(link.resource) and False)
    links = [favourites.Link("org.kde.plasma.favorites.applications", f"app{n}") for n in range(6)]
    plan = Plan(favourites=FavouritesPlan(add=links))
    result = running.Result(tmp_path)
    apply._apply_favourites(plan, result, tmp_path)
    assert tried == ["app0", "app1", "app2"]
    assert result.warnings == [
        "launcher favourites that could not be changed: 6 (is kactivitymanagerd running?)"
    ]
