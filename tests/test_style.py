import io

import pytest

from keepsake import cli, style


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def terminal_for(monkeypatch) -> Terminal:
    """Called in the test, not a fixture: pytest sets its own stdout after those."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    out = Terminal()
    monkeypatch.setattr("sys.stdout", out)
    return out


def test_only_in_a_terminal(monkeypatch):
    terminal_for(monkeypatch)
    assert style.headline("x") == "\x1b[1mx\x1b[0m" and style.headline("") == ""
    monkeypatch.setattr("sys.stdout", io.StringIO())
    assert style.headline("x") == "x"


@pytest.mark.parametrize(("name", "value"), [("NO_COLOR", "1"), ("TERM", "dumb")])
def test_it_can_be_turned_off(monkeypatch, name, value):
    terminal_for(monkeypatch)
    monkeypatch.setenv(name, value)
    assert style.warning("x") == "x"


def test_errors_look_at_their_own_stream(monkeypatch):
    """``keepsake … 2>log`` in a terminal writes plain text to the log."""
    terminal_for(monkeypatch)
    monkeypatch.setattr("sys.stderr", io.StringIO())
    assert style.error("x") == "x"
    monkeypatch.setattr("sys.stderr", Terminal())
    assert style.error("x") == "\x1b[31mx\x1b[0m"


def test_the_words_are_the_same_with_and_without(tmp_path, activate, monkeypatch):
    terminal = terminal_for(monkeypatch)
    home = activate(tmp_path / "home")
    (home / ".config/kdeglobals").write_text("[Icons]\nTheme=gone\n")
    file = str(tmp_path / "x.tar.gz")
    assert cli.main(["save", file]) == 0
    (home / ".config/kdeglobals").write_text("[Icons]\nTheme=other\n")
    assert cli.main(["restore", file, "--dry-run"]) == 0
    painted = terminal.getvalue()
    monkeypatch.setenv("NO_COLOR", "1")
    terminal.seek(0)
    terminal.truncate()
    assert cli.main(["save", file, "--force"]) == 0
    (home / ".config/kdeglobals").write_text("[Icons]\nTheme=other\n")
    assert cli.main(["restore", file, "--dry-run", "--json"]) == 0
    assert "\x1b" not in terminal.getvalue()
    assert "\x1b[1mappearance\x1b[0m\n" in painted
