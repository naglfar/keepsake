import os
import subprocess
from pathlib import Path
from typing import NoReturn

import pytest

from keepsake import (
    fonts,
    host,
    i18n,
    kcm_sources,
    kwin_addons,
    migrations,
    plasma,
    search_plugins,
    session,
    store,
    suggestions,
    this_system,
)

POPEN, KILL = subprocess.Popen, os.kill


@pytest.fixture(autouse=True)
def nothing_forgotten(monkeypatch, tmp_path):
    """The last resort: whatever the fixtures below do not replace fails, instead of starting a
    program in the session that runs the tests, or ending one. Only a script that the test has
    written itself may run. Told again at the end, as the code may take it for an error."""
    refused: list[str] = []

    def refuse(what: str) -> NoReturn:
        refused.append(what)
        pytest.fail(what)

    def start(command, *args, **options):  # also what subprocess.run() uses
        program = command if isinstance(command, str | os.PathLike) else command[0]
        if not Path(program).is_relative_to(tmp_path):
            refuse(f"starts a real program: {command}")
        return POPEN(command, *args, **options)

    def kill(pid: int, number: int) -> None:
        if pid != os.getpid():
            refuse(f"sends signal {number} to another process")
        KILL(pid, number)

    monkeypatch.setattr(subprocess, "Popen", start)
    monkeypatch.setattr(os, "kill", kill)
    yield
    assert not refused


@pytest.fixture
def real_programs(monkeypatch, nothing_forgotten) -> None:
    """For the few tests that need a second process, which they start and end themselves."""
    monkeypatch.setattr(subprocess, "Popen", POPEN)
    monkeypatch.setattr(os, "kill", KILL)


@pytest.fixture(autouse=True)
def no_real_screens(monkeypatch):
    """Keep tests independent of the monitors of the machine running them."""
    monkeypatch.setattr(plasma, "screens", lambda: None)
    # Never plasmashell --version; tests that care set a version of their own.
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    monkeypatch.setattr(plasma, "input_devices", lambda: None)
    monkeypatch.setattr(fonts, "installed", lambda: None)  # never the real fc-list
    monkeypatch.setattr(host, "identity", lambda: "this-system")
    monkeypatch.setattr(this_system, "has_locale", lambda name: name.startswith(("de_DE", "C")))


@pytest.fixture(autouse=True)
def no_real_state(monkeypatch, tmp_path):
    """Backups of restored files and the last-save record go to a temporary place unless
    a test sets its own, and nothing is read from the real home folder."""
    monkeypatch.setenv("HOME", str(tmp_path / "default-home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "default-state"))


@pytest.fixture(autouse=True)
def english(monkeypatch):
    """The same texts whatever the language of the session running the tests."""
    monkeypatch.setenv("LANGUAGE", "C")
    yield
    i18n.use([])


@pytest.fixture(autouse=True)
def no_real_session(monkeypatch):
    """Never touch the desktop session running the tests: no shell restart, no DBus."""
    monkeypatch.setattr(session, "plasmashell", lambda: None)
    monkeypatch.setattr(session, "reconfigure_kwin", lambda: False)
    monkeypatch.setattr(session, "reread", lambda _files: None)
    monkeypatch.setattr(session, "restart_activities", lambda _ids: True)
    monkeypatch.setattr(session, "update_file_types", lambda _data_home: False)
    monkeypatch.setattr(session, "notify", lambda *_args: False)
    monkeypatch.setattr(session, "call", lambda *_args: False)
    monkeypatch.setattr(session, "query", lambda *_args: None)
    monkeypatch.setattr(migrations, "binary", lambda: None)  # never the real kconf_update
    # The names of settings must not depend on what this system has installed.
    monkeypatch.setattr(kcm_sources, "read", lambda: {})
    monkeypatch.setattr(kwin_addons, "read", lambda: {})
    monkeypatch.setattr(search_plugins, "read", lambda: {})
    # Nor must what is suggested.
    monkeypatch.setattr(suggestions, "is_installed", lambda _known: True)


@pytest.fixture(autouse=True)
def programs(monkeypatch):
    """Never start real programs (store installers, Discover). Calls are recorded here."""
    calls: list[list[str]] = []

    def run_installer(command):
        calls.append(list(command))
        return True

    def open_in_discover(item):
        calls.append(["plasma-discover", item.url])
        return True

    monkeypatch.setattr(store, "run_installer", run_installer)
    monkeypatch.setattr(store, "open_in_discover", open_in_discover)
    monkeypatch.setattr(store, "discover", lambda: None)
    return calls


@pytest.fixture
def activate(monkeypatch):
    """Make a home (with its own XDG folders) the active one: ``activate(path)``."""

    def use(home: Path) -> Path:
        for folder in (".config", ".local/share", ".local/state"):
            (home / folder).mkdir(parents=True, exist_ok=True)
        for key, value in (
            ("HOME", home),
            ("XDG_CONFIG_HOME", home / ".config"),
            ("XDG_DATA_HOME", home / ".local/share"),
            ("XDG_STATE_HOME", home / ".local/state"),
            ("XDG_DATA_DIRS", home / "system"),
        ):
            monkeypatch.setenv(key, str(value))
        return home

    return use


@pytest.fixture
def shell(monkeypatch) -> list[str]:
    """A stand-in Plasma shell that runs, stops and starts; what happens is recorded."""
    events: list[str] = []
    monkeypatch.setattr(session, "plasmashell", lambda: "systemd")
    monkeypatch.setattr(session, "stop_plasmashell", lambda _how: events.append("stop") or True)
    monkeypatch.setattr(session, "start_plasmashell", lambda _how: events.append("start") or True)
    return events
