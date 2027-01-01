"""The script for testing in virtual machines (tools/vm_test.py): the whole way with it, with a
stand-in for KDE's programs. It never runs anything of this computer."""

import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

import pytest

from keepsake import cli, host, kcm_sources, kwin_addons
from keepsake.kconfig import KConfigFile

PATH = Path(__file__).parent.parent / "tools/vm_test.py"
spec = importlib.util.spec_from_file_location("keepsake_vm_test", PATH)
vm = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = vm  # for its dataclasses
spec.loader.exec_module(vm)


def config(command: tuple[str, ...]) -> str | None:
    """kreadconfig6 and kwriteconfig6."""
    options, rest = {"--group": []}, list(command[1:])
    while rest and rest[0].startswith("--"):
        name, value, *rest = rest
        if name == "--group":
            options[name].append(value)
        else:
            options[name] = value
    path, group = Path(options["--file"]), tuple(options["--group"])
    document = KConfigFile.read_or_empty(path)
    if "read" in command[0]:
        return (document.get(group, options["--key"]) or "") + "\n"
    document.set(group, options["--key"], rest[0])
    path.write_bytes(document.dump())
    return ""


@pytest.fixture
def machine(monkeypatch):
    """A virtual machine without a session: only settings, files and Keepsake itself."""
    asked: list[str] = []

    def run(*command: str, timeout: float = 60) -> str | None:
        asked.append(command[0])
        if command[0] == "systemd-detect-virt":
            return "kvm\n"
        if "config" in command[0]:
            return config(command)
        if command[-1] == "--version":
            return "keepsake 1\n"
        if command[0].endswith("/keepsake"):
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = cli.main(list(command[1:]))
            return said.getvalue() if code == cli.EXIT_OK else None
        return None

    monkeypatch.setattr(vm, "run", run)
    monkeypatch.setattr(vm, "kde_tool", lambda name: name + "6")
    monkeypatch.setattr(vm.time, "sleep", lambda _: None)
    monkeypatch.setattr(vm.signal, "signal", lambda *_: None)  # not for all other tests
    monkeypatch.setattr(vm.subprocess, "run", lambda *_, **__: pytest.fail("runs a program"))
    return asked


CHOICES = {
    "KWallet",
    "Proxy exceptions",
    "Opening a script",
    "Script in a hidden folder",
    "Autostart",
    "Konsole, changed in the menu editor",
    "Subpixel order",
}
ADDED = {"Added folder", "Added file in ~/.ssh"}


def wrong(undone: bool = False) -> list[str]:
    return [f.what for f in vm.check_files(undone) if not f.right]


def restored() -> set[str]:
    """What was only restored as it was turned on."""
    return {f.what for f in vm.check_files(undone=False) if f.right and f.detail == "restored"}


@pytest.mark.parametrize("command", ["prepare", "start", "check"])
@pytest.mark.parametrize("said", ["none\n", None])
def test_only_in_a_virtual_machine(tmp_path, activate, monkeypatch, capsys, command, said):
    home = activate(tmp_path / "home")
    asked = []
    monkeypatch.setattr(vm, "run", lambda *c, **_: asked.append(c) or said)
    before = sorted(home.rglob("*"))
    assert vm.main([command, *(["--yes"] if command != "check" else [])]) == 2
    assert asked == [("systemd-detect-virt", "--vm")] and sorted(home.rglob("*")) == before
    assert "not a virtual machine" in capsys.readouterr().out


def test_it_asks_first(tmp_path, activate, machine, monkeypatch):
    home = activate(tmp_path / "home")
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert vm.main(["prepare"]) == 1
    assert not (home / vm.WORK).exists()


def test_the_whole_way(tmp_path, activate, machine, monkeypatch, capsys):
    shared = tmp_path / "shared"
    monkeypatch.setattr(vm, "BUILT", tmp_path / "dist")  # the real one is large
    assert vm.main(["pack", str(shared)]) == 1  # none is built
    (tmp_path / "dist").mkdir()
    image = tmp_path / "dist/Keepsake-1-x86_64.AppImage"
    image.write_text("made up")
    os.utime(image, (1, 1))
    assert vm.main(["pack", str(shared)]) == 1 and not shared.exists()  # not of this code
    assert vm.main(["pack", "--anyway", str(shared)]) == 0
    os.utime(image)
    assert vm.main(["pack", str(shared)]) == 0
    assert {p.name for p in shared.iterdir()} == {"vm_test.py", image.name}
    monkeypatch.setattr(vm, "HERE", shared)

    monkeypatch.setattr(host, "identity", lambda: "old-system")
    old = activate(tmp_path / "old")
    konsole = "system/applications/org.kde.konsole.desktop"
    for home in ("old", "new"):
        place = tmp_path / home / konsole
        place.parent.mkdir(parents=True)
        place.write_text("[Desktop Entry]\nType=Application\nName=Konsole\nExec=sh\n")
    assert vm.main(["start", "--yes"]) == 1  # there is no backup yet
    script = kwin_addons.Addon(kcm_sources.Module(names={"": "Keepsake test"}), "page")
    monkeypatch.setattr(kwin_addons, "read", lambda: {"keepsake_suggested": script})
    capsys.readouterr()
    assert vm.main(["prepare", "--yes"]) == 0
    said = capsys.readouterr().out
    assert "on the list" not in said and "among the suggestions" not in said
    here = "File that is only here, in the added folder"
    assert set(wrong()) <= {"Font", "Language that is missing", here}
    assert "By hand" in (old / vm.WORK / vm.LOG).read_text()
    assert cli.main(["save", str(shared / "any name")]) == cli.EXIT_OK

    monkeypatch.setattr(host, "identity", lambda: "new-system")
    new = activate(tmp_path / "new")
    assert vm.main(["start", "--yes"]) == 0
    assert wrong(undone=True) == []
    assert len(wrong()) > 20  # it notices that nothing has been restored
    backup = str(new / vm.WORK / "any name.keepsake.tar.gz")
    assert cli.main(["restore", "--yes", "--create-folders", backup]) == cli.EXIT_OK
    assert wrong() == [] and restored() == {"Missing folder"}
    capsys.readouterr()
    vm.main(["check"])
    said = capsys.readouterr().out
    assert "since: 0" in said and "WRONG  The Plasma shell runs" in said
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert wrong(undone=True) == []

    assert (new / vm.WORK / "keepsake-gui").is_symlink()

    assert cli.main(["restore", "--yes", backup]) == cli.EXIT_OK
    assert wrong() == [] and restored() == set()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    options = ["--create-folders", "--system-specific", "--allow-hidden"]
    assert cli.main(["restore", "--yes", *options, backup]) == cli.EXIT_OK
    assert wrong() == [] and restored() == {"Missing folder", *CHOICES}
    assert set(wrong(undone=True)) >= CHOICES
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    options += ["--all-added", "--added", str(new / vm.KEYS)]
    assert cli.main(["restore", "--yes", *options, backup]) == cli.EXIT_OK
    assert wrong() == [] and restored() == {"Missing folder", *CHOICES, *ADDED}
    assert set(wrong(undone=True)) >= ADDED
    (new / vm.NOTES / "current").unlink()
    (new / vm.KEYS).chmod(0o644)
    assert set(wrong()) == ADDED
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not ADDED & set(wrong(undone=True))
    assert cli.main(["restore", "--yes", *options, backup]) == cli.EXIT_OK
    kwallet = next(s for s in vm.SETTINGS if s.what == "KWallet")
    vm.write_setting(kwallet, "99")  # neither of the two
    (new / "Papers/Current").rmdir()
    assert wrong() == ["KWallet", "Missing folder"]
    assert old != new


def test_a_file_that_its_program_writes_anew(tmp_path, activate):
    """Fcitx has another order and quotes, and makes one of its own when it starts."""
    home = activate(tmp_path / "home")
    path = home / ".config/fcitx5/profile"
    path.parent.mkdir(parents=True)

    def fcitx(undone: bool) -> bool | None:
        return next(f.right for f in vm.check_files(undone) if f.what == "Fcitx 5")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(vm, "read_setting", lambda _: "")
        path.write_text("[Groups/0]\n# Group Name\nName=KeepsakeTest\n")
        assert fcitx(undone=False) and not fcitx(undone=True)
        path.write_text("[Groups/0]\n# Group Name\nName=Default\n")
        assert fcitx(undone=True) and not fcitx(undone=False)


def test_the_terminal_is_still_seen_after_a_new_activity(tmp_path, activate, monkeypatch):
    """It stays in the activity it was started in, so that has to be the current one again."""
    activate(tmp_path / "home")
    known, current = {"first": "Default"}, ["first"]

    def bus(target, method, *arguments):
        if method == "ListActivities":
            return list(known)
        if method == "ActivityName":
            return known[arguments[-1]]
        if method == "AddActivity":
            known["second"] = arguments[-1]
            return "second"
        if method == "SetCurrentActivity":
            current.append(arguments[-1])
        return None

    monkeypatch.setattr(vm, "bus", bus)
    monkeypatch.setattr(vm, "run", lambda *_, **__: None)
    monkeypatch.setattr(vm.time, "sleep", lambda _: None)
    list(vm._change_session())
    assert known["second"] == vm.ACTIVITY and current == ["first", "second", "first"]


def test_what_it_says_is_kept_without_a_terminal(tmp_path):
    class Gone(io.StringIO):
        def write(self, _text):
            raise OSError(5, "Input/output error")

    both = vm.Both(Gone(), tmp_path / "log.txt")
    print("one", file=both)
    print("two", file=both)
    assert (tmp_path / "log.txt").read_text() == "one\ntwo\n"


def test_what_the_session_says(tmp_path, activate, monkeypatch):
    activate(tmp_path / "home")
    answers = {
        "ListActivities": ["a", "b"],
        "InputMethodGroups": ["KeepsakeTest"],
        "shortcutKeys": [[[vm.KEY, 0, 0, 0]]],
    }

    def run(*command: str, timeout: float = 60) -> str | None:
        if command[0] == "xdg-mime":
            return "keepsake-test.sh.desktop\n"
        method, last = command[8], command[-1]
        if method == "ActivityName":
            said = {"a": "Default", "b": "Work"}[last]
        elif method == "evaluateScript":
            said = (
                "yes" if "yes" in last
                else f"org.kde.color {vm.COLOR}" if "readConfig" in last
                else "left" if "location" in last
                else vm.WIDGET
            )  # fmt: skip
        else:
            said = answers[method]
        return json.dumps({"type": "s", "data": [said]})

    monkeypatch.setattr(vm, "run", run)
    assert [f.what for f in vm.check_session(False) if not f.right] == []
    assert not any(f.right for f in vm.check_session(True) if "shell" not in f.what)
