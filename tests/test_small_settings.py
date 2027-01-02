"""The small settings: spell checking, file search, recent files, updates, services, audio CDs,
and actions for devices."""

from pathlib import Path

import pytest

from keepsake import archive, cli, commands, host, operations, plasma, session, small_names, views
from keepsake.i18n import i18n
from keepsake.kconfig import KConfigFile
from keepsake.known import setting_names
from keepsake.manifest import load_builtin

EVERYWHERE = {
    "KDE/Sonnet.conf": "[General]\ncheckUppercase=false\n"
    'ignore_de_DE=KWin, Müsli, "x;y"\npreferredLanguages=@Invalid()\n',
    "kcmaudiocdrc": "[CDDA]\nniceLevel=5\n",
    "kcmaudiocd_encoder_flac_rc": "[Flac]\nflac_compression_level=7\n",
    "kcmcddbrc": "[Lookup]\nCacheLookupEnabled=false\n",
    "kactivitymanagerd-pluginsrc": "[Plugin-org.kde.ActivityManager.Resources.Scoring]\n"
    "what-to-remember=2\n",
}
HERE = {
    "PlasmaDiscoverUpdates": "[Global]\nUseUnattendedUpdates=true\n",
    "discoverrc": "[Software]\nUseOfflineUpdates=true\n",
    "kded5rc": "[Module-one]\nautoload=false\n",
    "PlasmaUserFeedback": "[Global]\nFeedbackLevel=16\n",
}
STATE = {
    "kcmaudiocdrc": "[CDDA]\ndevice=/dev/sr0\n",
    "PlasmaDiscoverUpdates": "[Global]\nLastUnattendedTrigger=2026,1,1\n",
    "discoverrc": "[Window]\nx=1\n",
    "kded5rc": "[PlasmaBrowserIntegration]\nshownCount=3\n",
}
ACTION = "[Desktop Action open]\nExec={}\nName=Copy\n\n[Desktop Entry]\nActions=open;\n"


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return activate(tmp_path / "home")


def write(home: Path, files: dict[str, str], folder: str = ".config") -> None:
    for name, text in files.items():
        path = home / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def save(path: Path) -> Path:
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    return path


def restore(path: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(path)]) == cli.EXIT_OK


def test_all_of_it_comes_back_on_the_same_system(home, tmp_path):
    write(home, EVERYWHERE | HERE)
    backup = save(tmp_path / "one.keepsake.tar.gz")
    for name in EVERYWHERE | HERE:
        (home / ".config" / name).unlink()
    restore(backup)
    for name, text in (EVERYWHERE | HERE).items():
        assert (home / ".config" / name).read_text().strip() == text.strip(), name


def test_another_system_keeps_what_is_its_own(home, tmp_path, monkeypatch):
    write(home, EVERYWHERE | HERE)
    backup = save(tmp_path / "one.keepsake.tar.gz")
    for name in EVERYWHERE | HERE:
        (home / ".config" / name).unlink()
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    restore(backup)
    for name in EVERYWHERE:
        assert (home / ".config" / name).exists(), name
    for name in HERE:
        assert not (home / ".config" / name).exists(), name


def test_state_is_not_saved(home, tmp_path):
    write(home, {"kcmcddbrc": EVERYWHERE["kcmcddbrc"]} | STATE)
    with archive.Archive(save(tmp_path / "one.keepsake.tar.gz")) as opened:
        assert not {m.file for m in opened.config} & STATE.keys()


def test_file_search(home, tmp_path, monkeypatch):
    write(
        home,
        {
            "baloofilerc": "[Basic Settings]\nIndexing-Enabled=false\n\n[General]\ndbVersion=2\n"
            f"exclude filters=a\nexclude filters version=9\nfolders={home}/x/\n"
        },
    )
    backup = save(tmp_path / "one.keepsake.tar.gz")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    write(home, {"baloofilerc": "[General]\ndbVersion=3\nexclude filters version=10\n"})
    restore(backup)
    now = KConfigFile.read(home / ".config/baloofilerc")
    general = ("General",)
    assert now.get(("Basic Settings",), "Indexing-Enabled") == "false"
    assert now.get(general, "folders") is None
    assert (now.get(general, "dbVersion"), now.get(general, "exclude filters")) == ("3", None)
    assert now.get(general, "exclude filters version") == "10"


def test_xwayland_without_the_scale_that_kwin_writes(home, tmp_path):
    write(home, {"kwinrc": "[Xwayland]\nScale=2\nXwaylandEavesdrops=None\n\n[Mine]\nScale=3\n"})
    backup = save(tmp_path / "one.keepsake.tar.gz")
    write(home, {"kwinrc": "[Xwayland]\nScale=1\n"})
    restore(backup)
    now = KConfigFile.read(home / ".config/kwinrc")
    assert now.get(("Xwayland",), "Scale") == "1"
    assert now.get(("Xwayland",), "XwaylandEavesdrops") == "None"
    assert now.get(("Mine",), "Scale") == "3"


def test_an_action_for_a_device_brings_its_script(tmp_path, activate, capsys):
    old = activate(tmp_path / "old")
    script = old / "bin/copy.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)
    files = {
        "mine.desktop": ACTION.format(f"{script} %f"),
        "gone.desktop": ACTION.format("no-such-program %f"),
    }
    write(old, files, ".local/share/solid/actions")
    backup = save(tmp_path / "one.keepsake.tar.gz")

    new = activate(tmp_path / "new")
    capsys.readouterr()
    restore(backup)
    said = capsys.readouterr().out
    assert "no-such-program" in said
    assert "action for a device" in said
    assert "copy.sh is missing" not in said
    folder = new / ".local/share/solid/actions"
    assert f"Exec={new}/bin/copy.sh %f" in (folder / "mine.desktop").read_text()
    assert (new / "bin/copy.sh").stat().st_mode & 0o100
    restore(backup)
    assert "already matches" in capsys.readouterr().out


MENU = (
    "[Desktop Entry]\nType=Service\nMimeType=text/plain;\nActions=mine;shell;gone;\n\n"
    "[Desktop Action mine]\nName=Mine\nName[de]=Meiner\nExec={home}/bin/mine.sh %F\n\n"
    "[Desktop Action shell]\nName=Shell\nExec=A=$(cat /tmp/x); if [ $A ]; then meld $A %U; fi\n\n"
    "[Desktop Action gone]\nName=Gone\nExec=no-such-program %F\n"
)


def test_entries_of_the_context_menu(tmp_path, activate, capsys):
    """KIO has the same form for them as for devices. They have to stay executable."""
    old = activate(tmp_path / "old")
    script = old / "bin/mine.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)
    write(old, {"mine.desktop": MENU.format(home=old)}, ".local/share/kio/servicemenus")
    (old / ".local/share/kio/servicemenus/mine.desktop").chmod(0o755)
    write(old, {"kservicemenurc": "[Show]\nmine=false\n\n[Other]\nx=1\n"})
    backup = save(tmp_path / "one.keepsake.tar.gz")

    new = activate(tmp_path / "new")
    capsys.readouterr()
    restore(backup)
    said = capsys.readouterr().out
    assert "no-such-program" in said and "entry of the context menu" in said
    assert "A=$" not in said and "mine.sh is missing" not in said
    menu = new / ".local/share/kio/servicemenus/mine.desktop"
    assert menu.read_text() == MENU.format(home=new)
    assert menu.stat().st_mode & 0o777 == 0o755
    assert (new / "bin/mine.sh").exists()
    assert (new / ".config/kservicemenurc").read_text().split() == ["[Show]", "mine=false"]
    shown = small_names.SmallNames().find("kservicemenurc", ("Show",), "mine", "false")
    assert (shown.group, shown.key) == ("Entries shown in the context menu", "Mine")
    assert small_names.SmallNames().find("kservicemenurc", ("Show",), "x", "false").key is None
    restore(backup)
    assert "already matches" in capsys.readouterr().out


@pytest.mark.parametrize("folder", [commands.MENUS, commands.ACTIONS])
def test_a_script_beside_its_entry_is_not_missing(tmp_path, activate, capsys, folder):
    old = activate(tmp_path / "old")
    place = old / ".local/share" / folder
    for name, line in (("one", f"{place}/mine.sh"), ("two", "mine.sh"), ("three", f"{place}/x.sh")):
        text = f"[Desktop Action a]\nExec={line} %F\nName={name}\n\n[Desktop Entry]\nActions=a;\n"
        write(old, {f"{name}.desktop": text}, f".local/share/{folder}")
    (place / "mine.sh").write_text("#!/bin/sh\n")
    (place / "mine.sh").chmod(0o755)
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    capsys.readouterr()
    restore(backup)
    missing = [line for line in capsys.readouterr().out.splitlines() if "is missing" in line]
    # Without its folder, the script is not found: that is none for programs.
    assert sorted(line.split()[0] for line in missing) == ["three", "two"]
    assert (new / ".local/share" / folder / "mine.sh").stat().st_mode & 0o100


def test_fields_of_the_information_panel(tmp_path, activate):
    """Without the version, Dolphin would set all of them back."""
    fields = "[Misc]\nversion=13\n\n[Show]\nkfileitem#owner=true\nlyrics=false\nwidth=false\n"
    write(activate(tmp_path / "old"), {"baloofileinformationrc": fields})
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    restore(backup)
    assert (new / ".config/baloofileinformationrc").read_text() == fields
    write(new, {"baloofileinformationrc": fields.replace("owner=true", "owner=false")})
    restore(backup)
    assert (new / ".config/baloofileinformationrc").read_text() == fields

    shown = small_names.SmallNames().find("baloofileinformationrc", ("Show",), "lyrics", "false")
    assert (shown.group, shown.key) == ("Fields in the information panel", None)
    for key, text in (("kfileitem#owner", "Owner"), ("lyrics", "Lyrics"), ("width", "Width")):
        assert setting_names.find("baloofileinformationrc", "Show", key).text == text


PAGE = "[page]\nTitle={}\nversion=1\n"
STORE_PAGE = """<?xml version="1.0"?>
<hotnewstuffregistry><stuff><name>Nice page</name><providerid>api.kde-look.org</providerid>
<id>5</id><installedfile>{}/.local/share/plasma-systemmonitor/nice.page</installedfile></stuff>
</hotnewstuffregistry>"""


def test_pages_of_the_system_monitor(tmp_path, activate, capsys):
    """One from the KDE Store is changed in the file that was installed, so it is saved, too."""
    old = activate(tmp_path / "old")
    pages = {"mine.page": PAGE.format("Mine"), "nice.page": PAGE.format("Nice, changed")}
    write(old, pages | {"notes.txt": "x"}, ".local/share/plasma-systemmonitor")
    registry = {"plasma-systemmonitor.knsregistry": STORE_PAGE.format(old)}
    write(old, registry, ".local/share/knewstuff3")
    order = "[General]\nhiddenPages=history.page\npageOrder=mine.page,nice.page\nstartPage=\n"
    write(old, {"systemmonitorrc": order + "lastVisitedPage=mine.page\nwidth=900\n"})
    backup = save(tmp_path / "one.keepsake.tar.gz")

    new = activate(tmp_path / "new")
    write(new, {"own.page": PAGE.format("Own")}, ".local/share/plasma-systemmonitor")
    write(new, {"systemmonitorrc": "[General]\nwidth=500\n"})
    capsys.readouterr()
    restore(backup)
    assert "Nice page" not in capsys.readouterr().out
    folder = new / ".local/share/plasma-systemmonitor"
    assert {p.name: p.read_text() for p in folder.iterdir()} == pages | {
        "own.page": PAGE.format("Own")
    }
    found = KConfigFile.read(new / ".config/systemmonitorrc").entries(("General",))
    assert {key: entry.value for (key, _), entry in found.items()} == {
        "hiddenPages": "history.page",
        "pageOrder": "mine.page,nice.page",
        "startPage": "",
        "width": "500",
    }
    name = setting_names.find("systemmonitorrc", "General", "startPage")
    assert name.own_values()[""] == "the one visited last"


def test_running_scripts_without_asking_is_only_restored_if_wanted(
    tmp_path, activate, monkeypatch, capsys
):
    """The questions before deleting always are, also if they are off."""
    old = (
        "[Confirmations]\nConfirmDelete=false\n\n[Executable scripts]\nbehaviourOnLaunch=execute\n"
    )
    home = activate(tmp_path / "old")
    write(home, {"kiorc": old + "\n[Other]\nx=1\n"})
    backup = save(tmp_path / "one.keepsake.tar.gz")
    (home / ".config/kiorc").unlink()
    restore(backup)
    assert (home / ".config/kiorc").read_text() == old

    home = activate(tmp_path / "new")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    here = "[Confirmations]\nConfirmDelete=true\n\n[Executable scripts]\nbehaviourOnLaunch=open\n"
    write(home, {"kiorc": here})
    capsys.readouterr()
    restore(backup)
    assert "behaviourOnLaunch" in capsys.readouterr().out
    assert (home / ".config/kiorc").read_text() == here.replace("true", "false")
    restore(backup, "--system-specific")
    assert (home / ".config/kiorc").read_text() == old
    name = setting_names.find("kiorc", "Executable scripts", "behaviourOnLaunch")
    assert name.own() == "When opening an executable file"
    assert name.own_values()["execute"] == "run it without asking"


@pytest.mark.parametrize(
    ("line", "missing"),
    [
        ("no-such-program %f", True),
        ("'/opt/My (App)/run' %f", True),
        ("X=$(cat y); z", False),
        ("if [ x ]; then y; fi", False),
        ("(a)", False),
    ],
)
def test_lines_for_a_shell_are_not_judged(line, missing):
    assert (commands.Command("a", "a", line).problem() is not None) == missing


def test_only_files_in_the_folder_are_actions():
    assert commands.is_action("kio/servicemenus/a.desktop")
    assert commands.is_action("solid/actions/a.desktop")
    assert not commands.is_action("solid/actions/a.png")
    assert not commands.is_action("applications/a.desktop")


def test_the_services_are_told():
    assert {"kded5rc", "baloofilerc"} <= session.REREAD.keys()


def test_names(tmp_path):
    names = small_names.SmallNames(tmp_path)
    general = ("General",)
    assert names.find("KDE/Sonnet.conf", general, "ignore_de_DE", "a").key == (
        i18n("Words to ignore ({language})", language="de_DE")
    )
    assert names.find("KDE/Sonnet.conf", general, "preferredLanguages", "@Invalid()").value == (
        "empty"
    )
    assert names.find("kded5rc", ("Module-gone",), "autoload", "true").group is None
    assert names.find("kded5rc", ("Module-../x",), "autoload", "true").group is None


def test_the_page_offers_what_is_of_another_system(home, tmp_path, monkeypatch):
    write(home, HERE)
    backup = save(tmp_path / "one.keepsake.tar.gz")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    write(home, {name: "" for name in HERE})
    with archive.Archive(backup) as opened:
        plan, here = operations.compute_plan(opened)
        report = operations.plan_report(plan, opened, here)
        found = views.plan_view(report, plan, backup, None)["by_category"]["other"]
    assert (found["changes"], found["system_specific"]) == (0, len(HERE))


ADDED_BY_HAND = {
    "window-management": "kwin/tabbox/mine/metadata.json",
    "appearance": "kwin/decorations/mine/metadata.json",
    "panels": "plasma/wallpapers/mine/metadata.json",
    "system-monitor": "ksysguard/sensorfaces/mine/metadata.json",
    "kate": "org.kde.syntax-highlighting/themes/mine.theme",
}


@pytest.mark.parametrize("version", ["5.27.11", "6.8.4"])
def test_add_ons_installed_by_hand(tmp_path, activate, monkeypatch, version):
    monkeypatch.setattr(plasma, "version", lambda: version)
    files = [
        *ADDED_BY_HAND.values(),
        "plasma/layout-templates/mine/metadata.json",
        "org.kde.syntax-highlighting/syntax/mine.xml",
        "katexmltools/mine.dtd.xml",
    ]
    write(activate(tmp_path / "old"), dict.fromkeys(files, "{}\n"), ".local/share")
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    restore(backup)
    assert [f for f in files if not (new / ".local/share" / f).is_file()] == []


@pytest.mark.parametrize("category", ADDED_BY_HAND)
def test_each_add_on_belongs_to_a_category(tmp_path, activate, category):
    file = ADDED_BY_HAND[category]
    write(activate(tmp_path / "old"), {file: "{}\n"}, ".local/share")
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", "-c", category, str(target)]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    restore(target)
    assert (new / ".local/share" / file).is_file()


def test_a_task_switcher_from_the_store_stays_a_reference(tmp_path, activate, capsys):
    old = activate(tmp_path / "old")
    folder = old / ".local/share/kwin/tabbox/bought"
    registry = old / ".local/share/knewstuff3/kwinswitcher.knsregistry"
    write(
        old, {"bought/metadata.json": "{}", "mine/metadata.json": "{}"}, ".local/share/kwin/tabbox"
    )
    registry.parent.mkdir(parents=True)
    registry.write_text(
        "<hotnewstuffregistry><stuff><name>Bought</name><providerid>api.kde-look.org</providerid>"
        f"<id>7</id><status>installed</status><installedfile>{folder}/*</installedfile></stuff>"
        "</hotnewstuffregistry>"
    )
    backup = save(tmp_path / "one.keepsake.tar.gz")
    with archive.Archive(backup) as saved:
        names = [member.path for member in saved.data]
        assert [item.name for item in saved.store] == ["Bought"]
    assert "kwin/tabbox/mine/metadata.json" in names
    assert not [name for name in names if "bought" in name]


KATE = {
    ".config": {
        "kate/externaltools/mine.ini": "[General]\nexecutable={home}/bin/mine\n",
        "kate/lspclient/settings.json": "{}\n",
        "kate/formatting/settings.json": "{}\n",
        "kate/debugger/dap.json": "{}\n",
        "katemoderc": "[Mine]\nWildcards=*.mine\n",
    },
    ".local/share": {
        "ktexteditor_snippets/data/mine.xml": "<snippets/>\n",
        "kate/keyboardmacros.json": "{}\n",
        "kate/sessions/mine.katesession": "[Document 0]\nURL=file://{home}/a.txt\n",
    },
}


def test_what_is_set_up_in_kate(tmp_path, activate):
    old = activate(tmp_path / "old")
    for folder, files in KATE.items():
        write(old, {n: text.replace("{home}", str(old)) for n, text in files.items()}, folder)
    write(old, {"kate/anonymous.katesession": "[Document 0]\n"}, ".local/share")
    target = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", "-c", "kate", str(target)]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    restore(target)
    for folder, files in KATE.items():
        for name, text in files.items():
            assert (new / folder / name).read_text() == text.replace("{home}", str(new)), name
    assert not (new / ".local/share/kate/anonymous.katesession").exists()


def test_the_language_of_a_single_application(tmp_path, activate):
    """Qt writes the file, in its own way."""
    old = "[Language]\nkate=@ByteArray(en_US)\norg.kde.a%20b=@ByteArray(de:fr)\n"
    write(activate(tmp_path / "old"), {"klanguageoverridesrc": old})
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    restore(backup)
    assert (new / ".config/klanguageoverridesrc").read_text() == old
    shown = small_names.SmallNames().find(
        "klanguageoverridesrc", ("Language",), "kate", "@ByteArray(en_US)"
    )
    assert shown.value == "en_US"


def test_yakuake_without_what_is_of_this_system(tmp_path, activate, monkeypatch):
    saved = "[Dialogs]\nFirstRun=false\n\n[Window]\nHeight=70\nScreen=2\n"
    write(activate(tmp_path / "old"), {"yakuakerc": saved})
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    restore(backup)
    assert (new / ".config/yakuakerc").read_text() == "[Window]\nHeight=70\n"


def test_network_folders(tmp_path, activate):
    folder = ".local/share/remoteview"
    write(activate(tmp_path / "old"), {"mine.desktop": "[Desktop Entry]\n", "a.txt": "x"}, folder)
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    restore(backup)
    assert [path.name for path in (new / folder).iterdir()] == ["mine.desktop"]


KRUSADER = """[Dependencies]
tar=/usr/bin/tar

[Look&Feel]
Mark Dirs=true

[Private]
cmdline history=secret

[Startup]
Show FN Keys=false
Splitter Sizes=1,2

[Startup][Left Tab Bar][Tabs][Tab0]
Type=List
Url=/somewhere

[Startup][Left Tab Bar][Tabs][Tab0][View]
IconSize=16
"""


def test_smaller_programs_without_their_state(tmp_path, activate, capsys):
    old = activate(tmp_path / "old")
    files = {
        "kcalcrc": "[General]\nbeep=false\n",
        "krusaderrc": KRUSADER,
        "krenamerc": "[ExtHistoryComboFILENAME_TEMPLATE]\nHistoryList=a\n\n"
        "[GUISettings]\nStepping=2\n",
        "kid3rc": "[MainWindow]\nGeometry=x\n\n[Network]\nProxyPassword=secret\n",
    }
    write(old, files)
    write(old, {"krusader/useractions.xml": "<a/>", "tellico/data/a.png": "x"}, ".local/share")
    target = tmp_path / "one.keepsake.tar.gz"
    wanted = ("other-applications", "kid3", "krusader", "tellico")
    options = [o for category in wanted for o in ("-c", category)]
    assert cli.main(["save", *options, str(target)]) == cli.EXIT_OK
    assert "kid3rc contains a password for a proxy" in capsys.readouterr().out
    new = activate(tmp_path / "new")
    restore(target)
    assert {name: (new / ".config" / name).read_text() for name in files} == {
        "kcalcrc": files["kcalcrc"],
        "krusaderrc": "[Look&Feel]\nMark Dirs=true\n\n[Startup]\nShow FN Keys=false\n",
        "krenamerc": "[GUISettings]\nStepping=2\n",
        "kid3rc": "[Network]\nProxyPassword=secret\n",
    }
    data = [p.name for p in (new / ".local/share").rglob("*") if p.is_file()]
    assert "useractions.xml" in data and "a.png" not in data


def test_each_program_that_shares_a_page_is_named():
    category = load_builtin(6).category("other-applications")
    assert {entry.file for entry in category.config} == set(small_names.PROGRAMS)
