"""Asked to quit mid-restore: the Plasma shell must come back."""

import contextlib
import itertools
import os
import signal
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from keepsake import apply, archive, cli, operations, paths, running, session


@pytest.fixture
def backup(tmp_path, monkeypatch, activate) -> Path:
    activate(tmp_path / "old")
    (tmp_path / "old/.config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
    activate(tmp_path / "new")
    return tmp_path / "b.keepsake.tar.gz"


def write_config_then(monkeypatch, number: int) -> None:
    """The quit request arrives while the settings are written."""
    write = apply._write_config

    def interrupted(*args, **kwargs):
        write(*args, **kwargs)
        os.kill(os.getpid(), number)

    monkeypatch.setattr(apply, "_write_config", interrupted)


@pytest.mark.parametrize("number", running.QUIT_SIGNALS)
def test_a_quit_request_mid_restore_starts_the_shell_again(
    backup, shell, monkeypatch, capsys, number
):
    before = {n: signal.getsignal(n) for n in running.QUIT_SIGNALS}
    write_config_then(monkeypatch, number)
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_INTERRUPTED
    assert shell == ["stop", "start"]
    assert "interrupted" in capsys.readouterr().err
    # The handlers are only Keepsake's while it writes.
    assert {n: signal.getsignal(n) for n in running.QUIT_SIGNALS} == before


def test_a_second_request_cannot_skip_the_restart(backup, shell, monkeypatch):
    write_config_then(monkeypatch, signal.SIGTERM)

    def start_while_asked_again(_how: str) -> bool:
        os.kill(os.getpid(), signal.SIGINT)  # impatient: Ctrl+C while the shell starts
        shell.append("start")
        return True

    monkeypatch.setattr(session, "start_plasmashell", start_while_asked_again)
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_INTERRUPTED
    assert shell == ["stop", "start"]


@pytest.mark.parametrize("command", [["restore", "--yes"], ["undo", "--yes"]])
def test_a_quit_request_while_the_shell_stops_starts_it_again(backup, shell, monkeypatch, command):
    if command[0] == "undo":
        assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
        shell.clear()
    else:
        command = [command[0], str(backup), *command[1:]]

    def stop_asked_to_quit(_how: str) -> bool:
        shell.append("stop")
        os.kill(os.getpid(), signal.SIGTERM)  # while systemctl waits for the shell to end
        return True

    monkeypatch.setattr(session, "stop_plasmashell", stop_asked_to_quit)
    assert cli.main(command) == cli.EXIT_INTERRUPTED
    assert shell == ["stop", "start"]


@contextlib.contextmanager
def terminal(monkeypatch) -> Iterator[Callable[[], None]]:
    """A terminal the output goes to; calling it closes the terminal's window. Not a fixture:
    pytest sets the output again before the test itself."""
    window, inside = os.openpty()
    opened = [window]

    def close() -> None:
        if opened:
            os.close(opened.pop())

    # Closing it writes what is left, which fails as well.
    with contextlib.suppress(OSError), os.fdopen(inside, "w", buffering=1) as output:
        with monkeypatch.context() as patched:
            patched.setattr(sys, "stdout", output)
            patched.setattr(sys, "stderr", output)
            assert sys.stdout.isatty()
            yield close
        close()


@pytest.mark.parametrize("hangs_up", [True, False], ids=["signal", "nohup"])
@pytest.mark.parametrize("command", ["restore", "undo"])
def test_the_shell_starts_again_when_the_terminal_is_closed(
    backup, shell, monkeypatch, command, hangs_up
):
    """The window is closed while the shell is stopped: nothing can be printed any more, and
    the process is asked to quit, unless nohup or the like keeps it from that."""
    arguments = [command, "--yes"] + ([str(backup)] if command == "restore" else [])
    if command == "undo":
        assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
        shell.clear()

    with terminal(monkeypatch) as close:

        def stop_as_it_closes(_how: str) -> bool:
            shell.append("stop")
            close()
            if hangs_up:
                os.kill(os.getpid(), signal.SIGHUP)
            return True

        monkeypatch.setattr(session, "stop_plasmashell", stop_as_it_closes)
        with contextlib.suppress(OSError):  # its last words have nowhere to go
            cli.main(arguments)
    assert shell == ["stop", "start"]
    kwinrc = Path.home() / ".config/kwinrc"
    restored = kwinrc.is_file() and "FocusFollowsMouse" in kwinrc.read_text()
    # Only asked to quit does it stop: without its terminal alone it does all of the work.
    assert restored == ((command == "undo") == hangs_up)


def test_no_fault_in_reporting_keeps_the_shell_from_starting(shell, tmp_path):
    def broken(step: running.Step, *_rest) -> None:
        if step is running.Step.START_SHELL:
            raise RuntimeError("the window is gone")

    with running.shell_stopped("systemd", running.Result(tmp_path), broken):
        pass
    assert shell == ["stop", "start"]


def test_a_first_request_while_the_shell_starts_waits_for_it(backup, shell, monkeypatch):
    def start_asked_to_quit(_how: str) -> bool:
        os.kill(os.getpid(), signal.SIGTERM)  # the first request, during the restart
        shell.append("start")
        return True

    monkeypatch.setattr(session, "start_plasmashell", start_asked_to_quit)
    before = {n: signal.getsignal(n) for n in running.QUIT_SIGNALS}
    # Handled once the shell runs again: the rest of the restore stops.
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_INTERRUPTED
    assert shell == ["stop", "start"]
    assert {n: signal.getsignal(n) for n in running.QUIT_SIGNALS} == before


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


def test_the_steps_fill_one_bar_in_order():
    spans = [step.span for step in running.Step]
    assert spans[0][0] == 0 and abs(spans[-1][1] - 1) < 1e-9
    assert all(abs(a[1] - b[0]) < 1e-9 for a, b in itertools.pairwise(spans))


def test_the_terminal_shows_each_step_once_and_counts_files(capsys):
    show = cli._progress(True)
    show(running.Step.BACK_UP, 0, 0)
    show(running.Step.BACK_UP, 0, 0)
    show(running.Step.FILES, 0, 300)
    show(running.Step.FILES, 250, 300)
    show(running.Step.INSTALLER, 0, 0, "Tela")
    out = capsys.readouterr().out
    assert out.count("Backing up the files that change …") == 1
    assert "\rWriting files: 250 of 300\n" in out
    assert "Starting the installer of Tela …" in out
