"""Settings files that are symbolic links (a dotfiles repository) stay links."""

import json
import os
from pathlib import Path

import pytest

from keepsake import apply, cli, migrations, store
from keepsake.kconfig import KConfigFile


@pytest.fixture
def backup(tmp_path, activate) -> Path:
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    assert cli.main(["save", "-c", "window-management", str(tmp_path / "b")]) == cli.EXIT_OK
    activate(tmp_path / "new")
    return tmp_path / "b.keepsake.tar.gz"


@pytest.fixture
def dotfiles() -> Path:
    """``~/.config/kwinrc`` is a relative link into ``~/dotfiles``."""
    folder = Path.home() / "dotfiles"
    folder.mkdir()
    (folder / "kwinrc").write_text("# mine\n[Windows]\nFocusPolicy=ClickToFocus\n")
    (Path.home() / ".config/kwinrc").symlink_to("../dotfiles/kwinrc")
    return folder


def test_a_restore_writes_where_the_link_leads(backup, dotfiles):
    link = Path.home() / ".config/kwinrc"
    assert cli.main(["restore", str(backup), "--yes"]) == cli.EXIT_OK
    assert link.is_symlink() and os.readlink(link) == "../dotfiles/kwinrc"
    assert (dotfiles / "kwinrc").read_text().startswith("# mine\n")
    assert "FocusFollowsMouse" in (dotfiles / "kwinrc").read_text()

    # The backup holds the content, at the place it is in.
    [folder] = (Path.home() / ".local/state/keepsake/backups").iterdir()
    saved = folder / "files" / (dotfiles / "kwinrc").relative_to("/")
    assert "ClickToFocus" in saved.read_text()
    assert json.loads((folder / "absent.json").read_text()) == []


def test_layout_edits_write_where_the_link_leads(tmp_path, activate):
    home = activate(tmp_path / "home")
    real = home / "dotfiles/appletsrc"
    real.parent.mkdir()
    real.write_text("[A]\nb=1\n")
    link = home / ".config/plasma-org.kde.plasma.desktop-appletsrc"
    link.symlink_to(real)
    result = apply.edit_files(
        [link], lambda: {link: b"[A]\nb=2\n"}, home / ".local/state", reload=False
    )
    assert link.is_symlink() and real.read_text() == "[A]\nb=2\n"
    assert (result.backup / "files" / real.relative_to("/")).read_text() == "[A]\nb=1\n"


def test_migration_records_are_written_where_the_link_leads(tmp_path):
    real = tmp_path / "dotfiles/kconf_updaterc"
    real.parent.mkdir()
    real.write_text("[kwin.upd]\ndone=a\n")
    link = tmp_path / "kconf_updaterc"
    link.symlink_to(real)
    migrations._write(link, KConfigFile.parse(b"[kwin.upd]\ndone=\n"))
    assert link.is_symlink() and real.read_text() == "[kwin.upd]\ndone=\n"


def test_a_registry_that_cannot_be_written_is_an_error(tmp_path, monkeypatch):
    def refuse(*_args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(store.os, "replace", refuse)
    item = store.StoreItem("icons.knsrc", "api.kde-look.org", "1", "Theme")
    with pytest.raises(OSError, match="No space left"):
        store.register(tmp_path / "share", item, tmp_path)
    assert list((tmp_path / "share" / store.REGISTRY_FOLDER).iterdir()) == []
