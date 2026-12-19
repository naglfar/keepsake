"""Members a made-up archive may hold, which Keepsake never writes: they are left out
instead of failing half-way through a restore."""

import io
import tarfile
from pathlib import Path

import pytest

from keepsake import archive, cli

SCHEMES = "categories/appearance/data/color-schemes"


@pytest.fixture
def saved(tmp_path, activate) -> Path:
    old = activate(tmp_path / "old")
    (old / ".config/kdeglobals").write_text("[General]\nColorScheme=A\n")
    schemes = old / ".local/share/color-schemes"
    schemes.mkdir()
    (schemes / "A.colors").write_text("[General]\nName=A\n")
    assert cli.main(["save", "-c", "appearance", str(tmp_path / "b")]) == cli.EXIT_OK
    activate(tmp_path / "new")
    return tmp_path / "b.keepsake.tar.gz"


def extended(source: Path, *added: tarfile.TarInfo, replace: bool = False) -> Path:
    """``source`` with members added at the end, or with ``replace`` in place of those of
    their names; regular files get one line of content."""
    target = source.with_name("made.keepsake.tar.gz")
    names = {a.name for a in added} if replace else set()
    with tarfile.open(source, "r:gz") as old, tarfile.open(target, "w:gz") as new:
        for info in old.getmembers():
            if info.name in names:
                continue
            new.addfile(info, old.extractfile(info) if info.isfile() else None)
        for info in added:
            content = b"added\n" if info.isfile() else b""
            info.size = len(content)
            new.addfile(info, io.BytesIO(content) if info.isfile() else None)
    return target


def link(name: str, to: str) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type, info.linkname = tarfile.SYMTYPE, to
    return info


def test_a_second_member_of_the_same_path_is_ignored(saved, capsys):
    made = extended(
        saved,
        link(f"{SCHEMES}/A.colors", "B.colors"),
        tarfile.TarInfo(f"{SCHEMES}/./A.colors"),  # the same path, written another way
    )
    with archive.Archive(made) as opened:
        assert opened.ignored == [f"{SCHEMES}/A.colors", f"{SCHEMES}/./A.colors"]
    assert cli.main(["restore", str(made), "--yes"]) == cli.EXIT_OK
    restored = Path.home() / ".local/share/color-schemes/A.colors"
    assert not restored.is_symlink() and restored.read_text() == "[General]\nName=A\n"


@pytest.mark.parametrize("member", [link(SCHEMES, "."), tarfile.TarInfo(SCHEMES)])
def test_a_member_in_the_place_of_its_folder_is_skipped(saved, capsys, member):
    made = extended(saved, member, replace=True)
    capsys.readouterr()
    assert cli.main(["diff", str(made)]) == cli.EXIT_OK
    assert "takes the place of its folder" in capsys.readouterr().out
    assert cli.main(["restore", str(made), "--yes"]) == cli.EXIT_OK
    folder = Path.home() / ".local/share/color-schemes"
    assert folder.is_dir() and not folder.is_symlink()
