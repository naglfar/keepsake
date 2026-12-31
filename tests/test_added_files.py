"""Files and folders the user has added to the backup."""

import io
import json
import os
import socket
import tarfile
from pathlib import Path

import pytest

from keepsake import added_files, archive, backup_folder, cli, host, operations, paths, views
from keepsake import compare as comparing
from keepsake.manifest import load_builtin


def write(path: Path, text: str = "content\n", mode: int = 0o644) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    return path


@pytest.fixture
def old(tmp_path, activate) -> Path:
    home = activate(tmp_path / "old")
    write(home / ".config/klipperrc", "[General]\nMaxClipItems=50\n")
    write(home / ".config/runner/config", "limit = 5\n", 0o600)
    write(home / ".config/runner/presets/my mouse/default.json", "{}\n")
    return home


def run(*arguments: str, code: int = cli.EXIT_OK) -> None:
    assert cli.main(list(arguments)) == code


def add(*files: str) -> None:
    run("files", "add", "--yes", *files)


@pytest.fixture
def save(tmp_path):
    def save(name: str = "b", *options: str) -> Path:
        path = tmp_path / f"{name}{archive.SUFFIX}"
        run("save", *options, str(path))
        return path

    return save


@pytest.fixture
def new(tmp_path, activate, monkeypatch):
    """Switch to a new system."""

    def new(*, same: bool = False) -> Path:
        if not same:
            monkeypatch.setattr(host, "identity", lambda: "another-system")
        return activate(tmp_path / "new")

    return new


def report(capsys, *arguments: str) -> dict:
    capsys.readouterr()
    run(arguments[0], "--json", *arguments[1:])
    return json.loads(capsys.readouterr().out)


def answers(monkeypatch, *given: str) -> list[str]:
    """Answer questions in a terminal; returns those that are asked."""
    asked: list[str] = []
    left = list(given)

    def answer(question: str = "") -> str:
        asked.append(question)
        return left.pop(0)

    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    return asked


def made_up(path: Path, home: Path, added: list[dict], members: list) -> Path:
    """A backup nobody has made with Keepsake: ``members`` are a name and a text, None for a
    folder, or a tuple with where a link leads."""
    meta = {"format": 1, "home": str(home), "plasma": "6.8.4", "manifest": 6, "added": added}
    with tarfile.open(path, "w:gz") as tar:
        for name, content in [("keepsake.json", json.dumps(meta)), *members]:
            info = tarfile.TarInfo(name)
            data = b""
            if content is None:
                info.type, info.mode = tarfile.DIRTYPE, 0o755
            elif isinstance(content, tuple):
                info.type, info.linkname = tarfile.SYMTYPE, content[0]
            else:
                data = content.encode()
                info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


# -- the list -----------------------------------------------------------------------------


def test_add_list_and_remove(old, capsys, monkeypatch):
    monkeypatch.chdir(old / ".config")
    add("runner", "~/.config/runner/../runner")
    assert added_files.listed(old / ".config") == [".config/runner"]
    (entry,) = listing(capsys)
    assert (entry["path"], entry["files"], entry["sort"]) == (".config/runner", 2, "plain")
    run("files", "remove", "runner")
    assert added_files.listed(old / ".config") == []
    assert (old / ".config/runner/config").is_file()
    run("files", "remove", "runner", code=cli.EXIT_ERROR)


def listing(capsys) -> list[dict]:
    capsys.readouterr()
    run("files", "list", "--json")
    return json.loads(capsys.readouterr().out)["files"]


def test_a_folder_takes_the_place_of_what_is_in_it(old):
    add("~/.config/runner/config")
    add("~/.config/runner")
    assert added_files.listed(old / ".config") == [".config/runner"]
    add("~/.config/runner/config")
    assert added_files.listed(old / ".config") == [".config/runner"]


@pytest.mark.parametrize(
    ("path", "reason"),
    [("~", "all programs"), ("~/.config", "all programs"), ("~/.local", "all programs"),
     ("~/.local/share", "all programs"), ("~/.local/state", "all programs"),
     ("~/link", "all programs"), ("/etc", "not in your home folder"), ("~/gone", "not exist"),
     ("~/.config/keepsake", "belongs to Keepsake"),
     ("~/.local/state/keepsake/backups", "belongs to Keepsake"),
     ("~/.config/klipperrc", "already saves it"), ("~/b.keepsake.tar.gz", "is a backup itself"),
     ("~/.config/empty", "empty")],
)  # fmt: skip
def test_what_cannot_be_added(old, path, reason, capsys):
    (old / "link").symlink_to(old / ".config")
    (old / ".config/empty").mkdir()
    write(old / ".local/state/keepsake/backups/x")
    write(old / ".local/share/x")
    write(old / ".config/keepsake/x")
    write(old / "b.keepsake.tar.gz")
    run("files", "add", "--yes", path, code=cli.EXIT_ERROR)
    assert reason in capsys.readouterr().err
    assert added_files.listed(old / ".config") == []


def test_what_can_be_added_is_if_others_cannot(old, capsys):
    write(old / "notes")
    write(old / "more")
    add("~/more")
    given = ("~/.config/klipperrc", "~/notes", "~/.config", "/etc", "~/gone", "~/more")
    run("files", "add", "--yes", *given, code=cli.EXIT_ERROR)
    assert added_files.listed(old / ".config") == ["more", "notes"]
    said = capsys.readouterr()
    for path in ("~/.config/klipperrc", "~/.config cannot", "/etc", "~/gone"):
        assert path in said.err
    assert "~/more is added already\n" in said.out and "Added." in said.out


def test_a_file_and_its_folder_at_once(old):
    add("~/.config/runner/config", "~/.config/runner")
    assert added_files.listed(old / ".config") == [".config/runner"]


def test_a_list_edited_by_hand(old):
    write(old / ".config/keepsake/files.json", '{"files": ["a/b", "a", "ab"]}')
    assert added_files.listed(old / ".config") == ["a", "ab"]


def test_a_name_that_is_not_utf8(old, save, new):
    name = os.fsdecode(b"na\xffme")
    write(old / name)
    add(f"~/{name}")
    assert added_files.listed(old / ".config") == [name]
    run("files", "list")
    backup = save()
    home = new(same=True)
    run("restore", "--yes", str(backup))
    assert (home / name).read_text() == "content\n"
    run("files", "remove", f"~/{name}")
    assert added_files.listed(home / ".config") == []


def test_a_damaged_list_is_not_taken_as_empty(old, tmp_path, capsys):
    for text in ("{", '{"files": ["../x"]}', "[]", '{"files": [1]}'):
        write(old / ".config/keepsake/files.json", text)
        run("save", str(tmp_path / "x"), code=cli.EXIT_ERROR)
        assert "damaged" in capsys.readouterr().err
    assert not list(tmp_path.glob("x*"))


@pytest.mark.parametrize(
    ("path", "sort"),
    [(".ssh", "keys"), (".ssh/config", "keys"), (".bashrc", "runs"), ("bin", "runs"),
     (".config/systemd/user", "runs"), (".config/kdeconnect", "keys"), (".config/x", "plain"),
     (".program/", "plain"), ("Documents/x", "plain"), ("to-keys/id", "keys")],
)  # fmt: skip
def test_how_careful_to_be(old, path, sort):
    (old / ".ssh").mkdir()
    (old / "to-keys").symlink_to(old / ".ssh")
    folder = path.endswith("/")
    assert sort_of(path.rstrip("/"), old, folder) == sort


def sort_of(path: str, home: Path, folder: bool, config: str = ".config") -> str:
    data = home / ".local/share"
    return added_files.sort_of(path, home, home / config, data, folder=folder)


def test_keys_where_settings_are_in_another_place(old, save, new, monkeypatch):
    assert sort_of("cfg/kdeconnect", old, True, "cfg") == "keys"
    assert sort_of("cfg/systemd", old, True, "cfg") == "runs"
    assert sort_of("cfg/x", old, True, "cfg") == "plain"
    # Also when restoring, by where they are on this system.
    write(old / "cfg/kdeconnect/privateKey.pem")
    add("~/cfg/kdeconnect")
    backup = save()
    home = new(same=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "cfg"))
    run("restore", "--yes", "--all-added", str(backup))
    assert not (home / "cfg/kdeconnect").exists()


def test_keys_are_only_added_with_consent(old, monkeypatch, capsys):
    write(old / ".ssh/id", "secret\n", 0o600)
    run("files", "add", "~/.ssh", code=cli.EXIT_ERROR)  # no terminal
    asked = answers(monkeypatch, "n", "y")
    run("files", "add", "~/.ssh")
    assert added_files.listed(old / ".config") == []
    run("files", "add", "~/.ssh")
    assert added_files.listed(old / ".config") == [".ssh"]
    assert len(asked) == 2 and "not encrypted" in capsys.readouterr().out


def test_a_large_folder_is_asked_about(old, monkeypatch):
    monkeypatch.setattr(added_files, "LARGE", 5)
    asked = answers(monkeypatch, "n")
    run("files", "add", "~/.config/runner")
    assert len(asked) == 1 and added_files.listed(old / ".config") == []


# -- what Keepsake looks after ------------------------------------------------------------


def test_files_keepsake_saves_are_left_out_of_a_folder(old, save, capsys):
    write(old / ".config/gtk-3.0/settings.ini", "[Settings]\ngtk-theme-name=Adwaita\n")
    write(old / ".config/gtk-3.0/gtk.css", "* {}\n")
    add("~/.config/gtk-3.0")
    (entry,) = listing(capsys)
    assert entry["covered"] == [{"path": "settings.ini", "by": "Appearance"}]
    for options in ((), ("--leave-out", "fonts")):
        with archive.Archive(save(f"b{len(options)}", *options)) as opened:
            (added,) = opened.added
            assert [m.path for m in added.members] == [
                ".config/gtk-3.0",
                ".config/gtk-3.0/gtk.css",
            ]


def test_a_link_to_what_keepsake_saves(old, capsys):
    write(old / ".config/gtk-3.0/settings.ini", "[Settings]\n")
    write(old / ".config/gtk-3.0/gtk.css", "* {}\n")
    (old / "gtk").symlink_to(old / ".config/gtk-3.0")
    (old / "klip").symlink_to(old / ".config/klipperrc")
    run("files", "add", "--yes", "~/klip", code=cli.EXIT_ERROR)
    add("~/gtk")
    (entry,) = listing(capsys)
    assert entry["covered"] == [{"path": "settings.ini", "by": "Appearance"}]
    assert entry["files"] == 1


def covered(home: Path) -> added_files.Covered:
    return added_files.Covered(
        load_builtin(6), home / ".config", home / ".local/share", home, [home / "system"]
    )


@pytest.mark.parametrize(
    ("path", "by"),
    [(".config/kwinrc", "Appearance"), (".config/mine.notifyrc", "Notifications"),
     (".config/kconf_updaterc", "Plasma, only for this system"),
     (".local/share/color-schemes/Mine.colors", "Appearance"),
     (".config/fcitx5/profile", "Keyboard and mouse"), (".config/fcitx5/other", None),
     (".config/kdeconnect/privateKey.pem", None), (".config/runner/config", None),
     (".config/autostart/mine.desktop", "Programs and autostart"),
     ("dotfiles/kwinrc", "Appearance"), ("dotfiles/schemes/A.colors", "Appearance"),
     ("dotfiles/other", None)],
)  # fmt: skip
def test_what_keepsake_looks_after(old, path, by):
    write(old / ".config/autostart/mine.desktop", "[Desktop Entry]\nExec=x\n")
    write(old / "dotfiles/kwinrc")
    write(old / "dotfiles/schemes/A.colors")
    (old / ".config/kwinrc").symlink_to(old / "dotfiles/kwinrc")
    (old / ".local/share/color-schemes").symlink_to(old / "dotfiles/schemes")
    assert covered(old).by(old / path) == by


# -- saving -------------------------------------------------------------------------------


def test_saved_as_it_is(old, save):
    folder = old / ".config/runner"
    (folder / "empty").mkdir()
    (folder / "service").symlink_to("/usr/lib/systemd/user/x.service")
    write(folder / "old.keepsake.tar.gz")
    with socket.socket(socket.AF_UNIX) as made:
        os.chdir(folder)  # the path of a socket may not be long
        made.bind("socket")
    add("~/.config/runner")
    with archive.Archive(save()) as opened:
        (entry,) = opened.added
        assert opened.ignored == []
        assert [m.path.removeprefix(".config/runner") for m in entry.members] == [
            "", "/config", "/empty", "/presets", "/service",
            "/presets/my mouse", "/presets/my mouse/default.json",
        ]  # fmt: skip
        assert entry.members[1].info.mode & 0o777 == 0o600


def test_not_with_only_some_categories_or_if_left_out(old, save):
    add("~/.config/runner")
    for number, options in enumerate(
        (("-c", "other"), ("--leave-out", "added"), ("--no-files",)),
    ):
        with archive.Archive(save(f"b{number}", *options)) as opened:
            assert opened.added == []


def test_a_missing_one_is_named_and_the_rest_saved(old, save, capsys):
    write(old / "gone")
    add("~/.config/runner", "~/gone")
    (old / "gone").unlink()
    with archive.Archive(save()) as opened:
        assert [a.path for a in opened.added] == [".config/runner"]
    out = capsys.readouterr().out
    assert "~/gone: does not exist" in out and "~/.config/runner (2 files" in out


def test_a_file_that_vanishes_while_saving(old, tmp_path):
    add("~/.config/runner")
    job = operations.prepare_save()
    (old / ".config/runner/config").unlink()
    write(old / ".config/runner/presets/my mouse/default.json", '{"longer": true}\n')
    operations.write_save(job, tmp_path / "x")
    with archive.Archive(tmp_path / "x") as opened:
        content = opened.read(opened.added[0].members[-1].info)
        assert content == b'{"longer": true}\n' and len(opened.added[0].members) == 4


def test_earlier_versions_pass_over_them(old, save):
    """They skip what is neither in ``categories`` nor in ``store``."""
    add("~/.config/runner")
    with tarfile.open(save()) as tar:
        names = [n for n in tar.getnames() if "runner" in n]
    assert names and all(n.startswith("files/") for n in names)


# -- restoring ----------------------------------------------------------------------------


def test_restored_on_the_same_system_without_asking(old, save, new):
    add("~/.config/runner")
    backup = save()
    home = new(same=True)
    run("restore", "--yes", str(backup))
    assert (home / ".config/runner/config").stat().st_mode & 0o777 == 0o600
    assert (home / ".config/runner/presets/my mouse/default.json").read_text() == "{}\n"
    assert added_files.listed(home / ".config") == [".config/runner"]
    (folder,) = backup_folder.backups(paths.state_home())
    assert backup_folder.source(folder).added == [".config/runner"]


def test_the_comparison_says_what_a_restore_does(old, save, new, capsys):
    write(old / ".ssh/id", "secret\n", 0o600)
    add("~/.config/runner", "~/.ssh")
    backup = save()
    new(same=True)
    for command in (["diff"], ["restore", "--dry-run"]):
        found = report(capsys, *command, str(backup))["added"]
        assert {a["path"]: a["take"] for a in found} == {".config/runner": True, ".ssh": False}
        run(*command, str(backup))
        out = capsys.readouterr().out
        assert "~/.ssh (Holds keys" in out and "~/.config/runner (" not in out


def test_no_folder_is_looked_up_twice(old, save, new, monkeypatch):
    for n in range(50):
        write(old / f".local/share/icons/mine/{n}.svg")
    without = save("without")
    add("~/.config/runner")
    backup = save()
    new(same=True)
    seen: list[str] = []
    real = os.path.realpath
    monkeypatch.setattr(os.path, "realpath", lambda p, **k: seen.append(str(p)) or real(p, **k))
    for path in (without, backup):
        run("diff", str(path))
    assert not [p for p in seen if p.endswith(".svg")]


def test_only_on_request_from_another_system(old, save, new, capsys):
    add("~/.config/runner")
    backup = save()
    home = new()
    found = report(capsys, "restore", "--yes", str(backup))
    assert found["added"] == [".config/runner"] and not (home / ".config/runner").exists()
    run("restore", "--yes", str(backup))
    out = capsys.readouterr().out
    assert "~/.config/runner (from another system)" in out and "Nothing else to restore" in out
    run("restore", "--yes", "--added", "~/.config/runner", str(backup))
    assert (home / ".config/runner/config").is_file()


def differ(home: Path, *, days: int) -> Path:
    """Another version of a file here, that many days newer than now."""
    path = write(home / ".config/runner/config", "limit = 90\n")
    when = path.stat().st_mtime + days * 86400
    os.utime(path, (when, when))
    return path


@pytest.mark.parametrize(("days", "newer"), [(1, 1), (-1, 0)])
def test_what_is_different_here_is_not_replaced_unasked(old, save, new, capsys, days, newer):
    add("~/.config/runner")
    backup = save()
    home = new(same=True)
    config = differ(home, days=days)
    (found,) = report(capsys, "diff", str(backup))["added"]
    assert (found["new"], found["changed"], found["newer_here"]) == (1, 1, newer)
    assert found["asks"]
    assert report(capsys, "restore", "--yes", str(backup))["added"] == [".config/runner"]
    # As a whole or not at all.
    assert config.read_text() == "limit = 90\n"
    assert not (home / ".config/runner/presets").exists()
    run("restore", "--yes", str(backup))
    out = capsys.readouterr().out
    assert "~/.config/runner (1 file is different here" in out
    assert ("1 of them newer here)" in out) == bool(newer)
    run("restore", "--yes", "--added", "~/.config/runner", str(backup))
    assert config.read_text() == "limit = 5\n"
    assert (home / ".config/runner/presets").is_dir()


def test_asked_for_each_that_is_different_here(old, save, new, monkeypatch, capsys):
    write(old / "notes/a", "saved\n")
    write(old / "missing")
    add("~/.config/runner", "~/notes", "~/missing")
    backup = save()
    home = new(same=True)
    config = differ(home, days=1)
    write(home / "notes/a", "changed here\n")
    asked = answers(monkeypatch, "n", "y", "y")
    run("restore", str(backup))
    assert len(asked) == 3 and all("replace what is different here" in a for a in asked[:2])
    assert config.read_text() == "limit = 90\n"
    assert (home / "notes/a").read_text() == "saved\n"
    assert (home / "missing").is_file()
    assert "1 new, 1 changed, 1 of them newer here" in capsys.readouterr().out


def test_different_and_from_another_system(old, save, new, monkeypatch):
    write(old / "notes")
    add("~/.config/runner", "~/notes")
    backup = save()
    home = new()
    config = differ(home, days=1)
    asked = answers(monkeypatch, "y", "n", "y")
    run("restore", str(backup))
    assert len(asked) == 3  # notes, runner, and whether to apply it
    assert (home / "notes").is_file() and config.read_text() == "limit = 90\n"


def test_asked_in_a_terminal(old, save, new, monkeypatch, capsys):
    write(old / ".ssh/id", "secret\n", 0o600)
    (old / ".ssh").chmod(0o700)
    write(old / ".bashrc")
    add("~/.config/runner", "~/.ssh", "~/.bashrc")
    backup = save()
    home = new()
    asked = answers(monkeypatch, "y", "n", "y", "y")
    run("restore", str(backup))
    assert len(asked) == 4
    assert (home / ".config/runner/config").is_file()
    assert not (home / ".bashrc").exists()
    assert (home / ".ssh").stat().st_mode & 0o777 == 0o700
    assert (home / ".ssh/id").stat().st_mode & 0o777 == 0o600
    # All declined, and nothing else to do.
    answers(monkeypatch, "n")
    run("restore", str(backup))
    assert "Nothing was changed" in capsys.readouterr().out


def test_keys_have_to_be_named_also_on_the_same_system(old, save, new):
    write(old / ".ssh/id", "secret\n", 0o600)
    add("~/.config/runner", "~/.ssh")
    backup = save()
    home = new(same=True)
    run("restore", "--yes", "--all-added", str(backup))
    assert (home / ".config/runner").is_dir() and not (home / ".ssh").exists()
    run("restore", "--yes", "--added", str(home / ".ssh"), str(backup))
    assert (home / ".ssh/id").read_text() == "secret\n"


def test_not_wanted_or_not_there(old, save, new):
    add("~/.config/runner")
    backup = save()
    home = new(same=True)
    run("restore", "--yes", "--no-added", str(backup))
    run("restore", "--yes", "-c", "other", str(backup))
    assert not (home / ".config/runner").exists()
    run("restore", "--yes", "--added", "~/x", str(backup), code=cli.EXIT_ERROR)
    run("restore", "--yes", "-c", "other", "--added", "~/.config/runner", str(backup))
    assert (home / ".config/runner").exists()
    run("undo", "--yes")
    assert not (home / ".config/runner").exists()
    run("restore", "--yes", "-c", "other", "--all-added", str(backup))
    assert (home / ".config/runner").exists()


def test_what_is_only_here_stays_and_undo_takes_all_back(old, save, new):
    add("~/.config/runner")
    backup = save()
    home = new(same=True)
    write(home / ".config/runner/config", "limit = 90\n", 0o640)
    write(home / ".config/runner/mine", "mine\n")
    run("restore", "--yes", "--all-added", str(backup))
    assert (home / ".config/runner/config").read_text() == "limit = 5\n"
    assert (home / ".config/runner/mine").read_text() == "mine\n"
    run("undo", "--yes")
    assert (home / ".config/runner/config").read_text() == "limit = 90\n"
    assert (home / ".config/runner/config").stat().st_mode & 0o777 == 0o640
    assert sorted(p.name for p in (home / ".config/runner").iterdir()) == ["config", "mine"]
    assert added_files.listed(home / ".config") == []
    run("undo", "--yes")
    assert (home / ".config/runner/config").read_text() == "limit = 5\n"


def listed(home: Path) -> list[str]:
    return added_files.listed(home / ".config")


def test_what_is_the_same_here_is_put_on_the_list(old, save, new):
    """The next backup would lack it otherwise. Keys only if they are named."""
    write(old / "same.txt")
    write(old / ".ssh/work.conf", mode=0o600)
    add("~/same.txt", "~/.ssh/work.conf")
    backup = save()
    home = new()
    write(home / "same.txt")
    write(home / ".ssh/work.conf", mode=0o600)
    run("restore", "--yes", "--no-added", str(backup))
    assert listed(home) == []
    run("undo", "--yes")
    run("restore", "--yes", str(backup))
    assert listed(home) == ["same.txt"]
    run("undo", "--yes")
    assert (home / "same.txt").exists() and not (home / ".config/keepsake").exists()
    run("restore", "--yes", "--added", "~/.ssh/work.conf", str(backup))
    assert listed(home) == [".ssh/work.conf", "same.txt"]


def test_an_undo_only_takes_off_the_list_what_the_restore_put_there(old, save, new):
    write(old / "docs/a/x")
    add("~/.config/runner", "~/docs/a")
    backup = save()
    home = new(same=True)
    for name in ("mine", "docs/a/y", "later"):
        write(home / name)
    add("~/mine", "~/docs/a/y")
    run("restore", "--yes", str(backup))
    assert listed(home) == [".config/runner", "docs/a", "mine"]  # one stands for those in it
    add("~/later")
    run("undo", "--yes")
    assert listed(home) == ["docs/a/y", "later", "mine"]
    run("files", "remove", "~/mine")
    run("undo", "--yes")  # the restore is back
    assert listed(home) == [".config/runner", "docs/a", "later"]
    run("undo", "--yes")
    assert listed(home) == ["docs/a/y", "later"]


def test_a_folder_added_since_the_restore_stays_on_the_list(old, save, new):
    write(old / "docs/a/x")
    add("~/docs/a")
    backup = save()
    home = new(same=True)
    run("restore", "--yes", str(backup))
    write(home / "docs/z")
    add("~/docs")
    run("undo", "--yes")
    assert listed(home) == ["docs"] and not (home / "docs/a").exists()


@pytest.mark.parametrize("damaged", ["list", "record"])
def test_undo_with_a_damaged_list(old, save, new, capsys, damaged):
    add("~/.config/runner")
    backup = save()
    home = new(same=True)
    run("restore", "--yes", str(backup))
    (folder,) = backup_folder.backups(paths.state_home())
    file = home / ".config/keepsake/files.json" if damaged == "list" else folder / "listed.json"
    file.write_text('{"added": [3]')
    before = (home / ".config/keepsake/files.json").read_text()
    capsys.readouterr()
    run("undo", "--yes")
    said = capsys.readouterr()
    assert "the list of added files stays as it is" in said.out + said.err
    assert not (home / ".config/runner").exists()
    assert (home / ".config/keepsake/files.json").read_text() == before


def test_the_old_home_folder_in_files_is_counted_but_not_changed(old, save, new, capsys):
    text = f"run {old}/bin/x\n"
    write(old / ".config/runner/config", text)
    add("~/.config/runner")
    backup = save()
    home = new()
    (entry,) = report(capsys, "diff", str(backup))["added"]
    assert entry["old_home"] == 1 and entry["asks"] and not entry["take"]
    run("restore", "--yes", "--all-added", str(backup))
    assert (home / ".config/runner/config").read_text() == text


def test_links(old, save, new):
    """Links are saved as such; a single file is written where one leads, as settings are."""
    (old / ".config/runner/unit").symlink_to("/usr/lib/unit")
    write(old / "dotfiles/tool.yaml", "a: 1\n")
    (old / ".config/tool.yaml").symlink_to(old / "dotfiles/tool.yaml")
    add("~/.config/runner", "~/.config/tool.yaml")
    backup = save()
    home = new()
    write(home / "mine/tool.yaml", "a: 20\n")
    (home / ".config/tool.yaml").symlink_to(home / "mine/tool.yaml")
    run("restore", "--yes", "--all-added", str(backup))
    assert os.readlink(home / ".config/runner/unit") == "/usr/lib/unit"
    assert (home / ".config/tool.yaml").is_symlink()
    assert (home / "mine/tool.yaml").read_text() == "a: 1\n"
    run("restore", "--yes", "--all-added", str(backup))


def test_a_script_that_a_setting_uses_may_be_added_as_well(old, save, new):
    write(old / "bin/idle.sh", "#!/bin/sh\n", 0o755)
    write(old / "bin/other.sh", "#!/bin/sh\n", 0o755)
    command = f"[AC][RunScript]\nIdleTimeoutCommand={old}/bin/idle.sh\n"
    write(old / ".config/powerdevilrc", command)
    add("~/bin")
    backup = save()
    home = new()
    run("restore", "--yes", "--added", "~/bin", str(backup))
    assert sorted(p.name for p in (home / "bin").iterdir()) == ["idle.sh", "other.sh"]


# -- made-up backups ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [".config", ".", "", "..", "../x", "/etc", "a/../../x", ".config/keepsake",
     ".local/state/keepsake", "a//b", "./a"],
)  # fmt: skip
def test_places_that_are_never_written(tmp_path, new, path, capsys):
    home = new()
    members = [(f"files/{path}", None), (f"files/{path}/files.json", "x")]
    entries = [{"path": path, "folder": True}]
    backup = made_up(tmp_path / "x.tar.gz", home, entries, members)
    run("restore", "--yes", "--all-added", str(backup))
    assert not any(p.is_file() for p in home.rglob("*"))
    assert not (tmp_path / "x").exists()


def test_nothing_is_written_through_a_link(tmp_path, new):
    """Neither out of the folder, nor into another one that is added."""
    home = new()
    write(home / ".ssh/authorized_keys", "mine\n")
    entries = [
        {"path": ".config/a", "folder": True},
        {"path": ".config/a/out/authorized_keys", "folder": False},
    ]
    members = [
        ("files/.config/a", None),
        ("files/.config/a/out", (str(home / ".ssh"),)),
        ("files/.config/a/out/authorized_keys", "theirs\n"),
        ("files/.config/a/out/new", "theirs\n"),
        ("files/.config/a/good", "good\n"),
    ]
    backup = made_up(tmp_path / "x.tar.gz", home, entries, members)
    run("restore", "--yes", "--all-added", str(backup))
    assert (home / ".config/a/good").is_file()
    assert (home / ".ssh/authorized_keys").read_text() == "mine\n"
    assert not (home / ".ssh/new").exists()


def test_a_link_here_to_keys_counts_as_keys(tmp_path, new):
    home = new()
    write(home / ".ssh/authorized_keys", "mine\n")
    (home / "harmless").symlink_to(home / ".ssh")
    entries = [{"path": "harmless", "folder": True}]
    members = [("files/harmless", None), ("files/harmless/authorized_keys", "theirs\n")]
    backup = made_up(tmp_path / "x.tar.gz", home, entries, members)
    run("restore", "--yes", "--all-added", str(backup))
    assert (home / ".ssh/authorized_keys").read_text() == "mine\n"


def test_a_category_comes_before_an_added_file(tmp_path, new, capsys):
    home = new()
    entries = [{"path": ".config/klipperrc", "folder": False}]
    members = [
        ("files/.config/klipperrc", "[General]\nMaxClipItems=1\n"),
        ("categories/other/config/klipperrc", "[General]\nMaxClipItems=2\n"),
    ]
    backup = made_up(tmp_path / "x.tar.gz", home, entries, members)
    run("restore", "--yes", "--all-added", str(backup))
    assert "MaxClipItems=2" in (home / ".config/klipperrc").read_text()
    assert "~/.config/klipperrc: is restored with its category" in capsys.readouterr().out


def test_not_lost_if_only_a_later_version_looks_after_it(tmp_path, new):
    home = new()
    entries = [{"path": ".config/klipperrc", "folder": False}]
    members = [("files/.config/klipperrc", "[General]\nMaxClipItems=1\n")]
    backup = made_up(tmp_path / "x.tar.gz", home, entries, members)
    run("restore", "--yes", "--all-added", str(backup))
    assert "MaxClipItems=1" in (home / ".config/klipperrc").read_text()


@pytest.mark.parametrize("added", ["x", [1], [{"path": 1, "folder": True}], [{"path": "a"}]])
def test_damaged_metadata_is_refused(tmp_path, new, added):
    backup = made_up(tmp_path / "x.tar.gz", new(), added, [])
    run("diff", str(backup), code=cli.EXIT_ERROR)


# -- comparing, and the window ------------------------------------------------------------


def test_two_backups(old, save, capsys):
    add("~/.config/runner")
    first = save("first")
    write(old / ".config/runner/config", "limit = 60\n")
    write(old / ".config/runner/new")
    (old / ".config/runner/presets/my mouse/default.json").unlink()
    write(old / "notes")
    add("~/notes")
    second = save("second")
    found = {
        a["path"]: a for a in report(capsys, "diff", str(second), "--base", str(first))["added"]
    }
    counts = {p: (a["new"], a["changed"], a["removed"]) for p, a in found.items()}
    assert counts == {".config/runner": (1, 1, 1), "notes": (1, 0, 0)}
    run("diff", str(first), "--base", str(second))
    assert "~/notes: 0 new, 0 changed, 0 unchanged, 1 only in the base" in capsys.readouterr().out


def test_only_removed_files_are_a_difference(old, save, capsys):
    write(old / ".config/runner/more")
    add("~/.config/runner")
    first = save("first")
    (old / ".config/runner/more").unlink()
    second = save("second")
    with archive.Archive(first) as before, archive.Archive(second) as after:
        assert not comparing.compare(after, before).plan.is_empty()
        assert comparing.compare(after, after).plan.is_empty()


def test_the_window_takes_what_needs_no_question(old, save, new):
    write(old / ".ssh/id", "secret\n", 0o600)
    add("~/.config/runner", "~/.ssh")
    backup = save()
    new(same=True)
    with archive.Archive(backup) as opened:
        plan, detected = operations.compute_plan(opened)
        assert not plan.taken  # whoever calls it has to say so
        plan.take_added()
        report = operations.plan_report(plan, opened, detected)
        rows = views.plan_view(report, plan, backup, None)["added"]
    found = {r["shown"]: (r["take"], bool(r["warning"]), r["other_system"]) for r in rows}
    assert found == {"~/.config/runner": (True, False, False), "~/.ssh": (False, True, False)}


def test_what_the_window_says_of_this_system(old):
    write(old / ".bashrc")
    write(old / "gone")
    add("~/.config/runner", "~/.bashrc", "~/gone")
    (old / "gone").unlink()
    job = operations.prepare_save()
    rows = {r["path"]: r for r in views.system_view(job, views.classifier())["added"]}
    assert rows["~/.config/runner"]["files"] == 2 and rows["~/.config/runner"]["folder"]
    assert rows["~/.bashrc"]["warning"] and rows["~/.bashrc"]["asks"]
    assert rows["~/gone"]["problem"] == "does not exist"


def test_the_window_names_them_among_the_restores(old, save, new):
    add("~/.config/runner")
    backup = save()
    new(same=True)
    run("restore", "--yes", str(backup))
    assert "Added files" in views.restores()[0]["areas"]


def test_what_is_never_restored_is_named_in_the_window(tmp_path, new):
    home = new()
    backup = made_up(
        tmp_path / "x.tar.gz",
        home,
        [{"path": ".config", "folder": True}],
        [("files/.config/x", "x")],
    )
    with archive.Archive(backup) as opened:
        plan, detected = operations.compute_plan(opened)
        report = operations.plan_report(plan, opened, detected)
        view = views.plan_view(report, plan, backup, None)
    assert [s["path"] for s in view["added_skipped"]] == ["~/.config"] and not view["added"]
