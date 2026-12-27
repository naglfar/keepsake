"""System Settings modules are read from their files, without Qt and without loading them."""

import json
import zlib
from pathlib import Path

import pytest

from keepsake import kcm_sources, kwin_addons, labels, views
from keepsake.kcm_sources import Module

READ = kcm_sources.read  # conftest replaces both for every test
READ_ADDONS = kwin_addons.read
QML = """// Zeichen: äöü
import QtQuick
QQC2.CheckBox {{
    text: i18nd("kcm", "{text}")
    KCM.SettingStateBinding {{ settingName: "{setting}" }}
}}
"""


def cbor(value: object) -> bytes:
    """As Qt writes it: maps without a length, text and numbers."""
    if isinstance(value, dict):
        return b"\xbf" + b"".join(cbor(k) + cbor(v) for k, v in value.items()) + b"\xff"
    if isinstance(value, list):
        return bytes([0x80 + len(value)]) + b"".join(map(cbor, value))
    if isinstance(value, bool):
        return b"\xf5" if value else b"\xf4"
    if isinstance(value, int):
        return bytes([value]) if value < 24 else b"\x19" + value.to_bytes(2, "big")
    text = str(value).encode()
    size = bytes([0x60 + len(text)]) if len(text) < 24 else b"\x79" + len(text).to_bytes(2, "big")
    return size + text


def resource(content: bytes) -> bytes:
    return len(content).to_bytes(4, "big") + content


def plugin(path: Path, names: dict[str, str], *resources: bytes) -> None:
    said = {"KPlugin": {**names, "Id": 7, "Tags": ["a", "b"], "Hidden": False, "Size": 1234}}
    metadata = {2: "org.kde.KPluginFactory", 3: "A" * 40, 4: said}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x7fELF\0\0" + b"qt-project!\0\x01\x06\x0c\x01" + cbor(metadata) + b"\0" * 9
        + b"code \x28\xb5\x2f\xfd that is no resource \x78\x9c neither\0settingName\0"
        + b"".join(resource(r) for r in resources) + b"\0\0end"
    )  # fmt: skip


@pytest.fixture(autouse=True)
def no_other_plugins(monkeypatch):
    monkeypatch.delenv("QT_PLUGIN_PATH", raising=False)


def read(root: Path) -> dict[str, Module]:
    return READ(root, [root / "usr/share"])


def test_plugins_of_plasma6(tmp_path):
    plain = QML.format(text="Plain", setting="One").encode()
    packed = QML.format(text="Packed", setting="Two").encode()
    folder = tmp_path / "usr/lib/qt6/plugins/plasma/kcms/systemsettings"
    names = {"Name": "Behavior", "Name[de]": "Verhalten", "Description": "no name"}
    plugin(folder / "kcm_a.so", names, b"\x89PNG picture", plain,
           len(packed).to_bytes(4, "big") + zlib.compress(packed), b"import QtQuick")  # fmt: skip
    found = read(tmp_path)
    assert found["kcm_a"].names == {"": "Behavior", "de": "Verhalten"}
    assert sorted(found["kcm_a"].qml) == sorted([plain.decode(), packed.decode()])
    shown = labels.Labels(found, labels.Translator([]))
    assert [shown.get(key).text for key in ("One", "Two")] == ["Plain", "Packed"]


@pytest.mark.parametrize("way", ["_zstandard", "_system_zstandard"])
def test_zstandard(tmp_path, monkeypatch, way):
    """One frame made with ``zstd``: a single raw block, so that no packer is needed."""
    text = QML.format(text="Packed", setting="Three").encode()
    block = ((len(text) << 3) | 1).to_bytes(3, "little")  # the last one, not compressed
    frame = b"\x28\xb5\x2f\xfd\x20" + bytes([len(text)]) + block + text
    decompress = getattr(kcm_sources, way)()
    if decompress is None:
        pytest.skip("no Zstandard here")
    assert decompress(frame) == text
    for damaged in (frame[:-3], b"\x28\xb5\x2f\xfd" + b"\xff" * 30):
        with pytest.raises(Exception):  # noqa: B017  each library has errors of its own
            decompress(damaged)


def test_modules_of_plasma5(tmp_path):
    """The name is in the plugin, the QML in files beside it."""
    plugin(tmp_path / "usr/lib/x86_64-linux-gnu/qt5/plugins/plasma/kcms/systemsettings/kcm_b.so",
           {"Name": "Pointers"})  # fmt: skip
    package = tmp_path / "usr/share/kpackage/kcms"
    for name in ("kcm_b", "kcm_c"):
        (package / name / "contents/ui").mkdir(parents=True)
        qml = QML.format(text="From a file", setting=name)
        (package / name / "contents/ui/main.qml").write_text(qml)
    (package / "kcm_c/metadata.json").write_text(json.dumps({"KPlugin": {"Name": "Third"}}))
    found = read(tmp_path)
    assert (found["kcm_b"].names, found["kcm_c"].names) == ({"": "Pointers"}, {"": "Third"})
    assert all(len(module.qml) == 1 for module in found.values())


@pytest.mark.parametrize(
    "content",
    [b"", b"settingName", b"\0settingName\0", b"qt-project!\0", b"qt-project!\0\1\2\3\4\xbf",
     b"qt-project!\0\1\2\3\4" + b"\x9f" * 5000, b"\0\0\1\0settingName", b"\x28\xb5\x2f\xfd"],
)  # fmt: skip
def test_odd_files_do_no_harm(tmp_path, content):
    path = tmp_path / "usr/lib64/qt6/plugins/plasma/kcms/odd.so"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    assert read(tmp_path) == {"odd": Module()}


def test_nothing_installed(tmp_path):
    assert read(tmp_path) == {}


def test_effects_and_scripts(tmp_path):
    """Plasma 5 has a folder for each built-in effect, Plasma 6 a file; one added by the
    user or from another package has its own."""
    own, system = tmp_path / "home", tmp_path / "usr/share"

    def metadata(path: Path, name: str, **more: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"KPlugin": {"Name": name, **more}}))

    metadata(system / "kwin/builtin-effects/glide.json", "Glide", **{"Name[de]": "Gleiten"})
    metadata(system / "kwin/builtin-effects/zoom/metadata.json", "Zoom")
    metadata(system / "kwin/effects/scale/metadata.json", "Scale", Id="kwin4_effect_scale")
    metadata(system / "kwin/scripts/tidy-up/metadata.json", "Tidy")
    metadata(own / "kwin/scripts/tidy-up/metadata.json", "Tidy, my own")
    metadata(system / "kwin/scripts/odd/metadata.json", "")
    (system / "kwin/scripts/odd/metadata.json").write_text("[]")
    plugin(tmp_path / "usr/lib/qt6/plugins/kwin/effects/plugins/idle.so", {"Name": "Idle"})
    found = READ_ADDONS(tmp_path, [own, system])
    assert {id_: addon.names.names[""] for id_, addon in found.items()} == {
        "glide": "Glide", "zoom": "Zoom", "kwin4_effect_scale": "Scale",
        "tidy-up": "Tidy, my own", "idle": "Idle",
    }  # fmt: skip

    pages = {"kcm_kwin_scripts": Module(names={"": "KWin Scripts"})}
    shown = labels.Labels(pages, labels.Translator([]), found)
    label = shown.get("tidy-upEnabled", "kwinrc", "Plugins")
    assert (label.text, label.where) == ("Tidy, my own", "KWin Scripts")
    assert shown.get("unknownEnabled", "kwinrc", "Plugins") is None
    assert shown.get("glideEnabled", "kwinrc", "Windows") is None
    assert shown.group("kwinrc", "Effect-glide") == "Glide"
    assert shown.group("kwinrc", "Script-tidy-up][Sub") == "Tidy, my own"
    assert shown.group("kwinrc", "Effect-gone") is None
    assert shown.group("kwinrc", "Windows") is None

    change = {"group": ["Effect-glide"], "key": "Unnamed", "from": None, "to": "300"}
    config = {"category": "window-management", "file": "kwinrc", "changes": [change]}
    views.label_plan({"config": [config], "decisions": []}, shown)
    assert change["group_name"] == "Glide"


DIALOG = """<ui version="4.0"><widget class="QWidget" name="Form"><layout class="QFormLayout">
 <item row="0" column="0"><widget class="QLabel" name="a">
  <property name="text"><string>&amp;Side:</string></property></widget></item>
 <item row="0" column="1"><widget class="QComboBox" name="kcfg_Side">
  <item><property name="text"><string>Left</string></property></item>
  <item><property name="text"><string>Right</string></property></item></widget></item>
</layout></widget></ui>"""


def test_settings_of_effects_and_scripts(tmp_path):
    """From the dialog a script brings along, or from the table for a built-in effect."""
    script = tmp_path / "kwin/scripts/tidy"
    (script / "contents/ui").mkdir(parents=True)
    (script / "contents/ui/config.ui").write_text(DIALOG)
    (script / "metadata.json").write_text(json.dumps({"KPlugin": {"Name": "Tidy"}}))
    (tmp_path / "kwin/builtin-effects").mkdir()
    glide = tmp_path / "kwin/builtin-effects/glide.json"
    glide.write_text(json.dumps({"KPlugin": {"Name": "Glide"}}))
    found = READ_ADDONS(tmp_path, [tmp_path])
    assert found["tidy"].catalog == ""

    shown = labels.Labels({}, labels.Translator([]), found)
    side = shown.get("Side", "kwinrc", "Script-tidy")
    assert (side.text, side.value("1"), side.value("7")) == ("Side", "Right", None)
    assert shown.get("Side", "kwinrc", "Script-other") is None
    assert shown.get("Side", "kwinrc", "Windows") is None
    # The dialog has the same label for opening and closing: the title of the box tells them apart.
    edge = shown.get("OutRotationEdge", "kwinrc", "Effect-glide")
    assert (edge.text, edge.value("2")) == ("Window Close Animation: Rotation edge", "Bottom")
    assert shown.get("Duration", "kwinrc", "Effect-glide").text == "Duration"


def test_a_script_with_its_own_translations(tmp_path, monkeypatch):
    script = tmp_path / "kwin/scripts/tidy"
    (script / "contents/ui").mkdir(parents=True)
    (script / "contents/ui/config.ui").write_text(DIALOG)
    metadata = {"KPlugin": {"Name": "Tidy"}, "X-KWin-Config-TranslationDomain": "tidy"}
    (script / "metadata.json").write_text(json.dumps(metadata))
    (script / "contents/locale").mkdir()
    addon = READ_ADDONS(tmp_path, [tmp_path])["tidy"]
    assert (addon.catalog, addon.locale) == ("tidy", script / "contents/locale")
