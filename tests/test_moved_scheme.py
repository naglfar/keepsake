"""The name of the color scheme, which Plasma moves to ``kdedefaults`` at login."""

import json
from pathlib import Path

import pytest

from keepsake import cli, moved_scheme, operations, views
from keepsake.kconfig import KConfigFile

THEME = "org.example.theme"


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return system(activate(tmp_path / "home"))


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def system(home: Path, theme_scheme: str = "ThemeLight") -> Path:
    """With a global theme, whose defaults Plasma has written."""
    defaults = f"[kdeglobals][General]\nColorScheme={theme_scheme}\n"
    write(home / f"system/plasma/look-and-feel/{THEME}/contents/defaults", defaults)
    write(home / ".config/kdedefaults/package", THEME)
    write(home / ".config/kdedefaults/kdeglobals", f"[General]\nColorScheme={theme_scheme}\n")
    return home


def globals_of(home: Path, folder: str = "") -> KConfigFile:
    return KConfigFile.read_or_empty(home / ".config" / folder / "kdeglobals")


def log_in(home: Path) -> None:
    """As startplasma does if the checksum of the scheme is another one."""
    own, moved = globals_of(home), globals_of(home, "kdedefaults")
    moved.set(*moved_scheme.PLACE, moved_scheme.in_use(home / ".config"))
    own.remove(*moved_scheme.PLACE)
    own.set(("General",), "ColorSchemeHash", "new")
    (home / ".config/kdeglobals").write_bytes(own.dump())
    (home / ".config/kdedefaults/kdeglobals").write_bytes(moved.dump())


def choose(home: Path, scheme: str) -> None:
    write(home / ".config/kdeglobals", f"[General]\nColorScheme={scheme}\nColorSchemeHash=old\n")


def save(home: Path) -> str:
    path = home.parent / "one.keepsake.tar.gz"
    assert cli.main(["save", "--force", "-c", "appearance", str(path)]) == cli.EXIT_OK
    return str(path)


def restore(backup: str) -> None:
    assert cli.main(["restore", "--yes", backup]) == cli.EXIT_OK


def undo() -> None:
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK


def in_use(home: Path) -> str | None:
    return moved_scheme.in_use(home / ".config")


def test_a_moved_scheme_is_saved(home, tmp_path, activate, capsys):
    choose(home, "Mine")
    log_in(home)
    assert globals_of(home).get(*moved_scheme.PLACE) is None
    backup = save(home)
    new = system(activate(tmp_path / "new"))
    restore(backup)
    assert globals_of(new).get(*moved_scheme.PLACE) == "Mine"
    # Also once it has been moved here.
    log_in(new)
    capsys.readouterr()
    assert cli.main(["restore", "-n", "--json", backup]) == cli.EXIT_OK
    changes = [c for f in json.loads(capsys.readouterr().out)["config"] for c in f["changes"]]
    assert "ColorScheme" not in [c["key"] for c in changes]


def test_that_of_the_global_theme_is_not(home, tmp_path, activate):
    write(home / ".config/kdeglobals", "[KDE]\nLookAndFeelPackage=org.example.theme\n")
    backup = save(home)
    new = system(activate(tmp_path / "new"), "OtherLight")
    restore(backup)
    assert globals_of(new).get(*moved_scheme.PLACE) is None and in_use(new) == "OtherLight"


@pytest.mark.parametrize("before", ["Before", None])
@pytest.mark.parametrize("moved_before", [True, False])
def test_an_undo_after_a_login_brings_the_scheme_back(
    home, tmp_path, activate, before, moved_before
):
    choose(home, "Mine")
    backup = save(home)
    new = system(activate(tmp_path / "new"))
    if before:
        choose(new, before)
    else:
        write(new / ".config/kdeglobals", "[KDE]\nSingleClick=true\n")
    if moved_before:
        log_in(new)
    used = in_use(new)
    assert used == (before or "ThemeLight")
    restore(backup)
    log_in(new)
    assert in_use(new) == "Mine"
    undo()
    assert in_use(new) == used
    undo()
    assert in_use(new) == "Mine"
    undo()
    assert in_use(new) == used


def test_an_undo_without_a_login_leaves_the_file_as_it_was(home, tmp_path, activate):
    choose(home, "Mine")
    backup = save(home)
    new = system(activate(tmp_path / "new"))
    choose(new, "Before")
    log_in(new)
    text = (new / ".config/kdeglobals").read_text()
    restore(backup)
    undo()
    assert (new / ".config/kdeglobals").read_text() == text


def test_back_to_the_scheme_of_the_theme(home):
    """To remove the name would do nothing, as the other one is in the second file."""
    write(home / ".config/kdeglobals", "[KDE]\nSingleClick=true\n")
    backup = save(home)
    choose(home, "Mine")
    log_in(home)
    restore(backup)
    assert in_use(home) == "ThemeLight"


def test_without_the_defaults_of_a_theme(tmp_path):
    config = tmp_path / ".config"
    assert moved_scheme.in_use(config) is None
    write(config / "kdedefaults/kdeglobals", "[General]\nColorScheme=X\n")
    for theme in ("", "../x", "gone"):
        write(config / "kdedefaults/package", theme)
        document = KConfigFile()
        assert moved_scheme.add_moved("kdeglobals", document, config, [tmp_path]) is None
        assert not document.lines
    assert not moved_scheme.bring_back(config, "Y")  # there is no file


def test_it_is_shown_for_this_system(home):
    choose(home, "Mine")
    log_in(home)
    job = operations.prepare_save(None)
    rows = views.system_entries(job, None, None, "appearance")["rows"]
    assert "Mine" in [r["value"] for r in rows if r["raw"] == "ColorScheme"]
