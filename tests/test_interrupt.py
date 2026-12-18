"""Asked to quit mid-restore: the Plasma shell must come back."""

import os
import signal
import threading
from pathlib import Path

import pytest

from keepsake import apply, archive, cli, operations, paths, session


def use(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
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


@pytest.fixture
def backup(tmp_path, monkeypatch) -> Path:
    use(monkeypatch, tmp_path / "old")
    (tmp_path / "old/.config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
    use(monkeypatch, tmp_path / "new")
    return tmp_path / "b.keepsake.tar.gz"


@pytest.fixture
def shell(monkeypatch) -> list[str]:
    """A stand-in Plasma shell that runs, stops and starts; what happens is recorded."""
    events: list[str] = []
    monkeypatch.setattr(session, "plasmashell_running", lambda: True)
    monkeypatch.setattr(session, "stop_plasmashell", lambda: events.append("stop") or True)
    monkeypatch.setattr(session, "start_plasmashell", lambda: events.append("start") or True)
    return events


def write_config_then(monkeypatch, number: int) -> None:
    """The quit request arrives while the settings are written."""
    write = apply._write_config

    def interrupted(*args, **kwargs):
        write(*args, **kwargs)
        os.kill(os.getpid(), number)

    monkeypatch.setattr(apply, "_write_config", interrupted)


@pytest.mark.parametrize("number", apply.QUIT_SIGNALS)
def test_a_quit_request_mid_restore_starts_the_shell_again(
    backup, shell, monkeypatch, capsys, number
):
    before = {n: signal.getsignal(n) for n in apply.QUIT_SIGNALS}
    write_config_then(monkeypatch, number)
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_INTERRUPTED
    assert shell == ["stop", "start"]
    assert "interrupted" in capsys.readouterr().err
    # The handlers are only Keepsake's while it writes.
    assert {n: signal.getsignal(n) for n in apply.QUIT_SIGNALS} == before


def test_a_second_request_cannot_skip_the_restart(backup, shell, monkeypatch):
    write_config_then(monkeypatch, signal.SIGTERM)

    def start_while_asked_again() -> bool:
        os.kill(os.getpid(), signal.SIGINT)  # impatient: Ctrl+C while the shell starts
        shell.append("start")
        return True

    monkeypatch.setattr(session, "start_plasmashell", start_while_asked_again)
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_INTERRUPTED
    assert shell == ["stop", "start"]


def test_a_worker_thread_leaves_signals_alone(backup, monkeypatch):
    """The GUI restores in a worker thread, where Python cannot set handlers."""
    failures: list[BaseException] = []

    def work() -> None:
        try:
            with archive.Archive(backup) as source:
                plan, _ = operations.compute_plan(source)
                apply.execute(plan, source, paths.state_home(), reload=False)
        except BaseException as error:  # reported below
            failures.append(error)

    worker = threading.Thread(target=work)
    worker.start()
    worker.join()
    assert failures == []
    assert "FocusFollowsMouse" in (Path.home() / ".config/kwinrc").read_text()
