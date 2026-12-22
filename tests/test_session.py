"""The Plasma shell outside systemd: found, stopped and started without touching the real
one (no process is signalled or started here)."""

from keepsake import session

REAL_PLASMASHELL = session.plasmashell  # conftest replaces it for every test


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


def test_a_shell_outside_systemd_is_started_on_its_own(monkeypatch):
    started = []
    monkeypatch.setattr(session, "_shell_processes", lambda: [])
    monkeypatch.setattr(session.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        session.subprocess, "Popen", lambda command, **options: started.append((command, options))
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
    monkeypatch.setattr(session.subprocess, "Popen", lambda command, **_: started.append(command))
    assert session.start_plasmashell("process")
    assert started == [["plasmashell"]]


def test_a_shell_that_keeps_running_is_not_started_twice(monkeypatch):
    started = []
    monkeypatch.setattr(session, "_shell_processes", lambda: [100])
    monkeypatch.setattr(session.time, "sleep", lambda _: None)
    monkeypatch.setattr(session, "STOP_TIMEOUT", -1)
    monkeypatch.setattr(session.subprocess, "Popen", lambda command, **_: started.append(command))
    assert session.start_plasmashell("process")  # one runs
    assert started == []
