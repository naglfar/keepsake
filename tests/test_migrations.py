import json
import os
import shutil
import stat
from pathlib import Path

import pytest

from keepsake import apply, backup_folder, cli, migrations, plasma, session, undo
from keepsake.kconfig import KConfigFile

SHELL_DIR = "/usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates"


def home(root: Path, done: dict[str, list[str]], performed: list[str]) -> Path:
    config = root / ".config"
    config.mkdir(parents=True)
    (config / "kconf_updaterc").write_text(
        "".join(f"[{name}]\ndone={','.join(ids)}\nmtime=1\n\n" for name, ids in done.items())
    )
    (config / "plasmashellrc").write_text(
        "[PlasmaViews][Panel 2]\nfloating=1\n\n[Updates]\nperformed="
        + ",".join(f"{SHELL_DIR}/{p}" for p in performed)
        + "\n"
    )
    (config / "kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    (config / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
        "[Containments][1]\nlocation=4\nplugin=org.kde.panel\n"
    )
    upd = root / "system/kconf_update"
    upd.mkdir(parents=True)
    for name in ("kwin.upd", "spectacle.upd", "plasmashell-6.0-keep.upd"):
        ids = "".join(f"Id={i}\n" for i in done.get(name, []))
        (upd / name).write_text("Version=6\n" + ids)
    return root


def use(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    for key, value in (
        ("HOME", root),
        ("XDG_CONFIG_HOME", root / ".config"),
        ("XDG_DATA_HOME", root / ".local/share"),
        ("XDG_STATE_HOME", root / ".local/state"),
        ("XDG_DATA_DIRS", root / "system"),
    ):
        monkeypatch.setenv(key, str(value))


def test_record(tmp_path):
    root = home(tmp_path, {"kwin.upd": ["a", "b"]}, ["x.js", "y.js"])
    assert migrations.record(root / ".config") == {
        "kconf_update": {"kwin.upd": ["a", "b"]},
        "shell": ["x.js", "y.js"],
    }


def test_missed_only_for_restored_categories(tmp_path):
    root = home(
        tmp_path,
        {"kwin.upd": ["a", "b", "c"], "spectacle.upd": ["s"], "gone.upd": ["g"]},
        ["x.js", "y.js"],
    )
    saved = {"kconf_update": {"kwin.upd": ["a"]}, "shell": ["x.js"]}
    found = migrations.missed(
        saved, root / ".config", [root / "system"], {"window-management": ("kwin.upd",)}, True
    )
    # spectacle is not restored; gone.upd is not installed any more.
    assert found.kconf_update == {"kwin.upd": ["b", "c"]}
    assert found.shell == ["y.js"]
    assert found.count == 3
    without_layout = migrations.missed(saved, root / ".config", [root / "system"], {}, False)
    assert (without_layout.kconf_update, without_layout.shell) == ({}, [])
    assert migrations.missed(None, root / ".config", [root / "system"], {}, True).unknown


def test_only_some_ids_of_a_file_can_belong_to_a_category(tmp_path):
    """Restoring shortcuts must not touch KWin's other settings."""
    ids = ["kwin-6.0-reset-mouse", "kwin-6.1-remove-expose-shortcuts"]
    root = home(tmp_path / "new", {"kwin.upd": ids}, [])
    saved = {"kconf_update": {}, "shell": []}
    patterns = {"shortcuts": ("kwin.upd:*-shortcuts",)}
    dirs = [root / "system"]
    found = migrations.missed(saved, root / ".config", dirs, patterns, False)
    assert found.kconf_update == {"kwin.upd": ids[1:]}
    patterns["window-management"] = ("kwin.upd",)
    both = migrations.missed(saved, root / ".config", dirs, patterns, False)
    assert both.kconf_update == {"kwin.upd": ids}
    left = both.without({"window-management"}, layout=False)
    assert left.kconf_update == {"kwin.upd": ids[1:]} and "kwin.upd" in left.files
    assert not both.without(set(patterns), layout=False).files


def test_leave_out_drops_migrations_of_excluded_categories(tmp_path):
    root = home(tmp_path, {"kwin.upd": ["a"], "spectacle.upd": ["s"]}, ["x.js"])
    found = migrations.missed(
        {"kconf_update": {}, "shell": []},
        root / ".config",
        [root / "system"],
        {
            "window-management": ("kwin.upd",),
            "shortcuts": ("kwin.upd",),
            "spectacle": ("spectacle.upd",),
        },
        True,
    )
    left = found.without({"spectacle", "shortcuts"}, layout=False)
    assert left.kconf_update == {"kwin.upd": ["a"]}  # window management still wants it
    assert left.shell == []
    assert "spectacle.upd" in found.kconf_update and found.shell  # the original stays


def fake_kconf_update(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "ran.txt"
    script = tmp_path / "kconf_update"
    script.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script, log


def test_replay_reopens_the_records_and_runs_the_files(tmp_path, monkeypatch):
    root = home(tmp_path / "home", {"kwin.upd": ["a", "b", "c"]}, ["x.js", "y.js"])
    script, log = fake_kconf_update(tmp_path)
    monkeypatch.setattr(migrations, "binary", lambda: str(script))
    found = migrations.missed(
        {"kconf_update": {"kwin.upd": ["a"]}, "shell": ["x.js"]},
        root / ".config",
        [root / "system"],
        {"window-management": ("kwin.upd",)},
        True,
    )
    assert migrations.replay(found) == []
    rc = KConfigFile.read(root / ".config/kconf_updaterc")
    assert rc.get(("kwin.upd",), "done") == "a"
    assert log.read_text().split() == [str(root / "system/kconf_update/kwin.upd")]
    shell = KConfigFile.read(root / ".config/plasmashellrc")
    assert shell.get(("Updates",), "performed") == f"{SHELL_DIR}/x.js"
    assert shell.get(("PlasmaViews", "Panel 2"), "floating") == "1"


def test_without_kconf_update_it_says_so(tmp_path):
    root = home(tmp_path, {"kwin.upd": ["a", "b"]}, [])
    found = migrations.missed(
        {"kconf_update": {"kwin.upd": ["a"]}, "shell": []},
        root / ".config",
        [root / "system"],
        {"window-management": ("kwin.upd",)},
        False,
    )
    assert "kconf_update not found" in migrations.replay(found)[0]


def test_restore_runs_what_the_backup_missed(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = home(tmp_path / "old", {"kwin.upd": ["a"]}, ["x.js"])
    use(monkeypatch, old)
    args = ["save", "-c", "window-management", "-c", "panels", str(tmp_path / "b")]
    assert cli.main(args) == cli.EXIT_OK

    new = home(tmp_path / "new", {"kwin.upd": ["a", "b"]}, ["x.js", "y.js"])
    (new / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    (new / ".config/plasma-org.kde.plasma.desktop-appletsrc").write_text(
        "[Containments][7]\nlocation=3\nplugin=org.kde.panel\n"
    )
    use(monkeypatch, new)
    script, log = fake_kconf_update(tmp_path)
    monkeypatch.setattr(migrations, "binary", lambda: str(script))
    archive = str(tmp_path / "b.keepsake.tar.gz")
    capsys.readouterr()
    assert cli.main(["restore", archive, "-n", "--json"]) == cli.EXIT_OK
    planned = json.loads(capsys.readouterr().out)["migrations"]
    assert (planned["kconf_update"], planned["shell"]) == ({"kwin.upd": ["b"]}, ["y.js"])

    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK
    assert "Migrations run again on the restored settings: 2" in capsys.readouterr().out
    assert KConfigFile.read(new / ".config/kconf_updaterc").get(("kwin.upd",), "done") == "a"
    assert log.read_text().split() == [str(new / "system/kconf_update/kwin.upd")]
    backups = list((new / ".local/state/keepsake/backups").iterdir())
    assert (backups[0] / "files" / str(new / ".config/kconf_updaterc").lstrip("/")).is_file()


def test_none_are_run_on_settings_of_a_newer_plasma(tmp_path, monkeypatch, capsys):
    """Plasma 5 has migrations a fresh Plasma 6 never knew; its settings are past them."""
    old = home(tmp_path / "old", {"kwin.upd": ["b"]}, [])
    use(monkeypatch, old)
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK

    new = home(tmp_path / "new", {"kwin.upd": ["a"]}, [])
    (new / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    use(monkeypatch, new)
    monkeypatch.setattr(migrations, "binary", lambda: pytest.fail("nothing to run"))
    archive = str(tmp_path / "b.keepsake.tar.gz")
    for version, planned in (("6.8.4", {"kwin.upd": ["a"]}), ("5.27.12", None)):
        monkeypatch.setattr(plasma, "version", lambda version=version: version)
        capsys.readouterr()
        assert cli.main(["restore", archive, "-n", "--json"]) == cli.EXIT_OK
        found = json.loads(capsys.readouterr().out)["migrations"]
        assert (found and found["kconf_update"]) == planned
    args = ["restore", archive, "--yes", "--allow-newer", "--no-reload"]
    assert cli.main(args) == cli.EXIT_OK
    assert KConfigFile.read(new / ".config/kconf_updaterc").get(("kwin.upd",), "done") == "a"


def script_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str]:
    """A backup of window management from a system that missed kwin.upd's Script= line,
    and a new home to restore it in, with files the script does and does not touch.
    Returns the new home and the archive."""
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = home(tmp_path / "old", {"kwin.upd": ["a"]}, [])
    use(monkeypatch, old)
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK

    new = home(tmp_path / "new", {"kwin.upd": ["a", "b"]}, [])
    (new / "system/kconf_update/kwin.upd").write_text(
        "Version=6\nId=b\nFile=kwinrc\nScript=kwin-b,sh\n"
    )
    config, state = new / ".config", new / ".local/state"
    (config / "kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    (config / "otherrc").write_text("[General]\nOld=1\n")
    (config / "untouchedrc").write_text("[General]\nSame=1\n")
    state.mkdir(parents=True)
    use(monkeypatch, new)
    # Like a Script= line: changes a file no File= line names, and makes new ones.
    script = tmp_path / "kconf_update"
    script.write_text(
        "#!/bin/sh\n"
        f"echo '[General]\\nNew=1' > {config}/otherrc\n"
        f"echo made > {config}/madebyscriptrc\n"
        f"echo made > {state}/madebyscriptstaterc\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(migrations, "binary", lambda: str(script))
    return new, str(tmp_path / "b.keepsake.tar.gz")


def the_backup(root: Path) -> Path:
    (backup,) = (root / ".local/state/keepsake/backups").iterdir()
    return backup


def copied(backup: Path, path: Path) -> Path:
    return backup / "files" / str(path).lstrip("/")


def test_files_a_script_changes_are_backed_up_and_undone(tmp_path, monkeypatch):
    new, archive = script_home(tmp_path, monkeypatch)
    config, state = new / ".config", new / ".local/state"
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK

    backup = the_backup(new)
    assert copied(backup, config / "otherrc").read_text() == "[General]\nOld=1\n"
    assert not copied(backup, config / "untouchedrc").exists()
    # Only what the script made counts as new, not the files it left alone.
    absent = json.loads((backup / "absent.json").read_text())
    assert set(absent) == {str(config / "madebyscriptrc"), str(state / "madebyscriptstaterc")}

    assert cli.main(["undo", "--yes", "--no-reload"]) == cli.EXIT_OK
    assert (config / "otherrc").read_text() == "[General]\nOld=1\n"
    assert (config / "untouchedrc").read_text() == "[General]\nSame=1\n"
    assert not (config / "madebyscriptrc").exists()
    assert not (state / "madebyscriptstaterc").exists()


def test_without_a_script_line_nothing_more_is_backed_up(tmp_path, monkeypatch):
    root = home(tmp_path, {"kwin.upd": ["a", "b"]}, [])
    (root / "system/kconf_update/kwin.upd").write_text("Version=6\nId=b\nFile=kwinrc\n")
    found = migrations.missed(
        {"kconf_update": {"kwin.upd": ["a"]}, "shell": []},
        root / ".config",
        [root / "system"],
        {"window-management": ("kwin.upd",)},
        False,
    )
    assert not migrations.runs_scripts(found)
    (root / "system/kconf_update/kwin.upd").write_text("Id=b\nFile=kwinrc\nScript=x,sh\n")
    assert migrations.runs_scripts(found)


def test_unchanged_copies_go_also_when_the_scripts_stop(tmp_path, monkeypatch):
    new, archive = script_home(tmp_path, monkeypatch)
    config = new / ".config"

    def stops(_missed):
        raise KeyboardInterrupt

    monkeypatch.setattr(migrations, "replay", stops)
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) != cli.EXIT_OK
    backup = the_backup(new)
    assert not copied(backup, config / "untouchedrc").exists()
    assert str(config / "untouchedrc") not in json.loads((backup / "absent.json").read_text())


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_a_file_that_cannot_be_read_is_left_out_with_a_warning(tmp_path, monkeypatch, capsys):
    new, archive = script_home(tmp_path, monkeypatch)
    config = new / ".config"
    locked = config / "lockedrc"
    locked.write_text("[General]\nSecret=1\n")
    locked.chmod(0)
    try:
        assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK
    finally:
        locked.chmod(0o600)
    assert f"could not back up {locked}" in capsys.readouterr().out
    backup = the_backup(new)
    # The rest is backed up as before; the locked file is neither copied nor new.
    assert copied(backup, config / "otherrc").read_text() == "[General]\nOld=1\n"
    assert not copied(backup, locked).exists()
    assert str(locked) not in json.loads((backup / "absent.json").read_text())


def test_a_snapshot_cut_short_leaves_no_copies_behind(tmp_path, monkeypatch):
    new, archive = script_home(tmp_path, monkeypatch)
    config = new / ".config"
    copy2 = shutil.copy2

    def stops_halfway(source, target, **options):
        if Path(source).name == "untouchedrc":
            Path(target).write_text("[Gen")  # half a copy
            raise KeyboardInterrupt
        return copy2(source, target, **options)

    monkeypatch.setattr(shutil, "copy2", stops_halfway)
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) != cli.EXIT_OK
    backup = the_backup(new)
    # Neither the half copy nor the copies of unchanged files taken before it.
    assert not copied(backup, config / "untouchedrc").exists()
    assert not copied(backup, config / "otherrc").exists()


def test_a_linked_file_is_backed_up_where_it_leads(tmp_path, monkeypatch):
    new, archive = script_home(tmp_path, monkeypatch)
    config = new / ".config"
    dotfiles = new / "dotfiles"
    dotfiles.mkdir()
    (dotfiles / "linkedrc").write_text("[General]\nOld=1\n")
    (config / "linkedrc").symlink_to(dotfiles / "linkedrc")
    (config / "alsolinkedrc").symlink_to(dotfiles / "linkedrc")
    (config / "nowhererc").symlink_to(new / "missing")
    script = tmp_path / "kconf_update"
    # Writes through the link, as KConfig does.
    script.write_text(script.read_text() + f"echo '[General]\\nNew=1' > {config}/linkedrc\n")
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK

    backup = the_backup(new)
    assert copied(backup, dotfiles / "linkedrc").read_text() == "[General]\nOld=1\n"
    assert not copied(backup, config / "linkedrc").exists()
    assert not copied(backup, config / "alsolinkedrc").exists()
    assert not copied(backup, config / "nowhererc").exists()  # unchanged link
    absent = json.loads((backup / "absent.json").read_text())
    assert not {str(config / "linkedrc"), str(config / "nowhererc")} & set(absent)

    assert cli.main(["undo", "--yes", "--no-reload"]) == cli.EXIT_OK
    assert (config / "linkedrc").is_symlink()
    assert (dotfiles / "linkedrc").read_text() == "[General]\nOld=1\n"
    assert (config / "nowhererc").is_symlink()


def test_a_link_a_script_replaces_by_a_file_is_put_back(tmp_path, monkeypatch):
    new, archive = script_home(tmp_path, monkeypatch)
    link, file = new / ".config/linkedrc", new / "dotfiles/linkedrc"
    file.parent.mkdir()
    file.write_text("[General]\nOld=1\n")
    link.symlink_to("../dotfiles/linkedrc")
    script = tmp_path / "kconf_update"
    # As sed -i does: a new file, renamed over the link.
    script.write_text(script.read_text() + f"echo new > {link}.tmp\nmv {link}.tmp {link}\n")
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK
    assert not link.is_symlink()
    assert os.readlink(copied(the_backup(new), link)) == "../dotfiles/linkedrc"

    for linked in (True, False, True):  # the undo, its own undo, and once more
        assert cli.main(["undo", "--yes", "--no-reload"]) == cli.EXIT_OK
        assert link.is_symlink() == linked
        assert link.read_text() == ("[General]\nOld=1\n" if linked else "new\n")
        assert file.read_text() == "[General]\nOld=1\n"


@pytest.mark.parametrize("error", [KeyboardInterrupt(), OSError(28, "No space left on device")])
def test_a_snapshot_cut_short_takes_nothing_from_the_user(tmp_path, monkeypatch, error):
    """The files it did not get to are not new, and no script runs without all copies."""
    new, archive = script_home(tmp_path, monkeypatch)
    config = new / ".config"
    before = {p.name: p.read_text() for p in config.iterdir()}
    copy2 = shutil.copy2

    def stops(source, target, **options):
        if Path(source).name == "otherrc":
            raise error
        return copy2(source, target, **options)

    with monkeypatch.context() as patched:
        patched.setattr(shutil, "copy2", stops)
        assert cli.main(["restore", archive, "--yes", "--no-reload"]) != cli.EXIT_OK
    assert not (config / "madebyscriptrc").exists()
    assert str(config / "untouchedrc") not in (the_backup(new) / "absent.json").read_text()
    assert cli.main(["undo", "--yes", "--no-reload"]) == cli.EXIT_OK
    assert {p.name: p.read_text() for p in config.iterdir()} == before


def test_a_file_a_script_makes_through_a_link_is_taken_away(tmp_path, monkeypatch):
    new, archive = script_home(tmp_path, monkeypatch)
    link, file = new / ".config/nowhererc", new / "dotfiles/nowhererc"
    file.parent.mkdir()
    link.symlink_to(file)
    script = tmp_path / "kconf_update"
    script.write_text(script.read_text() + f"echo made > {link}\n")
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK
    assert file.exists()
    assert cli.main(["undo", "--yes", "--no-reload"]) == cli.EXIT_OK
    assert link.is_symlink() and not file.exists()


def test_a_file_an_application_makes_later_stays(tmp_path, monkeypatch, shell):
    """An update script may make someapprc, but did not: then it is not the restore's."""
    new, archive = script_home(tmp_path, monkeypatch)
    upd = new / "system/kconf_update/kwin.upd"
    upd.write_text(upd.read_text() + "File=someapprc\nFile=missing/otherapprc\n")
    made = [new / ".config/someapprc", new / ".config/missing/otherapprc"]

    def start(_how: str) -> bool:
        made[0].write_text("by the shell, as it starts")
        return True

    monkeypatch.setattr(session, "start_plasmashell", start)
    assert cli.main(["restore", archive, "--yes"]) == cli.EXIT_OK
    listed = json.loads((the_backup(new) / "absent.json").read_text())
    assert listed and all(os.path.lexists(p) for p in listed)
    made[1].parent.mkdir()
    made[1].write_text("by an application, days later")
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert all(path.exists() for path in made)


def test_ids_of_another_file_in_the_records_do_not_count(tmp_path):
    """As kconf_update leaves them: the last id of the file it ran before comes first."""
    folder = tmp_path / "system/kconf_update"
    folder.mkdir(parents=True)
    (folder / "kwin.upd").write_text("Version=6\nId=a\nScript=a\nId=b\nScript=b\n")
    (tmp_path / "kconf_updaterc").write_text("[kwin.upd]\ndone=stray,a,b\n")

    def missed(*done: str) -> dict[str, list[str]]:
        saved = {"kconf_update": {"kwin.upd": list(done)}}
        patterns = {"window-management": ("kwin.upd",)}
        folders = [tmp_path / "system"]
        return migrations.missed(saved, tmp_path, folders, patterns, False).kconf_update

    assert missed("a") == {"kwin.upd": ["b"]}
    assert missed("a", "b") == {}  # nothing to run again


def test_a_full_disk_is_noticed_before_anything_is_written(tmp_path, monkeypatch, capsys):
    """In a VM the settings fitted on the disk, the snapshot for the scripts did not."""
    new, archive = script_home(tmp_path, monkeypatch)
    config = new / ".config"
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK
    first = the_backup(new)
    assert cli.main(["undo", "--yes", "--no-reload"]) == cli.EXIT_OK
    undo_of_first = backup_folder.backups(new / ".local/state")[-1]
    before = {p.name: p.read_text() for p in config.iterdir()}
    copy2 = shutil.copy2

    def full_disk(source, target, **options):
        if Path(source).name == "untouchedrc":
            raise OSError(28, "No space left on device")
        return copy2(source, target, **options)

    capsys.readouterr()
    with monkeypatch.context() as patched:
        patched.setattr(shutil, "copy2", full_disk)
        assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_ERROR
    assert "Nothing was changed." in capsys.readouterr().err
    assert {p.name: p.read_text() for p in config.iterdir()} == before
    # It left nothing that would hide the runs before it.
    assert backup_folder.copied(backup_folder.backups(new / ".local/state")[-1]) == []
    plan = undo.plan_latest_undo(new / ".local/state", new)
    assert plan is not None and plan.folder == undo_of_first != first


def test_what_applications_change_before_the_scripts_is_not_theirs(tmp_path, monkeypatch):
    """The snapshot is taken early; writing the files of a large backup takes a while."""
    new, archive = script_home(tmp_path, monkeypatch)
    config = new / ".config"
    write = apply._write_config

    def meanwhile(*args):
        write(*args)
        (config / "untouchedrc").write_text("by an application")
        (config / "newrc").write_text("by an application")

    monkeypatch.setattr(apply, "_write_config", meanwhile)
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK
    assert cli.main(["undo", "--yes", "--no-reload"]) == cli.EXIT_OK
    for name in ("untouchedrc", "newrc"):
        assert (config / name).read_text() == "by an application"
