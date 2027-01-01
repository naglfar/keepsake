"""Dolphin's view for all folders: in a file, or in an attribute of the folder."""

import tarfile
from pathlib import Path

import pytest

from keepsake import cli, folder_view
from keepsake.kconfig import KConfigFile

LIST = b"[Dolphin]\nSortRole=size\nTimestamp=2026,5,1,10,0,0\nVersion=4\nViewMode=1\n"
ICONS = b"[Dolphin]\nTimestamp=2026,9,9,9,9,9\nVersion=4\nZoomLevel=3\n"
NAME = f"categories/dolphin/data/{folder_view.FILE}"


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return activate(tmp_path / "home")


@pytest.fixture
def attributes(monkeypatch) -> dict[Path, bytes]:
    """Instead of real ones, which not every disk can keep."""
    found: dict[Path, bytes] = {}
    monkeypatch.setattr(folder_view, "_attribute", found.get)
    return found


def file(home: Path) -> Path:
    return home / ".local/share" / folder_view.FILE


def put(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def dolphin_moves(home: Path, attributes: dict[Path, bytes]) -> None:
    """What Dolphin does when it is opened, if the file has a view."""
    path = file(home)
    if path.exists() and folder_view.has_view(path.read_bytes()):
        attributes[path.parent] = path.read_bytes()
        path.unlink()


def view(home: Path) -> dict[str, str]:
    """What Dolphin shows, without the time and the version."""
    document = KConfigFile.parse(folder_view.read(file(home)) or b"")
    entries = {k[0]: e.value for k, e in document.entries(("Dolphin",)).items()}
    return {k: v for k, v in entries.items() if k not in ("Timestamp", "Version")}


def save(tmp_path: Path) -> Path:
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", "--force", str(target)]) == cli.EXIT_OK
    return target


def saved(backup: Path) -> bytes | None:
    with tarfile.open(backup) as tar:
        return tar.extractfile(NAME).read() if NAME in tar.getnames() else None


def restore(backup: Path) -> None:
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK


def undo() -> None:
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK


def test_it_is_saved_from_the_file_or_the_attribute_without_its_time(home, attributes, tmp_path):
    expected = LIST.replace(b"Timestamp=2026,5,1,10,0,0\n", b"")
    put(file(home), LIST)
    assert saved(save(tmp_path)) == expected
    dolphin_moves(home, attributes)
    assert not file(home).exists()
    assert saved(save(tmp_path)) == expected
    put(file(home), ICONS)  # Dolphin reads the file first
    assert b"ZoomLevel=3" in saved(save(tmp_path))
    put(file(home), b"[Desktop Entry]\nIcon=folder-red\n")  # not about the view
    assert b"ViewMode=1" in saved(save(tmp_path))


def test_nothing_is_saved_if_nothing_is_set_and_never_those_of_single_folders(
    home, attributes, tmp_path
):
    other = file(home).parents[1] / "local/secret/.directory"
    put(other, LIST)
    attributes[other.parent] = LIST
    settings = home / ".config/dolphinrc"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text("[General]\nShowFullPath=true\n")
    with tarfile.open(save(tmp_path)) as tar:
        assert not [name for name in tar.getnames() if "view_properties" in name]


@pytest.mark.parametrize("before", [None, ICONS])
@pytest.mark.parametrize("in_attribute", [False, True])
@pytest.mark.parametrize("opened", [False, True])
def test_undo_works_wherever_dolphin_has_put_it(
    home, attributes, tmp_path, before, in_attribute, opened
):
    put(file(home), LIST)
    backup = save(tmp_path)
    file(home).unlink()
    if before and in_attribute:
        file(home).parent.mkdir(exist_ok=True)
        attributes[file(home).parent] = before
    elif before:
        put(file(home), before)
    earlier = view(home)
    restored = {"SortRole": "size", "ViewMode": "1"}

    def open_dolphin() -> None:
        if opened:
            dolphin_moves(home, attributes)

    restore(backup)
    assert view(home) == restored
    open_dolphin()
    undo()
    assert view(home) == earlier
    open_dolphin()
    undo()  # the undo
    assert view(home) == restored


def test_a_restore_changes_nothing_if_only_the_time_differs(home, attributes, tmp_path, capsys):
    put(file(home), LIST)
    backup = save(tmp_path)
    dolphin_moves(home, attributes)
    attributes[file(home).parent] = LIST.replace(b"2026,5,1", b"2026,7,7")
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    assert not file(home).exists()


def test_a_link_in_its_place_stays(home, attributes, tmp_path):
    put(file(home), LIST)
    backup = save(tmp_path)
    file(home).unlink()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_bytes(ICONS)
    file(home).symlink_to(elsewhere)
    restore(backup)
    assert file(home).is_symlink()
    assert elsewhere.read_bytes() == ICONS


def test_the_attribute_is_looked_up_under_dolphins_name(tmp_path, monkeypatch):
    asked = []

    def getxattr(path, name):
        asked.append((path, name))
        raise OSError

    monkeypatch.setattr(folder_view.os, "getxattr", getxattr, raising=False)
    assert folder_view.read(tmp_path / ".directory") is None
    assert asked == [(tmp_path, "user.kde.fm.viewproperties#1")]
