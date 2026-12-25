"""Wallpapers and sounds of the old system, which the new one may not have."""

import json
from pathlib import Path

import pytest

from keepsake import archive, cli, operations, system_files
from keepsake.home_files import LAYOUT, LOCKER
from keepsake.kconfig import KConfigFile

DESKTOP = "[Containments][1][Wallpaper][org.kde.image][General]\n"
LOCK = "[Greeter][Wallpaper][org.kde.image][General]\n"


def write(path: Path, text: str = "picture\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def value(home: Path, file: str = LOCKER, key: str = "Image") -> str | None:
    document = KConfigFile.read(home / ".config" / file)
    return next((v for g in document.groups() if (v := document.get(g, key))), None)


@pytest.fixture
def system(tmp_path) -> Path:
    """The wallpapers of the old system."""
    folder = tmp_path / "usr/share/wallpapers"
    write(folder / "Hills.png")
    package = folder / "Coast"
    write(package / "metadata.json", "{}")
    write(package / "contents/images/1920x1080.jpg", "small\n")
    write(package / "contents/images_dark/1920x1080.jpg", "dark\n")
    write(package / "contents/run.sh", "#!/bin/sh\n")
    write(tmp_path / "usr/share/backgrounds/big.jpg", "big\n")
    link = package / "contents/images/3840x2160.jpg"
    link.symlink_to("../../../../backgrounds/big.jpg")
    return folder


@pytest.fixture
def move(tmp_path, activate, capsys, system):
    """Save a home with these settings, take the old system's wallpapers away, and restore."""

    def run(settings: dict[str, str], *args: str, keep: bool = False, prepare=None) -> Path:
        old = activate(tmp_path / "old")
        for file, text in settings.items():
            write(old / ".config" / file, text)
        backup = str(tmp_path / f"b{archive.SUFFIX}")
        assert cli.main(["save", backup]) == cli.EXIT_OK
        if not keep:
            system.rename(tmp_path / "gone")
        new = activate(tmp_path / "new")
        if prepare:
            prepare(new)
        capsys.readouterr()
        assert cli.main(["restore", "--yes", "--json", *args, backup]) == cli.EXIT_OK
        run.report = json.loads(capsys.readouterr().out)
        run.backup = backup
        return new

    return run


def test_a_picture_comes_along(move, system):
    path = f"{system}/Hills.png"
    new = move({LOCKER: f"{LOCK}Image={path}\nPreviewImage={path}\n"})
    here = new / ".local/share/wallpapers/Hills.png"
    assert here.read_text() == "picture\n"
    assert value(new) == value(new, key="PreviewImage") == str(here)
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not here.exists() and not (new / ".config" / LOCKER).exists()


def test_restoring_twice_changes_nothing(move, system, capsys):
    move({LOCKER: f"{LOCK}Image={system}/Hills.png\n"})
    capsys.readouterr()
    assert cli.main(["restore", "--yes", move.backup]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("{}/Coast/", "{}/Coast/"),
        ("file://{}/Coast/#day-night", "file://{}/Coast/#day-night"),
        ("file://{}/Coast/contents/images/1920x1080.jpg",
         "file://{}/Coast/contents/images/1920x1080.jpg"),
    ],
)  # fmt: skip
def test_a_package_comes_with_its_pictures_only(move, system, written, expected):
    new = move({LAYOUT: f"{DESKTOP}Image={written.format(system)}\n"})
    folder = new / ".local/share/wallpapers"
    assert value(new, LAYOUT) == expected.format(folder)
    files = {p.relative_to(folder / "Coast").as_posix() for p in folder.rglob("*") if p.is_file()}
    assert files == {
        "metadata.json", "contents/images/1920x1080.jpg", "contents/images/3840x2160.jpg",
        "contents/images_dark/1920x1080.jpg",
    }  # fmt: skip
    copied = folder / "Coast/contents/images/3840x2160.jpg"
    assert copied.read_text() == "big\n" and not copied.is_symlink()


def test_one_that_is_here_as_well_may_be_another(move, system, capsys):
    new = move({LOCKER: f"{LOCK}Image={system}/Hills.png\n"}, keep=True)
    assert value(new) == f"{new}/.local/share/wallpapers/Hills.png"


def test_one_in_use_here_stays(move, system):
    setting = f"{LOCK}Image={system}/Hills.png\n"
    new = move(
        {LOCKER: setting}, keep=True, prepare=lambda home: write(home / ".config" / LOCKER, setting)
    )
    assert value(new) == f"{system}/Hills.png"
    assert not (new / ".local/share/wallpapers").exists()


@pytest.mark.parametrize("left_out", ["power", "panels"])
def test_a_note_says_that_it_is_copied(move, system, left_out):
    move({LOCKER: f"{LOCK}Image={system}/Hills.png\n", LAYOUT: f"{DESKTOP}Image=x\n"})
    with archive.Archive(Path(move.backup)) as opened:
        found, _ = operations.compute_plan(opened)
        texts = [n.text for n in found.without({left_out}).notes if n.category]
    assert any("came with the old system" in t for t in texts) is (left_out == "panels")


def test_desktop_and_lock_screen_with_the_same(move, system):
    new = move({
        LOCKER: f"{LOCK}Image={system}/Hills.png\n",
        LAYOUT: f"{DESKTOP}Image=file://{system}/Hills.png\n",
    })  # fmt: skip
    here = f"{new}/.local/share/wallpapers/Hills.png"
    assert (value(new), value(new, LAYOUT)) == (here, f"file://{here}")
    with archive.Archive(Path(move.backup)) as opened:
        assert [m.path for m in opened.system_files] == ["wallpapers/Hills.png"]


def test_only_with_the_category_that_names_it(move, system):
    new = move({LOCKER: f"{LOCK}Image={system}/Hills.png\n"}, "-c", "session")
    assert not (new / ".local/share/wallpapers").exists()


def test_another_one_of_that_name_stays(move, system):
    def prepare(home: Path) -> None:
        write(home / ".local/share/wallpapers/Hills.png", "mine\n")

    new = move({LOCKER: f"{LOCK}Image={system}/Hills.png\n"}, prepare=prepare)
    assert (new / ".local/share/wallpapers/Hills.png").read_text() == "mine\n"
    assert move.report["kept_files"] == ["~/.local/share/wallpapers/Hills.png"]


def test_what_stays_out_is_named(tmp_path, activate, system, monkeypatch, capsys):
    monkeypatch.setattr(system_files, "MAX_SIZE", 3)
    home = activate(tmp_path / "old")
    write(home / ".config" / LOCKER, f"{LOCK}Image={system}/Hills.png\n")
    write(system / "Next/contents/images/1x1.png")
    write(home / ".config" / LAYOUT, f"{DESKTOP}Image={system}/Next/\n")
    backup = str(tmp_path / f"b{archive.SUFFIX}")
    assert cli.main(["save", backup]) == cli.EXIT_OK
    assert f"{system}/Hills.png: too large" in capsys.readouterr().out
    system.rename(tmp_path / "gone")
    activate(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["diff", "--json", backup]) == cli.EXIT_OK
    missing = json.loads(capsys.readouterr().out)["missing_designs"]
    assert {(d["name"], d["kind"], *d["used_by"]) for d in missing} == {
        ("Hills.png", "Wallpaper", "the lock screen"), ("Next", "Wallpaper", "the desktop"),
    }  # fmt: skip


def test_two_of_one_name(tmp_path, activate, system, capsys):
    home = activate(tmp_path / "old")
    other = write(tmp_path / "usr/share/backgrounds/Hills.png", "other\n")
    write(home / ".config" / LOCKER, f"{LOCK}Image={system}/Hills.png\n")
    write(home / ".config" / LAYOUT, f"{DESKTOP}Image={other}\n")
    assert cli.main(["save", str(tmp_path / "b")]) == cli.EXIT_OK
    assert "another one has the same name" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "rest", "accepted"),
    [
        ("a.png", "", True),
        ("a.sh", "", False),
        (".a.png", "", False),
        ("Coast", "metadata.json", True),
        ("Coast", "contents/images/1x1.png", True),
        ("Coast", "contents/images/run.sh", False),
        ("Coast", "contents/ui/main.qml", False),
        ("Coast", "contents/images/../../x.png", False),
    ],
)
def test_what_can_belong_to_a_wallpaper(name, rest, accepted):
    assert system_files.accepts(system_files.WALLPAPERS, name, rest) is accepted


def test_a_made_up_backup(tmp_path, activate, system, capsys):
    """Neither other files nor wallpapers that no setting names."""
    import io
    import tarfile

    home = activate(tmp_path / "old")
    write(home / ".config" / LOCKER, f"{LOCK}Image={system}/Coast/\n")
    backup = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(backup)]) == cli.EXIT_OK
    evil = tmp_path / f"evil{archive.SUFFIX}"
    with tarfile.open(backup) as source, tarfile.open(evil, "w:gz") as target:
        for member in source:
            target.addfile(member, source.extractfile(member))
        for name in ("Coast/contents/ui/main.qml", "Coast/x.desktop", "Other.png"):
            info = tarfile.TarInfo(f"categories/power/system/wallpapers/{name}")
            info.size, info.mode = 1, 0o755
            target.addfile(info, io.BytesIO(b"x"))
    system.rename(tmp_path / "gone")
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(evil)]) == cli.EXIT_OK
    folder = new / ".local/share/wallpapers"
    names = {p.name for p in folder.rglob("*") if p.is_file()}
    assert names == {"metadata.json", "1920x1080.jpg", "3840x2160.jpg"}


def test_comparing_backups(tmp_path, activate, system, capsys):
    backups = []
    for n, text in enumerate(("one\n", "another\n")):
        home = activate(tmp_path / f"home{n}")
        write(system / "Hills.png", text)
        write(home / ".config" / LOCKER, f"{LOCK}Image={system}/Hills.png\n")
        backups.append(str(tmp_path / f"{n}{archive.SUFFIX}"))
        assert cli.main(["save", backups[-1]]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["diff", "--json", "--base", *backups]) == cli.EXIT_OK
    (data,) = json.loads(capsys.readouterr().out)["data"]
    assert (data["path"], data["changed"]) == (f"{system}/Hills.png", 1)


# -- sounds -------------------------------------------------------------------------------


EVENT = "[Event/ding]\nAction=Sound\nSound={}\n"
THEME = "[Sounds]\nTheme=bells\n"


@pytest.fixture
def bells(tmp_path) -> Path:
    """A sound theme in the old system's data folder, which ``activate`` sets."""
    folder = tmp_path / "old/system/sounds/bells"
    write(folder / "index.theme", "[Sound Theme]\nName=Bells\n")
    write(folder / "stereo/bell.oga", "ding\n")
    write(folder / "stereo/run.sh", "#!/bin/sh\n")
    (folder / "stereo/message.oga").symlink_to("bell.oga")
    return folder


def test_a_sound_of_the_system(move, tmp_path):
    sound = write(tmp_path / "usr/share/sounds/ding dong.oga", "ding\n")
    new = move({"x.notifyrc": EVENT.format(f"file://{sound.parent}/ding%20dong.oga")})
    assert (new / ".local/share/sounds/ding dong.oga").read_text() == "ding\n"
    assert value(new, "x.notifyrc", "Sound") == f"file://{new}/.local/share/sounds/ding%20dong.oga"
    assert any("Sound “ding dong.oga”" in n["text"] for n in planned(move))


def planned(move) -> list[dict]:
    """The notes of the plan for a home where nothing is restored yet."""
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    with archive.Archive(Path(move.backup)) as opened:
        found, _ = operations.compute_plan(opened)
        return [{"text": n.text} for n in found.notes]


def test_a_sound_theme_of_the_system(move, bells, capsys):
    new = move({"kdeglobals": THEME})
    folder = new / ".local/share/sounds/bells"
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert files == {"index.theme", "stereo/bell.oga", "stereo/message.oga"}
    assert value(new, "kdeglobals", "Theme") == "bells"
    capsys.readouterr()
    assert cli.main(["restore", "--yes", move.backup]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out


def test_a_sound_theme_that_is_here_is_not_copied(move, bells):
    def prepare(home: Path) -> None:
        write(home / "system/sounds/bells/index.theme")

    new = move({"kdeglobals": THEME}, prepare=prepare)
    assert not (new / ".local/share/sounds").exists()


def test_own_sound_themes_belong_to_the_appearance(tmp_path, activate, move):
    write(tmp_path / "old/.local/share/sounds/bells/index.theme")
    new = move({"kdeglobals": THEME})
    assert (new / ".local/share/sounds/bells/index.theme").is_file()
    with archive.Archive(Path(move.backup)) as opened:
        assert not opened.system_files


def test_saving_does_not_name_a_saved_sound_theme_as_missing(tmp_path, activate, bells, capsys):
    home = activate(tmp_path / "old")
    write(home / ".config/kdeglobals", THEME)
    for args, outside in ((["--no-files"], ["bells"]), ([], [])):
        capsys.readouterr()
        assert cli.main(["save", "unused", "--dry-run", "--json", *args]) == cli.EXIT_OK
        report = json.loads(capsys.readouterr().out)
        assert [d["name"] for d in report["designs_outside"]] == outside


def test_missing_sounds_are_named(tmp_path, activate, bells, capsys):
    home = activate(tmp_path / "old")
    sound = write(tmp_path / "usr/share/sounds/ding.oga")
    write(home / ".config/kdeglobals", THEME)
    write(home / ".config/x.notifyrc", EVENT.format(sound))
    backup = str(tmp_path / f"b{archive.SUFFIX}")
    assert cli.main(["save", "--no-files", backup]) == cli.EXIT_OK
    sound.unlink()
    activate(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["diff", "--json", backup]) == cli.EXIT_OK
    missing = json.loads(capsys.readouterr().out)["missing_designs"]
    assert {(d["kind"], d["name"]) for d in missing} == {
        ("Sound", "ding.oga"), ("Sound theme", "bells"),
    }  # fmt: skip


@pytest.mark.parametrize("name", ["ocean", "freedesktop"])
def test_sound_themes_that_every_system_has(tmp_path, activate, name):
    home = activate(tmp_path / "old")
    write(home / f"system/sounds/{name}/index.theme")
    write(home / ".config/kdeglobals", f"[Sounds]\nTheme={name}\n")
    job = operations.prepare_save(None)
    assert not job.home_files and not job.designs_outside


def test_a_sound_that_is_only_named(move, tmp_path):
    """As Plasma 5 does it: looked for in the folders for sounds."""
    write(tmp_path / "old/system/sounds/Oxygen-Nudge.ogg", "nudge\n")
    new = move({"x.notifyrc": EVENT.format("Oxygen-Nudge.ogg")})
    assert (new / ".local/share/sounds/Oxygen-Nudge.ogg").read_text() == "nudge\n"
    assert value(new, "x.notifyrc", "Sound") == "Oxygen-Nudge.ogg"
    assert not move.report.get("missing_designs")


def test_the_name_of_a_sound_in_the_theme_is_no_file(move):
    new = move({"x.notifyrc": EVENT.format("message-new-instant")})
    assert not (new / ".local/share/sounds").exists()
