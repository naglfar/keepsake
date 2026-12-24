from pathlib import Path

import pytest

from keepsake.commands import Command
from keepsake.shortcut_names import ShortcutNames

DOLPHIN = "org.kde.dolphin.desktop"


@pytest.fixture
def folders(tmp_path) -> list[Path]:
    applications = tmp_path / "applications"
    applications.mkdir()
    (applications / DOLPHIN).write_text(
        "[Desktop Entry]\nName=Dolphin\nName[de]=Delfin\n\n"
        "[Desktop Action new]\nName=New Window\nName[de]=Neues Fenster\n"
    )
    (tmp_path / "kglobalaccel").mkdir()
    (tmp_path / "kglobalaccel/kscreen.desktop").write_text("[Desktop Entry]\nName=Screens\n")
    return [tmp_path]


def test_applications_and_their_actions(folders):
    names = ShortcutNames(folders, [])
    assert names.find(("services", DOLPHIN), "_launch") == ("Dolphin", "Launch")
    assert names.find((DOLPHIN,), "new") == ("Dolphin", "New Window")  # Plasma 5
    assert names.find(("services", DOLPHIN), "gone") == ("Dolphin", None)
    assert names.find(("services", "kscreen.desktop"), "_launch") == ("Screens", "Launch")


def test_in_the_users_language(folders, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "de_DE")
    assert ShortcutNames(folders, []).find((DOLPHIN,), "new") == ("Delfin", "Neues Fenster")


def test_an_application_that_is_not_here_and_other_shortcuts(folders):
    names = ShortcutNames(folders, [])
    assert names.find(("services", "gone.desktop"), "_launch") == (None, "Launch")
    assert names.find(("kwin",), "Overview") == (None, None)
    assert names.find((), "x") == (None, None)


def test_a_command_goes_before_an_application(folders):
    names = ShortcutNames(folders, [Command(DOLPHIN, "Mine", "tool --on")])
    assert names.find(("services", DOLPHIN), "_launch") == ("Mine", "tool --on")
