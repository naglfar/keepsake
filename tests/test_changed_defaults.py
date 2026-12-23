"""Changed defaults are asked about in words, and only if there is something to decide."""

import json
from importlib import resources

import pytest

from keepsake import cli, defaults, views
from keepsake import plan as planning
from keepsake.known import changed_defaults

CLICK = ("kdeglobals", "KDE", "SingleClick")
KCFG = """<?xml version="1.0" encoding="UTF-8"?>
<kcfg xmlns="http://www.kde.org/standards/kcfg/1.0"><kcfgfile name="{file}"/>
<group name="{group}"><entry name="{key}" type="{type}">
<label>{label}</label><default>{default}</default></entry></group></kcfg>
"""


def test_every_entry_is_complete():
    table = changed_defaults._table()
    text = (resources.files("keepsake.known") / "changed_defaults.toml").read_text()
    assert len(table) == text.count("[[setting]]")  # none twice
    for setting in table.values():
        if setting.values:
            assert setting.title and len(setting.values) > 1
        else:
            assert setting.obsolete
        assert all((*setting.values.values(), *setting.obsolete.values()))


def test_a_default_that_changes_more_than_once(monkeypatch):
    """Each value is described by itself, so every step between them is covered."""
    where = ("kwinrc", "Windows", "Delay")
    setting = changed_defaults.Setting(
        "Waiting", "Page, Section", {"1": "short", "2": "longer", "3": "long"}
    )
    monkeypatch.setattr(changed_defaults, "_table", lambda: {where: setting})

    def asked(old: str, new: str) -> tuple[str, str, str]:
        decision = planning.DefaultDecision("window-management", *where, "Int", old, new, None)
        return cli._in_words(decision)

    title = "Waiting (Page, Section)"
    assert asked("1", "3") == (title, "short", "long")
    assert asked("2", "3") == (title, "longer", "long")
    assert asked("3", "1") == (title, "long", "short")  # back to an older Plasma
    # A default nobody has described, a distribution's say: at least the title.
    assert asked("7", "3") == (title, "'7'", "long")


def test_obsolete_defaults_leave_nothing_to_decide():
    switcher = ("kwinrc", "TabBox", "LayoutName")
    assert changed_defaults.is_settled(*switcher, "thumbnails", "thumbnail_grid")
    assert not changed_defaults.is_settled(*switcher, "compact", "thumbnail_grid")
    assert not changed_defaults.is_settled("kdeglobals", "KDE", "SingleClick", "true", "false")


@pytest.fixture
def backup(tmp_path, activate):
    """Made where these settings had their old defaults, restored where they changed."""

    def system(name: str, values: tuple[str, str, str]) -> None:
        home = activate(tmp_path / name)
        for file in ("kwinrc", "kdeglobals"):  # something to save
            (home / ".config" / file).write_text("[KDE]\nMine=1\n[Windows]\nMine=1\n")
        folder = home / "system/config.kcfg"
        folder.mkdir(parents=True)
        for index, (file, group, key, kind, label) in enumerate(
            (
                (*CLICK, "Bool", "Single click to open files"),
                ("kwinrc", "TabBox", "LayoutName", "String", ""),
                ("kwinrc", "Windows", "Other", "Int", "How long  to wait"),
            )
        ):
            text = KCFG.format(
                file=file, group=group, key=key, type=kind, label=label, default=values[index]
            )
            (folder / f"{index}.kcfg").write_text(text)

    system("old", ("true", "thumbnails", "1"))
    chosen = ["-c", "appearance", "-c", "window-management"]
    assert cli.main(["save", *chosen, str(tmp_path / "b")]) == cli.EXIT_OK
    system("new", ("false", "thumbnail_grid", "2"))
    return str(tmp_path / "b.keepsake.tar.gz")


def test_questions_are_asked_in_words(backup, capsys):
    capsys.readouterr()
    assert cli.main(["restore", backup, "-n", "--json"]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    asked = {d["key"]: d for d in report["decisions"]}
    # Nothing to decide about the window switcher: the old one is gone.
    assert set(asked) == {"SingleClick", "Other"}
    click = changed_defaults.find("kdeglobals", "KDE", "SingleClick")
    assert click is not None and asked["SingleClick"]["label"] == click.title
    assert asked["SingleClick"]["old_text"] == click.values["true"]
    # Not explained, but the .kcfg file has a name for it.
    assert asked["Other"]["label"] == "How long to wait" and "old_text" not in asked["Other"]

    assert cli.main(["restore", backup, "-n"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert click.values["true"] in out and "SingleClick" not in out
    assert "How long to wait (kwinrc [Windows] Other)" in out


def test_keepsakes_own_words_win_over_those_of_system_settings(monkeypatch):
    class Found:
        def get(self, _key):
            raise AssertionError("not needed")

    decision = {"category": "appearance", "file": "kdeglobals", "key": "SingleClick",
                "label": "Clicking", "old_text": "x", "new_text": "y"}  # fmt: skip
    views.label_plan({"config": [], "decisions": [decision]}, Found())
    assert decision["label"] == "Clicking"


def test_a_label_makes_no_other_default():
    assert defaults.Default("1", "Int", "a") == defaults.Default("1", "Int", "b")
