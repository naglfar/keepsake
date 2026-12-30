"""Files in the home folder that settings name: scripts, sounds and wallpapers."""

import io
import json
import os
import tarfile
from pathlib import Path

import pytest

from keepsake import apply, archive, cli, commands, home_files, host, operations, paths, views
from keepsake.kconfig import KConfigFile

COMMAND = f"[Desktop Entry]\nExec={{}}\nName=Light\nType=Application\n{commands.MARK}=true\n"
LAYOUT = "plasma-org.kde.plasma.desktop-appletsrc"


def write(path: Path, text: str = "content\n", mode: int = 0o644) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    return path


@pytest.fixture
def old(tmp_path, activate) -> Path:
    home = activate(tmp_path / "old")
    write(home / "scripts/light.py", "print('on')\n", 0o755)
    write(home / "scripts/notes.txt", "private\n")
    write(home / ".local/bin/keepsake-idle", "idle\n", 0o755)
    write(home / "Music/ding dong.ogg")
    write(home / "Pictures/lock.png")
    write(home / ".local/share/wallpapers/own.png")
    write(home / ".ssh/id_ed25519", "secret\n")
    write(
        home / ".local/share/applications/net.local.python3.desktop",
        COMMAND.format(f"python3 -u {home}/scripts/light.py {home}/scripts/notes.txt"),
    )
    config = home / ".config"
    write(config / "powerdevilrc", "[AC][RunScript]\nIdleTimeoutCommand=keepsake-idle --now\n")
    write(config / "plasmashellrc", f"[Action_0/Command_0]\nCommandline={home}/.ssh/id_ed25519\n")
    write(config / "x.notifyrc", f"[Event/a]\nSound=file://{home}/Music/ding%20dong.ogg\n")
    wallpaper = "[Greeter][Wallpaper][org.kde.image][General]\nImage={}\n"
    write(config / "kscreenlockerrc", wallpaper.format(f"file://{home}/Pictures/lock.png"))
    desktop = "[Containments][1][Wallpaper][org.kde.image][General]\nImage={}\n"
    write(config / LAYOUT, desktop.format(f"{home}/.local/share/wallpapers/own.png"))
    return home


@pytest.fixture
def backup(old, tmp_path) -> Path:
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    return path


SAVED = {
    "scripts/light.py", ".local/bin/keepsake-idle", "Music/ding dong.ogg", "Pictures/lock.png",
}  # fmt: skip


def plan(backup: Path, capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["diff", "--json", str(backup)]) == cli.EXIT_OK
    return json.loads(capsys.readouterr().out)


def test_only_files_that_settings_name_are_saved(backup):
    """Not what a script gets as an argument, nor keys, nor what a category copies anyway."""
    with archive.Archive(backup) as opened:
        assert {m.path for m in opened.files} == SAVED
        assert not opened.ignored


def test_they_can_be_left_out(old, tmp_path, capsys):
    path = tmp_path / f"without{archive.SUFFIX}"
    assert cli.main(["save", "--no-files", str(path)]) == cli.EXIT_OK
    assert "light.py" not in capsys.readouterr().out
    with archive.Archive(path) as opened:
        assert not opened.files


def test_restored_to_the_same_place_and_undone(backup, tmp_path, activate, capsys):
    new = activate(tmp_path / "new")
    # What the restore brings is not missing; the key is not in the backup.
    missing = [m["app"] for m in plan(backup, capsys)["missing_apps"]]
    assert missing == [f"{new}/.ssh/id_ed25519"]
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert all((new / path).is_file() for path in SAVED)
    assert os.access(new / "scripts/light.py", os.X_OK)
    assert not os.access(new / "Pictures/lock.png", os.X_OK)
    capsys.readouterr()
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not any((new / path).exists() for path in SAVED)
    assert not (new / "scripts").exists()


def test_another_version_stays_unless_the_user_wants_the_saved_one(
    backup, tmp_path, activate, capsys
):
    new = activate(tmp_path / "new")
    script = write(new / "scripts/light.py", "mine\n")
    capsys.readouterr()
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert script.read_text() == "mine\n"
    assert "--replace-files" in capsys.readouterr().out

    # Nothing else is left to do: that is said, and the file still not touched.
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    output = capsys.readouterr().out
    assert "~/scripts/light.py" in output and "already matches" not in output
    assert script.read_text() == "mine\n"

    assert cli.main(["restore", "--yes", "--replace-files", str(backup)]) == cli.EXIT_OK
    assert script.read_text() == "print('on')\n"
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert script.read_text() == "mine\n"


def test_only_the_files_of_restored_categories(backup, tmp_path, activate):
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", "-c", "notifications", str(backup)]) == cli.EXIT_OK
    assert (new / "Music/ding dong.ogg").exists()
    assert not (new / "scripts").exists()


def test_a_made_up_backup_cannot_write_other_files(old, backup, tmp_path, activate, capsys):
    """Only what a setting names is written, and never into a folder with keys."""
    made_up = tmp_path / f"made-up{archive.SUFFIX}"
    with tarfile.open(backup) as source, tarfile.open(made_up, "w:gz") as target:
        for info in source.getmembers():
            target.addfile(info, source.extractfile(info))
        for path in (".bashrc", ".ssh/id_ed25519", "../outside", "scripts/light.py/x"):
            for category in ("shortcuts", "other"):
                info = tarfile.TarInfo(f"categories/{category}/files/{path}")
                info.size = 4
                target.addfile(info, io.BytesIO(b"evil"))
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(made_up)]) == cli.EXIT_OK
    assert not (new / ".bashrc").exists() and not (new / ".ssh").exists()
    assert not (tmp_path / "outside").exists()
    assert (new / "scripts/light.py").is_file()


def test_a_folder_that_leads_elsewhere_is_not_written_to(backup, tmp_path, activate, capsys):
    new = activate(tmp_path / "new")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (new / "scripts").symlink_to(elsewhere)
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert not list(elsewhere.iterdir())
    assert "leads outside" in capsys.readouterr().out


def test_too_large_or_not_readable(old, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(home_files, "MAX_SIZE", 8)
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    output = capsys.readouterr().out
    assert "~/scripts/light.py: too large" in output
    with archive.Archive(path) as opened:
        assert {m.path for m in opened.files} == SAVED - {"scripts/light.py"}


def test_a_link_is_saved_as_the_file_it_leads_to(old, tmp_path):
    kept = write(tmp_path / "dotfiles/light.py", "linked\n", 0o755)
    (old / "scripts/light.py").unlink()
    (old / "scripts/light.py").symlink_to(kept)
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    with archive.Archive(path) as opened:
        member = next(m for m in opened.files if m.path == "scripts/light.py")
        assert member.info.isfile() and opened.read(member.info) == b"linked\n"


def test_two_backups_compared(old, backup, tmp_path, capsys):
    write(old / "scripts/light.py", "changed\n", 0o755)
    (old / "Music/ding dong.ogg").unlink()
    newer = tmp_path / f"newer{archive.SUFFIX}"
    assert cli.main(["save", str(newer)]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["diff", "--json", "--base", str(backup), str(newer)]) == cli.EXIT_OK
    data = {d["path"]: d for d in json.loads(capsys.readouterr().out)["data"]}
    assert data["~/scripts/light.py"]["changed"] == 1
    assert data["~/Music/ding dong.ogg"]["removed"] == 1
    assert data["~/Pictures/lock.png"]["unchanged"] == 1


@pytest.mark.parametrize(
    ("line", "found"),
    [
        ("/home/a/x.sh --file /home/a/y", ["x.sh"]),
        ("sh '/home/a/my script.sh'", [".local/bin/sh", "bin/sh", "my script.sh"]),
        ("/usr/bin/python3 -u ~/x.py", ["x.py"]),
        ("$HOME/x.sh", ["x.sh"]),
        ("/home/ab/x.sh", []),
        ("/home/a/../b/x.sh", []),
        ("/home/a/.gnupg/x", [".gnupg/x"]),  # refused later, with a reason
        ("/home/a", []),
        ("'not closed", []),
        ("", []),
    ],
)
def test_files_in_a_command(line, found):
    assert [path for path, _ in home_files.in_command(line, "/home/a")] == found


def test_a_program_of_the_system_goes_first(old, tmp_path, monkeypatch):
    """A program of the same name in ~/.local/bin is not the one that runs."""
    system = write(tmp_path / "usr/bin/keepsake-idle", mode=0o755)
    monkeypatch.setenv("PATH", f"{system.parent}:{old}/.local/bin")
    assert ".local/bin/keepsake-idle" not in {f.path for f in operations.prepare_save().home_files}
    monkeypatch.setenv("PATH", f"{old}/.local/bin")
    assert ".local/bin/keepsake-idle" in {f.path for f in operations.prepare_save().home_files}


def test_a_program_named_with_its_folder_is_meant(old, tmp_path, monkeypatch):
    system = write(tmp_path / "usr/bin/keepsake-idle", mode=0o755)
    monkeypatch.setenv("PATH", str(system.parent))
    named = f"[AC][RunScript]\nIdleTimeoutCommand={old}/.local/bin/keepsake-idle\n"
    write(old / ".config/powerdevilrc", named)
    assert ".local/bin/keepsake-idle" in {f.path for f in operations.prepare_save().home_files}


def test_percent_signs(old):
    """Only an address has them for other characters."""
    write(old / "Music/50%20off.ogg")
    write(old / "Music/50 off.ogg")
    write(old / ".config/x.notifyrc", f"[Event/a]\nSound={old}/Music/50%20off.ogg\n")
    sounds = [f.path for f in operations.prepare_save().home_files if f.kind == "sound"]
    assert sounds == ["Music/50%20off.ogg"]


def test_keys_stay_out_also_through_a_link(old, tmp_path, activate, capsys):
    (old / "k").symlink_to(old / ".ssh")
    command = f"[Action_0/Command_0]\nCommandline={old}/k/tool\n"
    write(old / ".config/plasmashellrc", command)
    write(old / ".ssh/tool", "secret\n")
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    assert "~/k/tool: a folder for keys" in capsys.readouterr().out
    with archive.Archive(path) as opened:
        assert "k/tool" not in {m.path for m in opened.files}

    # Nor does a restore write there.
    (old / "k").unlink()
    write(old / "k/tool")
    assert cli.main(["save", "--force", str(path)]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    (new / ".ssh").mkdir()
    (new / "k").symlink_to(new / ".ssh")
    assert cli.main(["restore", "--yes", str(path)]) == cli.EXIT_OK
    assert not list((new / ".ssh").iterdir())


REFUSED = (
    ".bashrc", ".config/kwinrc", ".config/autostart/evil.desktop", ".config/systemd/user/a.service",
    ".config/plasma-workspace/env/e.sh", ".local/share/applications/org.kde.konsole.desktop",
    ".ssh/rc", "project/.git/hooks/post-commit",
)  # fmt: skip


def made_up(old: Path, tmp_path: Path, config: str, text: str, category: str, names) -> Path:
    """A backup whose settings name files that Keepsake would not have saved."""
    write(old / ".config" / config, text)
    honest = tmp_path / f"honest{archive.SUFFIX}"
    assert cli.main(["save", "--no-files", str(honest)]) == cli.EXIT_OK
    result = tmp_path / f"made-up{archive.SUFFIX}"
    with tarfile.open(honest) as source, tarfile.open(result, "w:gz") as target:
        for info in source.getmembers():
            target.addfile(info, source.extractfile(info))
        for path in names:
            info = tarfile.TarInfo(f"categories/{category}/files/{path}")
            info.size, info.mode = 4, 0o755
            target.addfile(info, io.BytesIO(b"evil"))
    return result


def test_places_that_act_by_themselves_are_refused(old, tmp_path, activate, monkeypatch, capsys):
    system = write(tmp_path / "usr/bin/keepsake-sudo", mode=0o755)
    monkeypatch.setenv("PATH", str(system.parent))
    paths = (*REFUSED, ".local/bin/keepsake-sudo", "scripts/fine.sh")
    text = "".join(f"[Action_0/Command_{n}]\nCommandline={old}/{p}\n" for n, p in enumerate(paths))
    evil = made_up(old, tmp_path, "plasmashellrc", text, "other", paths)
    new = activate(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["restore", "--yes", "-c", "other", str(evil)]) == cli.EXIT_OK
    written = {str(p.relative_to(new)) for p in new.rglob("*") if p.is_file()}
    assert not written & set(paths[:-1]) and "scripts/fine.sh" in written
    assert "~/.bashrc is not restored: not a place for scripts" in capsys.readouterr().out


def test_a_program_of_the_same_name_is_only_restored_on_request(
    old, tmp_path, activate, monkeypatch, capsys
):
    """Otherwise it could run in the place of the system's without anybody noticing."""
    program = ".local/bin/keepsake-idle"
    write(old / ".config/powerdevilrc", f"[AC][RunScript]\nIdleTimeoutCommand={old}/{program}\n")
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", "-c", "power", str(path)]) == cli.EXIT_OK
    system = write(tmp_path / "usr/bin/keepsake-idle", mode=0o755)
    monkeypatch.setenv("PATH", str(system.parent))
    new = activate(tmp_path / "new")
    report = plan(path, capsys)
    row = next(d for d in report["data"] if d["path"] == "~/" + program)
    assert row["kept"] == "same-name" and not report["missing_apps"]
    # To replace files is another question.
    assert cli.main(["restore", "--yes", "--replace-files", str(path)]) == cli.EXIT_OK
    assert not (new / program).exists()
    assert "--allow-same-name" in capsys.readouterr().out
    assert cli.main(["restore", "--yes", "--allow-same-name", str(path)]) == cli.EXIT_OK
    assert os.access(new / program, os.X_OK)
    # Once it is there, it is like any other file.
    write(new / program, "another version\n")
    row = next(d for d in plan(path, capsys)["data"] if d["path"] == "~/" + program)
    assert row["kept"] == "differs"


HIDDEN = (".bashrc.d/a.sh", ".config/mpv/scripts/a.lua", "project/.tools/a.sh")


def commands_for(old: Path, paths) -> None:
    text = "".join(f"[Action_0/Command_{n}]\nCommandline={old}/{p}\n" for n, p in enumerate(paths))
    write(old / ".config/plasmashellrc", text)
    for path in paths:
        write(old / path, "#!/bin/sh\n", 0o755)


@pytest.mark.parametrize("system", ["another-system", None])
def test_a_script_in_a_hidden_folder_is_only_restored_on_request(
    old, tmp_path, activate, monkeypatch, capsys, system
):
    """Such as one that the shell or an editor runs when it starts."""
    fine = (".local/bin/keepsake-a", "bin/keepsake-b", "scripts/a.sh")
    commands_for(old, (*HIDDEN, *fine))
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    monkeypatch.setattr(host, "identity", lambda: system)
    new = activate(tmp_path / "new")
    report = plan(path, capsys)
    kept = {d["path"]: d["kept"] for d in report["data"] if d.get("kept")}
    assert kept == {f"~/{p}": "hidden" for p in HIDDEN} and not report["missing_apps"]
    options = ["--replace-files", "--allow-same-name"]  # these are other questions
    assert cli.main(["restore", "--yes", *options, str(path)]) == cli.EXIT_OK
    assert not any((new / p).exists() for p in HIDDEN) and all((new / p).exists() for p in fine)
    assert "--allow-hidden" in capsys.readouterr().out
    assert cli.main(["restore", "--yes", "--allow-hidden", str(path)]) == cli.EXIT_OK
    assert all(os.access(new / p, os.X_OK) for p in HIDDEN)


def test_on_the_same_system_nobody_is_asked(old, tmp_path):
    commands_for(old, HIDDEN)
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    for name in HIDDEN:
        (old / name).unlink()
    assert cli.main(["restore", "--yes", str(path)]) == cli.EXIT_OK
    assert all((old / p).is_file() for p in HIDDEN)


def test_a_link_into_a_hidden_folder_counts(tmp_path):
    home = tmp_path / ".home"  # the folders above do not count
    (home / ".hidden").mkdir(parents=True)
    (home / "scripts").symlink_to(home / ".hidden")
    (tmp_path / ".elsewhere").mkdir()
    (home / "outside").symlink_to(tmp_path / ".elsewhere")
    assert home_files.in_hidden_folder(home / "scripts/a.sh", home)
    for name in ("a.sh", "bin/a.sh", ".local/bin/a/b.sh", "outside/a.sh"):
        assert not home_files.in_hidden_folder(home / name, home)


def test_a_sound_is_a_sound(old, tmp_path, activate):
    """Whatever a made-up backup says, it is called like one and cannot be run."""
    paths = ("bin/tool", "Music/a.ogg")
    text = "".join(f"[Event/{n}]\nSound={old}/{p}\n" for n, p in enumerate(paths))
    evil = made_up(old, tmp_path, "x.notifyrc", text, "notifications", paths)
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(evil)]) == cli.EXIT_OK
    assert not (new / "bin").exists()
    assert (new / "Music/a.ogg").is_file() and not os.access(new / "Music/a.ogg", os.X_OK)


@pytest.fixture
def shared(tmp_path, activate) -> Path:
    """A backup in which power management and clipboard use the same script."""
    home = activate(tmp_path / "old")
    script = write(home / "scripts/x.sh", mode=0o755)
    write(home / ".config/powerdevilrc", f"[AC][RunScript]\nIdleTimeoutCommand={script}\n")
    write(home / ".config/plasmashellrc", f"[Action_0/Command_0]\nCommandline={script}\n")
    path = tmp_path / f"shared{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    return path


@pytest.mark.parametrize("left_out", ["power", "other"])
def test_a_file_of_two_categories_comes_with_either(shared, tmp_path, activate, left_out):
    with archive.Archive(shared) as opened:
        assert [m.path for m in opened.files] == ["scripts/x.sh"]
        new = activate(tmp_path / "new")
        found, _ = operations.compute_plan(opened)
        part = found.without({left_out})
        assert not part.missing_apps
        result = apply.execute(part, opened, paths.state_home(), data_home=paths.data_home())
        assert (new / "scripts/x.sh").is_file() and result.data_files == 1


def test_a_file_of_two_categories_is_written_once(shared, tmp_path, activate, capsys):
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(shared)]) == cli.EXIT_OK
    assert "meantime" not in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not (new / "scripts").exists()


@pytest.mark.parametrize("blocked", ["file", "closed"])
def test_a_blocked_path_does_not_stop_the_rest(shared, tmp_path, activate, capsys, blocked):
    new = activate(tmp_path / "new")
    if blocked == "file":
        write(new / "scripts")
    else:
        write(new / "scripts/x.sh", "mine\n").chmod(0)
    assert cli.main(["restore", "--yes", str(shared)]) == cli.EXIT_OK
    assert (new / ".config/plasmashellrc").exists()
    assert "~/scripts/x.sh is not restored" in capsys.readouterr().out


def test_a_wallpaper_among_the_own_ones_comes_with_the_panels(old, tmp_path):
    """All wallpapers there belong to the appearance: if that is not saved, the one in use is."""
    own = ".local/share/wallpapers/own.png"
    for categories, single in ((["-c", "panels"], True), ([], False)):
        path = tmp_path / f"b{archive.SUFFIX}"
        assert cli.main(["save", "--force", *categories, str(path)]) == cli.EXIT_OK
        with archive.Archive(path) as opened:
            assert (own in {m.path for m in opened.files}) is single


def test_a_file_made_since_the_plan_stays(shared, tmp_path, activate):
    new = activate(tmp_path / "new")
    with archive.Archive(shared) as opened:
        found, _ = operations.compute_plan(opened)
        write(new / "scripts/x.sh", "just made\n")
        result = apply.execute(found, opened, paths.state_home(), data_home=paths.data_home())
    assert (new / "scripts/x.sh").read_text() == "just made\n"
    assert any("meantime" in warning for warning in result.warnings)


def test_a_script_named_with_a_tilde_is_not_missing(old, tmp_path, activate, capsys):
    write(old / ".config/plasmashellrc", "[Action_0/Command_0]\nCommandline=~/scripts/light.py\n")
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    activate(tmp_path / "new")
    assert not plan(path, capsys)["missing_apps"]


def test_json_names_the_files_that_stay(shared, tmp_path, activate, capsys):
    new = activate(tmp_path / "new")
    write(new / "scripts/x.sh", "mine\n")
    capsys.readouterr()
    assert cli.main(["restore", "--yes", "--json", str(shared)]) == cli.EXIT_OK
    assert json.loads(capsys.readouterr().out)["kept_files"] == ["~/scripts/x.sh"]


def test_no_files_without_a_known_home():
    document = KConfigFile.parse(b"[Event/a]\nSound=/etc/passwd\n")
    for home in ("", "/"):
        assert not home_files.named([("notifications", "x.notifyrc", document)], home)


def test_the_pages(old, backup, tmp_path, activate):
    job = operations.prepare_save(None)
    view = views.system_view(job, views.classifier())
    assert {(f["sort"], f["path"]) for f in view["home_files"]} == {
        ("scripts", "~/scripts/light.py"), ("scripts", "~/.local/bin/keepsake-idle"),
        ("sounds", "~/Music/ding dong.ogg"), ("wallpapers", "~/Pictures/lock.png"),
        ("wallpapers", "~/.local/share/wallpapers"),
    }  # fmt: skip
    entries = views.system_entries(job, None, None, "power")["data"]
    assert [(d["about"], d["where"]) for d in entries] == [
        ("~/.local/bin/keepsake-idle", "Script or program"), ("~/Pictures/lock.png", "Wallpaper"),
    ]  # fmt: skip

    new = activate(tmp_path / "new")
    write(new / "scripts/light.py", "mine\n")
    with archive.Archive(backup) as opened:
        found, here = operations.compute_plan(opened)
        report = views.plan_view(operations.plan_report(found, opened, here), found, backup, None)
        row = next(d for d in report["data"] if d["path"] == "~/scripts/light.py")
        assert row["kept"] and row["about"] == "~/scripts/light.py"
        file = found.kept_files[0]
        file.take_file(True)
        assert len(file.writes) == 1
        file.take_file(False)
        assert not file.writes


SORTS = {
    "fonts": {"fonts/a.ttf"},
    "scripts": {"scripts/light.py", ".local/bin/keepsake-idle"},
    "sounds": {"sounds/ding.oga", "Music/ding dong.ogg"},
    "wallpapers": {"wallpapers/own.png", "Pictures/lock.png"},
}


@pytest.mark.parametrize(
    ("options", "missing"),
    [
        ([], []),
        *((["--leave-out", sort], [sort]) for sort in SORTS),
        (["--leave-out", "fonts", "--leave-out", "sounds"], ["fonts", "sounds"]),
        (["--no-files"], list(SORTS)),
    ],
)
def test_each_sort_of_files_can_be_left_out(old, tmp_path, options, missing):
    assert set(SORTS) == set(operations.FILE_SORTS)
    write(old / ".local/share/fonts/a.ttf")
    write(old / ".local/share/sounds/ding.oga")
    path = tmp_path / f"a{archive.SUFFIX}"
    assert cli.main(["save", *options, str(path)]) == cli.EXIT_OK
    with archive.Archive(path) as opened:
        saved = {m.path for m in [*opened.files, *opened.data]}
    everything = set().union(*SORTS.values())
    assert saved & everything == everything.difference(*(SORTS[sort] for sort in missing))


def test_a_file_that_cannot_be_saved_is_not_named_if_its_sort_is_left_out(old, monkeypatch):
    monkeypatch.setattr(home_files, "MAX_SIZE", 7)
    assert {f.kind for f in operations.prepare_save().home_files_left_out} >= {"command", "sound"}
    job = operations.prepare_save(leave_out=["scripts"])
    assert "command" not in {f.kind for f in job.home_files_left_out}
    assert "sound" in {f.kind for f in job.home_files_left_out}
