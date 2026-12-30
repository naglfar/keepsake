"""The user's own fonts, how fonts are drawn, missing fonts, and the theme of GTK applications."""

import shutil
from pathlib import Path

import pytest

from keepsake import apply, archive, cli, fonts, host, operations, session, store, views
from keepsake.kconfig import KConfigFile

RULE = ' <match target="font">\n  <edit mode="assign" name="{}">\n   {}\n  </edit>\n </match>\n'
SLIGHT = RULE.format("hintstyle", "<const>hintslight</const>")
RGB = RULE.format("rgba", "<const>rgb</const>")
VBGR = RULE.format("rgba", "<const>vbgr</const>")
OWN_RULE = (
    ' <!-- mine: <match target="font"/> -->\n <match target="pattern">\n'
    '  <test name="family"><string>Mine</string></test>\n'
    '  <edit name="rgba"><const>none</const></edit>\n'
    '  <edit name="antialias"><bool>false</bool></edit>\n </match>\n'
)
RULES = ".config/fontconfig/fonts.conf"
GTK = ".config/gtk-3.0/settings.ini"
FONT = "{},10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"


def rules(*parts: str) -> str:
    head = '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n<fontconfig>\n'
    return head + "".join(parts) + "</fontconfig>\n"


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return activate(tmp_path / "home")


@pytest.fixture
def families(monkeypatch) -> dict[str, list[str]]:
    """The fonts that are installed."""
    found: dict[str, list[str]] = {}
    monkeypatch.setattr(fonts, "installed", lambda: found)
    return found


def write(home: Path, name: str, text: str) -> Path:
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def save(path: Path, *options: str) -> Path:
    assert cli.main(["save", *options, str(path)]) == cli.EXIT_OK
    return path


def restore(path: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(path)]) == cli.EXIT_OK


# -- names ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "value", "name"),
    [
        ("font", FONT.format("Noto Sans"), "Noto Sans"),
        ("font", "Noto Sans,10,-1,5,50,0,0,0,0,0,Regular", "Noto Sans"),
        ("Text Font", "Fira Code,10.5,-1,5,400,0,0,0,0,0", "Fira Code"),
        ("fixed", FONT.format("Hack [simp]"), "Hack"),
        ("fontFamily", "Comfortaa", "Comfortaa"),
        ("font", FONT.format("Sans Serif"), None),
        ("fontSize", "10", None),
        ("position", "1,2,3,4,5,6", None),
        ("font", None, None),
    ],
)
def test_the_font_in_a_setting(key, value, name):
    assert fonts.named(key, value) == name


def test_what_fontconfig_lists():
    found = fonts.parse("/a/x.ttf\tMine,Mine Light\n/b/y.ttf\tMine\n/b/z.ttf\tA\\-B\n\n")
    assert found == {
        "mine": ["/a/x.ttf", "/b/y.ttf"],
        "mine light": ["/a/x.ttf"],
        "a-b": ["/b/z.ttf"],
    }
    assert fonts.of_folders(found, [Path("/a")]) == ["mine", "mine light"]


# -- the user's own -------------------------------------------------------------------------


def test_own_fonts_come_along_from_both_places(tmp_path, activate, families, capsys):
    old = activate(tmp_path / "old")
    new_place = write(old, ".local/share/fonts/sub/one.ttf", "one")
    old_place = write(old, ".fonts/two.otf", "two")
    write(old, ".config/kdeglobals", f"[General]\nfont={FONT.format('One')}\n")
    families |= {"one": [str(new_place)], "two": [str(old_place)]}
    backup = save(tmp_path / "one.keepsake.tar.gz")
    with archive.Archive(backup) as opened:
        assert opened.meta["fonts"] == ["one", "two"]
        assert not opened.ignored

    new = activate(tmp_path / "new")
    families.clear()
    capsys.readouterr()
    restore(backup)
    assert "Font “" not in capsys.readouterr().out
    assert (new / ".local/share/fonts/sub/one.ttf").read_text() == "one"
    assert (new / ".fonts/two.otf").read_text() == "two"
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not (new / ".fonts/two.otf").exists()


def test_without_files_there_are_no_fonts(home, tmp_path, families):
    path = write(home, ".fonts/one.ttf", "one")
    write(home, ".config/kdeglobals", f"[General]\nfont={FONT.format('One')}\n")
    families["one"] = [str(path)]
    with archive.Archive(save(tmp_path / "a.keepsake.tar.gz", "--no-files")) as opened:
        assert not opened.data and opened.meta["fonts"] == []
    job = operations.prepare_save(leave_out=["fonts"])
    assert [(d.kind, d.name) for d in job.designs_outside] == [("Font", "One")]


def test_the_page_names_the_folders(home, families):
    write(home, ".fonts/one.ttf", "one")
    write(home, RULES, rules(SLIGHT))
    job = operations.prepare_save()
    view = views.system_view(job, None)
    assert view["home_files"] == [
        {"sort": "fonts", "categories": ["appearance"], "path": "~/.fonts", "bytes": 3}
    ]
    data = views.system_entries(job, None, None, "appearance")["data"]
    assert {(row["about"], row["where"]) for row in data} == {
        ("Your own fonts", "~/.fonts"),
        ("How fonts are drawn", "~/.config/fontconfig"),
    }
    assert {row["url"] for row in data} >= {(home / ".fonts").as_uri()}


def test_a_backup_cannot_leave_the_folder(home, tmp_path):
    """The names in an archive only say which file of the folder is meant."""
    write(home, ".fonts/one.ttf", "one")
    (home / ".fonts/out").symlink_to("../.ssh")
    backup = save(tmp_path / "one.keepsake.tar.gz")
    (home / ".fonts/out").unlink()
    (home / ".fonts/one.ttf").unlink()
    restore(backup)
    assert (home / ".fonts/one.ttf").exists()
    assert not (home / ".fonts/out").is_symlink()


# -- missing ones ---------------------------------------------------------------------------


def test_the_plan_names_missing_fonts(tmp_path, activate, families, capsys):
    old = activate(tmp_path / "old")
    lines = (
        f"font={FONT.format('Gone')}\nfixed={FONT.format('Hack')}\nmenuFont={FONT.format('Gone')}"
    )
    write(old, ".config/kdeglobals", f"[General]\n{lines}\n")
    write(old, ".local/share/konsole/Mine.profile", f"[Appearance]\nFont={FONT.format('Code')}\n")
    families |= {n: [f"/usr/share/fonts/{n}.ttf"] for n in ("gone", "hack", "code")}
    backup = save(tmp_path / "one.keepsake.tar.gz")
    said = capsys.readouterr().out
    assert "Font “Gone” (/usr/share/fonts/gone.ttf)" in said
    assert "Font “Code”" in said and "Hack" not in said

    new = activate(tmp_path / "new")
    del families["gone"], families["code"]
    restore(backup)
    said = capsys.readouterr().out
    assert said.count("Font “Gone”, used by: Appearance") == 1
    assert "Font “Code”, used by: Konsole" in said
    assert "Font “Hack”" not in said
    assert "Gone" in (new / ".config/kdeglobals").read_text()


def test_nothing_is_said_if_the_fonts_are_not_known(tmp_path, activate, capsys):
    write(activate(tmp_path / "old"), ".config/kdeglobals", f"[General]\nfont={FONT.format('X')}\n")
    backup = save(tmp_path / "one.keepsake.tar.gz")
    activate(tmp_path / "new")
    restore(backup)
    assert "Font “" not in capsys.readouterr().out


# -- how they are drawn ---------------------------------------------------------------------


def test_the_rules_come_back_whole_on_the_same_system(home, tmp_path):
    path = write(home, RULES, rules(SLIGHT, RGB, OWN_RULE))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    path.write_text(rules(VBGR))
    restore(backup)
    assert path.read_text() == rules(SLIGHT, RGB, OWN_RULE)


def test_another_screen_keeps_its_pixels(home, tmp_path, monkeypatch):
    path = write(home, RULES, rules(SLIGHT, RGB, OWN_RULE))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    path.write_text(rules(VBGR))
    restore(backup)
    assert path.read_text() == rules(SLIGHT, OWN_RULE, VBGR)
    restore(backup, "--system-specific")
    assert path.read_text() == rules(SLIGHT, RGB, OWN_RULE)
    path.unlink()
    restore(backup)
    assert path.read_text() == rules(SLIGHT, OWN_RULE)


def test_a_part_that_is_left_out_is_named(home, tmp_path, monkeypatch, capsys):
    path = write(home, RULES, rules(SLIGHT, RGB))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    path.unlink()
    with archive.Archive(backup) as opened:
        plan, here_ = operations.compute_plan(opened)
        view = views.plan_view(operations.plan_report(plan, opened, here_), plan, backup, None)
    (data,) = view["data"]
    assert (data["new"], data["system_specific"]) == (1, 1)
    assert view["by_category"]["appearance"]["system_specific"] == 1
    for _ in range(2):  # also if nothing else is left to restore
        capsys.readouterr()
        restore(backup)
        assert "--system-specific" in capsys.readouterr().out
        assert path.read_text() == rules(SLIGHT)
    restore(backup, "--system-specific")
    assert path.read_text() == rules(SLIGHT, RGB)


def test_a_new_folder_is_not_counted_as_a_file(home, tmp_path, capsys):
    """Neither in the plan, nor in what a restore says."""
    path = write(home, RULES, rules(SLIGHT))
    write(home, ".config/fontconfig/conf.d/10-mine.conf", rules(SLIGHT))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    shutil.rmtree(path.parent)
    with archive.Archive(backup) as opened:
        plan, here_ = operations.compute_plan(opened)
        (data,) = operations.plan_report(plan, opened, here_)["data"]
        assert (data["new"], data["changed"], data["unchanged"]) == (2, 0, 0)
        result = apply.execute(plan, opened, tmp_path / "state", reload=False)
        assert (result.data_files, result.planned_data_files) == (2, 2)
        plan, here_ = operations.compute_plan(opened)
        (data,) = operations.plan_report(plan, opened, here_)["data"]
        assert (data["new"], data["changed"], data["unchanged"]) == (0, 0, 2)


def test_the_same_pixels_are_no_change(home, tmp_path, monkeypatch, capsys):
    """Also if they are not at the end of the file, where those that are kept go."""
    path = write(home, RULES, rules(RGB, SLIGHT))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    capsys.readouterr()
    restore(backup)
    assert "already matches" in capsys.readouterr().out
    assert path.read_text() == rules(RGB, SLIGHT)


def test_a_linked_folder_is_not_named_as_skipped(home, tmp_path, capsys):
    path = write(home, RULES, rules(SLIGHT))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    path.unlink()
    path.parent.rmdir()
    (home / "dotfiles").mkdir()
    path.parent.symlink_to(home / "dotfiles")
    capsys.readouterr()
    restore(backup)
    assert "kipped" not in capsys.readouterr().out
    assert (home / "dotfiles/fonts.conf").read_text() == rules(SLIGHT)
    path.parent.unlink()
    path.parent.symlink_to(home / "nowhere")
    restore(backup)
    assert "kipped" in capsys.readouterr().out


def test_the_switch_works_both_ways(home, tmp_path, monkeypatch):
    path = write(home, RULES, rules(RGB))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    monkeypatch.setattr(host, "identity", lambda: "another-system")
    path.unlink()
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
        (data,) = plan.data
        assert not data.writes and not plan.is_empty()  # there is something to choose
        for take, count in ((True, 1), (True, 1), (False, 0), (False, 0)):
            plan.take_system_specific(take, "appearance")
            assert len(data.writes) == count
    path.write_text(rules(SLIGHT))
    with archive.Archive(backup) as opened:
        plan, _ = operations.compute_plan(opened)
        assert [w.content for w in plan.data[0].writes] == [rules().encode()]


def test_the_home_folder_in_the_rules(tmp_path, activate):
    old = activate(tmp_path / "old")
    write(old, RULES, rules(f" <dir>{old}/mine</dir>\n"))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    restore(backup)
    assert (new / RULES).read_text() == rules(f" <dir>{new}/mine</dir>\n")


def test_a_linked_file_stays(home, tmp_path):
    path = write(home, RULES, rules(SLIGHT))
    backup = save(tmp_path / "one.keepsake.tar.gz")
    kept = write(home, "dotfiles/fonts.conf", rules(VBGR))
    path.unlink()
    path.symlink_to(kept)
    restore(backup)
    assert path.is_symlink() and kept.read_text() == rules(VBGR)


# -- GTK ------------------------------------------------------------------------------------


def test_the_gtk_theme_alone(tmp_path, activate):
    old = activate(tmp_path / "old")
    write(old, GTK, "[Settings]\ngtk-font-name=A,  10\ngtk-theme-name=Mine\n")
    write(old, ".themes/Mine/gtk-3.0/gtk.css", "a")
    backup = save(tmp_path / "one.keepsake.tar.gz")
    new = activate(tmp_path / "new")
    write(new, GTK, "[Settings]\ngtk-font-name=B,  12\ngtk-theme-name=Breeze\n")
    restore(backup)
    now = KConfigFile.read(new / GTK)
    assert now.get(("Settings",), "gtk-theme-name") == "Mine"
    assert now.get(("Settings",), "gtk-font-name") == "B,  12"
    assert (new / ".themes/Mine/gtk-3.0/gtk.css").exists()


def test_a_missing_gtk_theme_leaves_the_one_here(tmp_path, activate, capsys):
    old = activate(tmp_path / "old")
    write(old, GTK, "[Settings]\ngtk-theme-name=Mine\n")
    write(old, ".config/klaunchrc", "[BusyCursorSettings]\nTimeout=9\n")
    write(old, "system/themes/Mine/gtk-3.0/gtk.css", "a")
    backup = save(tmp_path / "one.keepsake.tar.gz")
    assert "GTK theme “Mine”" in capsys.readouterr().out
    new = activate(tmp_path / "new")
    write(new, GTK, "[Settings]\ngtk-theme-name=Breeze\n")
    restore(backup)
    said = capsys.readouterr().out
    assert "GTK theme “Mine”" in said and "The current one stays" in said
    assert "Breeze" in (new / GTK).read_text()


def test_a_theme_from_the_store_is_only_a_reference(home):
    item = store.StoreItem("gtk_themes.knsrc", "x", "1", "A", installed=(".themes/A",))
    assert store.data_paths([item], home / ".local/share", home) == {"~/.themes/A"}


def test_plasma_sets_the_theme(home, tmp_path, monkeypatch):
    path = write(home, GTK, "[Settings]\ngtk-theme-name=Adwaita\n")
    backup = save(tmp_path / "one.keepsake.tar.gz")
    write(home, GTK, "[Settings]\n")
    assert session._gtk_theme()[-1] == "Breeze"
    told = []

    def reread(files):
        if session.GTK in files:
            told.append(session._gtk_theme()[-3:])

    monkeypatch.setattr(session, "reread", reread)
    path.write_text("[Settings]\ngtk-theme-name=Mine\n")
    restore(backup)
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert told == [("setGtkTheme", "s", "Adwaita"), ("setGtkTheme", "s", "Mine")]
