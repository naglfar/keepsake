"""The data the GUI's pages read: QML takes it by key, and a missing key shows up there
only as "undefined", so the keys the pages use are checked here."""

import time

import pytest

from keepsake import archive, cli, compare, labels, manifest, operations, origin, paths, views
from keepsake.kcm_sources import Module

QML = """
import org.kde.kirigami as Kirigami
Kirigami.Form {
    QQC2.ComboBox {
        Kirigami.FormData.label: i18nd("kcmkwm", "Focus policy:")
        textRole: "text"
        model: [ {text: i18nd("kcmkwm", "Focus follows mouse"), value: S.FocusFollowsMouse} ]
        KCM.SettingStateBinding { settingName: "FocusPolicy" }
    }
}
"""


def names() -> labels.Labels:
    return labels.Labels({"kcm_kwinoptions": Module([QML], {"": "Windows"})})


@pytest.fixture
def homes(tmp_path, activate):
    """A home with a few settings and a color scheme, its backup, and a fresh home."""
    old = activate(tmp_path / "old")
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    (old / ".config/kglobalshortcutsrc").write_text("[kwin]\nExpose=Meta+A,Ctrl+F9,Show\n")
    schemes = old / ".local/share/color-schemes"
    schemes.mkdir()
    (schemes / "Mine.colors").write_text("[General]\nName=Mine\n")
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    return old, tmp_path / "b.keepsake.tar.gz"


def test_this_system(homes):
    job = operations.prepare_save(None)
    view = views.system_view(job, views.classifier())
    assert {"plasma", "categories", "favorites", "store", "screens", "activities"} <= set(view)
    by_id = {c["id"]: c for c in view["categories"]}
    for key in ("id", "title", "description", "keys", "listed", "quiet", "section"):
        assert key in by_id["window-management"]
    assert {"installed", "config_files", "files", "size"} <= set(by_id["appearance"])
    assert by_id["appearance"]["files"] == 1


def test_rows_of_a_category(homes):
    job = operations.prepare_save(None)
    rows = views.system_entries(job, views.classifier(), names(), "window-management")
    (row,) = [r for r in rows["rows"] if r["raw"] == "FocusPolicy"]
    assert (row["section"], row["key"], row["where"], row["value"]) == (
        "~/.config/kwinrc  [Windows]",
        "Focus policy",
        "Windows",
        "Focus follows mouse",
    )
    assert row["diff"] is False and row["quiet"] is (row["origin"] in views.QUIET)
    assert "focus policy" in row["search"] and "focuspolicy" in row["search"]
    shortcuts = views.system_entries(job, None, names(), "shortcuts")["rows"]
    assert [r["value"] for r in shortcuts if r["raw"] == "Expose"] == ["Meta+A"]  # active only
    data = views.system_entries(job, None, None, "appearance")["data"]
    assert data == [
        {
            "about": "Color schemes",
            "where": "~/.local/share/color-schemes",
            "files": 1,
            "size": "20 B",
            "url": (paths.data_home() / "color-schemes").as_uri(),
        }
    ]


def test_what_looks_like_a_desktop_file_opens_its_folder(tmp_path, activate):
    """konsolerc has a group of that name. KDE would only complain that it has no type."""
    home = activate(tmp_path / "home")
    (home / ".config/konsolerc").write_text("[Desktop Entry]\nDefaultProfile=Mine.profile\n")
    job = operations.prepare_save(["konsole"])
    (row,) = views.system_entries(job, None, None, "konsole")["rows"]
    assert (row["raw"], row["place"]) == ("DefaultProfile", "~/.config/konsolerc")
    assert (row["url"], row["folder"]) == ((home / ".config").as_uri(), True)


def test_every_copied_folder_says_what_is_in_it():
    for version in manifest.BUILTIN:
        for category in manifest.load_builtin(version).categories:
            for path in category.data:
                assert views.copied_folder(path)["about"] != path, path


@pytest.mark.parametrize(
    ("group", "key", "value", "color"),
    [
        ("Colors:View", "ForegroundNormal", "61,174,233", "#ff3daee9"),
        ("WM", "activeBlend", "1, 2, 3", "#ff010203"),
        ("General", "AccentColor", "255,0,0,51", "#33ff0000"),
        ("General", "someColor", "#3DAEE9", "#ff3daee9"),
        ("General", "someColor", "#803daee9", "#803daee9"),
        ("General", "someColor", "256,0,0", ""),
        ("General", "someColor", "", ""),
        ("General", "ColorScheme", "BreezeDark", ""),
        ("General", "columnWidths", "61,174,233", ""),
        ("ColorEffects:Disabled", "ColorAmount", "0.5", ""),
    ],
)
def test_a_color_is_known_by_its_setting(tmp_path, activate, group, key, value, color):
    home = activate(tmp_path / "home")
    (home / ".config/kdeglobals").write_text(f"[{group}]\n{key}={value}\n")
    job = operations.prepare_save(["appearance"])
    rows = views.system_entries(job, None, None, "appearance")["rows"]
    assert [(r["raw"], r["color"], r["old_color"]) for r in rows] == [(key, color, "")]


def test_colors_come_last(tmp_path, activate):
    """In kdeglobals they come first, and there are over a hundred."""
    old = activate(tmp_path / "old")
    (old / ".config/kdeglobals").write_text(
        "[ColorEffects:Disabled]\nColor=1,1,1\n[Colors:View]\nForegroundNormal=2,2,2\n"
        "[General]\nfont=A\n[KDE]\nwidgetStyle=B\n[WM]\nactiveBackground=3,3,3\nactiveFont=C\n"
    )
    (old / ".config/plasmarc").write_text("[Theme]\nname=D\n")
    expected = ["font", "widgetStyle", "activeFont", "name",
                "Color", "ForegroundNormal", "activeBackground"]  # fmt: skip
    job = operations.prepare_save(None)
    rows = views.system_entries(job, None, None, "appearance")["rows"]
    assert [r["raw"] for r in rows] == expected
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    activate(tmp_path / "new")
    path = tmp_path / "b.keepsake.tar.gz"
    with archive.Archive(path) as source:
        plan, detected = operations.compute_plan(source)
        view = views.plan_view(operations.plan_report(plan, source, detected), plan, path, names())
    rows = view["by_category"]["appearance"]["rows"]
    assert [r["raw"] for r in rows] == expected
    assert [(r["color"], r["old_color"]) for r in rows[-1:]] == [("#ff030303", "")]


def test_a_plan(homes, tmp_path, activate):
    _old, path = homes
    activate(tmp_path / "new")
    with archive.Archive(path) as source:
        plan, detected = operations.compute_plan(source)
        report = operations.plan_report(plan, source, detected)
        view = views.plan_view(report, plan, path, names())
    for key in ("archive", "by_category", "config", "data", "decisions", "empty", "favorites",
                "file", "major_step", "migrations", "missing_apps", "notes", "plasma", "store",
                "version", "version_note"):  # fmt: skip
        assert key in view, key
    assert {"created", "plasma"} <= set(view["archive"])
    assert view["file"] == path.name and view["empty"] is False
    for data in view["data"]:
        assert {"category", "path", "new", "changed"} <= set(data)
    (change,) = [k for c in view["config"] for k in c["changes"] if k["key"] == "FocusPolicy"]
    assert (change["label"], change["to_text"]) == ("Focus policy", "Focus follows mouse")
    windows = view["by_category"]["window-management"]
    (row,) = [r for r in windows["rows"] if r["raw"] == "FocusPolicy"]
    assert (row["key"], row["value"], row["diff"]) == ("Focus policy", "Focus follows mouse", True)
    assert windows["changes"] == len(windows["rows"])
    files = sum(d["new"] + d["changed"] for d in view["data"] if d["category"] == "appearance")
    assert view["by_category"].get("appearance", {"files": 0})["files"] == files


def test_a_comparison(homes, tmp_path):
    old, path = homes
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    assert cli.main(["save", str(tmp_path / "later")]) == cli.EXIT_OK
    later = tmp_path / "later.keepsake.tar.gz"
    with archive.Archive(later) as newer, archive.Archive(path) as base:
        found = compare.compare(newer, base)
        report = operations.comparison_report(found, newer, base)
    view = views.plan_view(report, found.plan, later, None, base=path)
    shown = view["base"]
    assert set(shown) == {"file", "created", "when", "plasma", "only_in", "titles", "store"}
    assert (shown["file"], view["file"]) == (path.name, later.name)


def test_the_last_save(homes):
    record = views.last_save()
    assert record is not None and {"path", "name", "folder", "when", "size"} <= set(record)
    assert record["name"] == "b.keepsake.tar.gz"


def test_bytes_that_are_not_utf8_are_shown():
    assert views.shown({"k\udcfc": ["Gr\udcfc", 1]}) == {"k\\xfc": ["Gr\\xfc", 1]}


def test_categories_before_anything_is_read():
    ids = [c["id"] for c in views.categories()]
    assert "window-management" in ids and "appearance" in ids


def test_sizes():
    assert [operations.size_text(n) for n in (5, 2048, 3 * 1024 * 1024)] == [
        "5 B",
        "2.0 KiB",
        "3.0 MiB",
    ]


@pytest.fixture(autouse=True)
def _no_session_bus(monkeypatch):
    # system_view asks for activities and screens; conftest stubs screens.
    from keepsake import plasma

    monkeypatch.setattr(plasma, "activities", lambda *_: {"ids": {}, "current": None})
    monkeypatch.setenv("LANGUAGE", "C")  # untranslated labels


def test_the_terminal_asks_each_changed_default_until_answered(monkeypatch, capsys):
    from keepsake import plan as planning

    def decision(key: str) -> planning.DefaultDecision:
        return planning.DefaultDecision("window-management", "kwinrc", "Windows", key,
                                        "Int", "300", "150", None)  # fmt: skip

    plan = planning.Plan(decisions=[decision("Delay"), decision("Other")])
    answers = iter(["", "maybe", "k", " ADOPT "])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    cli._ask_decisions(plan)
    assert [d.choice for d in plan.decisions] == ["keep", "adopt"]
    out = capsys.readouterr().out
    assert "kwinrc [Windows] Delay" in out  # not explained yet: the key and its values
    assert "as in the backup: '300'" in out and "this system's default: '150'" in out


def test_times_are_those_of_the_users_clock(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        assert operations.local_time("2026-12-23T18:57:20+00:00") == "2026-12-23 19:57"
        assert operations.local_time("2026-07-01T23:30:00+00:00") == "2026-07-02 01:30"
        assert (operations.local_time(None), operations.local_time("soon")) == ("?", "soon")
    finally:
        monkeypatch.undo()
        time.tzset()


def test_libraries_with_their_versions():
    known = ["The wayland windowing system", "KDE Frameworks 6.33.0", "Qt 6.12.1 (built …)"]
    found = views.libraries(known, "6.12.1", "6.12.0")
    assert [item["name"] for item in found][:4] == [
        "KDE Frameworks 6.33.0",
        "Kirigami Addons",
        "Qt 6.12.1",
        "PySide 6.12.0",
    ]
    assert all(item["url"].startswith("https://") for item in found)
    assert views.libraries([], "", "")[0]["name"] == "KDE Frameworks"


def test_switches_are_on_or_off():
    assert views.display("kwinrc", "true") == "on"
    assert views.display("kwinrc", "false") == "off"
    assert views.display("kwinrc", "TrueColor") == "TrueColor"
    assert views.display("kglobalshortcutsrc", "Meta+W,none,false") == "Meta+W"


def test_the_note_names_the_default_like_the_value():
    table = labels.Labels({}, labels.Translator([]))
    known = {"krunnerrc": {"General": {"historyBehavior": {"value": "CompletionSuggestion"}}}}
    classifier = origin.Classifier(known, None, lambda *_: None)
    verdict = classifier.classify("krunnerrc", ("General",), "historyBehavior", None, "Disabled")
    change = {
        "group": ["General"], "key": "historyBehavior", "from": None, "to": "Disabled",
        "note": verdict.note, "default": verdict.default,
    }  # fmt: skip
    other = {**change, "key": "FreeFloating", "note": "default: off", "default": "false"}
    config = {"category": "session", "file": "krunnerrc", "changes": [change, other]}
    views.label_plan({"config": [config], "decisions": []}, table)
    assert (change["to_text"], change["note"]) == ("off", "default: suggests searches")
    assert other["note"] == "default: off"


def test_the_number_of_a_category_is_what_its_page_lists(homes):
    job, classifier = operations.prepare_save(None), views.classifier()
    for category in views.system_view(job, classifier)["categories"]:
        if category["favorites"]:
            continue
        page = views.system_entries(job, classifier, None, category["id"])
        assert category["listed"] == sum(not r["quiet"] for r in page["rows"]), category["id"]
        assert category["quiet"] == sum(r["quiet"] for r in page["rows"]), category["id"]
        assert category["files"] == sum(d["files"] > 0 for d in page["data"]), category["id"]
