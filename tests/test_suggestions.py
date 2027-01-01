"""What Keepsake suggests to add to the backup."""

import json
from pathlib import Path

import pytest

from keepsake import (
    added_files,
    archive,
    cli,
    host,
    kcm_sources,
    kwin_addons,
    operations,
    search_plugins,
    suggestions,
    views,
)
from keepsake.manifest import load_builtin
from keepsake.store import StoreItem

INPUTACTIONS = suggestions.KNOWN[0]
is_installed = suggestions.is_installed  # before the tests replace it


def write(path: Path, text: str = "content\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return activate(tmp_path / "home")


def run(*arguments: str, code: int = cli.EXIT_OK) -> None:
    assert cli.main(list(arguments)) == code


def find(home: Path, *items: StoreItem) -> dict[str, str]:
    return {s.path: s.reason for s in suggestions.find(home / ".config", home, items)}


def entry(*installed: str) -> StoreItem:
    return StoreItem("krunner.knsrc", "api.kde-look.org", "1", "Notes", installed=installed)


def test_known_programs_only_if_installed(home, monkeypatch):
    write(home / ".config/inputactions/config.yaml")
    write(home / ".config/unknown/config.yaml")
    assert find(home) == {".config/inputactions": "Settings of InputActions"}
    monkeypatch.setattr(suggestions, "is_installed", lambda _known: False)
    assert find(home) == {}


def test_what_is_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(kcm_sources, "plugin_folders", lambda _root: [tmp_path])
    monkeypatch.setattr(suggestions.shutil, "which", lambda name: None)
    assert not any(map(is_installed, suggestions.KNOWN))
    write(tmp_path / "kwin/effects/plugins/kwin_gestures.so")
    assert [k for k in suggestions.KNOWN if is_installed(k)] == [INPUTACTIONS]
    monkeypatch.setattr(suggestions.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert all(map(is_installed, suggestions.KNOWN))


def test_named_like_a_plugin(home, monkeypatch):
    monkeypatch.setattr(
        search_plugins, "read", lambda: {"krunner-vault": {"": "Vault"}, "bare": {}}
    )
    module = kcm_sources.Module(names={"": "Idle"})
    monkeypatch.setattr(
        kwin_addons, "read", lambda: {"Idle_Effect": kwin_addons.Addon(module, "page")}
    )
    for name in ("krunner_vault/config", "idle-effectrc", "bare.json", "krunner-vault-old/a"):
        write(home / ".config" / name)
    assert find(home) == {
        ".config/bare.json": "Has the name of a plugin: bare",
        ".config/idle-effectrc": "Has the name of a plugin: Idle",
        ".config/krunner_vault": "Has the name of a plugin: Vault",
    }


@pytest.mark.parametrize(
    "text",
    [
        "cp a ~/.config/notes/config",
        'mkdir -p "$HOME/.config/notes"',
        'mkdir -p "$HOME"/.config/notes',
        "cd ${HOME}/.config/notes",
        "cd $XDG_CONFIG_HOME/notes",
        'cd "${XDG_CONFIG_HOME}/notes"',
        'D="${XDG_CONFIG_HOME:-$HOME/.config}/notes"',
        'D="${XDG_CONFIG_HOME:-${HOME}/.config}/notes"',
    ],
)
def test_named_by_an_installer(home, text):
    write(home / ".config/notes/config")
    write(home / "src/notes/install.sh", f"#!/bin/sh\n{text}\n")
    assert find(home, entry("src/notes")) == {".config/notes": "Used by Notes from the KDE Store"}


def test_not_what_installers_make_again(home):
    for name in ("systemd/user/notes.service", "autostart/notes.desktop", "$NAME/a", "notes/a"):
        write(home / ".config" / name)
    script = "cp x ~/.config/systemd/user\ncp y ~/.config/autostart/\ncp z ~/.config/$NAME/a\n"
    write(home / "src/notes/install.sh", script + "cp w ~/.config/gone/a\n")
    write(home / "src/notes/README.md", "~/.config/notes")
    write(home / "src/notes/sub/install", "\0 ~/.config/notes")
    write(home / "src/notes/big-install", "~/.config/notes" + " " * suggestions.LARGEST)
    assert find(home, entry("src/notes", "src/gone")) == {
        ".config/systemd/user": "Services and timers of your own"
    }


def test_units_of_the_users_own(home, tmp_path):
    """Turning on one of the system makes links, also directly in the folder (``Alias=``)."""
    units = home / ".config/systemd/user"
    (units / "default.target.wants").mkdir(parents=True)
    system = write(tmp_path / "usr/lib/systemd/user/sync.service")
    for place in ("default.target.wants/sync.service", "alias.service"):
        (units / place).symlink_to(system)
    (units / "masked.service").symlink_to("/dev/null")
    (units / "gone.service").symlink_to(home / "gone.service")
    write(units / "notes.txt")
    assert find(home) == {}
    (units / "mine.timer").symlink_to(write(home / "project/mine.timer"))
    assert find(home) == {".config/systemd/user": "Services and timers of your own"}


def test_scripts_of_the_users_own(home, tmp_path):
    folder = home / ".local/bin"
    program = write(folder / "program", "\x7fELF")
    by_pip = write(
        folder / "tool",
        "#!/usr/bin/python3\nimport re\nimport sys\nfrom tool import main\n"
        "if __name__ == '__main__':\n    sys.argv[0] = re.sub('x', '', sys.argv[0])\n",
    )
    script = write(folder / "mine", "#!/bin/sh\n")
    for path in (program, by_pip):
        path.chmod(0o755)
    (folder / "gone").symlink_to("nowhere")
    (folder / "folder").mkdir()
    assert find(home) == {}  # it cannot be run
    script.chmod(0o755)
    assert find(home) == {".local/bin": "Scripts of your own"}
    assert [s.path for s in suggestions.find(tmp_path / "elsewhere", home, [])] == [".local/bin"]


def test_settings_outside_of_the_home_folder(home, tmp_path):
    write(tmp_path / "elsewhere/inputactions/config.yaml")
    assert suggestions.find(tmp_path / "elsewhere", home, []) == []


def test_not_what_is_saved_anyway(home, monkeypatch):
    monkeypatch.setattr(search_plugins, "read", lambda: {"klipper": {"": "A"}, "none": {"": "B"}})
    write(home / ".config/klipperrc", "[General]\nMaxClipItems=5\n")
    (home / ".config/none").mkdir()
    assert len(find(home)) == 2
    assert operations.suggested(load_builtin(6)) == []


def test_listed_until_added(home, capsys):
    write(home / ".config/inputactions/config.yaml")
    run("files", "list")
    said = capsys.readouterr().out
    assert "~/.config/inputactions: 1 file, 8 B. Settings of InputActions" in said
    assert added_files.listed(home / ".config") == []
    run("files", "list", "--json")
    (row,) = json.loads(capsys.readouterr().out)["suggested"]
    assert (row["path"], row["reason"]) == (".config/inputactions", "Settings of InputActions")
    run("files", "add", "~/.config/inputactions")
    capsys.readouterr()
    run("files", "list", "--json")
    assert json.loads(capsys.readouterr().out)["suggested"] == []


def test_for_the_window(home):
    write(home / ".config/inputactions/config.yaml")
    (row,) = views.suggested_rows(load_builtin(6))
    assert (row["path"], row["reason"]) == ("~/.config/inputactions", "Settings of InputActions")


def test_a_missing_program_is_named(home, tmp_path, activate, monkeypatch, capsys):
    write(home / ".config/inputactions/config.yaml")
    write(home / ".config/other/a")
    write(home / ".config/klipperrc", "[General]\nMaxClipItems=5\n")
    run("files", "add", "~/.config/inputactions/config.yaml", "~/.config/other")
    backup = tmp_path / f"b{archive.SUFFIX}"
    run("save", str(backup))
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    activate(tmp_path / "new")
    capsys.readouterr()
    run("restore", "-n", str(backup))
    assert "not installed" not in capsys.readouterr().out
    monkeypatch.setattr(suggestions, "is_installed", lambda _known: False)
    run("restore", "-n", str(backup))
    assert capsys.readouterr().out.count("InputActions is not installed here") == 1
    run("restore", "--yes", "--all-added", str(backup))
    capsys.readouterr()
    run("files", "list")
    assert capsys.readouterr().out.count("InputActions is not installed here") == 1
