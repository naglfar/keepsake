"""keepsake undo: a restore taken back from its backup folder, and an undo taken back too."""

import errno
import json
import os
import shutil
import signal
from pathlib import Path

import pytest

from keepsake import (
    apply,
    archive,
    backup_folder,
    cli,
    favorites,
    operations,
    running,
    session,
    undo,
    views,
)


@pytest.fixture
def restored(tmp_path, activate) -> Path:
    """A home whose kwinrc and color schemes a restore has just changed; its home."""
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    schemes = old / ".local/share/color-schemes"
    schemes.mkdir()
    (schemes / "A.colors").write_text("[General]\nName=A\n")
    args = ["save", "-c", "window-management", "-c", "appearance", str(tmp_path / "b")]
    assert cli.main(args) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    (new / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    assert cli.main(["restore", str(tmp_path / "b.keepsake.tar.gz"), "--yes"]) == cli.EXIT_OK
    return new


def kwinrc(home: Path) -> str:
    return (home / ".config/kwinrc").read_text()


def test_undo_puts_back_what_the_restore_changed(restored, capsys):
    capsys.readouterr()
    assert "FocusFollowsMouse" in kwinrc(restored)
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert kwinrc(restored) == "[Windows]\nFocusPolicy=ClickToFocus\n"
    # The scheme folder the restore created is gone, kept in the undo's own backup.
    schemes = restored / ".local/share/color-schemes"
    assert not schemes.exists()
    undo_backup = backup_folder.backups(restored / ".local/state")[-1]
    assert (undo_backup / "files" / schemes.relative_to("/") / "A.colors").is_file()
    assert json.loads((undo_backup / "undo.json").read_text())["undid"].endswith(
        backup_folder.backups(restored / ".local/state")[0].name
    )
    assert "Restored 1 file.\nRemoved 1 file or folder." in out


def test_an_undo_can_be_undone(restored):
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK  # the latest backup is the undo's
    assert "FocusFollowsMouse" in kwinrc(restored)
    assert (restored / ".local/share/color-schemes/A.colors").is_file()


def test_a_dry_run_only_lists(restored, capsys):
    capsys.readouterr()
    assert cli.main(["undo", "--dry-run"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Undoing: Restore of" in out
    assert "~/.config/kwinrc" in out and "~/.local/share/color-schemes" in out
    assert "FocusFollowsMouse" in kwinrc(restored)


def test_the_shell_is_stopped_while_putting_back(restored, shell):
    shell.clear()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert shell == ["stop", "start"]


def test_nothing_to_undo_without_a_restore(tmp_path, activate, capsys):
    activate(tmp_path / "home")
    assert cli.main(["undo", "--yes"]) == cli.EXIT_ERROR
    assert "no restore was made here" in capsys.readouterr().err


@pytest.fixture
def linked_outside(tmp_path, activate) -> tuple[Path, Path]:
    """A kwinrc that is a link to a file outside the home folder, just restored; the file
    and the home."""
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    file = tmp_path / "dotfiles/kwin"
    file.parent.mkdir()
    file.write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    (new / ".config/kwinrc").symlink_to(file)
    assert cli.main(["restore", str(tmp_path / "b.keepsake.tar.gz"), "--yes"]) == cli.EXIT_OK
    assert "FocusFollowsMouse" in file.read_text()
    return file, new


def test_a_file_linked_outside_the_home_folder_is_put_back(linked_outside, monkeypatch):
    file, home = linked_outside
    kwin = []
    monkeypatch.setattr(session, "reconfigure_kwin", lambda: kwin.append(1) or True)
    for value in ("ClickToFocus", "FocusFollowsMouse"):  # the undo, and its own undo
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
        assert value in file.read_text() and (home / ".config/kwinrc").is_symlink()
    assert len(kwin) == 2


@pytest.mark.parametrize("name", ["kwinrulesrc", "breezerc", "auroraerc"])
def test_kwin_is_told_about_its_other_files_too(tmp_path, activate, monkeypatch, name):
    old = activate(tmp_path / "old")
    (old / ".config" / name).write_text("[One]\nkey=value\n")
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    activate(tmp_path / "new")
    kwin = []
    monkeypatch.setattr(session, "reconfigure_kwin", lambda: kwin.append(1) or True)
    assert cli.main(["restore", str(tmp_path / "b.keepsake.tar.gz"), "--yes"]) == cli.EXIT_OK
    assert len(kwin) == 1
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert len(kwin) == 2


def test_no_folders_are_made_outside_the_home_folder(linked_outside, capsys):
    file, _home = linked_outside
    file.unlink()
    file.parent.rmdir()  # not mounted
    capsys.readouterr()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert f"(folder is missing)\n  {file}\n" in out and "Nothing to undo" in out
    assert not file.parent.exists()


def test_favorites_are_turned_back(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(favorites, "link", lambda link: calls.append(("link", link.resource)))
    monkeypatch.setattr(favorites, "unlink", lambda link: calls.append(("unlink", link.resource)))
    agent = "org.kde.plasma.favorites.applications"
    recorded = {
        "removed": [{"agent": agent, "resource": "old.desktop", "activity": ":global"}],
        "added": [{"agent": agent, "resource": "new.desktop", "activity": ":global"}],
    }
    result = running.Result(tmp_path)
    undo._turn_back_favorites(recorded, result, tmp_path)
    assert calls == [("unlink", "new.desktop"), ("link", "old.desktop")]
    # Returned None: both count as failed, and the log says nothing changed.
    assert json.loads((tmp_path / "favorites.json").read_text()) == {"removed": [], "added": []}


def test_backups_in_the_order_they_were_made(tmp_path):
    folder = tmp_path / "keepsake/backups"
    for name in ("20261221-101500-10", "20261221-101500", "20261220-235959", "20261221-101500-2"):
        (folder / name).mkdir(parents=True)
    assert [p.name for p in backup_folder.backups(tmp_path)] == [
        "20261220-235959",
        "20261221-101500",
        "20261221-101500-2",
        "20261221-101500-10",
    ]


@pytest.mark.parametrize(
    "times",
    [
        # Restore, undo, undo of the undo. The end of summer time: 02:59 comes before 02:01.
        ("20261025-025900", "20261025-020100", "20261025-020200"),
        # The same hour and second again, and a clock that was years ahead at first.
        ("20261025-023000", "20261025-023000", "20261025-023000"),
        ("20310101-120000", "20261224-120000", "20261223-120000"),
    ],
)
def test_the_latest_run_is_the_latest_whatever_the_clock_says(
    tmp_path, activate, monkeypatch, times
):
    home = activate(tmp_path / "home")
    kwinrc = home / ".config/kwinrc"
    names = iter(["20261001-100000", *times])
    monkeypatch.setattr(
        backup_folder, "named_now", lambda state: backup_folder.all_in(state) / next(names)
    )

    def save(name: str, number: int) -> str:
        kwinrc.write_text(f"[Desktops]\nNumber={number}\n")
        assert cli.main(["save", str(tmp_path / name)]) == cli.EXIT_OK
        return str(tmp_path / f"{name}.keepsake.tar.gz")

    two, three = save("two", 2), save("three", 3)
    kwinrc.write_text("[Desktops]\nNumber=1\n")
    assert cli.main(["restore", two, "--yes"]) == cli.EXIT_OK  # an older one, to mix up
    assert cli.main(["restore", three, "--yes"]) == cli.EXIT_OK
    seen = []
    for _ in range(2):
        last = views.last_restore()
        assert last is not None
        seen.append((kwinrc.read_text()[-2], last["brings_back"]))
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    seen.append((kwinrc.read_text()[-2], views.last_restore()["brings_back"]))
    assert seen == [("3", False), ("2", True), ("3", False)]
    assert [e["undone"] for e in views.restores()] == [False, False]


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"number": "x"}', '{"number": true}'])
def test_a_folder_without_its_number_does_not_stop_anything(restored, content):
    (folder,) = backup_folder.backups(restored / ".local/state")
    (folder / "run.json").write_text(content)
    assert views.last_restore() is not None
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert backup_folder.backups(restored / ".local/state")[0] == folder
    last = views.last_restore()
    assert last is not None and last["brings_back"]


def test_the_gui_counts_what_undoing_the_latest_restore_changes(restored):
    last = views.last_restore()
    assert last is not None
    assert last["kind"] == "restore"
    assert (last["put_back"], last["remove"], last["empty"]) == (1, 1, False)
    assert Path(last["folder"]) == backup_folder.backups(restored / ".local/state")[-1]


def test_no_last_restore_without_one(tmp_path, activate):
    activate(tmp_path / "home")
    assert views.last_restore() is None


def test_the_folder_for_automatic_backups_can_be_made_before_the_first_one(tmp_path, activate):
    home = activate(tmp_path / "home")
    state = home / ".local/state"
    folder = backup_folder.make_all_in(state)
    assert folder.is_dir() and folder == backup_folder.make_all_in(state)
    assert folder == backup_folder.named_now(state).parent
    assert views.last_restore() is None and views.restores() == []


def test_backup_time_from_the_folder_name():
    made = operations.backup_time(Path("20261221-101500-2"))
    assert made is not None and made.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-21 10:15:00"
    assert operations.backup_time(Path("something-else")) is None


def test_running_applications_are_told_also_when_an_undo_is_undone(restored, monkeypatch):
    told = []
    monkeypatch.setattr(session, "notify", lambda file, groups: told.append((file, groups)))
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert ("kwinrc", {"Windows": ["FocusPolicy"]}) in told
    told.clear()
    # Its undo.json leads to the restore it took back, and so to the keys.
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert ("kwinrc", {"Windows": ["FocusPolicy"]}) in told


def test_settings_reach_the_disk_but_data_files_go_without(restored, monkeypatch):
    registry = restored / ".local/share/knewstuff3/plasmoids.knsregistry"
    registry.parent.mkdir()
    registry.write_text("now")
    copy = (
        backup_folder.backups(restored / ".local/state")[-1] / "files" / registry.relative_to("/")
    )
    copy.parent.mkdir(parents=True)
    copy.write_text("before")
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    synced = []
    real = os.fsync
    monkeypatch.setattr(
        os, "fsync", lambda fd: synced.append(os.readlink(f"/proc/self/fd/{fd}")) or real(fd)
    )
    # Undoing the undo puts back the color scheme too, which the first one took away.
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (restored / ".local/share/color-schemes/A.colors").is_file()
    names = [Path(p).name for p in synced]
    assert any(n.startswith(".kwinrc.") for n in names)
    assert any(n.startswith(".plasmoids.knsregistry.") for n in names)
    assert not any(".colors" in n for n in names)


def test_what_appeared_since_the_plan_is_kept(tmp_path, activate, restored):
    """The GUI may hold a plan for long. A file in the way is backed up, and a folder that
    is there by now is not the restore's to take away."""
    activate(tmp_path / "home")
    schemes = tmp_path / "home/.local/share/color-schemes"
    state = tmp_path / "home/.local/state"
    with archive.Archive(tmp_path / "b.keepsake.tar.gz") as source:
        plan, _ = operations.compute_plan(source)
        schemes.mkdir()
        (schemes / "A.colors").write_text("mine")
        (schemes / "Other.colors").write_text("other")
        apply.execute(plan, source, state, reload=False)
    assert "Name=A" in (schemes / "A.colors").read_text()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (schemes / "A.colors").read_text() == "mine"
    assert (schemes / "Other.colors").read_text() == "other"


def test_what_was_added_to_a_restored_folder_stays(restored, capsys):
    schemes = restored / ".local/share/color-schemes"
    (schemes / "Mine.colors").write_text("mine")
    (schemes / "sub").mkdir()
    (schemes / "sub/Also.colors").write_text("mine too")
    capsys.readouterr()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    left = out[out.index("To keep") :]
    assert "~/.local/share/color-schemes/Mine.colors" in left
    assert "~/.local/share/color-schemes/sub\n" in left
    assert not (schemes / "A.colors").exists()
    assert (schemes / "Mine.colors").read_text() == "mine"
    assert (schemes / "sub/Also.colors").read_text() == "mine too"
    # And back: only the restored scheme returns.
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (schemes / "A.colors").is_file() and (schemes / "Mine.colors").is_file()


def test_no_empty_folders_are_left_after_several_undos(restored):
    schemes = restored / ".local/share/color-schemes"
    for there in (False, True, False, True, False):
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
        assert schemes.exists() == there


def test_undo_again_finishes_one_that_stopped(restored, monkeypatch, capsys):
    schemes = restored / ".local/share/color-schemes"
    restore_backup = backup_folder.backups(restored / ".local/state")[-1]

    def full_disk(*_args):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:  # after the settings, before the schemes
        patched.setattr(undo, "_move_into", full_disk)
        assert cli.main(["undo", "--yes"]) == cli.EXIT_ERROR
    assert "keepsake undo finishes it" in capsys.readouterr().err
    assert "ClickToFocus" in kwinrc(restored) and schemes.exists()
    stopped = backup_folder.backups(restored / ".local/state")[-1]
    last = views.last_restore()
    assert last is not None and last["folder"] == str(restore_backup)

    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert "ClickToFocus" in kwinrc(restored) and not schemes.exists()
    # Named, the stopped one itself is taken back.
    assert cli.main(["undo", str(stopped), "--yes"]) == cli.EXIT_OK
    assert "FocusFollowsMouse" in kwinrc(restored)


@pytest.mark.parametrize("command", ["undo", "restore"])
def test_a_run_that_changed_nothing_does_not_hide_the_restore(
    restored, tmp_path, shell, monkeypatch, command
):
    def asked_to_quit(_how: str) -> bool:
        os.kill(os.getpid(), signal.SIGINT)
        return True

    with monkeypatch.context() as patched:
        patched.setattr(session, "stop_plasmashell", asked_to_quit)
        if command == "restore":
            (restored / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=Other\n")
            args = ["restore", str(tmp_path / "b.keepsake.tar.gz"), "--yes"]
        else:
            args = ["undo", "--yes"]
        assert cli.main(args) == cli.EXIT_INTERRUPTED
    last = views.last_restore()
    assert last is not None and (last["kind"], last["empty"]) == ("restore", False)
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert "ClickToFocus" in kwinrc(restored)


def test_a_file_linked_since_the_restore_stays_a_link(restored):
    link, moved = restored / ".config/kwinrc", restored / "dotfiles/kwinrc"
    moved.parent.mkdir()
    link.rename(moved)
    link.symlink_to(moved)
    for value in ("ClickToFocus", "FocusFollowsMouse"):  # the undo, and its own undo
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
        assert link.is_symlink() and value in moved.read_text()


def test_a_link_that_leads_nowhere_is_replaced(restored):
    link = restored / ".config/kwinrc"
    link.unlink()
    link.symlink_to(restored / "gone/kwinrc")
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not link.is_symlink() and "ClickToFocus" in link.read_text()
    assert not (restored / "gone").exists()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert link.is_symlink()


def test_favorites_changed_before_an_interruption_are_turned_back(tmp_path, monkeypatch):
    linked = {"old"}

    def link(item):
        linked.add(item.resource)
        if item.resource == "b":  # the service did it, the answer never came
            raise KeyboardInterrupt
        return True

    monkeypatch.setattr(favorites, "link", link)
    monkeypatch.setattr(favorites, "unlink", lambda i: linked.discard(i.resource) or True)
    agent = "org.kde.plasma.favorites.applications"
    remove, *add = [favorites.Link(agent, name) for name in ("old", "a", "b", "c")]
    restored = running.Result(tmp_path)
    with pytest.raises(KeyboardInterrupt):
        apply.change_favorites([remove], add, restored, tmp_path)
    assert linked == {"a", "b"} and restored.favorites_changed == 3

    recorded = json.loads((tmp_path / "favorites.json").read_text())
    undo._turn_back_favorites(recorded, running.Result(tmp_path), tmp_path)
    assert linked == {"old"}


def test_turning_favorites_back_gives_up_on_a_silent_service(tmp_path, monkeypatch):
    tried = []
    monkeypatch.setattr(favorites, "unlink", lambda link: tried.append(link.resource) and False)
    links = [favorites.Link("agent", f"app{n}").to_json() for n in range(6)]
    recorded = {"removed": [], "added": links}
    undo._turn_back_favorites(recorded, running.Result(tmp_path), tmp_path)
    assert tried == ["app0", "app1", "app2"]


@pytest.mark.parametrize("content", ["", "[1]", '{"removed": [{}], "added": []}'])
def test_a_damaged_log_is_a_warning(restored, capsys, content):
    folder = backup_folder.backups(restored / ".local/state")[-1]
    (folder / "absent.json").write_text(content)
    (folder / "favorites.json").write_text(content)
    last = views.last_restore()
    assert last is not None and len(last["warnings"]) == 2 and not last["empty"]
    capsys.readouterr()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "absent.json is damaged" in out and "favorites.json is damaged" in out
    # The settings go back all the same, what the restore created stays.
    assert "ClickToFocus" in kwinrc(restored)
    assert (restored / ".local/share/color-schemes/A.colors").is_file()


def test_a_full_disk_keeps_the_log_and_no_half_copies(tmp_path, monkeypatch):
    backup = backup_folder.Backup(tmp_path / "backup")
    backup.folder.mkdir()
    backup.new([tmp_path / "made"])
    backup.save()

    def full_disk(source, target, **_options):
        Path(target).write_text("[Gen")
        raise OSError(28, "No space left on device")

    (tmp_path / "settings").write_text("[General]\n")
    monkeypatch.setattr(shutil, "copy2", full_disk)
    with pytest.raises(OSError, match="No space"):
        backup.copy([tmp_path / "settings"])
    monkeypatch.setattr(os, "fsync", lambda _fd: (_ for _ in ()).throw(OSError(28, "full")))
    with pytest.raises(OSError, match="full"):
        backup.save()
    assert json.loads((backup.folder / "absent.json").read_text()) == [str(tmp_path / "made")]
    assert not [p for p in (backup.folder / "files").rglob("*") if p.is_file()]
    assert [p.name for p in backup.folder.iterdir() if p.is_file()] == ["absent.json"]


@pytest.mark.parametrize("mixed", [False, True])
def test_taking_away_from_another_disk(restored, monkeypatch, mixed):
    """There a move is a copy. Cut short, it leaves the original and no half copy; undone,
    the stopped undo changes nothing in it."""
    schemes = restored / ".local/share/color-schemes"
    (schemes / "A.colors").chmod(0o600)
    whole = (schemes / "A.colors").read_text()
    if mixed:  # then the file goes on its own, not with its folder
        (schemes / "Mine.colors").write_text("mine")
    copyfile, rename = shutil.copyfile, os.rename

    def other_disk(source, target, **options):
        if ".local/share" in str(source).removeprefix(str(restored / ".local/state")):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        rename(source, target, **options)

    def full_disk(source, target, **options):
        if Path(source).name == "A.colors":
            Path(target).write_text(whole[:5])
            raise OSError(28, "No space left on device")
        return copyfile(source, target, **options)

    monkeypatch.setattr(os, "rename", other_disk)
    with monkeypatch.context() as patched:
        patched.setattr(shutil, "copyfile", full_disk)
        assert cli.main(["undo", "--yes"]) == cli.EXIT_ERROR
    assert (schemes / "A.colors").read_text() == whole
    stopped = backup_folder.backups(restored / ".local/state")[-1]
    assert not (stopped / "partial").exists() and not list(stopped.rglob("A.colors"))
    assert cli.main(["undo", str(stopped), "--yes"]) == cli.EXIT_OK
    assert (schemes / "A.colors").read_text() == whole

    # With room, it goes, and comes back as it was.
    assert (
        cli.main(["undo", str(backup_folder.backups(restored / ".local/state")[0]), "--yes"]) == 0
    )
    assert (schemes / "A.colors").exists() is False and schemes.exists() == mixed
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (schemes / "A.colors").read_text() == whole
    assert (schemes / "A.colors").stat().st_mode & 0o777 == 0o600


def test_only_favorites_that_really_change_are_recorded(tmp_path, monkeypatch):
    linked = {favorites.Link("agent", "kate")}
    monkeypatch.setattr(favorites, "read", lambda _data_home: sorted(linked))
    monkeypatch.setattr(favorites, "link", lambda link: linked.add(link) or True)
    monkeypatch.setattr(favorites, "unlink", lambda link: linked.discard(link) or True)
    before = set(linked)
    # As after a restore that stopped before it linked "never", or was undone already.
    recorded = {
        "removed": [favorites.Link("agent", "kate").to_json()],
        "added": [favorites.Link("agent", "never").to_json()],
    }
    for _ in range(3):  # the undo, its own undo, and once more
        result = running.Result(tmp_path)
        undo._turn_back_favorites(recorded, result, tmp_path)
        assert linked == before and (result.favorites_changed, result.warnings) == (0, [])
        recorded = json.loads((tmp_path / "favorites.json").read_text())


@pytest.fixture
def unmounted(tmp_path, activate) -> tuple[Path, Path]:
    """A home whose color schemes are a link to a disk that is not there, and a backup."""
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    schemes = old / ".local/share/color-schemes"
    schemes.mkdir()
    for name in "AB":
        (schemes / f"{name}.colors").write_text(f"[General]\nName={name}\n")
    args = ["save", "-c", "window-management", "-c", "appearance", str(tmp_path / "b")]
    assert cli.main(args) == cli.EXIT_OK
    link = activate(tmp_path / "new") / ".local/share/color-schemes"
    link.symlink_to(tmp_path / "disk/color-schemes")
    return link, tmp_path / "b.keepsake.tar.gz"


def test_data_below_a_link_that_leads_nowhere_is_skipped(unmounted, capsys):
    link, archive = unmounted
    assert cli.main(["restore", str(archive), "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert out.count("a link that leads nowhere") == 1  # not for each file
    assert "FocusFollowsMouse" in (link.parents[2] / ".config/kwinrc").read_text()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert link.is_symlink()  # the user's own, not made by the restore


def test_empty_folders_come_back_too(restored):
    empty = restored / ".local/share/color-schemes/empty/deep"
    folder = backup_folder.backups(restored / ".local/state")[-1]
    listed = json.loads((folder / "absent.json").read_text())
    (folder / "absent.json").write_text(json.dumps([*listed, str(empty.parent), str(empty)]))
    empty.mkdir(parents=True)  # as if restored
    for there in (False, True, False):
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
        assert empty.is_dir() == there and empty.parents[1].is_dir() == there


@pytest.mark.parametrize("parent", [False, True])
def test_something_else_in_the_way_does_not_stop_the_undo(restored, capsys, parent):
    folder = backup_folder.backups(restored / ".local/state")[-1]
    copy = folder / "files" / str(restored).lstrip("/") / ".config/sub/apprc"
    copy.parent.mkdir()
    copy.write_text("before")
    target = restored / ".config/sub/apprc"
    if parent:
        target.parent.write_text("a file where the folder was")
    else:
        target.mkdir(parents=True)
    capsys.readouterr()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert ("no folder any more" if parent else "is a folder now") in out
    assert str(copy.parent) in out  # where the earlier version is
    assert "ClickToFocus" in kwinrc(restored) and copy.read_text() == "before"


def test_a_link_cut_short_leaves_nothing_behind(tmp_path, monkeypatch):
    copy = tmp_path / "copy"
    copy.symlink_to("somewhere")
    (tmp_path / "home").mkdir()

    def interrupted(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        undo._put_back(copy, tmp_path / "home/link", sync=True)
    assert list((tmp_path / "home").iterdir()) == []


def test_an_undo_that_stopped_and_was_finished_is_one(restored, monkeypatch, capsys):
    """Interrupted as the shell started, with all written: the next one had nothing left
    to do, and each after that only undid that nothing."""
    before = "ClickToFocus"
    scheme = restored / ".local/share/color-schemes/A.colors"

    def interrupted(_how: str) -> bool:
        signal.raise_signal(signal.SIGINT)
        return True

    with monkeypatch.context() as patched:
        patched.setattr(session, "plasmashell", lambda: "systemd")
        patched.setattr(session, "stop_plasmashell", lambda _how: True)
        patched.setattr(session, "start_plasmashell", interrupted)
        for _ in range(2):  # also if the second one stops too
            assert cli.main(["undo", "--yes"]) == cli.EXIT_INTERRUPTED
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert before in kwinrc(restored) and not scheme.exists()
    for there in (True, False, True):
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
        assert (before not in kwinrc(restored)) == there and scheme.exists() == there


def test_the_undo_of_an_undo_is_about_the_restore(restored, capsys):
    """What counts for the user is the restore, not the steps since."""
    for brings_back, headline in (
        (False, "Undoing: Restore of "),
        (True, "Bringing back: Restore of "),
        (False, "Undoing: Restore of "),
    ):
        last = views.last_restore()
        assert last is not None and last["brings_back"] == brings_back
        assert last["title"].startswith("Restore of ")
        capsys.readouterr()
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
        assert capsys.readouterr().out.startswith(headline)


def test_favorites_of_several_runs_together():
    a, b, c = ({"resource": name} for name in "abc")
    first, second = {"removed": [a], "added": [b]}, {"removed": [b], "added": [c]}
    assert undo._together([first, second]) == {"removed": [a], "added": [c]}
    assert undo._together([]) is None


def test_all_restores_with_their_state_now(restored, tmp_path, capsys):
    """One entry each, however often it was undone, and each can be undone by itself."""
    kwinrc_file = restored / ".config/kwinrc"
    state = restored / ".local/state"
    first = backup_folder.backups(state)[0]
    kwinrc_file.write_text("[Windows]\nFocusPolicy=FocusUnderMouse\n")
    assert cli.main(["restore", str(tmp_path / "b.keepsake.tar.gz"), "--yes"]) == cli.EXIT_OK
    second = backup_folder.backups(state)[1]

    def entries() -> list[tuple[Path, bool]]:
        return [(c.start, c.undone) for c in undo.changes_made(state)]

    assert entries() == [(second, False), (first, False)]
    for _ in range(3):
        assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert entries() == [(second, True), (first, False)]
    listed = views.restores()
    undone = backup_folder.backups(state)[-1]
    assert [(e["undone"], e["title"]) for e in listed] == [
        (True, f"Before the undo of {operations.change_time(undone)}"),
        (False, f"Before the restore of {operations.change_time(first)}"),
    ]
    last = views.last_restore()
    assert last is not None and last["others"] == 1

    # The entry of the older one takes it back, that of the newer brings it back.
    for entry, value in ((listed[1], "ClickToFocus"), (listed[0], "FocusFollowsMouse")):
        assert cli.main(["undo", entry["folder"], "--yes"]) == cli.EXIT_OK
        assert value in kwinrc(restored)
    assert entries() == [(second, False), (first, True)]


def test_the_list_says_which_backup_a_restore_was_from(restored):
    (entry,) = views.restores()
    assert entry["file"] == "b.keepsake.tar.gz"
    assert entry["areas"] == ["Appearance", "Window management"]  # as in the sidebar
    with archive.Archive(restored.parent / "b.keepsake.tar.gz") as source:
        assert entry["saved"] == operations.local_time(source.meta["created"])
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    (undone,) = views.restores()
    assert undone["undone"] and undone["title"].startswith("Before the undo of ")
    assert [undone[k] for k in ("file", "saved", "areas")] == [
        entry[k] for k in ("file", "saved", "areas")
    ]


def test_automatic_backups_are_sorted_by_what_they_are_from_before(restored, tmp_path):
    """An older restore that was undone just now comes first."""
    folder = restored / ".local/state/keepsake/backups"
    (first,) = folder.iterdir()
    old = first.rename(folder / "20260101-100000")
    second = str(tmp_path / "b.keepsake.tar.gz")
    (restored / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusUnderMouse\n")
    assert cli.main(["restore", second, "--yes"]) == cli.EXIT_OK
    made = backup_folder.backups(restored / ".local/state")[-1].rename(folder / "20260102-100000")
    assert [e["folder"] for e in views.restores()] == [str(made), str(old)]
    assert cli.main(["undo", str(old), "--yes"]) == cli.EXIT_OK
    listed = views.restores()
    assert [e["undone"] for e in listed] == [True, False]
    assert listed[1]["title"] == "Before the restore of 2026-01-02 10:00"


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{",
        "[]",
        "{}",
        '{"file": 1, "created": null, "categories": [], "store": false}',
        '{"file": "b", "created": null, "categories": [["x"]], "store": false}',
    ],
)
def test_without_a_readable_source_the_restore_is_still_listed(restored, content):
    path = backup_folder.backups(restored / ".local/state")[0] / "source.json"
    path.unlink()
    if content is not None:
        path.write_text(content)
    (entry,) = views.restores()
    assert (entry["file"], entry["areas"], entry["changed"]) == ("", [], 1)


def test_an_undo_names_later_restores_of_the_same_files(restored, tmp_path, capsys):
    state = restored / ".local/state"
    first = backup_folder.backups(state)[0]
    (restored / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusUnderMouse\n")
    archive = str(tmp_path / "b.keepsake.tar.gz")
    assert cli.main(["restore", archive, "-c", "window-management", "--yes"]) == cli.EXIT_OK
    second = backup_folder.backups(state)[1]
    plan = undo.plan_undo(first, restored)
    assert undo.later_changes(plan, state) == [second]
    assert len(views.undo_view(first)["later"]) == 1
    capsys.readouterr()
    assert cli.main(["undo", str(first), "-n"]) == cli.EXIT_OK
    assert "changed again later" in capsys.readouterr().out
    # Not for the latest, nor once the later one is undone.
    assert undo.later_changes(undo.plan_undo(second, restored), state) == []
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert undo.later_changes(plan, state) == []


def test_the_question_lists_the_files(restored):
    (folder,) = backup_folder.backups(restored / ".local/state")

    def rows() -> list[tuple[str, bool]]:
        return [(r["text"], r["heading"]) for r in views.undo_view(folder)["files"]]

    assert rows() == [
        ("To restore", True),
        ("~/.config/kwinrc", False),
        ("To remove", True),
        ("~/.local/share/color-schemes/", False),  # new as a whole: not file by file
    ]
    (restored / ".local/share/color-schemes/Mine.colors").touch()
    assert rows()[3:] == [
        ("~/.local/share/color-schemes/A.colors", False),
        ("To keep (added since)", True),
        ("~/.local/share/color-schemes/Mine.colors", False),
    ]


def test_restores_that_changed_nothing_are_not_listed(restored):
    folder = restored / ".local/state/keepsake/backups/20300101-000000"
    folder.mkdir()
    (folder / "stopped.json").write_text("{}")
    assert len(views.restores()) == 1


def test_backups_that_were_moved_still_belong_together(restored, tmp_path):
    """An undo names its restore by path; copied from elsewhere, that path is another."""
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    folder = restored / ".local/state/keepsake/backups"
    folder.rename(tmp_path / "elsewhere")
    shutil.copytree(tmp_path / "elsewhere", tmp_path / "state/keepsake/backups", symlinks=True)
    [change] = undo.changes_made(tmp_path / "state")
    assert change.undone and change.start.parent == tmp_path / "state/keepsake/backups"
