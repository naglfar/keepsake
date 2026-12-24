"""What the window offers to report about a fault of Keepsake's own."""

import tomllib
from pathlib import Path

import keepsake
from keepsake import __version__, fault


def test_the_details_name_versions_and_the_place_but_not_the_home_folder(monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/somewhere/Keepsake.AppImage")
    path = Path.home() / ".config/kwinrc"
    try:
        raise KeyError(str(path))
    except KeyError as error:
        text = fault.details(error, "6.8.4")
    assert text.startswith(f"Keepsake: {__version__} (AppImage)\nPlasma: 6.8.4\n")
    assert "test_fault.py" in text and "raise KeyError" in text
    assert text.endswith("KeyError: '~/.config/kwinrc'")
    assert str(Path.home()) not in text


def test_the_details_include_what_caused_it():
    try:
        try:
            raise ValueError("first")
        except ValueError as cause:
            raise RuntimeError("second") from cause
    except RuntimeError as error:
        text = fault.details(error, None)
    assert "Plasma: unknown" in text
    assert "ValueError: first" in text and "RuntimeError: second" in text


def test_the_version_says_whether_it_is_the_appimage(monkeypatch):
    monkeypatch.delenv("APPIMAGE", raising=False)
    assert fault.version() == __version__
    monkeypatch.setenv("APPIMAGE", "/somewhere/Keepsake.AppImage")
    assert fault.version() == f"{__version__} (AppImage)"


def test_the_version_of_a_source_tree_is_that_of_the_project():
    project = Path(__file__).parents[1] / "pyproject.toml"
    wanted = tomllib.loads(project.read_text())["project"]["version"]
    assert keepsake._source_version() == f"{wanted}+source"
