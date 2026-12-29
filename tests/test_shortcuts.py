"""Restored global shortcuts reach the running session, which would overwrite them."""

import json
import os
from pathlib import Path

import pytest
from shortcut_service import ShortcutService

from keepsake import cli, migrations, session, shortcuts
from keepsake.kconfig import KConfigFile

KONSOLE = "org.kde.konsole.desktop"
DEFAULTS = {
    ("kwin", "Expose"): "Ctrl+F9\tMeta+F9",
    ("kwin", "Walk Through Windows"): "Alt+Tab\tMeta+Tab",
    ("kwin", "Overview"): "Meta+W",
    ("kwin", "Kill Window"): "Meta+Ctrl+Esc",
    ("plasmashell", "next activity"): "Meta+A",
    (KONSOLE, "_launch"): "Ctrl+Alt+T",
}

SAVED = f"""[kwin]
Expose=Meta+X,Ctrl+F9,Fenster zeigen
Kill Window=Meta+W,Meta+Ctrl+Esc,Fenster beenden
Overview=Meta+O,Meta+W,Übersicht
Walk Through Windows=Alt+Tab,Alt+Tab,Fenster wechseln
_k_friendly_name=KWin

[plasmashell]
next activity=Meta+Tab,none,Nächste Aktivität

[{KONSOLE}]
_launch=Meta+Y\\tCtrl+Alt+T,Ctrl+Alt+T,Konsole
"""


def save(tmp_path: Path, activate, text: str = SAVED) -> str:
    old = activate(tmp_path / "old")
    (old / ".config/kglobalshortcutsrc").write_text(text)
    assert cli.main(["save", "--force", "-c", "shortcuts", str(tmp_path / "b")]) == cli.EXIT_OK
    return str(tmp_path / "b.keepsake.tar.gz")


@pytest.fixture
def backup(tmp_path, activate) -> str:
    return save(tmp_path, activate)


@pytest.fixture
def service(backup, tmp_path, activate, monkeypatch) -> ShortcutService:
    """A session of a newer Plasma, in which the user has set one shortcut."""
    config = activate(tmp_path / "new") / ".config"
    (config / "kglobalshortcutsrc").write_text("[kwin]\nExpose=Meta+E,Ctrl+F9\\tMeta+F9,Expose\n")
    running = ShortcutService(monkeypatch, config, DEFAULTS)
    running.write()
    return running


def test_restored_shortcuts_stay_restored(service, backup, capsys):
    before = dict(service.keys)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Global shortcuts" not in out  # nothing about a new login

    for _ in range(2):  # in use at once, and the same after a new login
        assert service.now("kwin", "Expose") == "Meta+X"
        assert service.now("kwin", "Kill Window") == "Meta+W"  # was Overview's here
        assert service.now("kwin", "Overview") == "Meta+O"
        assert service.now(KONSOLE, "_launch") == "Ctrl+Alt+T\tMeta+Y"
        # Defaults stay those of the newer Plasma.
        assert service.now("kwin", "Walk Through Windows") == "Alt+Tab\tMeta+Tab"
        assert service.now("plasmashell", "next activity") == "Meta+A"
        service.write()
        service.log_in()

    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    for _ in range(2):
        assert service.keys == before
        service.write()
        service.log_in()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert service.now("kwin", "Expose") == "Meta+X"


def test_a_key_of_a_new_default_goes_to_the_users_shortcut(tmp_path, activate, monkeypatch, capsys):
    backup = save(tmp_path, activate, "[kwin]\nExpose=Meta+A,Ctrl+F9,Fenster zeigen\n")
    config = activate(tmp_path / "new") / ".config"
    service = ShortcutService(monkeypatch, config, DEFAULTS)
    service.write()
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert service.now("kwin", "Expose") == "Meta+A"
    assert service.now("plasmashell", "next activity") == "none"
    assert "“plasmashell: next activity” has lost a key to your shortcut" in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert service.now("plasmashell", "next activity") == "Meta+A"


def test_a_second_undo_also_reaches_the_session(service, backup, monkeypatch):
    """The first put the file back and stopped before the session knew."""
    before = dict(service.keys)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK

    def interrupted(*_args):
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(shortcuts, "put_back", interrupted)
        patched.setattr(session, "start_plasmashell", lambda _how: True)  # writes nothing
        assert cli.main(["undo", "--yes"]) == cli.EXIT_INTERRUPTED
    assert service.now("kwin", "Expose") == "Meta+X"
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert service.keys == before


def test_an_undo_takes_no_keys_from_others(service, backup):
    """Two actions may have shared a key before; that is put back as it was."""
    service.keys["kwin", "Overview"] = service.keys["kwin", "Expose"]
    service.write()
    before = dict(service.keys)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert service.keys == before


def test_only_what_changes_is_set(service, backup):
    service.keys["kwin", "Overview"] = service.codes("Meta+O")
    service.learn("Meta+O")
    service.write()
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert sorted(set(service.calls)) == [
        ("kwin", "Expose"),
        ("kwin", "Kill Window"),
        (KONSOLE, "_launch"),
    ]


def test_shortcuts_the_service_does_not_know_wait_for_the_login(service, backup, capsys):
    del service.keys[KONSOLE, "_launch"]
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert "applications that are not in use here yet" in capsys.readouterr().out
    assert service.file().get((KONSOLE,), "_launch", None) is not None


@pytest.mark.parametrize("options", [["--no-reload"], []])
def test_without_the_service_the_file_has_them(service, backup, monkeypatch, capsys, options):
    monkeypatch.setattr(session, "query", lambda *_args: None)
    monkeypatch.setattr(session, "start_plasmashell", lambda _how: True)
    assert cli.main(["restore", backup, "--yes", *options]) == cli.EXIT_OK
    assert "Otherwise Plasma may overwrite your global shortcuts" in capsys.readouterr().out
    assert not service.calls
    assert (service.file().get(("kwin",), "Expose") or "").startswith("Meta+X,")


def test_what_the_service_refuses_is_a_warning(service, backup, monkeypatch, capsys):
    monkeypatch.setattr(session, "call", lambda *_args: False)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert "“kwin: Expose” could not be set" in capsys.readouterr().out


def test_an_unknown_key_is_a_warning(tmp_path, activate, monkeypatch, capsys):
    backup = save(tmp_path, activate, "[kwin]\nExpose=Meta+Nokey,Ctrl+F9,Zeigen\n")
    config = activate(tmp_path / "new") / ".config"
    service = ShortcutService(monkeypatch, config, DEFAULTS)
    service.write()
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert "unknown key in Meta+Nokey" in capsys.readouterr().out
    assert not service.calls


@pytest.mark.parametrize(
    ("name", "codes"),
    [  # as Qt has them: QKeySequence(name)[i].toCombined()
        ("Meta+Y", (0x10000059,)),
        ("Ctrl+Alt+T", (0x0C000054,)),
        ("Launch (C)", (0x010000AE,)),
        ("Meta+Volume Mute", (0x11000071,)),
        ("Alt+`", (0x08000060,)),
        ("Meta+Num+5", (0x30000035,)),
        ("Ctrl++", (0x0400002B,)),
        ("Meta+,", (0x1000002C,)),
        ("Meta+Ö", (0x100000D6,)),
        ("Alt+Shift+Backtab", (0x0B000001,)),  # as the service has it: Shift+Tab
        ("Meta+K, Meta+L", (0x1000004B, 0x1000004C)),
    ],
)
def test_key_codes(name, codes):
    assert shortcuts._codes([name]) == {codes}


def test_both_formats_of_the_file():
    old = KConfigFile.parse(f"[{KONSOLE}]\n_launch=Meta+Y,Ctrl+Alt+T,Konsole\n".encode())
    new = KConfigFile.parse(f"[services][{KONSOLE}]\n_launch=Meta+Y\n".encode())
    assert shortcuts.changes(old, new) == {}
    assert shortcuts.changes(new, KConfigFile()) == {(KONSOLE, "_launch"): None}


def test_the_answer_of_busctl(monkeypatch):
    class Done:
        stdout = json.dumps({"type": "ao", "data": [["/component/kwin"]]}).encode()

    commands = []
    monkeypatch.undo()  # the real query, with a made-up busctl
    monkeypatch.setattr(session.shutil, "which", lambda name: name)
    monkeypatch.setattr(session.subprocess, "run", lambda c, **_: commands.append(c) or Done)
    assert session.query("s", "/p", "i", "m") == ["/component/kwin"]
    assert commands == [
        ["busctl", "--user", "--json=short", "--auto-start=no", "call", "s", "/p", "i", "m"]
    ]
    Done.stdout = b""
    assert session.query("s", "/p", "i", "m") is None


def test_a_shortcut_set_since_goes_back_in_the_session_too(service, tmp_path, activate):
    """The backup looked at all shortcuts: one it does not have was at its default."""
    here = {name: os.environ[name] for name in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME")}
    without = "".join(line for line in SAVED.splitlines(True) if not line.startswith("Expose"))
    (tmp_path / "other").mkdir()
    backup = save(tmp_path / "other", activate, without)
    for name, value in here.items():
        os.environ[name] = value
    assert service.now("kwin", "Expose") == "Meta+E"
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    for _ in range(2):  # at once, and after a new login
        assert service.now("kwin", "Expose") == DEFAULTS["kwin", "Expose"]
        service.write()
        service.log_in()


REMOVED = [("kwin", "Expose"), ("kwin", "Overview")]


@pytest.fixture
def scripts(monkeypatch, service):
    """KWin's update script that takes shortcuts away, for a backup of an older Plasma."""

    def replay(_missed):
        for action in REMOVED:
            service.keys.pop(action, None)
        service.write()
        return []

    missed = migrations.Missed(kconf_update={"kwin.upd": ["remove-shortcuts"]})
    monkeypatch.setattr(migrations, "missed", lambda *_: missed)
    monkeypatch.setattr(migrations, "replay", replay)


@pytest.mark.parametrize("keys", ["Meta+X", "", "none"])
def test_update_scripts_do_not_take_the_users_shortcuts(
    scripts, service, tmp_path, activate, capsys, keys
):
    """Also not "no key", which Plasma 5 may write as an empty text."""
    config = service.config_home
    text = f"[kwin]\nExpose={keys},Ctrl+F9,Fenster zeigen\nOverview=Meta+W,Meta+W,Übersicht\n"
    backup = save(tmp_path, activate, text)
    activate(config.parent)
    before = dict(service.keys)
    capsys.readouterr()
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert "after logging out" in capsys.readouterr().out
    service.write()
    service.log_in()
    assert service.now("kwin", "Expose") == (keys or "none")
    assert service.now("kwin", "Overview") == "Meta+W"  # its default, set by KWin at login
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    service.write()
    service.log_in()
    assert service.keys == before


def test_one_that_is_brought_back_gets_its_key(scripts, service, tmp_path, activate, capsys):
    """Also if another action has it here by a new default."""
    config = service.config_home
    backup = save(tmp_path, activate, "[kwin]\nExpose=Meta+A,Ctrl+F9,Fenster zeigen\n")
    activate(config.parent)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert service.now("kwin", "Expose") == "Meta+A"
    assert service.now("plasmashell", "next activity") == "none"
    assert "has lost a key to your shortcut" in capsys.readouterr().out


def test_nor_one_that_is_the_same_in_the_backup(scripts, service, tmp_path, activate):
    config = service.config_home
    backup = save(tmp_path, activate, "[kwin]\nExpose=Meta+E,Ctrl+F9,Fenster zeigen\n")
    activate(config.parent)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    service.write()
    service.log_in()
    assert service.now("kwin", "Expose") == "Meta+E"


def test_an_undo_right_after_brings_them_back(scripts, service, tmp_path, activate):
    config = service.config_home
    backup = save(tmp_path, activate, "[kwin]\nExpose=Ctrl+F9,Ctrl+F9,Fenster zeigen\n")
    activate(config.parent)
    before = dict(service.keys)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert ("kwin", "Expose") not in service.keys  # back with its default at the next login
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    service.write()
    service.log_in()
    assert service.keys == before


def test_what_this_system_does_not_have_is_not_added(scripts, service, tmp_path, activate):
    config = service.config_home
    backup = save(tmp_path, activate, "[kwin]\nShowDesktopGrid=Meta+Z,Meta+F8,Raster\n")
    activate(config.parent)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert ("kwin", "ShowDesktopGrid") not in service.keys
