import json
import stat
from pathlib import Path

import pytest

from keepsake import cli, migrations, plasma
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
        (upd / name).write_text("Version=6\n")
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


def test_files_a_script_changes_are_backed_up_and_undone(tmp_path, monkeypatch):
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
    archive = str(tmp_path / "b.keepsake.tar.gz")
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) == cli.EXIT_OK

    (backup,) = (state / "keepsake/backups").iterdir()
    files = backup / "files"
    assert (files / str(config / "otherrc").lstrip("/")).read_text() == "[General]\nOld=1\n"
    assert not (files / str(config / "untouchedrc").lstrip("/")).exists()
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
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = home(tmp_path / "old", {"kwin.upd": ["a"]}, [])
    use(monkeypatch, old)
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
    new = home(tmp_path / "new", {"kwin.upd": ["a", "b"]}, [])
    (new / "system/kconf_update/kwin.upd").write_text("Id=b\nFile=kwinrc\nScript=kwin-b,sh\n")
    config = new / ".config"
    (config / "kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    (config / "untouchedrc").write_text("[General]\nSame=1\n")
    use(monkeypatch, new)

    def stops(_missed):
        raise KeyboardInterrupt

    monkeypatch.setattr(migrations, "replay", stops)
    archive = str(tmp_path / "b.keepsake.tar.gz")
    assert cli.main(["restore", archive, "--yes", "--no-reload"]) != cli.EXIT_OK
    (backup,) = (new / ".local/state/keepsake/backups").iterdir()
    assert not (backup / "files" / str(config / "untouchedrc").lstrip("/")).exists()
    assert str(config / "untouchedrc") not in json.loads((backup / "absent.json").read_text())
