import importlib.util
import json
from pathlib import Path

from keepsake import defaults, known, origin
from keepsake.kconfig import KConfigFile

TOOLS = Path(__file__).parent.parent / "tools"


def generator(name="ktexteditor_defaults"):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SOURCE = """
KateDocumentConfig::KateDocumentConfig()
{
    addConfigEntry(ConfigEntry(TabWidth, "Tab Width", QStringLiteral("tab-width"), 4,
                               [](const QVariant &value) { return value.toInt() >= 1; }));
    addConfigEntry(ConfigEntry(CamelCursor, "Camel Cursor", QString(), false));
    addConfigEntry(ConfigEntry(Prober, "Prober", QString(), KEncodingProber::Universal));
    addConfigEntry(ConfigEntry(Chars, "Chars To Enclose", QString(), QStringLiteral("<>(){}")));
}
KateViewConfig::KateViewConfig()
{
    addConfigEntry(ConfigEntry(LineHeight, "Line Height", QString(), 1.5));
}
"""


def test_generator_reads_literal_defaults():
    found = generator().defaults(SOURCE)
    assert found == {
        "KTextEditor Document": {
            "Tab Width": ("4", "Int"),
            "Camel Cursor": ("false", "Bool"),
            "Chars To Enclose": ("<>(){}", "String"),
        },
        "KTextEditor View": {"Line Height": ("1.5", "Double")},
    }


def test_the_shipped_table_covers_ktexteditor():
    table = json.loads((Path(known.__file__).parent / "ktexteditor.json").read_text())
    assert len(table["groups"]["KTextEditor View"]) > 40
    assert table["groups"]["KTextEditor Document"]["Camel Cursor"][0][:2] == ["6.0.0", "true"]


def test_defaults_follow_the_component_version():
    newer = known.defaults({"KTextEditor": "6.32.0"})["KTextEditor Document"]["Camel Cursor"]
    older = known.defaults({"KTextEditor": "6.10.0"})["KTextEditor Document"]["Camel Cursor"]
    unknown = known.defaults({})["KTextEditor Document"]["Camel Cursor"]
    assert (newer["value"], newer["earlier"]) == ("false", {"true": "6.23.0"})
    assert (older["value"], older["earlier"]) == ("true", {})
    assert unknown["value"] == "false"


def test_left_over_defaults_and_main_window_choices():
    c = origin.Classifier(
        {}, KConfigFile(), lambda *_: None, known.defaults({"KTextEditor": "6.32.0"})
    )
    group = ("KTextEditor Document",)
    stale = c.classify("katerc", group, "Camel Cursor", None, "true")
    assert (stale.origin, stale.note) == ("default", "the default before version 6.23.0")
    assert c.classify("katerc", group, "Camel Cursor", None, "false").origin == "default"
    assert c.classify("katerc", group, "Tab Width", None, "8").origin == "changed"
    menu = c.classify("konsolerc", ("MainWindow",), "MenuBar", None, "Disabled")
    assert menu.origin == "changed"


def test_main_window_keys_at_their_default_are_defaults():
    # KF5 wrote ToolBarsMovable=Disabled always; MenuBar=Enabled appears when the
    # system sets a default for it.
    c = origin.Classifier({}, KConfigFile(), lambda *_: None)
    group = ("MainWindow",)
    assert c.classify("konsolerc", group, "MenuBar", None, "Enabled").origin == "default"
    assert c.classify("konsolerc", group, "StatusBar", None, "Enabled").origin == "default"
    movable = c.classify("konsolerc", group, "ToolBarsMovable", None, "Disabled")
    assert movable.origin == "default"
    unlocked = c.classify("konsolerc", group, "ToolBarsMovable", None, "Enabled")
    assert (unlocked.origin, unlocked.note) == ("changed", "toolbars unlocked by you")


KCFG = """<kcfg xmlns="http://www.kde.org/standards/kcfg/1.0"><kcfgfile arg="true"/>
<group name="{group}">
 <entry name="Speed" type="Int"><default>3</default></entry>
 <entry name="Edges" type="IntList"><default>ElectricTopLeft</default></entry>
</group></kcfg>"""


def test_generator_reads_the_effects_of_kwin():
    tool = generator("kwin_effects")
    found = tool.effects({
        "src/plugins/slide/slide.kcfg": KCFG.format(group="Effect-slide"),
        "src/plugins/nightlight/night.kcfg": KCFG.format(group="NightColor"),
    })  # fmt: skip
    # Not what is a name in C++, nor what is not an effect.
    assert {g: {k: d.value for k, d in keys.items()} for g, keys in found.items()} == {
        "Effect-slide": {"Speed": "3"}
    }


def test_the_shipped_table_of_effects():
    table = json.loads((Path(known.__file__).parent / "kwin_effects.json").read_text())
    assert len(table["groups"]) > 20
    assert set(table["names"]) <= set(table["groups"])
    assert known.names()["Effect-blur"]["BlurStrength"].label == (("Blur strength:", None),)


def test_an_effect_writes_only_what_is_not_the_default():
    """So a value that was the default once is one the user has chosen."""
    c = origin.Classifier({}, KConfigFile(), lambda *_: None, known.defaults({"KWin": "6.8.0"}))
    group = ("Effect-shakecursor",)
    once = c.classify("kwinrc", group, "Magnification", None, "2")
    assert (once.origin, once.default) == ("changed", "3")
    assert c.classify("kwinrc", group, "Magnification", None, "3").origin == "default"


def test_defaults_of_scripts_and_effects(tmp_path):
    own, system = tmp_path / "own", tmp_path / "system"

    def define(path: Path, default: str, group: str = "") -> None:
        file = path / "contents/config/main.xml"
        file.parent.mkdir(parents=True)
        file.write_text(
            f'<kcfg><kcfgfile name=""/><group name="{group}"><entry name="Wait" type="int">'
            f"<default>{default}</default></entry></group></kcfg>"
        )

    define(own / "kwin/scripts/tidy", "5")
    define(system / "kwin/scripts/tidy", "9")
    define(system / "kwin/effects/scale", "7", "More")
    (own / "kwin/scripts/broken/contents/config").mkdir(parents=True)
    (own / "kwin/scripts/broken/contents/config/main.xml").write_text("<kcfg>")
    index = defaults.load([own, system])
    assert index == {"kwinrc": {
        "Script-tidy": {"Wait": defaults.Default("5", "Int")},
        "Effect-scale][More": {"Wait": defaults.Default("7", "Int")},
    }}  # fmt: skip


def test_kid3_writes_what_it_has_by_default():
    c = origin.Classifier({}, KConfigFile(), lambda *_: None, known.defaults({}))

    def verdict(file: str, key: str, value: str) -> str:
        return c.classify(file, ("Files",), key, None, value).origin

    assert verdict("kid3rc", "MarkChanges", "true") == "default"
    assert verdict("kid3rc", "MarkChanges", "false") == "changed"
    assert verdict("otherrc", "MarkChanges", "true") == "unknown"  # the group is a common name
    commands = known.defaults({})["kid3rc/MenuCommands"]
    assert commands["Command2"]["value"] == "Album Art,@beginmenu,0"
