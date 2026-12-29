"""Language and formats, folders, KWallet, the proxy, automatic mounting, activities and tiles."""

import json
from pathlib import Path

import pytest

from keepsake import (
    archive,
    cli,
    host,
    labels,
    layout,
    operations,
    plasma,
    session,
    small_names,
    views,
)
from keepsake import this_system as here
from keepsake.kconfig import KConfigFile
from keepsake.manifest import load_builtin

REAL_LOCALES, REAL_RESTART = here.has_locale, session.restart_activities
UDI = "/org/freedesktop/UDisks2/block_devices/sdb1"
HERE = {
    "user-dirs.dirs": '# made by xdg-user-dirs-update\nXDG_MUSIC_DIR="$HOME/Songs"\n',
    "kwalletrc": "[Wallet]\nIdle Timeout=5\n",
    "kioslaverc": "[Proxy Settings]\nhttpProxy=http://proxy.example 8080\nProxyType=1\n",
    "kded_device_automounterrc": f"[Devices][{UDI}]\nForceLoginAutomount=true\n\n"
    "[General]\nAutomountOnLogin=true\n",
    "kwinrc": '[Tiling][desk][screen]\npadding=8\ntiles={"tiles":[{"width":0.3},{"width":0.7}]}\n',
}
PASSWORD = "[Proxy Settings]\nhttpProxy=http://me:secret@proxy.example 8080\n"


@pytest.fixture
def home(tmp_path, activate) -> Path:
    home = activate(tmp_path / "home")
    (home / "Songs").mkdir(parents=True)
    return home


@pytest.fixture
def elsewhere(monkeypatch):
    return lambda: monkeypatch.setattr(host, "identity", lambda: "another-system")


def write(home: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = home / ".config" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def read(home: Path, name: str) -> KConfigFile:
    return KConfigFile.read(home / ".config" / name)


def save(tmp_path: Path) -> Path:
    path = tmp_path / "one.keepsake.tar.gz"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    return path


def restore(path: Path, *options: str) -> None:
    assert cli.main(["restore", "--yes", *options, str(path)]) == cli.EXIT_OK


def remove(home: Path, files) -> None:
    for name in files:
        (home / ".config" / name).unlink()


# -- for one system only ------------------------------------------------------------------


def test_all_of_it_comes_back_on_the_same_system(home, tmp_path):
    write(home, HERE)
    backup = save(tmp_path)
    remove(home, HERE)
    restore(backup)
    for name, text in HERE.items():
        now, then = read(home, name), KConfigFile.parse(text.encode())
        assert {g: now.entries(g) for g in then.groups()} == {
            g: then.entries(g) for g in then.groups()
        }, name


def test_another_system_only_gets_it_if_wanted(home, tmp_path, elsewhere):
    write(home, HERE)
    backup = save(tmp_path)
    remove(home, HERE)
    elsewhere()
    restore(backup)
    assert [n for n in HERE if (home / ".config" / n).exists()] == ["user-dirs.dirs"]
    restore(backup, "--system-specific")
    assert all((home / ".config" / name).exists() for name in HERE)


def test_state_and_permissions_are_not_saved(home, tmp_path):
    write(
        home,
        {
            "kwalletrc": "[Auto Allow]\nkdewallet=Mine\n\n[Wallet]\nFirst Use=false\n",
            "kioslaverc": "[Browser Settings/SMBro]\nPassword=secret\n",
            "kded_device_automounterrc": f"[Devices][{UDI}]\nEverMounted=true\nLastNameSeen=X\n",
            "klipperrc": "[General]\nMaxClipItems=5\n",
        },
    )
    held = {m.file for m in archive.Archive(save(tmp_path)).config}
    assert not held & {"kwalletrc", "kioslaverc", "kded_device_automounterrc"}


def test_tiles_made_since_stay(home, tmp_path):
    write(home, {"kwinrc": HERE["kwinrc"]})
    backup = save(tmp_path)
    write(home, {"kwinrc": "[Tiling][new][screen]\npadding=2\n"})
    restore(backup)
    now = read(home, "kwinrc")
    assert now.get(("Tiling", "new", "screen"), "padding") == "2"
    assert now.get(("Tiling", "desk", "screen"), "padding") == "8"


# -- the proxy ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "has"),
    [
        ("http://me:secret@proxy.example 8080", True),
        ("me:se@cr:et@proxy.example", True),
        ("socks://:secret@proxy.example", True),
        ("http://proxy.example:8080", False),
        ("http://me@proxy.example", False),
        ("localhost,127.0.0.1", False),
        ("", False),
        (None, False),
    ],
)
def test_what_has_a_password(value, has):
    assert here.has_password("kioslaverc", ("Proxy Settings",), value) is has
    assert not here.has_password("kwinrc", ("Proxy Settings",), value)


def test_a_password_is_saved_as_it_is_with_a_warning(home, tmp_path, capsys):
    write(home, {"kioslaverc": PASSWORD})
    backup = save(tmp_path)
    assert "contains a password for a proxy in plain text" in capsys.readouterr().out
    remove(home, ["kioslaverc"])
    restore(backup)
    assert (home / ".config/kioslaverc").read_text().strip() == PASSWORD.strip()
    job = operations.prepare_save()
    assert operations.save_summary(job)["passwords"] == [
        {"category": "other", "file": "kioslaverc"}
    ]
    assert views.system_view(job, views.classifier())["passwords"] == ["other"]
    rows = views.system_entries(job, views.classifier(), None, "other")["rows"]
    assert "password in plain text" in json.dumps(rows, default=str)


def test_no_warning_without_one(home, tmp_path, capsys):
    write(home, HERE)
    save(tmp_path)
    assert "password" not in capsys.readouterr().out
    assert operations.save_summary(operations.prepare_save())["passwords"] == []


# -- the screens --------------------------------------------------------------------------


def test_screens_are_only_shown():
    full = {"name": "DP-1", "label": "One", "width": 3840, "height": 2160, "scale": 1.5}
    full |= {"x": 0, "y": 0, "rate": 59.95, "rotation": 2, "hdr": True}
    old = {"name": "DP-2", "width": 1920, "height": 1080, "scale": 1}
    rows = views.screen_rows([full, old])
    assert rows[0] == {
        "name": "One (DP-1)",
        "about": "primary screen, 3840 × 2160, 60 Hz, scale 150 %, position 0, 0, "  # noqa: RUF001
        "rotated 90° to the left, HDR",
    }
    assert rows[1] == {"name": "DP-2", "about": "1920 × 1080, scale 100 %"}  # noqa: RUF001
    assert "position" not in views.screen_rows([full])[0]["about"]


def test_odd_screens_in_a_backup():
    odd = {"name": None, "width": "wide", "scale": float("nan"), "rotation": "x", "rate": None}
    assert views.screen_rows([odd, {}]) == [
        {"name": "", "about": "primary screen"},
        {"name": "", "about": ""},
    ]


# -- folders and languages ----------------------------------------------------------------


def test_a_folder_that_is_missing_is_not_used(home, tmp_path, capsys):
    write(home, {"user-dirs.dirs": HERE["user-dirs.dirs"]})
    backup = save(tmp_path)
    (home / "Songs").rmdir()
    now = 'XDG_MUSIC_DIR="$HOME/Music"\n'
    write(home, {"user-dirs.dirs": now})
    restore(backup)
    assert (home / ".config/user-dirs.dirs").read_text() == now
    assert "--create-folders:\n  ~/Songs" in capsys.readouterr().out


def renamed(home, tmp_path, value='"$HOME/Papers/Songs"') -> Path:
    """A backup that names a folder which is no longer there."""
    write(home, {"user-dirs.dirs": f"XDG_MUSIC_DIR={value}\n"})
    backup = save(tmp_path)
    write(home, {"user-dirs.dirs": HERE["user-dirs.dirs"]})
    return backup


def test_a_missing_folder_is_made_if_wanted_and_taken_away_again(home, tmp_path, capsys):
    backup = renamed(home, tmp_path)
    restore(backup)
    assert not (home / "Papers").exists()
    assert "--create-folders:\n  ~/Papers/Songs" in capsys.readouterr().out
    restore(backup, "--create-folders")
    assert (home / "Papers/Songs").is_dir()
    assert "Papers/Songs" in (home / ".config/user-dirs.dirs").read_text()
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not (home / "Papers").exists()
    assert (home / ".config/user-dirs.dirs").read_text() == HERE["user-dirs.dirs"]


def test_a_folder_that_has_been_used_since_stays(home, tmp_path):
    restore(renamed(home, tmp_path), "--create-folders")
    (home / "Papers/Songs/one.ogg").write_text("a song")
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (home / "Papers/Songs/one.ogg").read_text() == "a song"


def test_folders_of_another_system_need_only_one_switch(home, tmp_path, elsewhere):
    backup = renamed(home, tmp_path)
    elsewhere()
    restore(backup)
    assert not (home / "Papers").exists()
    restore(backup, "--create-folders")
    assert "Papers/Songs" in (home / ".config/user-dirs.dirs").read_text()


def test_a_folder_that_is_there_is_used_on_another_system(home, tmp_path, elsewhere):
    write(home, {"user-dirs.dirs": HERE["user-dirs.dirs"]})
    backup = save(tmp_path)
    write(home, {"user-dirs.dirs": 'XDG_MUSIC_DIR="$HOME"\nXDG_VIDEOS_DIR="$HOME/Films"\n'})
    elsewhere()
    restore(backup)
    now = read(home, "user-dirs.dirs")
    assert now.get((), "XDG_MUSIC_DIR") == '"$HOME/Songs"'
    assert now.get((), "XDG_VIDEOS_DIR") == '"$HOME/Films"'  # not in the backup


def test_a_folder_that_cannot_be_made_leaves_the_setting(home, tmp_path, monkeypatch, capsys):
    backup = renamed(home, tmp_path)
    real = Path.mkdir

    def mkdir(self, *args, **options):
        if self.name == "Songs":
            raise PermissionError(13, "Permission denied")
        real(self, *args, **options)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    restore(backup, "--create-folders")
    assert "skipped ~/Papers/Songs: Permission denied" in capsys.readouterr().out
    assert (home / ".config/user-dirs.dirs").read_text() == HERE["user-dirs.dirs"]


def test_only_folders_in_the_home_folder_are_made(home):
    (home / "file").write_text("")
    (home / "gone").symlink_to(home / "nowhere")
    make = lambda value: here.to_make(here.FOLDERS, value, home)  # noqa: E731
    assert make('"$HOME/A/B"') == home / "A/B"
    for value in ("/mnt/A", "$HOME/../A", "$HOME/file", "$HOME/file/A", "$HOME/gone/A"):
        assert make(f'"{value}"') is None, value
    assert make('"$HOME/Songs"') is None and make('"$HOME"') is None and make(None) is None
    assert here.to_make("kwinrc", '"$HOME/A"', home) is None


def test_the_page_asks_about_missing_folders(home, tmp_path):
    with archive.Archive(renamed(home, tmp_path)) as source:
        plan, version = operations.compute_plan(source)
        view = views.plan_view(
            operations.plan_report(plan, source, version), plan, source.path, None
        )
    found = view["by_category"]["power"]
    assert [r["folder_to_make"] for r in found["folders"]] == ["~/Papers/Songs"]
    assert found["changes"] == 0 and not view["empty"]
    assert [n["about"] for n in view["notes"]] == ["folder"]


def test_folders_follow_the_home_folder():
    assert here.folder('"$HOME/Songs"', Path("/home/me")) == Path("/home/me/Songs")
    assert here.folder('"$HOME"', Path("/home/me")) == Path("/home/me")
    assert here.folder('"/mnt/Songs"', Path("/home/me")) == Path("/mnt/Songs")
    assert here.folder("Songs", Path("/home/me")) is None


def test_languages_only_if_they_are_installed(home, tmp_path, elsewhere, capsys):
    write(
        home,
        {
            "plasma-localerc": "[Formats]\nLANG=de_DE.UTF-8\nLC_TIME=xx_XX.UTF-8\n"
            "LC_PAPER=xx_XX.UTF-8\n\n[Translations]\nLANGUAGE=de:fr\n"
        },
    )
    backup = save(tmp_path)
    write(home, {"plasma-localerc": "[Formats]\nLANG=en_US.UTF-8\nLC_TIME=C\n"})
    elsewhere()
    capsys.readouterr()
    restore(backup)
    now = read(home, "plasma-localerc")
    assert now.get(("Formats",), "LANG") == "de_DE.UTF-8"
    assert now.get(("Formats",), "LC_TIME") == "C"
    assert now.get(("Formats",), "LC_PAPER") is None
    assert now.get(("Translations",), "LANGUAGE") == "de:fr"
    assert capsys.readouterr().out.count("“xx_XX.UTF-8” is not installed here") == 1


def test_has_locale():
    assert REAL_LOCALES("C") and REAL_LOCALES("POSIX")
    assert not REAL_LOCALES("xx_XX.UTF-8")
    assert not REAL_LOCALES("../../etc") and not REAL_LOCALES("") and not REAL_LOCALES("a\0b")


def test_the_unit_for_file_sizes(home, tmp_path, elsewhere):
    write(home, {"kdeglobals": "[Locale]\nBinaryUnitDialect=2\nCountry=de\n"})
    backup = save(tmp_path)
    write(home, {"kdeglobals": ""})
    elsewhere()
    restore(backup)
    assert read(home, "kdeglobals").get(("Locale",), "BinaryUnitDialect") == "2"
    assert read(home, "kdeglobals").get(("Locale",), "Country") is None


def test_only_languages_are_languages(home, tmp_path, elsewhere, capsys):
    """Old versions have written more to the file."""
    write(home, {here.REGION: "[Formats]\nLC_TIME=C.UTF-8\nuseDetailed=true\n"})
    backup = save(tmp_path)
    (home / ".config" / here.REGION).unlink()
    elsewhere()
    capsys.readouterr()
    restore(backup)
    assert "true" not in capsys.readouterr().out
    assert (home / ".config" / here.REGION).read_text().split() == ["[Formats]", "LC_TIME=C.UTF-8"]


# -- activities ---------------------------------------------------------------------------

ACTIVITIES = (
    "[activities]\nid-home=Home\nid-work=Work\n\n[activities-icons]\nid-work=briefcase\n\n"
    "[main]\ncurrentActivity=id-home\n"
)
DESKTOPS = (
    "[Containments][1]\nactivityId=id-home\nplugin=org.kde.plasma.folder\nlastScreen=0\n\n"
    "[Containments][2]\nactivityId=id-work\nplugin=org.kde.plasma.folder\nlastScreen=0\n"
)


@pytest.fixture
def restarted(monkeypatch) -> list[set[str]]:
    calls: list[set[str]] = []
    monkeypatch.setattr(session, "restart_activities", lambda ids: calls.append(set(ids)) or True)
    return calls


def test_missing_activities_are_made(home, tmp_path, elsewhere, restarted, capsys):
    write(home, {layout.ACTIVITIES: ACTIVITIES, layout.LAYOUT: DESKTOPS})
    backup = save(tmp_path)
    fresh = "[activities]\nnew=Default\n\n[main]\ncurrentActivity=new\n"
    write(home, {layout.ACTIVITIES: fresh, layout.LAYOUT: ""})
    elsewhere()
    capsys.readouterr()
    restore(backup)
    now = read(home, layout.ACTIVITIES)
    names = {k: e.value for (k, _), e in now.entries(("activities",)).items()}
    assert names == {"new": "Home", "id-work": "Work"}
    assert now.get(("activities-icons",), "id-work") == "briefcase"
    desktops = read(home, layout.LAYOUT)
    assert desktops.get(("Containments", "1"), "activityId") == "new"
    assert desktops.get(("Containments", "2"), "activityId") == "id-work"
    assert restarted == [{"new", "id-work"}]
    assert "activity “" not in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert (home / ".config" / layout.ACTIVITIES).read_text() == fresh
    assert restarted[1:] == [{"new"}]


def test_no_activity_takes_the_place_of_another(home, tmp_path, elsewhere, restarted):
    in_work = ACTIVITIES.replace("currentActivity=id-home", "currentActivity=id-work")
    write(home, {layout.ACTIVITIES: in_work, layout.LAYOUT: DESKTOPS})
    backup = save(tmp_path)
    here = "[activities]\nnew=Home\n\n[main]\ncurrentActivity=new\n"
    write(home, {layout.ACTIVITIES: here, layout.LAYOUT: ""})
    elsewhere()
    restore(backup)
    now = read(home, layout.ACTIVITIES)
    names = {k: e.value for (k, _), e in now.entries(("activities",)).items()}
    assert names == {"new": "Home", "id-work": "Work"}
    desktops = read(home, layout.LAYOUT)
    assert desktops.get(("Containments", "1"), "activityId") == "new"
    assert desktops.get(("Containments", "2"), "activityId") == "id-work"


def test_an_activity_made_since_stays(home, tmp_path, restarted):
    write(home, {layout.ACTIVITIES: ACTIVITIES})
    backup = save(tmp_path)
    write(home, {layout.ACTIVITIES: "[activities]\nid-home=House\nid-play=Play\n"})
    restore(backup)
    now = read(home, layout.ACTIVITIES)
    names = {k: e.value for (k, _), e in now.entries(("activities",)).items()}
    assert names == {"id-home": "Home", "id-work": "Work", "id-play": "Play"}


def test_nothing_is_restarted_without_a_change(home, tmp_path, restarted):
    write(home, {layout.ACTIVITIES: ACTIVITIES, "kwalletrc": HERE["kwalletrc"]})
    backup = save(tmp_path)
    remove(home, ["kwalletrc"])
    restore(backup)
    assert restarted == []


def test_the_current_activity_is_state(home, monkeypatch, tmp_path):
    write(home, {layout.ACTIVITIES: ACTIVITIES})
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    assert plasma.activities(home / ".config")["current"] == "id-home"
    (state / "kactivitymanagerdstaterc").write_text("[main]\ncurrentActivity=id-work\n")
    assert plasma.activities(home / ".config")["current"] == "id-work"
    (state / "kactivitymanagerdstaterc").write_text("[main]\ncurrentActivity=gone\n")
    assert plasma.activities(home / ".config")["current"] == "id-home"


def test_a_service_that_does_not_run_is_not_started(monkeypatch):
    monkeypatch.setattr(session, "_run", lambda *_args, **_options: False)
    monkeypatch.setattr(session, "_processes", lambda _name: [])
    monkeypatch.setattr(session, "call", lambda *_args: pytest.fail("called"))
    assert REAL_RESTART(["one"])


@pytest.mark.parametrize(
    ("current", "wanted"), [("gone", "stays"), ("other", "other"), (None, "stays")]
)
@pytest.mark.parametrize("systemd", [True, False])
def test_the_service_starts_again_in_an_activity_there_is(monkeypatch, systemd, current, wanted):
    ran, called, killed = [], [], []
    processes = [[42], []]
    monkeypatch.setattr(session, "query", lambda *_args: current)

    def run(*command, timeout=30):
        ran.append(command)
        return systemd

    monkeypatch.setattr(session, "_run", run)
    monkeypatch.setattr(session, "call", lambda *args: called.append(args[3:]) or True)
    monkeypatch.setattr(session, "_processes", lambda _name: processes.pop(0))
    monkeypatch.setattr(session.os, "kill", lambda *args: killed.append(args))
    assert REAL_RESTART(["stays", "other"])
    assert called == [("SetCurrentActivity", "s", wanted)]
    if systemd:
        assert ran[-1] == ("systemctl", "--user", "restart", session.ACTIVITIES)
        assert not killed
    else:
        assert killed == [(42, session.signal.SIGTERM)]


# -- names --------------------------------------------------------------------------------


def test_names(home):
    write(home, HERE | {layout.ACTIVITIES: ACTIVITIES})

    names = labels.Labels({}, labels.Translator([]))

    def rows(category):
        job = operations.prepare_save([category])
        found = views.system_entries(job, None, names, category)["rows"]
        return {json.dumps(row, default=str) for row in found}

    other = "".join(rows("other"))
    for text in ("Device sdb1", "Mount at login", "set by hand"):
        assert text in other, text
    session = "".join(rows("power"))
    assert "Music" in session and "~/Songs" in session
    assert "[]" not in other + session
    assert "2 tiles" in "".join(rows("window-management"))
    assert "Icon of an activity" in "".join(rows("panels"))


def test_tiles():
    assert small_names._tiles('{"tiles":[{"tiles":[{},{}]},{}]}') == "3 tiles"
    assert small_names._tiles("{}") == "1 tile"
    assert small_names._tiles("not") is None and small_names._tiles(None) is None


@pytest.mark.parametrize("plasma_version", [5, 6])
def test_both_manifests_have_them(plasma_version):
    manifest = load_builtin(plasma_version)
    other = {e.file: e for e in manifest.category("other").config}
    for name in ("kwalletrc", "kioslaverc", "kded_device_automounterrc"):
        assert other[name].system_specific == ("*/*",)
    session = {e.file: e for e in manifest.category("power").config}
    assert session["user-dirs.dirs"].system_specific == ()
    assert manifest.category("region").config[0].file == here.REGION
