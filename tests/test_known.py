import importlib.util
import json
from pathlib import Path

from keepsake import known, origin
from keepsake.kconfig import KConfigFile

TOOLS = Path(__file__).parent.parent / "tools/ktexteditor_defaults.py"


def generator():
    spec = importlib.util.spec_from_file_location("ktexteditor_defaults", TOOLS)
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
