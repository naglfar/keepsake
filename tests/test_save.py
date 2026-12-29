import json
import os
import signal
import tarfile
from pathlib import Path

import pytest

from keepsake import archive, cli, defaults, operations, plasma, views
from keepsake.kconfig import KConfigFile
from keepsake.manifest import ConfigEntry
from keepsake.selection import filter_document

KCFG = """\
<?xml version="1.0" encoding="UTF-8"?>
<kcfg xmlns="http://www.kde.org/standards/kcfg/1.0">
  <kcfgfile name="kdeglobals"/>
  <group name="General">
    <entry name="ColorScheme" type="String"><default>BreezeLight</default></entry>
    <entry name="Computed" type="Int"><default code="true">compute()</default></entry>
    <entry name="AsInKWin" type="Int"><default type="code">[] { return 1; }()</default></entry>
  </group>
  <group name="KDE">
    <entry name="SingleClick" type="Bool"><default>false</default></entry>
  </group>
</kcfg>
"""

KDEGLOBALS = b"""\
[$Version]
update_info=filepicker.upd:filepicker-remove-old-previews-entry

[General]
ColorScheme=BreezeDark

[Colors:View]
BackgroundNormal=35,38,41

[KFileDialog Settings]
Show hidden files=true

[Shortcuts]
Copy=Ctrl+C
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    config = tmp_path / "config"
    data = tmp_path / "data"
    config.mkdir()
    data.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    system = tmp_path / "system"
    (system / "config.kcfg").mkdir(parents=True)
    (system / "config.kcfg" / "test.kcfg").write_text(KCFG)
    monkeypatch.setenv("XDG_DATA_DIRS", str(system))
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")

    (config / "kdeglobals").write_bytes(KDEGLOBALS)
    (config / "kwinrc").write_bytes(b"[Tiling][abc]\npadding=4\n[Windows]\nFocusPolicy=x\n")
    (config / "kconf_updaterc").write_bytes(b"[x.upd]\ndone=1\n")
    schemes = data / "color-schemes"
    schemes.mkdir()
    (schemes / "Mine.colors").write_text("[General]\nName=Mine\n")
    icons = data / "icons" / "Theme"
    icons.mkdir(parents=True)
    (icons / "index.theme").write_text("[Icon Theme]\n")
    (icons / "alias.svg").symlink_to("index.theme")
    return tmp_path


def save_json(capsys, *args: str) -> dict:
    assert cli.main(["save", *args, "--json"]) == cli.EXIT_OK
    return json.loads(capsys.readouterr().out)


def test_filter_uses_globs_and_never_groups():
    document = KConfigFile.parse(KDEGLOBALS)
    entry = ConfigEntry("kdeglobals", groups=("General", "Colors:*", "$Version"))
    filtered = filter_document(document, entry, never=("$Version",))
    assert filtered.groups() == [("General",), ("Colors:View",)]
    # The selected lines are kept byte for byte.
    assert b"[Colors:View]\nBackgroundNormal=35,38,41\n" in filtered.dump()


def test_filter_keys():
    document = KConfigFile.parse(b"[Mouse]\ncursorTheme=x\nX11Accel=1\n[Other]\nk=v\n")
    only = ConfigEntry("kcminputrc", groups=("Mouse",), keys=("cursor*",))
    assert filter_document(document, only, never=()).dump() == b"[Mouse]\ncursorTheme=x\n"
    without = ConfigEntry("kcminputrc", exclude_keys=("cursor*", "k"))
    assert filter_document(document, without, never=()).dump() == b"[Mouse]\nX11Accel=1\n"


def test_filter_drops_groups_left_empty():
    document = KConfigFile.parse(b"[A]\nsize=1\n\n[A][B]\nsize=2\nname=x\n")
    entry = ConfigEntry("f", exclude_keys=("size",))
    assert filter_document(document, entry, never=()).dump() == b"[A][B]\nname=x\n"


def test_defaults_are_recorded(home, capsys):
    result = save_json(capsys, str(home / "backup"))
    built_in = len(defaults.SPELL_CHECKING) + len(defaults.FILE_DIALOG) + 1  # file sizes
    assert result["defaults"] == 3 + built_in
    with tarfile.open(result["archive"]) as tar:
        recorded = json.load(tar.extractfile("defaults.json"))
    assert recorded.pop(defaults.SPELLING)["General"].keys() == defaults.SPELL_CHECKING.keys()
    assert recorded.pop("gtk-3.0/settings.ini")["Settings"].keys() == {"gtk-theme-name"}
    dialog = recorded["kdeglobals"].pop("KFileDialog Settings")
    assert dialog.keys() == defaults.FILE_DIALOG.keys()
    assert recorded["kdeglobals"].pop("Locale").keys() == {"BinaryUnitDialect"}
    # Keys in scope with a static default, set or not; computed defaults are skipped.
    # [KDE] is in the appearance scope although kdeglobals has no such group.
    assert recorded == {
        "kdeglobals": {
            "General": {"ColorScheme": {"value": "BreezeLight", "type": "String"}},
            "KDE": {"SingleClick": {"value": "false", "type": "Bool"}},
        }
    }


@pytest.mark.parametrize(
    ("given", "written"),
    [
        ("backup", "backup.keepsake.tar.gz"),
        ("backup.v2", "backup.v2.keepsake.tar.gz"),
        ("backup.tar.gz", "backup.tar.gz"),
        ("backup.keepsake.tar.gz", "backup.keepsake.tar.gz"),
    ],
)
def test_archive_name(home, capsys, given, written):
    result = save_json(capsys, str(home / given))
    assert Path(result["archive"]).name == written


def test_dry_run_writes_nothing(home, capsys):
    result = save_json(capsys, str(home / "backup"), "--dry-run")
    assert result["archive"] is None
    assert not (home / "backup.keepsake.tar.gz").exists()
    appearance = result["categories"]["appearance"]
    assert appearance["config"]["kdeglobals"] == ["General", "Colors:View"]
    assert appearance["skipped"]["plasmarc"].startswith("not present")


def test_save_writes_archive(home, capsys):
    result = save_json(capsys, str(home / "backup"))
    path = Path(result["archive"])
    assert path == home / "backup.keepsake.tar.gz"
    assert path.stat().st_mode & 0o777 == 0o600

    with tarfile.open(path) as tar:
        names = tar.getnames()
        meta = json.load(tar.extractfile("keepsake.json"))
        kdeglobals = tar.extractfile("categories/appearance/config/kdeglobals").read()
        shortcuts = tar.extractfile("categories/shortcuts/config/kdeglobals").read()
        kwinrc = tar.extractfile("categories/window-management/config/kwinrc").read()
        link = tar.getmember("categories/appearance/data/icons/Theme/alias.svg")

    assert meta["plasma"] == "6.8.4"
    assert meta["manifest"] == 6
    assert meta["categories"]["appearance"]["config"]["kdeglobals"] == [
        ["General"],
        ["Colors:View"],
    ]
    assert b"$Version" not in kdeglobals
    assert b"KFileDialog" not in kdeglobals
    assert shortcuts == b"[Shortcuts]\nCopy=Ctrl+C\n"
    assert b"Tiling" in kwinrc
    assert b"FocusPolicy=x" in kwinrc
    assert not any("kconf_updaterc" in name for name in names)
    assert "categories/appearance/data/color-schemes/Mine.colors" in names
    assert link.issym() and link.linkname == "index.theme"
    assert link.uname == "" and link.uid == 0


def test_save_single_category(home, capsys):
    result = save_json(capsys, str(home / "backup"), "-c", "shortcuts")
    assert list(result["categories"]) == ["shortcuts"]


def test_unknown_category(home, capsys):
    assert cli.main(["save", str(home / "backup"), "-c", "nope"]) == cli.EXIT_ERROR
    assert "unknown categories: nope" in capsys.readouterr().err


def test_refuses_to_overwrite(home, capsys):
    target = home / "backup.keepsake.tar.gz"
    target.write_bytes(b"precious")
    assert cli.main(["save", str(target)]) == cli.EXIT_ERROR
    assert "already exists" in capsys.readouterr().err
    assert target.read_bytes() == b"precious"
    assert cli.main(["save", str(target), "--force"]) == cli.EXIT_OK
    assert tarfile.is_tarfile(target)


def test_nothing_to_save(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(plasma, "version", lambda: None)
    assert cli.main(["save", str(tmp_path / "backup")]) == cli.EXIT_ERROR
    assert "nothing to save" in capsys.readouterr().err
    assert not (tmp_path / "backup.keepsake.tar.gz").exists()


def test_text_report(home, capsys):
    assert cli.main(["save", str(home / "backup"), "-c", "appearance"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "config  kdeglobals" in out
    assert "Saved to" in out


@pytest.mark.parametrize(("text", "major"), [("6.8.4", 6), ("5.27", 5), (None, None), ("x", None)])
def test_plasma_major(text, major):
    assert plasma.major(text) == major


def test_last_save_is_remembered(tmp_path, monkeypatch):
    from keepsake import operations

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert operations.last_save() is None
    target = tmp_path / "remembered.keepsake.tar.gz"
    target.write_bytes(b"x" * 10)
    job = operations.SaveJob(None, 6, operations.Selection(), [], False)
    operations._remember(target, job)
    assert operations.last_save()["size"] == 10
    target.unlink()
    assert operations.last_save() is None


def test_a_backup_counts_although_it_cannot_be_remembered(tmp_path, activate, monkeypatch):
    home = activate(tmp_path / "home")
    (home / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    (home / ".local/state/keepsake").write_text("a file where the folder should be")
    path = tmp_path / "b.keepsake.tar.gz"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    assert path.is_file()


def test_a_save_that_is_asked_to_quit_leaves_nothing_behind(tmp_path, activate, monkeypatch):
    home = activate(tmp_path / "home")
    (home / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    folder = tmp_path / "backups"
    folder.mkdir()
    monkeypatch.setattr(archive, "to_disk", lambda _path: signal.raise_signal(signal.SIGTERM))
    assert cli.main(["save", str(folder / "b")]) == cli.EXIT_INTERRUPTED
    assert not list(folder.iterdir())


def test_members_have_whole_second_times_and_no_extra_headers(tmp_path, activate):
    """A fractional time takes a pax header per member: three blocks instead of one, and
    an archive that opens twice as slowly."""
    home = activate(tmp_path / "home")
    schemes = home / ".local/share/color-schemes"
    schemes.mkdir()
    (schemes / "A.colors").write_text("[General]\nName=A\n")
    os.utime(schemes / "A.colors", (1_000_000.75, 1_000_000.75))
    assert cli.main(["save", "-c", "appearance", str(tmp_path / "b")]) == cli.EXIT_OK
    with tarfile.open(tmp_path / "b.keepsake.tar.gz") as tar:
        members = tar.getmembers()
    assert all(not m.pax_headers for m in members)
    (scheme,) = [m for m in members if m.name.endswith("A.colors")]
    assert scheme.mtime == 1_000_000


def test_folder_counts_skip_links_to_folders_and_unreadable_folders(tmp_path, activate, capsys):
    home = activate(tmp_path / "home")
    theme = home / ".local/share/icons/T"
    (theme / "apps").mkdir(parents=True)
    (theme / "apps/a.svg").write_text("<svg/>")  # 6 bytes
    (theme / "alias.svg").symlink_to("apps/a.svg")  # a file, 0 bytes
    (theme / "elsewhere").symlink_to(tmp_path)  # a link to a folder: counted, not followed
    closed = theme / "closed"
    closed.mkdir()
    (closed / "hidden.svg").write_text("x")
    closed.chmod(0)
    try:
        if os.access(closed, os.R_OK):
            pytest.skip("running as root: every folder is readable")
        args = ["save", "-c", "appearance", "--dry-run", str(tmp_path / "b")]
        assert cli.main(args) == cli.EXIT_OK
    finally:
        closed.chmod(0o755)
    assert "icons                 3 files, 6 B" in capsys.readouterr().out


def test_a_linked_data_folder_is_saved_with_its_content(tmp_path, activate, capsys):
    home = activate(tmp_path / "home")
    kept = tmp_path / "dotfiles/icons"
    (kept / "T").mkdir(parents=True)
    (kept / "T/index.theme").write_text("[Icon Theme]\n")
    data = home / ".local/share"
    data.mkdir(parents=True, exist_ok=True)
    (data / "icons").symlink_to(kept)
    (data / "wallpapers").symlink_to(tmp_path / "gone")
    assert cli.main(["save", "-c", "appearance", str(tmp_path / "b")]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "wallpapers" in out and "a link to something missing" in out
    with tarfile.open(tmp_path / "b.keepsake.tar.gz") as tar:
        theme = tar.getmember("categories/appearance/data/icons/T/index.theme")
        folder = tar.getmember("categories/appearance/data/icons")
    assert theme.isfile() and folder.isdir()


def test_further_hard_links_to_a_file_are_saved_with_their_content(home, tmp_path):
    icons = tmp_path / "data/icons/Mine"
    icons.mkdir(parents=True, exist_ok=True)
    (icons / "a.svg").write_text("drawing")
    (icons / "b.svg").hardlink_to(icons / "a.svg")
    target = tmp_path / "links.tar.gz"
    assert cli.main(["save", str(target)]) == 0
    with tarfile.open(target) as saved:
        for name in ("a.svg", "b.svg"):
            content = saved.extractfile(f"categories/appearance/data/icons/Mine/{name}")
            assert content is not None and content.read() == b"drawing"
            assert saved.getmember(f"categories/appearance/data/icons/Mine/{name}").isfile()


def test_a_backup_the_file_dialog_has_not_asked_about(tmp_path):
    """Typed "mine" while mine.keepsake.tar.gz exists: the dialog looks for "mine" only."""
    existing = tmp_path / "mine.keepsake.tar.gz"
    existing.write_bytes(b"")
    assert operations.unasked_target(tmp_path / "mine") == existing
    assert operations.unasked_target(existing) is None  # the dialog has asked
    assert operations.unasked_target(tmp_path / "other") is None


@pytest.fixture
def locked():
    """Take the right to read something away, and give it back for the clean-up."""
    if os.geteuid() == 0:
        pytest.skip("root may read everything")
    changed = []

    def lock(path):
        changed.append((path, path.stat().st_mode))
        path.chmod(0)
        return path

    yield lock
    for path, mode in changed:
        path.chmod(mode)


FILES = {
    "kwinrc": "[Desktops]\nNumber=2\n",
    "kdeglobals": "[General]\nColorScheme=Mine\n",
    "katerc": "[General]\nShow Tabs=false\n",
    "kactivitymanagerdrc": "[activities]\na=Mine\n",
    "kconf_updaterc": "[kwin.upd]\ndone=a\n",
    "plasmashellrc": "[PlasmaViews][Panel 1]\nfloating=1\n",
    "kglobalshortcutsrc": "[kwin]\nExpose=Meta+X,Ctrl+F9,Expose\n",
}
SAVED = [name for name in FILES if name != "kconf_updaterc"]


@pytest.mark.parametrize("name", FILES)
def test_one_unreadable_file_does_not_stop_the_rest(tmp_path, activate, capsys, locked, name):
    home = activate(tmp_path / "home")
    for file, text in FILES.items():
        (home / ".config" / file).write_text(text)
    assert cli.main(["save", str(tmp_path / "whole")]) == cli.EXIT_OK
    path = locked(home / ".config" / name)
    capsys.readouterr()
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert (f"~/.config/{name}" in out and "cannot be read" in out) is (name in SAVED)
    with archive.Archive(tmp_path / "b.keepsake.tar.gz") as opened:
        assert {m.file for m in opened.config} == set(SAVED) - {name}
        assert all(name not in files for files in opened.meta["scope"].values())
    job = operations.prepare_save(None)
    view = views.system_view(job, views.classifier())  # what the window starts with
    assert view["unreadable"] == ([f"~/.config/{name}"] if name in SAVED else [])

    # A restore does the rest as well, and says which file it leaves alone.
    for file in FILES:
        if file != name:
            (home / ".config" / file).unlink()
    whole = str(tmp_path / "whole.keepsake.tar.gz")
    capsys.readouterr()
    assert cli.main(["restore", whole, "--yes", "--no-reload"]) == cli.EXIT_OK
    assert ("so its settings are not restored" in capsys.readouterr().out) is (name in SAVED)
    path.chmod(0o600)
    assert all((home / ".config" / file).read_text() for file in SAVED)


def test_unreadable_files_among_others(tmp_path, activate, capsys, locked):
    home = activate(tmp_path / "home")
    theme = home / ".local/share/icons/T"
    (theme / "closed").mkdir(parents=True)
    (theme / "index.theme").write_text("[Icon Theme]\n")
    (theme / "secret.svg").write_text("x")
    (theme / "closed/inside.svg").write_text("x")
    locked(theme / "secret.svg")
    locked(theme / "closed")
    capsys.readouterr()
    assert cli.main(["save", str(tmp_path / "b"), "--json"]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert sorted(report["unreadable"]) == [str(theme / "closed"), str(theme / "secret.svg")]
    with tarfile.open(tmp_path / "b.keepsake.tar.gz") as tar:
        names = [n for n in tar.getnames() if "/icons/T/" in n]
    assert names == ["categories/appearance/data/icons/T/index.theme"]


def test_a_system_with_an_unreadable_file_does_not_simply_match(tmp_path, activate, capsys, locked):
    home = activate(tmp_path / "home")
    (home / ".config/kwinrc").write_text(FILES["kwinrc"])
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    locked(home / ".config/kwinrc")
    capsys.readouterr()
    assert cli.main(["restore", str(tmp_path / "b.keepsake.tar.gz"), "--yes"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "~/.config/kwinrc cannot be read" in out and "already matches" not in out
