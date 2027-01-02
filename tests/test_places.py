"""The places in the sidebar of Dolphin and the file dialog."""

from pathlib import Path

import pytest

from keepsake import cli, host
from keepsake.places import Places

HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xbel>\n'
    '<xbel xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks">\n'
)
COUNT = iter(range(1, 10_000))


def notes(**told: str) -> str:
    return (
        '<info><metadata owner="http://www.kde.org">'
        + "".join(f"<{key}>{value}</{key}>" for key, value in told.items())
        + "</metadata></info>"
    )


def place(title: str, address: str, **told: str) -> str:
    told = {"ID": f"{next(COUNT)}/0"} | told
    icon = '<metadata owner="http://freedesktop.org"><bookmark:icon name="folder"/></metadata>'
    inner = notes(**told).replace("<info>", "<info>" + icon)
    return f' <bookmark href="{address}">\n  <title>{title}</title>\n  {inner}\n </bookmark>\n'


def disk(uuid: str, **told: str) -> str:
    told = {"UDI": "/org/" + uuid, "uuid": uuid, "isSystemItem": "true"} | told
    return f" <separator>{notes(**told)}</separator>\n"


def xbel(*entries: str, **told: str) -> str:
    return HEAD + notes(**({"kde_places_version": "4"} | told)) + "".join(entries) + "</xbel>\n"


def file(home: Path) -> Path:
    return home / ".local/share/user-places.xbel"


def titles(home: Path) -> list[str]:
    found = Places.parse(file(home).read_bytes())
    texts = [e.getElementsByTagName("title") for e in found._entries()]
    return [t[0].firstChild.data if t else "disk" for t in texts]


def addresses(home: Path) -> list[str]:
    found = Places.parse(file(home).read_bytes())
    return [e.getAttribute("href") for e in found._entries()]


@pytest.fixture
def old(tmp_path, activate) -> Path:
    return activate(tmp_path / "old")


def save(tmp_path: Path) -> Path:
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", "--force", str(target)]) == cli.EXIT_OK
    return target


def restore(backup: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(backup)]) == cli.EXIT_OK


@pytest.fixture
def another(tmp_path, activate, monkeypatch):
    """Go on with another system."""

    def use() -> Path:
        monkeypatch.setattr(host, "identity", lambda: "another-system")
        return activate(tmp_path / "new home")

    return use


def test_order_names_and_hidden_ones_come_back_and_new_places_stay(old, tmp_path, capsys):
    home = place("Home", f"file://{old}", isSystemItem="true")
    trash = place("Trash", "trash:/", isSystemItem="true", IsHidden="true")
    mine = place("Work", f"file://{old}/work", ID="7/7")
    file(old).write_text(xbel(mine, trash, home, disk("one", IsHidden="true")))
    backup = save(tmp_path)
    before = xbel(
        home,
        trash.replace("<IsHidden>true</IsHidden>", ""),
        place("Renamed", f"file://{old}/work/2", ID="7/7"),  # the same one, changed since
        disk("one"),
        disk("two"),
        place("Later", "smb://server/share"),
    )
    file(old).write_text(before)
    restore(backup)
    assert titles(old) == ["Work", "Trash", "Home", "disk", "disk", "Later"]
    text = file(old).read_text()
    assert text.count("<IsHidden>true</IsHidden>") == 2
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>') and "<!DOCTYPE xbel>" in text
    assert '<bookmark:icon name="folder"/>' in text  # KDE looks for exactly this name
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert file(old).read_text() == before


def test_the_same_places_on_another_system_are_no_change(old, tmp_path, another, capsys):
    """Only the numbers that KDE gives them differ, and that one is said not to be hidden."""

    def made(home: Path, **told: str) -> str:
        return xbel(place("Trash", "trash:/", **told), place("Home", f"file://{home}"))

    file(old).write_text(made(old))
    backup = save(tmp_path)
    new = another()
    address = str(new).replace(" ", "%20")
    here = made(Path(address), IsHidden="false")
    file(new).write_text(here)
    capsys.readouterr()
    restore(backup)
    assert "user-places" not in capsys.readouterr().out
    assert file(new).read_text() == here


def test_a_disk_that_is_in_the_list_twice(old, tmp_path, capsys):
    """KDE makes such lists. They must not grow with each restore."""
    one, two = disk("one"), disk("one", IsHidden="true")
    file(old).write_text(xbel(one, place("Mine", "file:///"), two))
    backup = save(tmp_path)
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    file(old).write_text(xbel(two, one, one))
    restore(backup)
    assert titles(old) == ["disk", "Mine", "disk", "disk"]
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out


def test_places_on_a_missing_disk_only_if_wanted(old, tmp_path, another, capsys):
    there = tmp_path / "disk"
    there.mkdir()
    file(old).write_text(
        xbel(
            place("In the home folder", f"file://{old}/not%20yet/%C3%BC"),
            place("Gone", "file:///no-such-disk/films"),
            place("Here", f"file://{there}"),
            place("Server", "sftp://server/no-such-disk"),
        )
    )
    backup = save(tmp_path)
    new = another()
    capsys.readouterr()
    restore(backup)
    assert "user-places.xbel" in capsys.readouterr().out.partition("--system-specific")[2]
    assert titles(new) == ["In the home folder", "Here", "Server"]
    assert addresses(new)[0] == f"file://{tmp_path}/new%20home/not%20yet/%C3%BC"
    restore(backup, "--system-specific")
    assert titles(new) == ["In the home folder", "Gone", "Here", "Server"]
    capsys.readouterr()
    restore(backup)  # one that is here is never taken away
    assert "already matches" in capsys.readouterr().out


def test_folders_that_are_called_something_else_here(old, tmp_path, another):
    """As in another language: only KDE's own place for it leads to the one here."""
    (old / "Dokumente").mkdir()
    file(old).write_text(
        xbel(
            place("Documents", f"file://{old}/Dokumente", isSystemItem="true", IsHidden="true"),
            place("Mine", f"file://{old}/Dokumente"),
        )
    )
    backup = save(tmp_path)
    new = another()
    (new / "Documents").mkdir()
    (new / ".config/user-dirs.dirs").write_text('XDG_DOCUMENTS_DIR="$HOME/Documents"\n')
    address = f"file://{tmp_path}/new%20home"
    file(new).write_text(xbel(place("Documents", f"{address}/Documents", isSystemItem="true")))
    restore(backup)
    assert titles(new) == ["Documents", "Mine"]
    assert addresses(new) == [f"{address}/Documents", f"{address}/Dokumente"]
    assert "<IsHidden>true" in file(new).read_text()


@pytest.mark.parametrize("order", [("Mine", "Documents"), ("Documents", "Mine")])
@pytest.mark.parametrize("make", [True, False])
def test_folders_that_the_same_restore_changes(old, tmp_path, another, make, order, capsys):
    """KDE's own place leads to the folder that is set afterward, also if nothing else in the
    list would change."""
    folders = 'XDG_DOCUMENTS_DIR="$HOME/{}"\n'
    (old / "Papers").mkdir()
    (old / ".config/user-dirs.dirs").write_text(folders.format("Papers"))

    def made(home: str, name: str, order: tuple[str, ...] = order) -> str:
        entries = {
            "Documents": place("Documents", f"file://{home}/{name}", isSystemItem="true"),
            "Mine": place("Mine", "file:///"),
        }
        return xbel(*(entries[title] for title in order))

    file(old).write_text(made(str(old), "Papers"))
    backup = save(tmp_path)
    new = another()
    address = str(new).replace(" ", "%20")
    (new / "Dokumente").mkdir()
    (new / ".config/user-dirs.dirs").write_text(folders.format("Dokumente"))
    file(new).write_text(made(address, "Dokumente", ("Documents", "Mine")))
    restore(backup, *["--create-folders"] * make)
    assert titles(new) == list(order)
    name = "Papers" if make else "Dokumente"
    assert f"file://{address}/{name}" in addresses(new)
    assert name in (new / ".config/user-dirs.dirs").read_text()
    if make:
        capsys.readouterr()
        restore(backup)
        assert "already matches" in capsys.readouterr().out


def test_kde_still_adds_what_an_older_list_does_not_have(old, tmp_path):
    file(old).write_text(xbel(place("Home", "file:///"), kde_places_version="3"))
    backup = save(tmp_path)
    file(old).write_text(xbel(place("Home", "file:///"), withRecentlyUsed="true"))
    restore(backup)
    text = file(old).read_text()
    assert "<kde_places_version>3<" in text and "<withRecentlyUsed>true<" in text


def test_a_file_without_kdes_prefixes(old, tmp_path, another):
    """KDE only declares them in files it creates, but uses them in any."""

    def bare(*entries: str) -> str:
        return xbel(*entries).replace(HEAD, "<xbel>\n")

    mine = place("Mine", f"file://{old}/a")
    file(old).write_text(bare(mine, place("Trash", "trash:/")))
    backup = save(tmp_path)
    new = another()
    for write in (bare, xbel):
        file(new).parent.mkdir(parents=True, exist_ok=True)
        file(new).write_text(write(place("Here", "file:///b"), place("Trash", "trash:/")))
        restore(backup)
        assert titles(new) == ["Mine", "Trash", "Here"]
        assert addresses(new)[0] == f"file://{new}/a".replace(" ", "%20")
        text = file(new).read_text()
        assert text.count("xmlns:bookmark=") == 1 and text.count("<bookmark:icon") == 3
    assert Places.parse(bare(mine).encode()).same_as(Places.parse(xbel(mine).encode()))


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<xbel>",
        b"<other/>",
        b'<!DOCTYPE xbel [<!ENTITY a "b">]><xbel>&a;</xbel>',
        b'<?xml version="1.0" encoding="no-such"?><xbel/>',
    ],
)
def test_what_is_no_list_of_places(old, tmp_path, content, capsys):
    assert Places.parse(content) is None
    file(old).write_bytes(content)
    backup = save(tmp_path)
    mine = xbel(place("Mine", "file:///"))
    file(old).write_text(mine)
    restore(backup)
    assert file(old).read_text() == mine
    file(old).write_text(mine)
    backup = save(tmp_path)
    file(old).write_bytes(content)  # a broken one here is replaced
    restore(backup)
    assert titles(old) == ["Mine"]
