"""Settings of the search, the clipboard, the session and sound."""

import json
from pathlib import Path

import pytest

from keepsake import archive, cli, defaults, labels, plasma, search, search_plugins, session
from keepsake.kcm_sources import Module
from keepsake.kconfig import KConfigFile

REREAD = session.reread
NOTIFY = session.notify
"""The real ones: tests have stand-ins for them (conftest.py)."""
READ_PLUGINS = search_plugins.read

FILES = {
    "krunnerrc": """\
[General]
FreeFloating=true
HistoryEnabled=false

[PlasmaRunnerManager]
migrated=true

[Plugins]
calculatorEnabled=false

[Runners][krunner_kill]
useTriggerWord=false
""",
    "klipperrc": """\
[General]
ActionListChanged=3
MaxClipItems=50
Version=6.8.4
""",
    "plasmashellrc": """\
[General]
Number of Actions=1
Something=else

[Action_0]
Description=Links
Number of commands=1

[Action_0/Command_0]
Commandline=/nowhere/player %s
Output=1
""",
    "ksmserverrc": """\
[General]
loginMode=emptySession

[LegacySession: saved at previous logout]
count=1

[Session: saved at previous logout]
count=4
""",
    "plasmaparc": """\
[General]
GlobalMute=true
GlobalMuteDevices=a
GlobalMuteSinks=true
GlobalMuteSinksMutedDevices=a
GlobalMuteSources=true
GlobalMuteSourcesMutedDevices=b
VolumeStep=2
""",
}


@pytest.fixture
def save(tmp_path, activate, monkeypatch):
    def run(version: str) -> Path:
        old = activate(tmp_path / "old")
        for name, text in FILES.items():
            (old / ".config" / name).write_text(text)
        monkeypatch.setattr(plasma, "version", lambda: version)
        path = tmp_path / f"b{archive.SUFFIX}"
        assert cli.main(["save", str(path)]) == cli.EXIT_OK
        monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
        return path

    return run


def test_only_settings_are_saved_not_state(save, tmp_path, activate, monkeypatch):
    backup = save("6.8.4")
    new = activate(tmp_path / "new") / ".config"
    told = []
    monkeypatch.setattr(session, "reread", lambda files: told.append(set(files)))
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    found = {name: KConfigFile.read(new / name) for name in FILES}
    assert found["krunnerrc"].get(("Plugins",), "calculatorEnabled") == "false"
    assert found["krunnerrc"].get(("Runners", "krunner_kill"), "useTriggerWord") == "false"
    assert ("PlasmaRunnerManager",) not in found["krunnerrc"].groups()
    general = ("General",)
    assert {key for key, _ in found["klipperrc"].entries(general)} == {"MaxClipItems"}
    assert {key for key, _ in found["plasmashellrc"].entries(general)} == {"Number of Actions"}
    assert found["plasmashellrc"].get(("Action_0/Command_0",), "Output") == "1"
    assert found["ksmserverrc"].groups() == [general]
    assert {key for key, _ in found["plasmaparc"].entries(general)} == {"VolumeStep"}
    assert "klipperrc" in told[-1]


@pytest.mark.parametrize(("version", "history"), [("5.27.12", "Disabled"), ("6.8.4", None)])
def test_a_search_history_switched_off_in_plasma_5(save, tmp_path, activate, version, history):
    """In a file of Plasma 6 the old key is a leftover that means nothing."""
    backup = save(version)
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    found = KConfigFile.read(new / ".config/krunnerrc")
    assert found.get(("General",), "historyBehavior") == history
    if history:
        assert found.get(("General",), "HistoryEnabled") is None


def test_restoring_twice_changes_nothing(save, tmp_path, activate, capsys):
    backup = save("5.27.12")
    activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out


def test_the_plan_names_missing_commands_and_origins(save, tmp_path, activate, capsys):
    backup = save("6.8.4")
    activate(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["diff", "--json", str(backup)]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    missing = [(m["app"], m["places"]) for m in report["missing_apps"]]
    assert missing == [("/nowhere/player %s", ["clipboard"])]
    origins = {c["key"]: c["origin"] for f in report["config"] for c in f["changes"]}
    assert origins["calculatorEnabled"] == origins["Commandline"] == "changed"
    assert origins["Number of Actions"] == "derived"


def test_the_clipboard_reads_its_file_again(monkeypatch):
    calls = []
    monkeypatch.setattr(session, "_run", lambda *command: calls.append(command) or True)
    REREAD(["klipperrc", "krunnerrc"])
    assert [c[-4:] for c in calls] == [
        ("org.kde.klipper", "/klipper", "org.kde.klipper.klipper", "reloadConfig")
    ]
    assert "--auto-start=no" in calls[0]


def test_names():
    command = search.shown(("Action_1/Command_0",), "Output", "1")
    assert (command.group, command.value) == (
        "Clipboard action 2, command 1", "replaces the text",
    )  # fmt: skip
    assert search.shown(("Action_1",), "Regexp", "1").value is None
    assert search.shown(("General",), "MaxClipItems", "1").group is None


def test_search_plugins(tmp_path):
    folder = tmp_path / "krunner/dbusplugins"
    folder.mkdir(parents=True)
    entry = "[Desktop Entry]\nName={}\nName[de]=Aktivitäten\nX-KDE-ServiceTypes={}\n"
    (folder / "a.desktop").write_text(
        entry.format("Activities", "Plasma/Runner") + "X-KDE-PluginInfo-Name=org.example.act\n"
    )
    (folder / "b.desktop").write_text(entry.format("Other", "Something"))
    found = READ_PLUGINS(tmp_path / "root", [tmp_path])
    assert found == {"org.example.act": {"": "Activities", "de": "Aktivitäten"}}

    pages = {"kcm_plasmasearch": Module(names={"": "Plasma Search"})}
    shown = labels.Labels(pages, labels.Translator([]), search_plugins=found)
    label = shown.get("org.example.actEnabled", "krunnerrc", "Plugins")
    assert (label.text, label.where) == ("Activities", "Plasma Search")
    assert shown.get("otherEnabled", "krunnerrc", "Plugins") is None
    favorites = shown.get("plugins", "krunnerrc", "Plugins][Favorites")
    assert favorites.value("org.example.act,other") == "Activities, other"
    assert favorites.text == "Favorites, in this order"
    assert shown.group("krunnerrc", "Runners][org.example.act") == "Activities"
    assert shown.group("krunnerplugins/org.example.actrc", "General") == "Activities"


def test_actions_of_the_clipboard_leave_the_rest_of_the_shells_file(save, tmp_path, activate):
    """The panels are in the same file, which another category restores."""
    backup = save("5.27.12")
    new = activate(tmp_path / "new") / ".config/plasmashellrc"
    here = "[General]\nSomething=mine\n\n[PlasmaViews][Panel 2]\nfloating=1\n"
    new.write_text(here)
    assert cli.main(["restore", "--yes", "-c", "session", str(backup)]) == cli.EXIT_OK
    found = KConfigFile.read(new)
    assert found.get(("PlasmaViews", "Panel 2"), "floating") == "1"
    assert found.get(("General",), "Something") == "mine"
    assert found.get(("General",), "Number of Actions") == "1"
    assert found.get(("Action_0/Command_0",), "Commandline") == "/nowhere/player %s"
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert new.read_text() == here


ENGINE = "[Desktop Entry]\nHidden=false\nKeys=mine\nName=My Search\nQuery=https://example.org/?q=\\\\{@}\n"


@pytest.mark.parametrize(
    ("version", "folder"),
    [("6.8.4", "kf6/searchproviders"), ("5.27.12", "kservices5/searchproviders")],
)
def test_web_search_keywords_and_files_of_plugins(save, tmp_path, activate, version, folder):
    old = activate(tmp_path / "old")
    (old / ".local/share" / folder).mkdir(parents=True)
    (old / ".local/share" / folder / "mine.desktop").write_text(ENGINE)
    (old / ".config/krunnerplugins").mkdir()
    (old / ".config/krunnerplugins/examplerc").write_text("[General]\nA=1\n")
    (old / ".config/krunnerplugins/cache").write_text("[General]\nA=1\n")
    (old / ".config/kuriikwsfilterrc").write_text("[General]\nDefaultWebShortcut=mine\n")
    backup = save(version)

    new = activate(tmp_path / "new")
    (new / ".config/krunnerplugins").mkdir(parents=True)
    (new / ".config/krunnerplugins/otherrc").write_text("[General]\nB=1\n")
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    # Plasma 6 has a new place for them, and does not look at the old one.
    assert (new / ".local/share/kf6/searchproviders/mine.desktop").read_text() == ENGINE
    assert not (new / ".local/share/kservices5").exists()
    settings = KConfigFile.read(new / ".config/kuriikwsfilterrc")
    assert settings.get(("General",), "DefaultWebShortcut") == "mine"
    plugin = KConfigFile.read(new / ".config/krunnerplugins/examplerc")
    assert plugin.get(("General",), "A") == "1"
    assert not (new / ".config/krunnerplugins/cache").exists()


def test_names_and_defaults_of_web_search_keywords(tmp_path):
    folder = tmp_path / search.ENGINES
    folder.mkdir(parents=True)
    (folder / "mine.desktop").write_text(ENGINE)
    names = search.KeywordNames([tmp_path])
    assert names.shown("PreferredWebShortcuts", "mine,gone").value == "My Search, gone"
    assert names.shown("DefaultWebShortcut", "").value == "none"
    assert names.shown("KeywordDelimiter", " ").value == "space"
    assert names.shown("EnableWebShortcuts", "true").value is None
    assert names.shown("DefaultWebShortcut", None).value is None

    known = defaults.load([tmp_path])[search.KEYWORDS]["General"]
    assert known["DefaultWebShortcut"].value == "duckduckgo"
    # Plasma 5 had others, depending on its version.
    assert search.KEYWORDS not in defaults.load([tmp_path / "other"])


def test_programs_are_told_about_web_search_keywords(monkeypatch):
    calls = []
    monkeypatch.setattr(session, "_run", lambda *command: calls.append(command) or True)
    NOTIFY("kuriikwsfilterrc", {"General": ["EnableWebShortcuts"]})
    assert calls[-1][-3:] == ("/", "org.kde.KUriFilterPlugin", "configure")
