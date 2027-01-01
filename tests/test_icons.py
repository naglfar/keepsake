"""Icons on the desktop and in panels: Plasma keeps a file for each."""

import tarfile
from pathlib import Path

import pytest

from keepsake import cli

LAYOUT = """[Containments][1]
formfactor=0
lastScreen=0
plugin=org.kde.plasma.folder

[Containments][1][Applets][2]
plugin=org.kde.plasma.icon

[Containments][1][Applets][2][Configuration]
localPath={home}/.local/share/plasma_icons/tool.desktop
url=file:///usr/share/applications/tool.desktop
"""
TOOL = """[Desktop Entry]
Exec={home}/scripts/tool.sh %u
Icon={home}/Pictures/tool.png
Name=My own name
Type=Application

[Desktop Action other]
Exec={home}/scripts/other.sh
Name=Other
"""
LINK = """[Desktop Entry]
Icon={home}/.cache/favicons/example.org.png
Name=Example
Type=Link
URL[$e]=file://{home}/Documents
"""


def fill(home: Path) -> None:
    icons = home / ".local/share/plasma_icons"
    for path, text in (
        (home / ".config/plasma-org.kde.plasma.desktop-appletsrc", LAYOUT),
        (icons / "tool.desktop", TOOL),
        (icons / "link.desktop", LINK),
        (icons / "notes.txt", "not an icon"),
        (home / "scripts/tool.sh", "#!/bin/sh\n"),
        (home / "Pictures/tool.png", "a picture"),
        (home / ".cache/favicons/example.org.png", "a picture"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.replace("{home}", str(home)))
    (icons / "tool.desktop").chmod(0o744)
    (home / "scripts/tool.sh").chmod(0o755)


@pytest.fixture
def backup(tmp_path, activate) -> Path:
    fill(activate(tmp_path / "old"))
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", str(target)]) == cli.EXIT_OK
    return target


def test_an_icon_comes_back_with_its_picture_and_script(backup, tmp_path, activate, capsys):
    home = activate(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert "is missing" not in capsys.readouterr().out
    icons = home / ".local/share/plasma_icons"
    assert (icons / "tool.desktop").read_text() == TOOL.replace("{home}", str(home))
    assert (icons / "tool.desktop").stat().st_mode & 0o100  # KIO does not start it otherwise
    assert (icons / "link.desktop").read_text() == LINK.replace("{home}", str(home))
    assert not (icons / "notes.txt").exists()
    layout = (home / ".config/plasma-org.kde.plasma.desktop-appletsrc").read_text()
    assert f"localPath={icons}/tool.desktop" in layout
    assert (home / "scripts/tool.sh").stat().st_mode & 0o100
    for picture in ("Pictures/tool.png", ".cache/favicons/example.org.png"):
        assert (home / picture).read_text() == "a picture"
        assert not (home / picture).stat().st_mode & 0o111
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not icons.exists() and not (home / "Pictures/tool.png").exists()


def test_a_missing_program_is_named_once(tmp_path, activate, capsys):
    old = activate(tmp_path / "old")
    fill(old)
    (old / "scripts/tool.sh").unlink()
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", str(target)]) == cli.EXIT_OK
    activate(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["restore", "--yes", str(target)]) == cli.EXIT_OK
    said = capsys.readouterr().out
    assert said.count("tool.sh is missing") == 1 and "other.sh" not in said
    assert "icon on the desktop or in a panel" in said


@pytest.mark.parametrize("picture", [".ssh/id.png", "notes.txt"])
def test_only_a_picture_is_taken_for_one(tmp_path, activate, picture):
    old = activate(tmp_path / "old")
    fill(old)
    path = old / picture
    path.parent.mkdir(exist_ok=True)
    path.write_text("private")
    tool = old / ".local/share/plasma_icons/tool.desktop"
    tool.write_text(tool.read_text().replace("Pictures/tool.png", picture))
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", str(target)]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(target)]) == cli.EXIT_OK
    assert (new / ".local/share/plasma_icons/tool.desktop").exists()
    assert not (new / picture).exists()


def test_without_files_there_are_no_pictures(tmp_path, activate):
    fill(activate(tmp_path / "old"))
    target = tmp_path / "one.keepsake.tar.gz"
    for option, there in (("--leave-out=wallpapers", True), ("--no-files", False)):
        assert cli.main(["save", "--force", option, str(target)]) == cli.EXIT_OK
        with tarfile.open(target) as tar:
            assert any("Pictures/tool.png" in name for name in tar.getnames()) == there
