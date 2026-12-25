"""The Plasma shell outside systemd: found, stopped and started without touching the real
one (no process is signalled or started here)."""

import subprocess

import pytest

from keepsake import session

REAL_PLASMASHELL = session.plasmashell  # conftest replaces it for every test
REAL_NOTIFY = session.notify


def test_shell_processes_are_found_by_name(tmp_path):
    for pid, stat in {
        "100": "100 (plasmashell) S 1 100",
        "101": "101 (plasmashell) Z 1 101",  # ended, not yet reaped
        "102": "102 (plasma (shell)) S 1 102",
        "103": "103 (kwin_wayland) S 1 103",
    }.items():
        (tmp_path / pid).mkdir()
        (tmp_path / pid / "stat").write_text(stat)
    (tmp_path / "self").mkdir()
    assert session._shell_processes(tmp_path) == [100]


def test_a_shell_outside_systemd_is_found(monkeypatch):
    monkeypatch.setattr(session, "_run", lambda *_: False)
    monkeypatch.setattr(session, "_shell_processes", lambda: [100])
    assert REAL_PLASMASHELL() == "process"
    monkeypatch.setattr(session, "_shell_processes", lambda: [])
    assert REAL_PLASMASHELL() is None


def test_a_shell_outside_systemd_is_stopped_with_sigterm(monkeypatch):
    running = [[100], [100], []]
    signalled = []
    monkeypatch.setattr(session, "_shell_processes", lambda: running.pop(0))
    monkeypatch.setattr(session.os, "kill", lambda pid, sig: signalled.append((pid, sig)))
    monkeypatch.setattr(session.time, "sleep", lambda _: None)
    assert session.stop_plasmashell("process")
    assert signalled == [(100, session.signal.SIGTERM)]


def test_a_shell_that_does_not_end_is_reported(monkeypatch):
    monkeypatch.setattr(session, "_shell_processes", lambda: [100])
    monkeypatch.setattr(session.os, "kill", lambda pid, sig: None)
    monkeypatch.setattr(session.time, "sleep", lambda _: None)
    monkeypatch.setattr(session, "STOP_TIMEOUT", -1)
    assert not session.stop_plasmashell("process")


class Started:
    """A started shell that keeps running, or has ended at once with ``code``."""

    def __init__(self, code: int | None = None) -> None:
        self.code = code

    def wait(self, timeout: float) -> int:
        if self.code is None:
            raise subprocess.TimeoutExpired("plasmashell", timeout)
        return self.code


@pytest.mark.parametrize(
    ("code", "others", "runs"), [(1, [], False), (0, [], False), (0, [7], True)]
)
def test_a_shell_that_ends_at_once_does_not_count_as_started(monkeypatch, code, others, runs):
    found = [[], others]
    monkeypatch.setattr(session, "_shell_processes", lambda: found.pop(0))
    monkeypatch.setattr(session.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(session.subprocess, "Popen", lambda *_args, **_options: Started(code))
    assert session.start_plasmashell("process") is runs


def test_a_shell_outside_systemd_is_started_on_its_own(monkeypatch):
    started = []
    monkeypatch.setattr(session, "_shell_processes", lambda: [])
    monkeypatch.setattr(session.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        session.subprocess,
        "Popen",
        lambda command, **options: started.append((command, options)) or Started(),
    )
    assert session.start_plasmashell("process")
    ((command, options),) = started
    assert command == ["plasmashell"] and options["start_new_session"] is True


def test_without_plasmashell_nothing_is_started(monkeypatch):
    monkeypatch.setattr(session, "_shell_processes", lambda: [])
    monkeypatch.setattr(session.shutil, "which", lambda name: None)
    assert not session.start_plasmashell("process")


def test_a_shell_still_ending_is_waited_for(monkeypatch):
    running = [[100], [100], []]
    started = []
    monkeypatch.setattr(session, "_shell_processes", lambda: running.pop(0))
    monkeypatch.setattr(session.time, "sleep", lambda _: None)
    monkeypatch.setattr(session.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        session.subprocess, "Popen", lambda command, **_: started.append(command) or Started()
    )
    assert session.start_plasmashell("process")
    assert started == [["plasmashell"]]


def test_a_shell_that_keeps_running_is_not_started_twice(monkeypatch):
    started = []
    monkeypatch.setattr(session, "_shell_processes", lambda: [100])
    monkeypatch.setattr(session.time, "sleep", lambda _: None)
    monkeypatch.setattr(session, "STOP_TIMEOUT", -1)
    monkeypatch.setattr(
        session.subprocess, "Popen", lambda command, **_: started.append(command) or Started()
    )
    assert session.start_plasmashell("process")  # one runs
    assert started == []


def signals(monkeypatch, file: str, changes: dict[str, list[str]]) -> list[tuple[str, ...]]:
    """What is sent for changed keys: name and arguments."""
    sent = []

    def run(*command, **_options):
        assert command[:3] == ("busctl", "--user", "emit")
        sent.append(command[5:])
        return True

    monkeypatch.setattr(session, "_run", run)
    assert REAL_NOTIFY(file, changes)
    return sent


def test_running_applications_take_over_how_they_look(monkeypatch):
    def look(file: str, *keys: tuple[str, str]) -> list[tuple[str, ...]]:
        changes: dict[str, list[str]] = {}
        for group, key in keys:
            changes.setdefault(group, []).append(key)
        first, *others = signals(monkeypatch, file, changes)
        assert first[0] == "ConfigChanged"  # always, and once
        return others

    palette = ("notifyChange", "ii", "0", "0")
    assert look("kdeglobals", ("Colors:View", "BackgroundNormal")) == [palette]
    assert look("kdeglobals", ("Colors:Header\x1dInactive", "BackgroundNormal")) == [palette]
    style = ("notifyChange", "ii", "2", "0")
    both = look("kdeglobals", ("General", "ColorScheme"), ("KDE", "widgetStyle"))
    assert both == [style, palette]  # the new style draws with the new colors
    assert look("kdeglobals", ("General", "fixed"), ("WM", "activeFont")) == [("refreshFonts",)]
    assert look("kdeglobals", ("Icons", "Theme")) == [
        ("iconChanged", "i", str(number)) for number in range(6)
    ]
    assert look("kcminputrc", ("Mouse", "cursorTheme")) == [("notifyChange", "ii", "5", "0")]
    # Nothing to do with it, or another file with groups of the same names.
    assert look("kdeglobals", ("KDE", "SingleClick"), ("General", "BrowserApplication")) == []
    assert look("kcminputrc", ("Mouse", "PointerAcceleration")) == []
    assert look("dolphinrc", ("General", "ColorScheme")) == []


def test_starting_the_shell_does_not_run_into_systemds_limit(monkeypatch):
    """It allows three starts a minute; "reset-failed" makes it forget the earlier ones."""
    ran = []

    def run(*command: str, timeout: float = 30) -> bool:
        ran.append((command[2], timeout))
        return command[2] != "reset-failed"  # as when there is nothing to forget

    monkeypatch.setattr(session, "_run", run)
    assert session.start_plasmashell("systemd")
    assert [command for command, _ in ran] == ["reset-failed", "start"]
    assert ran[1][1] > 40  # as long as systemd itself waits for the shell to be up


def test_commands_do_not_end_with_the_terminal(monkeypatch):
    seen = []

    def run(command, **options):
        seen.append(options)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(session.shutil, "which", lambda name: name)
    monkeypatch.setattr(session.subprocess, "run", run)
    assert session.start_plasmashell("systemd") is True
    assert seen and all(options["start_new_session"] is True for options in seen)
