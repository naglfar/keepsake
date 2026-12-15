import hashlib
from pathlib import Path

from keepsake import origin
from keepsake.kconfig import KConfigFile

SCHEME = b"[Colors:Window]\nBackgroundNormal=42,46,50\n\n[WM]\nactiveBackground=1,2,3\n"
DEFAULTS = {"kwinrc": {"Windows": {"FocusPolicy": {"value": "ClickToFocus", "type": "Enum"}}}}


def classifier(tmp_path: Path, globals_text: str) -> origin.Classifier:
    (tmp_path / "color-schemes").mkdir(exist_ok=True)
    (tmp_path / "color-schemes/Mine.colors").write_bytes(SCHEME)
    document = KConfigFile.parse(globals_text.encode())
    return origin.Classifier(DEFAULTS, document, origin.scheme_finder([tmp_path]))


def verdict(c: origin.Classifier, file: str, group: tuple[str, ...], key: str, value: str):
    return c.classify(file, group, key, None, value)


def test_shortcuts(tmp_path):
    c = classifier(tmp_path, "")
    shortcut = ("kglobalshortcutsrc", ("kwin",))
    assert verdict(c, *shortcut, "Overview", "Meta+W,Meta+W,Toggle Overview").origin == "default"
    changed = verdict(c, *shortcut, "Overview", "Meta+Tab,Meta+W,Toggle, with a comma")
    assert (changed.origin, changed.note) == ("changed", "default: Meta+W")
    assert verdict(c, *shortcut, "_k_friendly_name", "KWin").origin == "derived"
    inverse = ("kglobalshortcutsrc", ("kwin", "$InverseAction"))
    assert verdict(c, *inverse, "x", "a,b,c").origin == "derived"
    service = ("kglobalshortcutsrc", ("services", "org.kde.konsole.desktop"))
    assert verdict(c, *service, "_launch", "Meta+Return").origin == "changed"
    assert verdict(c, *service, "_launch", "none").origin == "default"


def test_plasma5_shortcuts_without_a_default():
    c = origin.Classifier({}, KConfigFile(), lambda *_: None)
    shortcut = ("kglobalshortcutsrc", ("kwin",))
    assert verdict(c, *shortcut, "Decrease Opacity", "none,,Deckkraft").origin == "default"
    assert verdict(c, *shortcut, "{d036}", ",none,Suchen").origin == "default"
    added = verdict(c, *shortcut, "Layout", "Meta+Alt+K,none,Umschalten")
    assert (added.origin, added.note) == ("changed", "default: none")


def test_same_shortcut_compares_the_shortcut_in_use():
    assert origin.same_shortcut("none,none,Decrease Opacity", "none,,Deckkraft verringern")
    assert origin.same_shortcut("Meta+Alt+K,Meta+Alt+K,Switch", "Meta+Alt+K,none,Umschalten")
    assert not origin.same_shortcut("Meta+W,Meta+W,Overview", "Meta+Tab,Meta+W,Overview")
    # Not registered here: only an entry without any shortcut is moot.
    assert origin.same_shortcut(None, ",none,Suchen")
    assert not origin.same_shortcut(None, "none,Meta+E,Removed by the user")
    assert not origin.same_shortcut(None, "Meta+E,none,Added by the user")


def test_kconfigxt_defaults(tmp_path):
    c = classifier(tmp_path, "")
    assert verdict(c, "kwinrc", ("Windows",), "FocusPolicy", "ClickToFocus").origin == "default"
    assert verdict(c, "kwinrc", ("Windows",), "FocusPolicy", "FocusFollowsMouse").origin == (
        "changed"
    )
    assert verdict(c, "kwinrc", ("Windows",), "Other", "1").origin == "unknown"


def test_colours_by_scheme_name_and_by_hash(tmp_path):
    by_name = classifier(tmp_path, "[General]\nColorScheme=Mine\n")
    digest = hashlib.sha1(SCHEME).hexdigest()
    by_hash = classifier(tmp_path, f"[General]\nColorSchemeHash={digest}\n")
    for c in (by_name, by_hash):
        same = verdict(c, "kdeglobals", ("Colors:Window",), "BackgroundNormal", "42,46,50")
        assert (same.origin, same.note) == ("derived", "from the colour scheme Mine")
        # Plasma fills a missing header from the window colours.
        header = verdict(c, "kdeglobals", ("Colors:Header",), "BackgroundNormal", "42,46,50")
        assert header.origin == "derived"
        assert verdict(c, "kdeglobals", ("WM",), "activeBackground", "1,2,3").origin == "derived"
        assert verdict(c, "kdeglobals", ("Colors:Window",), "BackgroundNormal", "9,9,9").origin == (
            "changed"
        )


def test_accent_colour_explains_other_colours(tmp_path):
    c = classifier(tmp_path, "[General]\nColorScheme=Mine\nAccentColor=200,0,0\n")
    v = verdict(c, "kdeglobals", ("Colors:Window",), "BackgroundNormal", "9,9,9")
    assert (v.origin, v.note) == ("derived", "from the accent colour")


def test_without_a_scheme_colours_are_unknown(tmp_path):
    c = classifier(tmp_path, "[General]\nColorScheme=Missing\n")
    assert verdict(c, "kdeglobals", ("Colors:Window",), "BackgroundNormal", "1,1,1").origin == (
        "unknown"
    )


def test_window_rules_are_the_users(tmp_path):
    c = classifier(tmp_path, "")
    assert verdict(c, "kwinrulesrc", ("1",), "wmclass", "firefox").origin == "changed"
    assert verdict(c, "kwinrulesrc", ("General",), "count", "1").origin == "derived"


def test_plan_marks_the_origin_of_backup_values(tmp_path, monkeypatch, capsys):
    import json

    from keepsake import cli, plasma

    def home(root: Path) -> Path:
        (root / ".config").mkdir(parents=True)
        for key, value in (
            ("HOME", root),
            ("XDG_CONFIG_HOME", root / ".config"),
            ("XDG_DATA_HOME", root / ".local/share"),
            ("XDG_DATA_DIRS", root / "system"),
        ):
            monkeypatch.setenv(key, str(value))
        return root

    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = home(tmp_path / "old")
    (old / ".config/kglobalshortcutsrc").write_text(
        "[kwin]\nOverview=Meta+W,Meta+W,Toggle Overview\nExpose=Meta+Tab,Ctrl+F9,Expose\n"
    )
    assert cli.main(["save", "-c", "shortcuts", str(tmp_path / "b")]) == cli.EXIT_OK
    home(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["restore", str(tmp_path / "b.keepsake.tar.gz"), "-n", "--json"]) == 0
    (config,) = json.loads(capsys.readouterr().out)["config"]
    assert {c["key"]: c["origin"] for c in config["changes"]} == {
        "Overview": "default",
        "Expose": "changed",
    }
