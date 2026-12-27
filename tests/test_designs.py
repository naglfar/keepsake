import json
from pathlib import Path

import pytest

from keepsake import cli, designs, operations, views
from keepsake import plan as planning
from keepsake.kconfig import KConfigFile
from keepsake.manifest import ConfigEntry
from keepsake.store import StoreItem

GLOBALS = """\
[Colors:View]
BackgroundNormal=1,2,3

[General]
ColorScheme=BreathDark

[Icons]
Theme=papirus

[KDE]
LookAndFeelPackage=Mine
"""

DEFAULTS = """\
[kcminputrc][Mouse]
cursorTheme=Breath_Light

[kdeglobals][Icons]
Theme=breath-icons

[plasmarc][Theme]
name=breath-dark

[kwinrc][org.kde.kdecoration2]
theme=__aurorae__svg__Edges
"""


def write(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def theme(home: Path, name: str = "Mine", defaults: str = DEFAULTS) -> Path:
    folder = home / ".local/share/plasma/look-and-feel" / name
    write(folder / "metadata.json", "{}")
    write(folder / "contents/defaults", defaults)
    return folder


@pytest.fixture
def old(tmp_path, activate) -> Path:
    home = activate(tmp_path / "old")
    write(home / ".config/kdeglobals", GLOBALS)
    theme(home)
    return home


@pytest.fixture
def found(tmp_path, activate, capsys):
    """Save the active home and plan its restore in another one: kind → missing design."""

    def run(prepare=lambda _home: None, *args: str) -> dict[str, dict]:
        file = str(tmp_path / "backup.tar.gz")
        assert cli.main(["save", file]) == 0
        new = activate(tmp_path / "new")
        prepare(new)
        capsys.readouterr()
        assert cli.main(["restore", file, "--dry-run", "--json", *args]) == 0
        designs = json.loads(capsys.readouterr().out)["missing_designs"]
        assert len({d["kind"] for d in designs}) == len(designs)
        return {d["kind"]: d for d in designs}

    return run


def test_names_in_the_settings_and_in_the_global_theme(old, found):
    missing = found()
    assert {k: d["name"] for k, d in missing.items()} == {
        "Color scheme": "BreathDark",
        "Icon theme": "papirus",  # not breath-icons: the user's own choice counts more
        "Cursor theme": "Breath_Light",
        "Plasma style": "breath-dark",
        "Window decoration": "Edges",
    }
    assert missing["Icon theme"]["used_by"] == ["your settings"]
    assert missing["Plasma style"]["used_by"] == ["the global theme “Mine”"]
    assert missing["Color scheme"]["effect"] == designs.COLORS_KEPT
    assert "no title bar" in missing["Window decoration"]["effect"]
    assert missing["Icon theme"]["effect"] == designs.STAYS


def test_what_this_system_has_is_not_missing(old, found):
    def prepare(new: Path) -> None:
        system = new / "system"
        write(system / "color-schemes/BreathDark.colors")
        write(system / "icons/papirus/index.theme")
        write(new / ".icons/Breath_Light/cursors/left_ptr")
        write(system / "plasma/desktoptheme/breath-dark/metadata.json")
        write(system / "aurorae/themes/Edges/decoration.svgz")

    assert found(prepare) == {}


def test_what_the_restore_brings_is_not_missing(old, found):
    data = old / ".local/share"
    write(data / "color-schemes/BreathDark.colors", "[General]\nName=Breath Dark\n")
    write(data / "icons/Papirus-real/index.theme")
    (data / "icons/papirus").symlink_to("Papirus-real")
    write(data / "icons/Breath_Light/cursors/left_ptr")
    write(data / "plasma/desktoptheme/breath-dark/metadata.json")
    write(data / "aurorae/themes/Edges/decoration.svg")
    assert found() == {}


def test_a_part_of_an_icon_theme_is_not_the_theme(old, found):
    write(old / ".local/share/icons/papirus/apps/mine.svg")
    assert found()["Icon theme"]["name"] == "papirus"


def test_a_setting_of_this_system_that_stays_counts_more_than_the_theme(old, found):
    missing = found(lambda new: write(new / ".config/plasmarc", "[Theme]\nname=default\n"))
    assert "Plasma style" not in missing


def test_a_missing_global_theme(old, found):
    write(old / ".config/kdeglobals", "[KDE]\nLookAndFeelPackage=org.manjaro.breath\n")
    assert {k: d["name"] for k, d in found().items()} == {"Global theme": "org.manjaro.breath"}


@pytest.mark.parametrize("name", ["", "../Mine", "\\x00"])
def test_names_that_are_none(old, found, name):
    write(old / ".config/kdeglobals", f"[KDE]\nLookAndFeelPackage={name}\n")
    assert found() == {}


def test_a_global_theme_with_colors_of_its_own(old, found):
    write(old / ".config/kdeglobals", "[KDE]\nLookAndFeelPackage=Mine\n")
    folder = theme(old, defaults="[kdeglobals][General]\nColorScheme=Own\n")
    write(folder / "contents/colors", "[General]\nName=Own\n")
    assert found() == {}


def test_the_themes_for_day_and_night(old, found):
    """They replace the user's choices when Plasma switches to them."""
    write(
        old / ".config/kdeglobals",
        "[Icons]\nTheme=hicolor\n\n[KDE]\nDefaultDarkLookAndFeel=Night\n",
    )
    theme(
        old, "Night", "[kdeglobals][Icons]\nTheme=dark\n\n[kdeglobals][General]\nColorScheme=Dark\n"
    )
    missing = found()
    assert missing["Icon theme"]["name"] == "dark"
    assert missing["Color scheme"]["effect"] == designs.COLORS_UNCHANGED


def test_only_with_the_category_that_names_them(old, found):
    write(old / ".config/kglobalshortcutsrc", "[kwin]\nExpose=Meta+W\n")
    assert found(lambda _new: None, "--category", "shortcuts") == {}


def test_the_store_entry_with_the_design_is_named(old, found):
    data = old / ".local/share"
    write(data / "icons/papirus/index.theme")
    write(
        data / "knewstuff3/icons.knsregistry",
        "<hotnewstuffregistry><stuff><name>Papirus icons</name>"
        "<providerid>api.kde-look.org</providerid><id>1</id>"
        f"<installedfile>{data}/icons/papirus/*</installedfile></stuff></hotnewstuffregistry>",
    )
    missing = found()
    assert missing["Icon theme"]["store"] == "Papirus icons"
    assert missing["Color scheme"]["store"] == ""


@pytest.mark.parametrize(
    ("file", "name", "same"),
    [
        ("BreathDark.colors", "BreathDark", True),
        ("151532-Optimal.colors", "Optimal", True),
        ("BreezeDark.colors", "Breeze Dark", True),
        ("BreezeDark.colors", "BreezeLight", False),
        ("Foo.colors", "...", False),
    ],
)
def test_color_schemes_are_found_as_plasma_does(file, name, same):
    assert designs._is_scheme(file, name) is same


def test_the_plan_says_it_in_words(old, tmp_path, activate, capsys):
    file = str(tmp_path / "backup.tar.gz")
    cli.main(["save", file])
    activate(tmp_path / "new")
    capsys.readouterr()
    cli.main(["restore", file, "--dry-run"])
    out = capsys.readouterr().out
    assert "Designs missing on this system" in out
    assert "Icon theme “papirus”, used by: your settings" in out


def saved(capsys, *args: str) -> dict:
    capsys.readouterr()
    assert cli.main(["save", "unused", "--dry-run", "--json", *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_saving_names_what_the_backup_does_not_contain(old, capsys):
    system = old / "system"
    write(system / "color-schemes/BreathDark.colors")
    write(old / ".local/share/icons/papirus/index.theme")  # in the backup
    write(system / "icons/papirus/index.theme")  # the user's own comes first
    write(old / ".icons/Breath_Light/cursors/left_ptr")  # not saved by Keepsake
    # breath-dark and Edges are missing here, too: nothing the user could take along.
    outside = saved(capsys)["designs_outside"]
    assert {d["kind"]: d["path"] for d in outside} == {
        "Color scheme": str(system / "color-schemes/BreathDark.colors"),
        "Cursor theme": str(old / ".icons/Breath_Light"),
    }


def test_saving_says_it_in_words(old, capsys):
    write(old / "system/icons/papirus/index.theme")
    capsys.readouterr()
    cli.main(["save", "unused", "--dry-run"])
    out = capsys.readouterr().out
    assert "In use, but not in the backup" in out
    assert "Icon theme “papirus”" in out


def test_saving_does_not_name_what_comes_with_plasma(old, capsys):
    write(old / ".config/kdeglobals", "[Icons]\nTheme=breeze-dark\n")
    write(old / "system/icons/breeze-dark/index.theme")
    assert saved(capsys)["designs_outside"] == []


def test_saving_other_categories_names_none(old, capsys):
    write(old / ".config/kglobalshortcutsrc", "[kwin]\nExpose=Meta+W\n")
    write(old / "system/icons/papirus/index.theme")
    assert saved(capsys, "--category", "shortcuts")["designs_outside"] == []


def test_what_a_missing_global_theme_names_is_known_from_the_backup(old, found):
    write(old / ".config/kdeglobals", "[KDE]\nLookAndFeelPackage=Packaged\n")
    folder = old / "system/plasma/look-and-feel/Packaged"
    write(folder / "metadata.json", "{}")
    write(folder / "contents/defaults", "[plasmarc][Theme]\nname=breath-dark\n")
    missing = found()
    assert {k: d["name"] for k, d in missing.items()} == {
        "Global theme": "Packaged",
        "Plasma style": "breath-dark",
    }
    assert missing["Plasma style"]["used_by"] == ["the global theme “Packaged”"]


def test_the_save_dialog_names_them_with_their_category(old):
    write(old / "system/icons/papirus/index.theme")
    write(old / "system/color-schemes/BreathDark.colors")
    view = views.system_view(operations.prepare_save(None), views.classifier())
    assert set(view["designs_outside"]) == {"appearance"}
    assert set(view["designs_outside"]["appearance"]) == {"BreathDark", "papirus"}


AURORAE = "[org.kde.kdecoration2]\nBorderSize=Large\nlibrary=org.kde.kwin.aurorae\n"


def test_without_the_design_icons_and_decoration_stay(old, tmp_path, activate, capsys):
    """The panels would have no icons, and the windows no title bar."""
    write(old / ".config/kwinrc", AURORAE + "theme=__aurorae__svg__Edges\n")
    file = str(tmp_path / "backup.tar.gz")
    assert cli.main(["save", file]) == 0
    new = activate(tmp_path / "new")
    write(new / ".config/kdeglobals", "[Icons]\nTheme=breeze-dark\n")
    write(new / ".config/kwinrc", "[org.kde.kdecoration2]\nlibrary=org.kde.breeze\ntheme=Breeze\n")
    capsys.readouterr()
    assert cli.main(["restore", "--yes", file]) == 0
    assert "The current one stays" in capsys.readouterr().out
    icons = KConfigFile.read(new / ".config/kdeglobals")
    assert icons.get(("Icons",), "Theme") == "breeze-dark"
    assert icons.get(("General",), "ColorScheme") == "BreathDark"
    window = KConfigFile.read(new / ".config/kwinrc")
    group = ("org.kde.kdecoration2",)
    assert window.get(group, "theme") == "Breeze"
    assert window.get(group, "library") == "org.kde.breeze"
    assert window.get(group, "BorderSize") == "Large"

    # Once they are installed, a restore brings them.
    write(new / "system/icons/papirus/index.theme")
    write(new / "system/aurorae/themes/Edges/decoration.svg")
    assert cli.main(["restore", "--yes", file]) == 0
    assert KConfigFile.read(new / ".config/kdeglobals").get(("Icons",), "Theme") == "papirus"
    window = KConfigFile.read(new / ".config/kwinrc")
    assert window.get(group, "theme") == "__aurorae__svg__Edges"
    assert window.get(group, "library") == "org.kde.kwin.aurorae"


@pytest.mark.parametrize("install", [True, False])
def test_icons_from_a_store_entry_in_the_backup(install):
    item = StoreItem("icons.knsrc", "api.kde-look.org", "1", "Papirus icons")
    entry = planning.StoreEntry(item, "bundled", install=install)
    change = planning.KeyChange(("Icons",), "Theme", None, "breeze", "papirus", "backup")
    config = planning.ConfigPlan("appearance", "kdeglobals", Path("x"), ConfigEntry("kdeglobals"))
    config.changes = [change]
    design = designs.MissingDesign("Icon theme", "papirus", "", "appearance", [], item.name)
    plan = planning.Plan(config=[config], store=[entry], missing_designs=[design])
    planning._leave_without_design(plan)
    assert design.effect == designs.STAYS_UNLESS_INSTALLED
    assert plan.resolved_changes(config) == ([change] if install else [])


def test_names_of_designs(tmp_path, monkeypatch):
    data = tmp_path / "share"
    for path, text in {
        "icons/snow/index.theme": "[Icon Theme]\nName=Snow White\nName[de]=Schneeweiß\n",
        "sounds/sea/index.theme": "[Sound Theme]\nName=The Sea\n",
        "color-schemes/Night.colors": "[General]\nName=Deep Night\n",
        "plasma/desktoptheme/glass/metadata.json": '{"KPlugin": {"Name": "Clear Glass"}}',
        "aurorae/themes/edges/metadata.desktop": "[Desktop Entry]\nName=Sharp Edges\n",
        "aurorae/themes/edges/decoration.svg": "",
    }.items():
        (data / path).parent.mkdir(parents=True, exist_ok=True)
        (data / path).write_text(text)
    names = designs.Names(designs.Files([data], data, tmp_path))
    cursor = ("kcminputrc", ("Mouse",), "cursorTheme")
    decoration = ("kwinrc", ("org.kde.kdecoration2",), "theme")
    assert names.find(*cursor, "snow") == "Snow White"
    assert names.find("kdeglobals", ("Sounds",), "Theme", "sea") == "The Sea"
    assert names.find("kdeglobals", ("General",), "ColorScheme", "Night") == "Deep Night"
    assert names.find("plasmarc", ("Theme",), "name", "glass") == "Clear Glass"
    assert names.find(*decoration, "__aurorae__svg__edges") == "Sharp Edges"
    for value in ("gone", "../snow", "", None):
        assert names.find(*cursor, value) is None
    assert names.find(*decoration, "Breeze") is None
    assert names.find("kcminputrc", ("Mouse",), "cursorSize", "snow") is None
    monkeypatch.setenv("LANGUAGE", "de")
    german = designs.Names(designs.Files([data], data, tmp_path))
    assert german.find(*cursor, "snow") == "Schneeweiß"


def test_two_designs_of_the_same_name_keep_their_ids(tmp_path):
    for name in ("one", "two"):
        (tmp_path / "icons" / name).mkdir(parents=True)
        (tmp_path / "icons" / name / "index.theme").write_text("[Icon Theme]\nName=Same\n")
    change = {
        "group": ["Mouse"], "key": "cursorTheme", "from": "one", "to": "two",
        "note": "default: one", "default": "one",
    }  # fmt: skip
    views.name_special({"config": [{"file": "kcminputrc", "changes": [change]}]}, [tmp_path])
    assert (change.get("from_text"), change.get("to_text")) == (None, None)
    assert change["note"] == "default: Same"
