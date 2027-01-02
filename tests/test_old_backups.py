"""Backups of released versions, made with their code (tools/make_test_backup.py), are restored
in full by this one, whatever has become of the categories since."""

import runpy
from pathlib import Path

import pytest

from keepsake import archive, cli, grouping
from keepsake.kconfig import KConfigFile
from keepsake.manifest import ConfigEntry, load_builtin

FOLDER = Path(__file__).parent / "backups"
RELEASES = sorted(FOLDER.glob("*.keepsake.tar.gz"))
MADE = runpy.run_path(str(Path(__file__).parent.parent / "tools/make_test_backup.py"))
AFTER_B2 = (
    "baloofilerc",
    "KDE/Sonnet.conf",
    "kcmcddbrc",
    "gtk-3.0/settings.ini",
    "solid/actions/mine.desktop",
    "fonts/mine.ttf",
    "bin/device.sh",
    "mimeapps.list",
    "autostart/mine.desktop",
    "bin/start.sh",
    "mime/packages/application-x-mine.xml",
    "plasma-localerc",
    "user-dirs.dirs",
    "kwalletrc",
    "kioslaverc",
    "kded_device_automounterrc",
    "kactivitymanagerdrc",
    "ktrashrc",
    "freespacenotifierrc",
    "plasmakeyboardrc",
    "krdpserverrc",
    "fcitx5/profile",
    "kdeconnect/mine_id/kdeconnect_share/config",
    "menus/applications-kmenuedit.menu",
    "flatpak/overrides/org.mine.App",
    "desktop-directories/mine.directory",
    "applications/run.sh.desktop",
    "bin/run.sh",
)
AFTER_B3 = (
    "auroraerc",
    "kservicemenurc",
    "kiorc",
    "baloofileinformationrc",
    "systemmonitorrc",
    "user-places.xbel",
    "dolphin/view_properties/global/.directory",
    "kfile/bookmarks.xml",
    "plasma_icons/mine.desktop",
    "kwin/tabbox/mine/metadata.json",
    "org.kde.syntax-highlighting/themes/mine.theme",
    "plasma-systemmonitor/mine.page",
    "kio/servicemenus/mine.desktop",
    "bin/menu.sh",
)
AFTER_B4 = (
    "oxygenrc",
    "klanguageoverridesrc",
    "systemsettingsrc",
    "ffmpegthumbsrc",
    "jpegcreatorrc",
    "fileviewsvnpluginrc",
    "katemoderc",
    "kate/externaltools/mine.ini",
    "kate/lspclient/settings.json",
    "okular-generator-popplerrc",
    "okular-generator-ghostscriptrc",
    "gwenview_importerrc",
    "yakuakerc",
    "kcalcrc",
    "elisarc",
    "filelightrc",
    "krusaderrc",
    "krusader/useractions.xml",
    "kate/sessions/mine.katesession",
    "kate/fsbookmarks.xml",
    "kate/keyboardmacros.json",
    "ktexteditor_snippets/data/mine.xml",
    "remoteview/mine.desktop",
    "yakuake/skins/mine/title.skin",
)
NOT_YET = {
    "1.0.0b1": (
        "krunnerplugins/minerc",
        "kuriikwsfilterrc",
        "kf6/searchproviders/mine.desktop",
        *AFTER_B2,
        *AFTER_B3,
        *AFTER_B4,
    ),
    "1.0.0b2": (*AFTER_B2, *AFTER_B3, *AFTER_B4),
    "1.0.0b3": (*AFTER_B3, *AFTER_B4),
    "1.0.0b4": AFTER_B4,
}
"""What a release did not save."""


@pytest.fixture
def home(tmp_path, activate) -> Path:
    return activate(tmp_path / "home")


def restore(backup: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(backup)]) == cli.EXIT_OK


def values(text: str) -> dict:
    document = KConfigFile.parse(text.encode())
    return {(g, k): e.value for g in document.groups() for k, e in document.entries(g).items()}


def test_there_is_one_of_each_release_that_changed_something():
    assert [path.name.removesuffix(archive.SUFFIX) for path in RELEASES] == [
        "1.0.0b1",
        "1.0.0b2",
        "1.0.0b3",
        "1.0.0b4",
    ]


@pytest.mark.parametrize("backup", RELEASES, ids=lambda path: path.name)
def test_all_of_it_comes_back(home, backup, capsys):
    options = ("--system-specific", "--create-folders", "--no-added")
    restore(backup, *options)
    left_out = NOT_YET.get(backup.name.removesuffix(archive.SUFFIX), ())
    for folder, files in ((".config", MADE["CONFIG"]), (".local/share", MADE["DATA"])):
        for name, text in files.items():
            if name in left_out:
                assert not (home / folder / name).exists(), name
                continue
            now = values((home / folder / name).read_text())
            assert now.items() >= values(text.replace("{home}", str(home))).items(), name
    for name in set(MADE["SCRIPTS"]) - set(left_out):
        assert (home / name).stat().st_mode & 0o100, name
    capsys.readouterr()
    restore(backup, *options)
    said = capsys.readouterr().out  # the second, if something the user had added is left out
    assert "already matches" in said or "Nothing else to restore" in said


def test_what_the_user_had_added_comes_back(home):
    """Saved since 1.0.0b4."""
    added = [o for name in MADE["ON_THE_LIST"] for o in ("--added", str(home / name))]
    restore(FOLDER / "1.0.0b4.keepsake.tar.gz", *added)
    for name, text in MADE["ADDED"].items():
        assert (home / name).read_text() == text


@pytest.mark.parametrize("backup", RELEASES, ids=lambda path: path.name)
def test_every_category_is_one_of_today(backup):
    with archive.Archive(backup) as opened:
        manifest = load_builtin(6)
        ids = [c.id for c in manifest.categories]
        members = [*opened.config, *opened.data, *opened.files]
        assert {m.category for m in members} <= set(ids)
        # All were looked at, as the backup was made without a choice; some are newer.
        newer = {"kid3", "konqueror", "krusader", "tellico", "other-applications"}
        if backup.name.startswith(("1.0.0b1", "1.0.0b2")):
            newer.add("region")
        if backup.name.startswith(("1.0.0b1", "1.0.0b2", "1.0.0b3")):
            newer.add("system-monitor")
        looked_at = [c.id for c in manifest.categories if c.config and c.id not in newer]
        assert opened.looked_at == looked_at
        assert opened.ignored == []


@pytest.mark.parametrize("backup", RELEASES, ids=lambda path: path.name)
def test_what_was_at_its_default_goes_back_to_it(home, backup):
    (home / ".config/klipperrc").write_text(
        "[General]\nMaxClipItems=5\nKeepClipboardContents=false\n"
    )
    (home / ".config/kwinrc").write_text("[Windows]\nBorderlessMaximizedWindows=true\n")
    restore(backup)
    assert values((home / ".config/klipperrc").read_text()) == {
        (("General",), ("MaxClipItems", None)): "50"
    }
    assert "Borderless" not in (home / ".config/kwinrc").read_text()


def test_the_former_search_session_and_sound_can_be_restored_in_parts(home):
    beta = FOLDER / "1.0.0b1.keepsake.tar.gz"
    restore(beta, "-c", "search")
    assert [p.name for p in (home / ".config").iterdir()] == ["krunnerrc"]
    restore(beta, "-c", "other")
    assert (home / "bin/clip.sh").is_file() and not (home / "bin/idle.sh").exists()
    assert not (home / ".config/ksmserverrc").exists()
    restore(beta, "-c", "power")
    assert (home / ".config/ksmserverrc").exists() and (home / "bin/idle.sh").is_file()


def test_a_shared_file_is_put_together_and_divided_anew():
    manifest = load_builtin(6)
    text = "[Mouse]\ncursorTheme=Mine\nXLbInptPointerAcceleration=1\n"
    parts = [
        archive.ConfigMember("gone", "kcminputrc", KConfigFile.parse(text.encode())),
        archive.ConfigMember(
            "old", "kcminputrc", KConfigFile.parse(b"[Keyboard]\nRepeatDelay=2\n")
        ),
        archive.ConfigMember("old", "unknownrc", KConfigFile.parse(b"[A]\nb=c\n")),
    ]
    found = {(m.category, m.file): m.document for m in grouping.config(parts, manifest)}
    assert list(found) == [
        ("appearance", "kcminputrc"),
        ("input", "kcminputrc"),
        ("old", "unknownrc"),
    ]
    theme = found["appearance", "kcminputrc"]
    assert theme.groups() == [("Mouse",)] and theme.get(("Mouse",), "cursorTheme") == "Mine"
    assert theme.get(("Mouse",), "XLbInptPointerAcceleration") is None
    mine = found["input", "kcminputrc"]
    assert mine.get(("Keyboard",), "RepeatDelay") == "2"
    assert mine.get(("Mouse",), "XLbInptPointerAcceleration") == "1"
    assert mine.get(("Mouse",), "cursorTheme") is None


def test_only_categories_with_something_in_common_were_looked_at():
    manifest = load_builtin(6)

    def found(*entries: ConfigEntry) -> list[str]:
        return grouping.looked_at(entries, manifest)

    assert found(ConfigEntry("kdeglobals", groups=("Shortcuts",))) == ["shortcuts"]
    assert found(ConfigEntry("kwinrc", exclude_groups=("org.kde.kdecoration2",))) == [
        "window-management"
    ]
    assert found(ConfigEntry("kcminputrc", keys=("cursorTheme",))) == ["appearance"]
    assert found(ConfigEntry("one.notifyrc")) == ["notifications"]
    assert found(ConfigEntry("unknownrc")) == []


def test_both_versions_of_plasma_group_alike():
    """A backup is grouped by the manifest of its Plasma, and may be restored on the other."""
    old, new = (
        {(e.file, e.groups, e.keys): c.id for c in load_builtin(v).categories for e in c.config}
        for v in (5, 6)
    )
    shared = old.keys() & new.keys()
    assert shared and {k: old[k] for k in shared} == {k: new[k] for k in shared}
    assert [c.id for c in load_builtin(5).categories] == [c.id for c in load_builtin(6).categories]
