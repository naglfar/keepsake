"""Two restores or undos at once, such as in the window and in a terminal."""

import fcntl
import subprocess
import sys
from pathlib import Path

import pytest

from keepsake import cli, running, session


@pytest.fixture
def backup(tmp_path, activate) -> str:
    home = activate(tmp_path / "home")
    kwinrc = home / ".config/kwinrc"
    kwinrc.write_text("[Desktops]\nNumber=2\n")
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    kwinrc.write_text("[Desktops]\nNumber=3\n")
    return str(tmp_path / "b.keepsake.tar.gz")


def lock() -> Path:
    return Path.home() / ".local/state/keepsake/lock"


def number() -> str:
    return (Path.home() / ".config/kwinrc").read_text()[-2]


def test_a_second_one_is_refused_and_changes_nothing(backup, shell, monkeypatch, capsys):
    # An earlier restore, which undo would take: the one under way has no copies yet.
    assert cli.main(["restore", backup, "--yes", "--no-reload"]) == cli.EXIT_OK
    (Path.home() / ".config/kwinrc").write_text("[Desktops]\nNumber=4\n")
    codes = []

    def meanwhile(_how: str) -> bool:
        """While the first has stopped the shell, others are started."""
        codes.append(cli.main(["restore", backup, "--yes"]))
        codes.append(cli.main(["undo", "--yes"]))
        shell.append("stop")
        return True

    monkeypatch.setattr(session, "stop_plasmashell", meanwhile)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    assert codes == [cli.EXIT_ERROR] * 2 and shell == ["stop", "start"]
    assert capsys.readouterr().err.count("another restore or undo is under way") == 2
    assert number() == "2"
    monkeypatch.setattr(session, "stop_plasmashell", lambda _how: True)
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK and number() == "4"


def test_another_process_counts_and_its_end_frees_the_lock(backup, real_programs):
    lock().parent.mkdir(parents=True, exist_ok=True)
    hold = (
        "import fcntl, sys; f = open(sys.argv[1], 'w'); fcntl.flock(f, fcntl.LOCK_EX); "
        "print(1, flush=True); input()"
    )
    with subprocess.Popen(
        [sys.executable, "-c", hold, lock()], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as other:
        assert other.stdout is not None
        other.stdout.readline()
        assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_ERROR and number() == "3"
        other.kill()  # also when it is killed on the spot
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK and number() == "2"


def test_a_shell_started_here_does_not_keep_the_lock(tmp_path, real_programs):
    with running._locked(tmp_path):
        child = subprocess.Popen(["sleep", "30"])
    try:
        with open(tmp_path / "lock", "w") as again:
            fcntl.flock(again, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        child.kill()
        child.wait()


def test_without_locks_it_works_all_the_same(backup, monkeypatch):
    def unsupported(*_arguments):
        raise OSError(95, "Operation not supported")

    monkeypatch.setattr(running.fcntl, "flock", unsupported)
    assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK and number() == "2"


@pytest.mark.parametrize("command", ["restore", "undo"])
def test_no_answer_to_a_question(backup, monkeypatch, capsys, command):
    """Ctrl+D."""
    if command == "undo":
        assert cli.main(["restore", backup, "--yes"]) == cli.EXIT_OK
    before = number()

    def end(_question):
        raise EOFError

    monkeypatch.setattr("builtins.input", end)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    capsys.readouterr()
    arguments = [command, backup] if command == "restore" else [command]
    assert cli.main(arguments) == cli.EXIT_ERROR
    assert "no answer, so nothing was changed" in capsys.readouterr().err
    assert number() == before
