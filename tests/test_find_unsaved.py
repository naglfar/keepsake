"""The tool that finds settings no category has."""

import runpy
from pathlib import Path

from keepsake.manifest import load_builtin

TOOL = runpy.run_path(str(Path(__file__).parent.parent / "tools/find_unsaved.py"))


def program(path: Path, *names: str, kde: bool = True) -> Path:
    """As Qt has its texts in a program, and one of them in plain bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    content = b"\x7fELF\1\0" + (b"libKF6ConfigCore.so.6\0" if kde else b"") + b"plainrc\0\1"
    path.write_bytes(content + b"\0\0\1".join(n.encode("utf-16-le") for n in names) + b"\0\0")
    return path


def test_names_in_programs_of_kde(tmp_path):
    path = program(tmp_path / "a", "/user-places.xbel", "kio/servicemenus", "some text", "kiorc")
    assert {"user-places.xbel", "kio/servicemenus", "kiorc", "plainrc"} <= TOOL["names_in"](path)
    assert TOOL["names_in"](program(tmp_path / "b", "kiorc", kde=False)) == set()
    (tmp_path / "link").symlink_to(path)
    assert TOOL["names_in"](tmp_path / "link") == set()
    (tmp_path / "script").write_text("#!/bin/sh\nlibKF6 kiorc\n")
    assert TOOL["names_in"](tmp_path / "script") == set()


def test_what_counts_as_a_name(tmp_path):
    config, mine, system = (tmp_path / name for name in ("config", "mine", "system"))
    for folder in (
        config,
        mine / "dolphin",
        system / "kio/menus",
        system / "cups",
        system / "kfoo",
    ):
        folder.mkdir(parents=True)
    (config / "here.json").touch()
    (mine / "user-places.xbel").touch()
    (system / "config.kcfg").mkdir()
    (system / "config.kcfg/a.kcfg").write_text('<kcfg><kcfgfile name="describedrc"/></kcfg>')
    (system / "config.kcfg/b.kcfg").write_text("<kcfg>")
    names = {
        "kiorc", "iconSrc", "here.json", "gone.json", "dolphin", "kio/menus", "cups", "kfoo",
        "user-places.xbel",
    }  # fmt: skip
    found = TOOL["find"]([("one", names), ("two", {"kiorc"})], config, [mine, system])
    assert found.settings == {
        "kiorc": {"one", "two"},
        "here.json": {"one"},
        "describedrc": {"a.kcfg"},
    }
    assert set(found.data) == {"dolphin", "kio/menus", "kfoo", "user-places.xbel"}


def test_what_is_saved():
    categories, is_saved = load_builtin(6).categories, TOOL["is_saved"]
    assert is_saved("dolphinrc", categories, settings=True)
    assert is_saved("kio/servicemenus", categories, settings=False)
    assert is_saved("plasma", categories, settings=False)  # a folder in it is
    assert is_saved("applications", categories, settings=False)
    assert not is_saved("no-such-rc", categories, settings=True)
    assert not is_saved("kio_other", categories, settings=False)


def test_nothing_is_both_saved_and_left_out():
    categories = load_builtin(6).categories
    saved = {e.file for c in categories for e in c.config if "/" not in e.file}
    patterns = TOOL["left_out"]("settings")
    assert all(patterns.values())
    both = {f for f in saved for p in patterns if TOOL["fnmatchcase"](f, p)}
    assert both <= {"kwinoutputconfig.json"}


def test_what_a_program_names_after_itself(tmp_path):
    for name in ("foo", "bar", "gone"):
        path = tmp_path / f"share/applications/org.kde.{name}.desktop"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    config = tmp_path / "config"
    (config / "bar").mkdir(parents=True)
    (config / "foorc").touch()
    names = TOOL["from_their_names"]([tmp_path / "share"], config)
    assert sorted(names) == [("bar", "org.kde.bar.desktop"), ("foorc", "org.kde.foo.desktop")]
