import struct
import tomllib
from pathlib import Path

from keepsake import labels
from keepsake.kcm_sources import Module

WINDOW_ACTIONS = """
import QtQuick
import org.kde.kirigami as Kirigami

Kirigami.Form {
    id: root
    // A model shared by several combo boxes: { text: i18n("not this one") }
    readonly property var commandAllModel: [
        { text: i18nd("kcmkwm", "Move"), value: S.CommandAll_Move },
        { text: i18nd("kcmkwm", "Focus, raise, and move"),
          value: S.CommandAll_ActivateRaiseAndMove }
    ]

    Kirigami.FormGroup {
        title: i18ndc("kcmkwm", "@title:group", "Unfocused Inner Window Actions")

        Kirigami.FormEntry {
            contentItem: QQC2.ComboBox {
                Kirigami.FormData.label: i18nd("kcmkwm", "&Left click:")
                textRole: "text"
                model: [
                    {text: i18nd("kcmkwm", "Focus, click through, and raise on release"),
                     value: S.CommandWindow1_ActivateRaiseOnReleaseAndPassClick},
                    {text: i18nd("kcmkwm", "Focus and raise"),
                     value: S.CommandWindow1_ActivateRaise}
                ]
                onActivated: { if (true) { kcm.x = currentValue } }
                KCM.SettingStateBinding {
                    configObject: kcm.kwinSettings
                    settingName: "CommandWindow1"
                }
            }
        }
        QQC2.ComboBox {
            Kirigami.FormData.label: i18nd("kcmkwm", "Right click:")
            model: root.commandAllModel
            KCM.SettingStateBinding { configObject: kcm.kwinSettings; settingName: "CommandAll3" }
        }
    }
    Kirigami.FormGroup {
        Kirigami.FormEntry {
            title: i18nc("@title:group prefix", "Bounce keys:")
            contentItem: QQC2.CheckBox {
                text: i18nc("@option:check Bounce keys enable", "Enable");
                KCMUtils.SettingStateBinding { settingName: "BounceKeys" }
            }
        }
        QQC2.RadioButton {
            Kirigami.FormData.label: i18n("Clicking files or folders:")
            text: i18n("Opens them")
            checked: kcm.globalsSettings.singleClick
            KCM.SettingStateBinding { settingName: "singleClick" }
        }
        QQC2.RadioButton {
            text: i18n("Selects them")
            onToggled: kcm.globalsSettings.singleClick = false
            KCM.SettingStateBinding { settingName: "singleClick" }
        }
        QQC2.ComboBox {
            Kirigami.FormData.label: i18n("Focus policy:")
            textRole: "title"
            model: [
                { title: i18n("Click to focus"), description: i18n("Not this"),
                  value: S.ClickToFocus }
            ]
            KCM.SettingStateBinding { settingName: "FocusPolicy" }
        }
    }
}
"""


def test_parse_finds_labels_sections_and_choices():
    found = {b.setting: b for b in labels.parse(WINDOW_ACTIONS)}
    window = found["CommandWindow1"]
    assert window.label == [labels.Text("&Left click:", None, "kcmkwm")]
    assert window.section == labels.Text("Unfocused Inner Window Actions", "@title:group", "kcmkwm")
    assert window.choices["ActivateRaise"].msgid == "Focus and raise"
    assert set(found["CommandAll3"].choices) == {"Move", "ActivateRaiseAndMove"}
    bounce = found["BounceKeys"]
    assert [t.msgid for t in bounce.label] == ["Bounce keys:", "Enable"] and bounce.joined
    assert found["FocusPolicy"].choices["ClickToFocus"].msgid == "Click to focus"


def test_labels_match_keys_and_values():
    found = labels.Labels(
        {"kcm_kwinoptions": Module([WINDOW_ACTIONS], {"": "Window Behavior"})},
        labels.Translator([]),
    )
    window = found.get("commandwindow1")
    assert (window.text, window.where) == (
        "Left click",
        "Window Behavior › Unfocused Inner Window Actions",  # noqa: RUF001
    )
    # The config stores a choice by a value of its own, in another word order.
    assert window.value("Activate, pass click and raise on release") == (
        "Focus, click through, and raise on release"
    )
    assert window.value("Something else") is None
    assert found.get("CommandAll3").value("Activate, raise and move") == "Focus, raise, and move"
    assert found.get("BounceKeys").text == "Bounce keys: Enable"
    assert found.get("FocusPolicy").value("ClickToFocus") == "Click to focus"
    single = found.get("SingleClick")
    assert single.text == "Clicking files or folders"
    # Radio buttons name the values they set; the second one has no label of its own.
    assert (single.value("true"), single.value("false")) == ("Opens them", "Selects them")


def test_the_same_setting_with_two_labels_gets_none():
    other = (
        'QQC2.CheckBox { text: i18n("Something else")\n'
        '    X.SettingStateBinding { settingName: "BounceKeys" } }'
    )
    found = labels.Labels(
        {"a": Module([WINDOW_ACTIONS]), "b": Module([other])}, labels.Translator([])
    )
    assert found.get("BounceKeys") is None
    assert found.get("CommandWindow1") is not None


def write_mo(path: Path, messages: dict[str, str]) -> None:
    """A minimal gettext catalogue; a context is written as ``context\\x04msgid``."""
    keys = sorted(messages)
    ids = b"".join(k.encode() + b"\0" for k in keys)
    strs = b"".join(messages[k].encode() + b"\0" for k in keys)
    start = 7 * 4 + 16 * len(keys)
    offsets, position = [], start
    for k in keys:
        offsets += [len(k.encode()), position]
        position += len(k.encode()) + 1
    values, position = [], start + len(ids)
    for k in keys:
        values += [len(messages[k].encode()), position]
        position += len(messages[k].encode()) + 1
    header = struct.pack("Iiiiiii", 0x950412DE, 0, len(keys), 28, 28 + 8 * len(keys), 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        header
        + struct.pack(f"{len(offsets)}i", *offsets)
        + struct.pack(f"{len(values)}i", *values)
        + ids
        + strs
    )


def test_translated_with_the_systems_catalogues(tmp_path, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "de")
    write_mo(
        tmp_path / "de/LC_MESSAGES/kcmkwm.mo",
        {"&Left click:": "&Linksklick:", "Focus and raise": "Fokussieren und nach vorn holen"},
    )
    write_mo(  # i18n() without a domain: the module's own catalogue
        tmp_path / "de/LC_MESSAGES/kcmkwinoptions.mo",
        {"@option:check Bounce keys enable\x04Enable": "Aktivieren"},
    )
    found = labels.Labels(
        {"kcm_kwinoptions": Module([WINDOW_ACTIONS])}, labels.Translator([tmp_path])
    )
    window = found.get("CommandWindow1")
    assert window.text == "Linksklick"
    assert window.value("Activate and raise") == "Fokussieren und nach vorn holen"
    assert found.get("BounceKeys").text == "Bounce keys: Aktivieren"


def test_module_names_by_language():
    module = Module(names={"": "Window Behavior", "de": "Fensterverhalten"})
    assert module.name(["de_DE"]) == "Fensterverhalten"
    assert module.name(["fr"]) == "Window Behavior"


def test_a_page_binding_takes_the_module_name_and_quick_settings_are_skipped():
    page = 'KCM.GridViewKCM {\n    KCM.SettingStateBinding { settingName: "cursorTheme" }\n}\n'
    quick = (
        'Kirigami.Form {\n QQC2.CheckBox { text: i18n("Other words")\n'
        '  KCM.SettingStateBinding { settingName: "BounceKeys" } } }'
    )
    found = labels.Labels(
        {
            "kcm_cursortheme": Module([page], {"": "Cursors"}),
            "kcm_landingpage": Module([quick]),
            "kcm_access": Module([WINDOW_ACTIONS]),
        },
        labels.Translator([]),
    )
    assert found.get("CursorTheme").text == "Cursors"
    assert found.get("BounceKeys").text == "Bounce keys: Enable"


def test_title_bar_buttons_are_named():
    found = labels.Labels(
        {"kcm_kwindecoration": Module(names={"": "Window Decorations"})}, labels.Translator([])
    )
    left = found.get("ButtonsOnLeft")
    assert (left.text, left.where) == (
        "Title bar buttons on the left",
        "Window Decorations › Titlebar",  # noqa: RUF001
    )
    assert left.value("MSE") == (
        "Window menu, On all desktops, Hide from screenshots and screen recordings"
    )
    assert left.value("") == "none"


def test_settings_no_module_ties_to_their_key_are_named_by_the_table(tmp_path, monkeypatch):
    """In KDE's words and translation, with the page's name from the system."""
    monkeypatch.setenv("LANGUAGE", "de")
    hinting = "Used as a noun, and precedes a combobox full of options\x04Hinting:"
    write_mo(
        tmp_path / "de/LC_MESSAGES/kcm_fonts.mo",
        {"General font": "Allgemeine Schriftart", hinting: "Kantenform:",
         "Sub-pixel rendering:": "Ohne Kontext:"},
    )  # fmt: skip
    write_mo(tmp_path / "de/LC_MESSAGES/kcm_kwintabbox.mo", {"Alternative": "Alternativ"})
    modules = {
        "kcm_fonts": Module(names={"": "Fonts", "de": "Schriftarten"}),
        "kcm_icons": Module(names={"": "Icons", "de": "Symbole"}),
        "kcm_kwintabbox": Module(names={"": "Task Switcher"}),
    }
    found = labels.Labels(modules, labels.Translator([tmp_path]))

    def shown(file: str, group: str, key: str) -> tuple[str, str]:
        label = found.get(key, file, group)
        return label.text, label.where

    assert shown("kdeglobals", "General", "font") == ("Allgemeine Schriftart", "Schriftarten")
    assert shown("kdeglobals", "General", "XftHintStyle")[0] == "Kantenform"
    assert shown("kdeglobals", "General", "XftSubPixel")[0] == "Ohne Kontext"
    assert shown("kdeglobals", "Icons", "Theme") == ("Symbole", "")  # the page's own name
    assert shown("kwinrc", "TabBoxAlternative", "LayoutName") == (
        "Visualization",
        "Task Switcher › Alternativ",  # noqa: RUF001
    )
    # Without the page on this system, and in a group whose name varies.
    device = "Libinput][1133][16493][A mouse"
    assert shown("kcminputrc", device, "LeftHanded") == ("Swap left and right buttons", "")
    assert found.get("Theme", "kdeglobals", "Sounds") is None
    assert found.get("font", "kdeglobals", "Other") is None
    assert found.get("font", "otherrc", "General") is None


def test_the_table_of_names_is_sound():
    from importlib import resources

    from keepsake.known import setting_names

    text = (resources.files("keepsake.known") / "setting_names.toml").read_text()
    seen = set()
    for page in tomllib.loads(text)["page"]:
        parts = {
            "module",
            "section",
            "catalogue",
            "file",
            "groups",
            "page_itself",
            "settings",
            "own",
        }
        assert set(page) <= parts
        assert "catalogue" in page or not ("settings" in page or "section" in page)
        assert "module" in page or "page_itself" not in page
        for key in [*page.get("settings", {}), *page.get("own", {}), *page.get("page_itself", [])]:
            for group in page["groups"]:
                place = (page["file"], group, key)
                assert place not in seen, place
                seen.add(place)
                assert setting_names.find(page["file"], group.replace("*", "][1"), key)
