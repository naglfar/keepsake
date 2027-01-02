"""The bookmarks of the file dialog, Dolphin and Konqueror."""

from pathlib import Path

import pytest

from keepsake import bookmarks, cli
from keepsake.bookmarks import DOLPHIN, SHARED, Bookmarks

HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xbel>\n'
    '<xbel xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks">\n'
)


def mark(title: str, address: str = "", visits: int = 0) -> str:
    notes = f"<time_visited>1</time_visited><visit_count>{visits}</visit_count>"
    return (
        f'<bookmark href="{address or "https://example.org/" + title}"><title>{title}</title><info>'
        '<metadata owner="http://freedesktop.org"><bookmark:icon name="folder"/></metadata>'
        + (f'<metadata owner="http://www.kde.org">{notes}</metadata>' if visits else "")
        + "</info></bookmark>\n"
    )


def folder(title: str, *entries: str, folded: str = "yes") -> str:
    return f'<folder folded="{folded}"><title>{title}</title>{"".join(entries)}</folder>\n'


def xbel(*entries: str) -> str:
    return HEAD + "".join(entries) + "</xbel>\n"


def put(home: Path, name: str, *entries: str) -> Path:
    path = home / ".local/share" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(xbel(*entries))
    return path


def tree(content: bytes | str) -> list:
    """The titles, with folders as lists that begin with their own."""
    parsed = Bookmarks.parse(content.encode() if isinstance(content, str) else content)

    def of(node) -> list:
        found = []
        for entry in bookmarks._entries(node):
            title = bookmarks.xbel.title(entry) or "---"
            found.append([title, *of(entry)] if entry.tagName == "folder" else title)
        return found

    return of(parsed._root)


def merged(saved: str, here: str) -> list:
    result = Bookmarks.parse(saved.encode())
    result.add(Bookmarks.parse(here.encode()))
    again = Bookmarks.parse(saved.encode())
    again.add(Bookmarks.parse(result.dump()))
    assert again.same_as(result)  # a second restore changes nothing
    return tree(result.dump())


@pytest.fixture
def old(tmp_path, activate) -> Path:
    return activate(tmp_path / "old")


def save(tmp_path: Path) -> Path:
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", "--force", str(target)]) == cli.EXIT_OK
    return target


def restore(backup: Path) -> None:
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK


def test_new_ones_stay_in_their_folders():
    saved = xbel(mark("a"), folder("Work", mark("b"), "<separator/>", mark("c")), mark("d"))
    here = xbel(mark("new"), mark("d"), folder("Work", mark("c"), mark("e")), mark("a"))
    assert merged(saved, here) == ["a", ["Work", "b", "---", "c", "e"], "d", "new"]


def test_folders_that_are_only_here():
    saved = xbel(mark("a"), mark("b"))
    here = xbel(
        folder("Empty"),
        folder("Mine", mark("x"), "<separator/>", folder("Inner", mark("y"))),
        folder("Sorted since", mark("a"), mark("z")),
        folder("All known", mark("b")),
    )
    assert merged(saved, here) == [
        "a", "b", ["Empty"], ["Mine", "x", "---", ["Inner", "y"]], ["Sorted since", "z"],
    ]  # fmt: skip


def test_the_same_address_twice_stays_twice():
    twice = xbel(mark("one", "https://example.org"), mark("two", "https://example.org"))
    assert merged(twice, twice) == ["one", "two"]
    once = xbel(mark("one", "https://example.org"))
    assert merged(once, twice) == ["one", "two"]


def test_what_kde_notes_by_itself_is_no_change(old, tmp_path, capsys):
    path = put(old, SHARED, mark("a", visits=1), folder("F", mark("b")))
    backup = save(tmp_path)
    put(old, SHARED, mark("a", visits=9), folder("F", mark("b"), folded="no"))
    before = path.read_text()
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out and path.read_text() == before


def test_the_home_folder_is_adjusted_in_folders_too(old, tmp_path, activate):
    address = f"file://{old}/My%20notes"
    put(old, SHARED, folder("F", mark(f"file://{old}/My notes", address), mark("Mine", address)))
    backup = save(tmp_path)
    new = activate(tmp_path / "new")
    restore(backup)
    text = (new / ".local/share" / SHARED).read_text()
    assert str(old) not in text and text.count(f'href="file://{new}/My%20notes"') == 2
    assert tree(text) == [["F", f"file://{new}/My notes", "Mine"]]
    assert "<!DOCTYPE xbel>" in text and "xmlns:bookmark" in text


def test_undo(old, tmp_path):
    path = put(old, SHARED, mark("a"))
    backup = save(tmp_path)
    before = put(old, SHARED, mark("b")).read_bytes()
    restore(backup)
    assert tree(path.read_bytes()) == ["a", "b"]
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert path.read_bytes() == before


def test_dolphins_own_are_not_hidden_by_a_new_shared_file(old, tmp_path, activate):
    """Dolphin does not read its own file once the other one is there."""
    put(old, SHARED, mark("a"))
    backup = save(tmp_path)
    new = activate(tmp_path / "new")
    own = put(new, DOLPHIN, mark("b"))
    restore(backup)
    assert tree((new / ".local/share" / SHARED).read_bytes()) == ["a", "b"]
    assert tree(own.read_bytes()) == ["b"]


def test_dolphins_own_go_into_the_shared_file_if_it_is_there(old, tmp_path, activate):
    put(old, DOLPHIN, mark("a"))
    backup = save(tmp_path)
    new = activate(tmp_path / "new")
    shared = put(new, SHARED, mark("b"))
    restore(backup)
    assert tree(shared.read_bytes()) == ["a", "b"]
    assert not (new / ".local/share" / DOLPHIN).exists()


def test_a_file_that_is_none_is_left_out(old, tmp_path, activate):
    path = put(old, "konqueror/bookmarks.xml")
    path.write_text('<!DOCTYPE x [<!ENTITY a "b">]><xbel>&a;</xbel>')
    put(old, SHARED, mark("a"))
    backup = save(tmp_path)
    new = activate(tmp_path / "new")
    restore(backup)
    assert not (new / ".local/share/konqueror/bookmarks.xml").exists()


def test_files_that_could_do_harm_are_none():
    def nested(depth: int) -> bytes:
        return b"<xbel>" + b"<folder>" * depth + b"</folder>" * depth + b"</xbel>"

    assert Bookmarks.parse(nested(50)) is not None
    assert Bookmarks.parse(nested(3000)) is None
    entity = '<?xml version="1.0" encoding="{}"?><!DOCTYPE xbel [<!ENTITY a "b">]><xbel>&a;</xbel>'
    for encoding in ("utf-8", "utf-16"):
        assert Bookmarks.parse(entity.format(encoding).encode(encoding)) is None


def test_a_name_in_several_parts_gets_no_line_breaks():
    parsed = Bookmarks.parse(b"<xbel><folder><title>a <![CDATA[<b>]]> c</title></folder></xbel>")
    assert b"<title>a &lt;b&gt; c</title>" in parsed.dump()
    assert tree(parsed.dump()) == [["a <b> c"]]


def test_those_of_the_file_browser_in_kate(old, tmp_path, activate, capsys):
    put(old, bookmarks.KATE, mark("saved", f"file://{old}/work"))
    backup = str(tmp_path / "kate.keepsake.tar.gz")
    assert cli.main(["save", "-c", "kate", backup]) == cli.EXIT_OK
    new = activate(tmp_path / "another")
    path = put(new, bookmarks.KATE, mark("here"))
    assert cli.main(["restore", "--yes", backup]) == cli.EXIT_OK
    assert tree(path.read_bytes()) == ["saved", "here"]
    assert f"file://{new}/work" in path.read_text()
    capsys.readouterr()
    assert cli.main(["restore", "--yes", backup]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out
