"""Damaged or made-up archives are refused with a message, before anything is written."""

import contextlib
import io
import json
import tarfile
import zlib
from pathlib import Path

import pytest

from keepsake import archive, cli, plan


@pytest.fixture
def saved(tmp_path, activate) -> Path:
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
    activate(tmp_path / "new")
    return tmp_path / "b.keepsake.tar.gz"


def rewritten(source: Path, target: Path, **members: bytes) -> Path:
    """A copy of ``source`` with members replaced or added (``__`` stands for ``/``)."""
    changed = {name.replace("__", "/"): data for name, data in members.items()}
    with tarfile.open(source, "r:gz") as old, tarfile.open(target, "w:gz") as new:
        for info in old.getmembers():
            if info.name in changed:
                continue
            new.addfile(info, old.extractfile(info) if info.isfile() else None)
        for name, data in changed.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            new.addfile(info, io.BytesIO(data))
    return target


def meta(source: Path) -> dict:
    with tarfile.open(source, "r:gz") as tar:
        return json.loads(tar.extractfile(archive.METADATA_NAME).read())


def refused(capsys, path: Path, message: str) -> None:
    capsys.readouterr()
    assert cli.main(["restore", str(path), "--yes"]) == cli.EXIT_ERROR
    err = capsys.readouterr().err
    assert message in err, err
    assert "Traceback" not in err
    assert not (Path.home() / ".config/kwinrc").exists()


def test_a_cut_off_archive(saved, tmp_path, capsys):
    data = saved.read_bytes()
    cut = tmp_path / "cut.keepsake.tar.gz"
    cut.write_bytes(data[: len(data) // 2])
    refused(capsys, cut, "damaged or incomplete archive")


def test_an_archive_cut_off_anywhere_is_refused_or_read(saved, tmp_path):
    """Every length short of the whole, also within the first bytes: refused with a
    message, never another exception. Missing only its last bytes (the end of the tar
    archive and of the gzip stream), it can still be read: every member is there in full."""
    data = saved.read_bytes()
    cut = tmp_path / "cut.keepsake.tar.gz"
    for length in range(len(data)):
        cut.write_bytes(data[:length])
        with contextlib.suppress(archive.ArchiveError):
            archive.Archive(cut).close()


def test_corrupt_compressed_data(saved, tmp_path, capsys):
    """Garbled bytes in the middle: whatever they hit, a message and no traceback."""
    packed = bytearray(saved.read_bytes())
    middle = len(packed) // 2
    packed[middle : middle + 16] = bytes(16)
    broken = tmp_path / "broken.keepsake.tar.gz"
    broken.write_bytes(bytes(packed))
    refused(capsys, broken, "keepsake: ")


def test_a_read_error_inside_the_archive(saved, capsys, monkeypatch):
    def garbled(*_args):
        raise zlib.error("invalid stored block lengths")

    monkeypatch.setattr(tarfile.TarFile, "extractfile", garbled)
    message = "keepsake: keepsake.json: damaged archive (invalid stored block lengths)\n"
    refused(capsys, saved, message)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("plasma", 6),
        ("home", ["/home/x"]),
        ("screens", {"name": "DP-1"}),
        ("screens", [{"name": "DP-1", "model": ["a", "list"]}]),
        ("activities", ["id"]),
        ("activities", {"ids": {"a": 1}}),
        ("migrations", {"kconf_update": {"x.upd": "not-a-list"}}),
        ("manifest", "6"),
    ],
)
def test_metadata_of_another_form(saved, tmp_path, capsys, key, value):
    content = meta(saved) | {key: value}
    made = rewritten(
        saved, tmp_path / "made.keepsake.tar.gz", **{"keepsake.json": json.dumps(content).encode()}
    )
    refused(capsys, made, "keepsake.json: unexpected content")


def test_metadata_that_is_no_object(saved, tmp_path, capsys):
    made = rewritten(saved, tmp_path / "made.keepsake.tar.gz", **{"keepsake.json": b"[1, 2]"})
    refused(capsys, made, "unsupported archive format")


def test_a_backup_of_a_newer_version_says_so(saved, tmp_path, capsys):
    content = json.dumps(meta(saved) | {"format": archive.FORMAT + 1}).encode()
    made = rewritten(saved, tmp_path / "made.keepsake.tar.gz", **{"keepsake.json": content})
    refused(capsys, made, "made by a newer version of Keepsake")


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("defaults.json", {"kwinrc": {"Windows": {"Delay": "300"}}}),
        ("defaults.json", ["kwinrc"]),
        ("defaults.json", {"kwinrc": {"Windows": {"Delay": {}}}}),
        ("defaults.json", {"kwinrc": {"Windows": {"Delay": {"value": 300, "type": "Int"}}}}),
        ("defaults.json", {"kwinrc": {"Windows": {"Delay": {"value": "300"}}}}),
        ("store.json", {"not": "a list"}),
        ("favorites.json", [1, 2]),
    ],
)
def test_other_json_of_another_form(saved, tmp_path, capsys, name, content):
    made = rewritten(
        saved, tmp_path / "made.keepsake.tar.gz", **{name: json.dumps(content).encode()}
    )
    refused(capsys, made, f"{name}: unexpected content")


def test_a_store_entry_that_cannot_be_read_is_left_out(saved, tmp_path):
    entries = [
        {"provider": "p", "id": "1"},  # no knsrc
        {"knsrc": "plasmoids.knsrc", "provider": "p", "id": "2", "name": "Clock"},
    ]
    path = rewritten(
        saved, tmp_path / "s.tar.gz", **{archive.STORE_NAME: json.dumps(entries).encode()}
    )
    with archive.Archive(path) as opened:
        assert [i.name for i in opened.store] == ["Clock"]


def test_settings_too_large_are_refused_before_reading(saved, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(archive, "MAX_SETTINGS_FILE", 20_000)
    made = rewritten(
        saved,
        tmp_path / "big.keepsake.tar.gz",
        categories__appearance__config__kdeglobals=b"\n" * 20_001,
    )
    refused(capsys, made, "kdeglobals: too large (20001 bytes)")


def test_settings_too_large_together(saved, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(archive, "MAX_SETTINGS_TOTAL", 2500)
    members = {f"categories__appearance__config__file{n}rc": b"\n" * 900 for n in range(3)}
    made = rewritten(saved, tmp_path / "big.keepsake.tar.gz", **members)
    refused(capsys, made, "the settings in the archive are too large")


def test_color_schemes_are_read_up_to_a_total(saved, tmp_path, monkeypatch):
    """They stay in memory: made-up ones that unpack to gigabytes must not fill it."""
    monkeypatch.setattr(plan, "MAX_SETTINGS_FILE", 1000)
    monkeypatch.setattr(plan, "MAX_SETTINGS_TOTAL", 2000)
    folder = "categories__appearance__data__color-schemes__"
    sizes = {"A": 900, "TooLarge": 1001, "B": 900, "OverTotal": 900, "Small": 100}
    members = {f"{folder}{name}.colors": b"\n" * size for name, size in sizes.items()}
    made = rewritten(saved, tmp_path / "schemes.keepsake.tar.gz", **members)
    with archive.Archive(made) as opened:
        assert set(plan._saved_schemes(opened)) == {"A.colors", "B.colors", "Small.colors"}
