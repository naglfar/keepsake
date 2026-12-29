"""Settings files of Qt's, whose values are escaped in another way than KConfig's."""

import json
from pathlib import Path

import pytest

from keepsake import cli, plasma, small_names
from keepsake.kconfig import KConfigFile, by_qt

FILE = ".config/KDE/Sonnet.conf"
GENERAL = ("General",)
# As written by Qt 5 and Qt 6; the words are 6" nail | Größe | a, b | 中文 | an emoji.
WORDS = ['6" nail', "Größe", "a, b", "中文", "😀"]
QT5 = r'6\" nail, Gr\xf6\xdf\x65, "a, b", \x4e2d\x6587, \xd83d\xde00'
QT6 = r'6\" nail, Größe, "a, b", 中文, 😀'
TEXT = "[General]\ncheckUppercase=false\nignore_de_DE={}\nskipRunTogether=false\n"


@pytest.fixture
def old(tmp_path, activate) -> Path:
    return activate(tmp_path / "old")


def write(home: Path, words: str) -> Path:
    path = home / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEXT.format(words))
    return path


def save(home: Path) -> Path:
    path = home.parent / "one.keepsake.tar.gz"
    assert cli.main(["save", "--force", str(path)]) == cli.EXIT_OK
    return path


def restore(path: Path) -> None:
    assert cli.main(["restore", "--yes", str(path)]) == cli.EXIT_OK


@pytest.mark.parametrize("words", [QT5, QT6])
def test_what_a_value_stands_for(words):
    assert by_qt.items(words) == WORDS


def test_odd_values():
    assert by_qt.items("") == [""]
    assert by_qt.items(r"a\nb\101\\") == ["a\nbA\\"]
    assert by_qt.items('"open, end') == ["open, end"]
    assert by_qt.items("@@a, b@@") == ["@a", "b@@"]
    assert by_qt.items(r"\xd83d") == ["\ufffd"]  # half a character


def test_only_files_of_qt():
    assert by_qt.is_one("KDE/Sonnet.conf") and by_qt.is_one(Path("/a/.config/KDE/Sonnet.conf"))
    assert not by_qt.is_one("kwinrc") and not by_qt.is_one("NotKDE/Sonnet.conf")


@pytest.mark.parametrize("words", [QT5, QT6])
@pytest.mark.parametrize("before", [None, "KWin"])
def test_a_restore_writes_them_as_they_were(old, tmp_path, activate, words, before):
    write(old, words)
    backup = save(old)
    new = activate(tmp_path / "new")
    if before is not None:
        write(new, before)
    restore(backup)
    assert (new / FILE).read_text() == TEXT.format(words)


def test_the_same_words_written_by_plasma_5_are_no_change(old, tmp_path, activate, capsys):
    write(old, QT5)
    backup = save(old)
    new = activate(tmp_path / "new")
    write(new, QT6)
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    assert (new / FILE).read_text() == TEXT.format(QT6)


def test_the_home_folder_is_adjusted(old, tmp_path, activate):
    write(old, rf"6\" nail, {old}/x")
    backup = save(old)
    new = activate(tmp_path / "new")
    restore(backup)
    assert (new / FILE).read_text() == TEXT.format(rf"6\" nail, {new}/x")


def test_undo_and_comparing(old, tmp_path, activate, monkeypatch, capsys):
    write(old, QT5)
    monkeypatch.setattr(plasma, "version", lambda: "5.27.12")
    backup = save(old)
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    new = activate(tmp_path / "new")
    write(new, "KWin")
    restore(backup)
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (new / FILE).read_text() == TEXT.format("KWin")
    other = new.parent / "two.keepsake.tar.gz"
    write(new, QT6)
    assert cli.main(["save", str(other)]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["diff", "--json", str(backup), "--base", str(other)]) == cli.EXIT_OK
    config = json.loads(capsys.readouterr().out)["config"]
    assert not any(c["changes"] for c in config if c["file"] == "KDE/Sonnet.conf")


def test_they_are_shown_in_plain_text():
    names = small_names.SmallNames()

    def shown(key: str, value: str) -> str | None:
        return names.find("KDE/Sonnet.conf", GENERAL, key, value).value

    assert shown("ignore_de_DE", QT5) == ", ".join(WORDS)
    assert shown("ignore_de_DE", "@Invalid()") == "empty"
    assert shown("skipRunTogether", "false") is None  # shown as on and off


def test_a_file_read_in_whole_stays_byte_for_byte(tmp_path):
    path = write(tmp_path, QT5)
    document = KConfigFile.read(path)
    assert document.verbatim and document.get(GENERAL, "ignore_de_DE") == QT5
    document.set(GENERAL, "ignore_de_DE", QT5)
    assert document.dump() == path.read_bytes()
