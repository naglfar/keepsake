"""Settings with bytes that are not UTF-8 (Latin-1 leftovers in old files) are restored as
they are, and shown as \\xNN instead of failing."""

from pathlib import Path

import pytest

from keepsake import cli, session
from keepsake.kconfig import KConfigFile
from keepsake.kconfig.escape import printable
from keepsake.session import notify  # the real one; tests replace it on the module

LATIN1 = b"[Windows]\nTitle=Gr\xfc\xdfe\nGr\xfcn=1\n"


def test_printable():
    assert printable("Gr\udcfc\udcdfe ok") == "Gr\\xfc\\xdfe ok"
    assert printable("Grüße") == "Grüße"


def test_a_locale_with_such_bytes_is_written_back_as_it_was():
    data = b"[Windows]\nName[d\xfc]=x\n"
    assert KConfigFile.parse(data).dump() == data


def test_notify_sends_the_bytes_of_the_key(monkeypatch):
    sent: list[tuple[str, ...]] = []
    monkeypatch.setattr(session, "_run", lambda *args: sent.append(args) or True)
    assert notify("kwinrc", {"Windows": ["Gr\udcfcn"]})
    # a{saay}: 1 group, "Windows", 1 key of 4 bytes, the bytes
    assert sent[0][-8:] == ("1", "Windows", "1", "4", *(str(b) for b in b"Gr\xfcn"))


@pytest.fixture
def backup(tmp_path, activate) -> Path:
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_bytes(LATIN1)
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
    activate(tmp_path / "new")
    return tmp_path / "b.keepsake.tar.gz"


def test_diff_and_restore_show_and_keep_the_bytes(backup, capsys, monkeypatch):
    sent: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(session, "notify", lambda f, g: sent.append((f, g)) or True)
    capsys.readouterr()
    assert cli.main(["diff", str(backup)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Gr\\xfc\\xdfe" in out
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
    # KConfig writes such bytes in a value as \\xNN, which it reads as the same bytes.
    restored = KConfigFile.read(Path.home() / ".config/kwinrc")
    assert restored.get(("Windows",), "Title") == "Gr\udcfc\udcdfe"
    assert restored.get(("Windows",), "Gr\udcfcn") == "1"
    assert sent and sent[0][0] == "kwinrc"
