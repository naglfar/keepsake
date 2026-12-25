import io
import json
import os
import tarfile
from pathlib import Path

import pytest

from keepsake import apply, cli, operations, plasma, running, session

KCFG = """\
<?xml version="1.0" encoding="UTF-8"?>
<kcfg xmlns="http://www.kde.org/standards/kcfg/1.0">
  <kcfgfile arg="true"/>
  <group name="Windows">
    <entry name="FocusPolicy" type="Enum">
      <choices name="KWin::Options::FocusPolicy">
        <choice name="ClickToFocus"/>
        <choice name="FocusFollowsMouse"/>
      </choices>
      <default>Options::{default}</default>
    </entry>
    <entry name="Delay" type="Int"><default>300</default></entry>
  </group>
</kcfg>
"""


class Machine:
    """An isolated home with its own XDG directories and KConfigXT definitions."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.home = root / "home"
        self.config = self.home / ".config"
        self.data = self.home / ".local/share"
        self.state = self.home / ".local/state"
        self.system = root / "system"
        for folder in (self.config, self.data, self.state, self.system / "config.kcfg"):
            folder.mkdir(parents=True)
        self._monkeypatch = monkeypatch
        self.focus_default("ClickToFocus")

    def focus_default(self, value: str) -> None:
        (self.system / "config.kcfg" / "kwin.kcfg").write_text(KCFG.format(default=value))

    def activate(self) -> None:
        mp = self._monkeypatch
        mp.setenv("HOME", str(self.home))
        mp.setenv("XDG_CONFIG_HOME", str(self.config))
        mp.setenv("XDG_DATA_HOME", str(self.data))
        mp.setenv("XDG_STATE_HOME", str(self.state))
        mp.setenv("XDG_DATA_DIRS", str(self.system))


@pytest.fixture
def machines(tmp_path, monkeypatch):
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = Machine(tmp_path / "old", monkeypatch)
    new = Machine(tmp_path / "new", monkeypatch)

    (old.config / "kwinrc").write_text("[Windows]\nDelay=100\n[Desktops]\nNumber=2\n")
    (old.config / "kdeglobals").write_text(
        f"[General]\nColorScheme=Mine\n[KDE]\nWallpaper={old.home}/Pictures/a.png\n"
    )
    theme = old.data / "icons" / "Theme"
    theme.mkdir(parents=True)
    (theme / "index.theme").write_text("[Icon Theme]\n")
    (theme / "alias.svg").symlink_to("index.theme")

    old.activate()
    assert cli.main(["save", str(tmp_path / "backup")]) == cli.EXIT_OK
    new.activate()
    return old, new, tmp_path / "backup.keepsake.tar.gz"


def run_json(capsys, *args: str) -> dict:
    assert cli.main([*args, "--json"]) == cli.EXIT_OK
    return json.loads(capsys.readouterr().out)


def restore(archive: Path, *args: str) -> int:
    return cli.main(["restore", str(archive), "--yes", "--no-reload", *args])


def test_restore_into_empty_home(machines, capsys):
    _old, new, archive = machines
    capsys.readouterr()
    assert restore(archive) == cli.EXIT_OK

    kwinrc = (new.config / "kwinrc").read_text()
    assert "Delay=100" in kwinrc
    assert "Number=2" in kwinrc
    kdeglobals = (new.config / "kdeglobals").read_text()
    assert "ColorScheme=Mine" in kdeglobals
    assert (new.data / "icons/Theme/index.theme").read_text() == "[Icon Theme]\n"
    assert (new.data / "icons/Theme/alias.svg").readlink() == Path("index.theme")


def test_home_paths_are_rewritten(machines):
    old, new, archive = machines
    assert restore(archive) == cli.EXIT_OK
    kdeglobals = (new.config / "kdeglobals").read_text()
    assert f"Wallpaper={new.home}/Pictures/a.png" in kdeglobals
    assert str(old.home) not in kdeglobals


def test_second_diff_is_empty(machines, capsys):
    _old, _new, archive = machines
    assert restore(archive) == cli.EXIT_OK
    capsys.readouterr()
    plan = run_json(capsys, "diff", str(archive))
    assert all(not c["changes"] for c in plan["config"])
    assert all(d["new"] == d["changed"] == 0 for d in plan["data"])


def test_existing_files_keep_the_rest_and_are_backed_up(machines):
    """Comments and groups that belong to no category stay; what is set in a category and not
    in the backup was at its default then (test_reset.py)."""
    _old, new, archive = machines
    (new.config / "kwinrc").write_text("# mine\n[Tiling]\npadding=4\n[Windows]\nDelay=5\nOther=x\n")
    assert restore(archive) == cli.EXIT_OK
    text = (new.config / "kwinrc").read_text()
    assert text.startswith("# mine\n[Tiling]\npadding=4\n[Windows]\nDelay=100\n")
    assert "Other" not in text

    [backup] = (new.state / "keepsake" / "backups").iterdir()
    saved = backup / "files" / (new.config / "kwinrc").relative_to("/")
    assert saved.read_text() == "# mine\n[Tiling]\npadding=4\n[Windows]\nDelay=5\nOther=x\n"
    log = json.loads((backup / "restore.json").read_text())
    change = next(
        c for f in log if f["file"] == "kwinrc" for c in f["changes"] if c["key"] == "Delay"
    )
    assert (change["from"], change["to"]) == ("5", "100")


def test_dry_run_changes_nothing(machines, capsys):
    _old, new, archive = machines
    assert cli.main(["restore", str(archive), "--dry-run"]) == cli.EXIT_OK
    assert not (new.config / "kwinrc").exists()
    assert not (new.data / "icons").exists()


def test_single_category(machines):
    _old, new, archive = machines
    assert restore(archive, "-c", "appearance") == cli.EXIT_OK
    assert (new.config / "kdeglobals").exists()
    assert not (new.config / "kwinrc").exists()


def test_category_not_in_archive(machines, capsys):
    _old, _new, archive = machines
    assert restore(archive, "-c", "nope") == cli.EXIT_ERROR
    assert "not in the archive: nope" in capsys.readouterr().err


# -- changed defaults ---------------------------------------------------------------------


def test_changed_default_is_offered(machines, capsys):
    _old, new, archive = machines
    new.focus_default("FocusFollowsMouse")
    plan = run_json(capsys, "restore", str(archive), "--dry-run")
    [decision] = plan["decisions"]
    assert (decision["file"], decision["group"], decision["key"]) == (
        "kwinrc",
        "Windows",
        "FocusPolicy",
    )
    assert (decision["old_default"], decision["new_default"]) == (
        "ClickToFocus",
        "FocusFollowsMouse",
    )
    assert decision["choice"] is None


def test_changed_default_needs_a_decision(machines, capsys):
    _old, new, archive = machines
    new.focus_default("FocusFollowsMouse")
    assert restore(archive) == cli.EXIT_ERROR
    assert "needs a decision" in capsys.readouterr().err
    assert not (new.config / "kwinrc").exists()


def test_keep_old_default(machines):
    _old, new, archive = machines
    new.focus_default("FocusFollowsMouse")
    assert restore(archive, "--changed-defaults", "keep") == cli.EXIT_OK
    assert "FocusPolicy=ClickToFocus" in (new.config / "kwinrc").read_text()


def test_adopt_new_default(machines):
    _old, new, archive = machines
    new.focus_default("FocusFollowsMouse")
    assert restore(archive, "--changed-defaults", "adopt") == cli.EXIT_OK
    assert "FocusPolicy" not in (new.config / "kwinrc").read_text()


def test_deliberate_setting_is_no_decision(machines, capsys):
    # Delay=100 was set on purpose; a changed default does not matter for it.
    _old, new, archive = machines
    (new.system / "config.kcfg" / "kwin.kcfg").write_text(
        KCFG.format(default="ClickToFocus").replace("<default>300<", "<default>500<")
    )
    plan = run_json(capsys, "restore", str(archive), "--dry-run")
    assert plan["decisions"] == []


# -- session handling ---------------------------------------------------------------------


def test_plasmashell_is_stopped_while_writing(machines, monkeypatch):
    _old, new, archive = machines
    calls = []
    monkeypatch.setattr(session, "plasmashell", lambda: "systemd")
    monkeypatch.setattr(session, "stop_plasmashell", lambda _how: calls.append("stop") or True)
    monkeypatch.setattr(
        session,
        "start_plasmashell",
        lambda _how: calls.append(("start", (new.config / "kwinrc").exists())) or True,
    )
    monkeypatch.setattr(session, "reconfigure_kwin", lambda: calls.append("kwin") or True)
    monkeypatch.setattr(session, "notify", lambda f, g: calls.append(("notify", f)) or True)

    assert cli.main(["restore", str(archive), "--yes"]) == cli.EXIT_OK
    assert calls[0] == "stop"
    assert calls[1] == ("start", True)  # files were written before the shell came back
    assert "kwin" in calls
    assert ("notify", "kdeglobals") in calls


def test_dbus_path():
    assert session.dbus_path("plasma-org.kde.plasma.desktop-appletsrc") == (
        "/plasma_org_kde_plasma_desktop_appletsrc"
    )


# -- hostile or broken archives -----------------------------------------------------------


def _archive(path: Path, members: list[tarfile.TarInfo], data: dict[str, bytes]) -> Path:
    meta = json.dumps({"format": 1, "home": "/home/x", "plasma": "6.8.4"}).encode()
    with tarfile.open(path, "w:gz") as tar:
        info = tarfile.TarInfo("keepsake.json")
        info.size = len(meta)
        tar.addfile(info, io.BytesIO(meta))
        for member in members:
            payload = data.get(member.name, b"")
            member.size = len(payload) if member.isfile() else 0
            tar.addfile(member, io.BytesIO(payload) if member.isfile() else None)
    return path


def _member(name: str, kind: bytes = tarfile.REGTYPE, link: str = "") -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = link
    info.mode = 0o644
    return info


def test_hostile_members_are_not_written(machines, tmp_path, capsys):
    _old, new, _ = machines
    evil = _archive(
        tmp_path / "evil.keepsake.tar.gz",
        [
            _member("categories/appearance/config/../../../.bashrc"),
            _member("categories/appearance/config/autostart/evil.desktop"),
            _member("categories/appearance/data/icons/T/out", tarfile.SYMTYPE, "/etc/passwd"),
            _member("categories/appearance/data/icons/T/up", tarfile.SYMTYPE, "../../../.."),
            _member("categories/appearance/data/../../.profile"),
            _member("categories/appearance/data/icons/T/ok.svg"),
        ],
        {
            "categories/appearance/config/../../../.bashrc": b"evil",
            "categories/appearance/config/autostart/evil.desktop": b"[Desktop Entry]\n",
            "categories/appearance/data/../../.profile": b"evil",
            "categories/appearance/data/icons/T/ok.svg": b"<svg/>",
        },
    )
    plan = run_json(capsys, "restore", str(evil), "--dry-run")
    skipped = {(s["path"], s["reason"]) for s in plan["skipped"]}
    assert ("autostart/evil.desktop", "not restored on this system") in skipped
    assert ("icons/T/out", "symlink pointing outside its directory") in skipped
    assert ("icons/T/up", "symlink pointing outside its directory") in skipped

    assert restore(evil) == cli.EXIT_OK
    assert (new.data / "icons/T/ok.svg").read_bytes() == b"<svg/>"
    assert not (new.data / "icons/T/out").exists()
    assert not (new.data / "icons/T/up").is_symlink()
    assert not (new.home / ".bashrc").exists()
    assert not (new.home / ".profile").exists()
    assert not (new.config / "autostart").exists()


def test_not_an_archive(tmp_path, capsys):
    path = tmp_path / "x.keepsake.tar.gz"
    path.write_bytes(b"nope")
    assert cli.main(["diff", str(path)]) == cli.EXIT_ERROR
    assert "not a readable archive" in capsys.readouterr().err


def test_missing_metadata(tmp_path, capsys):
    path = tmp_path / "x.tar.gz"
    with tarfile.open(path, "w:gz"):
        pass
    assert cli.main(["diff", str(path)]) == cli.EXIT_ERROR
    assert "not a Keepsake archive" in capsys.readouterr().err


def test_hard_links_are_never_restored(machines, tmp_path, capsys):
    # Learned from a libarchive-based extractor (libremerge PR #30): a hard link entry with
    # an absolute or "../" target turned an extracted file into a link to a user file.
    _old, new, _ = machines
    victim = tmp_path / "victim.txt"
    victim.write_text("precious")
    evil = _archive(
        tmp_path / "hardlinks.keepsake.tar.gz",
        [
            _member("categories/appearance/data/icons/T/abs", tarfile.LNKTYPE, str(victim)),
            _member(
                "categories/appearance/data/icons/T/up", tarfile.LNKTYPE, "../../../../victim.txt"
            ),
            _member("categories/appearance/config/kdeglobals", tarfile.LNKTYPE, str(victim)),
        ],
        {},
    )
    plan = run_json(capsys, "restore", str(evil), "--dry-run")
    assert plan["config"] == [] and plan["data"] == []
    assert restore(evil) == cli.EXIT_OK
    assert not (new.data / "icons").exists()
    assert not (new.config / "kdeglobals").exists()
    assert victim.read_text() == "precious"
    assert victim.stat().st_nlink == 1


def test_hard_link_with_payload_cannot_reach_its_target(machines, tmp_path, capsys):
    # The PAX variant from the same report: a hard link entry that carries data.
    _old, _new, _ = machines
    victim = tmp_path / "victim.txt"
    victim.write_text("precious")
    path = tmp_path / "payload.keepsake.tar.gz"
    meta = json.dumps({"format": 1, "home": "/home/x"}).encode()
    with tarfile.open(path, "w:gz", format=tarfile.PAX_FORMAT) as tar:
        info = tarfile.TarInfo("keepsake.json")
        info.size = len(meta)
        tar.addfile(info, io.BytesIO(meta))
        link = _member("categories/appearance/config/kdeglobals", tarfile.LNKTYPE, str(victim))
        link.size = 4
        tar.addfile(link, io.BytesIO(b"evil"))
    # Reading such an archive may fail or ignore the entry; it must never write.
    cli.main(["restore", str(path), "--yes", "--no-reload"])
    assert victim.read_text() == "precious"
    assert victim.stat().st_nlink == 1


def test_symlink_chain_cannot_escape(machines, tmp_path, capsys):
    # "up -> ." passes a lexical check, and so does "up/up2 -> ../..", but on disk up2
    # would point above icons/.
    _old, new, _ = machines
    evil = _archive(
        tmp_path / "chain.keepsake.tar.gz",
        [
            _member("categories/appearance/data/icons/T/up", tarfile.SYMTYPE, "."),
            _member("categories/appearance/data/icons/T/up/up2", tarfile.SYMTYPE, "../.."),
            _member("categories/appearance/data/icons/T/up/up2/evil"),
        ],
        {"categories/appearance/data/icons/T/up/up2/evil": b"evil"},
    )
    assert restore(evil) == cli.EXIT_OK
    assert "leads outside" in capsys.readouterr().out
    assert (new.data / "icons/T/up").is_symlink()
    assert not (new.data / "icons/T/up2").is_symlink()
    assert not (new.data / "evil").exists()
    assert not (new.home / ".local" / "evil").exists()


def test_existing_symlink_out_is_not_followed(machines, tmp_path, capsys):
    _old, new, _ = machines
    outside = tmp_path / "outside"
    outside.mkdir()
    (new.data / "icons/T").mkdir(parents=True)
    (new.data / "icons/T/sub").symlink_to(outside)
    evil = _archive(
        tmp_path / "existing.keepsake.tar.gz",
        [
            _member("categories/appearance/data/icons/T/sub/made", tarfile.DIRTYPE),
            _member("categories/appearance/data/icons/T/sub/made/file"),
        ],
        {"categories/appearance/data/icons/T/sub/made/file": b"x"},
    )
    assert restore(evil) == cli.EXIT_OK
    assert list(outside.iterdir()) == []


def test_a_link_over_a_folder_an_earlier_member_made_is_skipped(machines, tmp_path, capsys):
    # The file "a/b" makes the folder "a"; a link named "a" after it would have to remove
    # it. The plan cannot see this: on disk, neither is there yet.
    _old, new, _ = machines
    made = _archive(
        tmp_path / "over.keepsake.tar.gz",
        [
            _member("categories/appearance/data/icons/T/a/b"),
            _member("categories/appearance/data/icons/T/a", tarfile.SYMTYPE, "c"),
            _member("categories/appearance/data/icons/T/ok.svg"),
        ],
        {
            "categories/appearance/data/icons/T/a/b": b"b",
            "categories/appearance/data/icons/T/ok.svg": b"<svg/>",
        },
    )
    assert restore(made) == cli.EXIT_OK
    assert "exists and is not a symlink" in capsys.readouterr().out
    assert (new.data / "icons/T/a/b").read_bytes() == b"b"
    assert (new.data / "icons/T/ok.svg").read_bytes() == b"<svg/>"


def test_folders_are_checked_once_not_for_each_file(tmp_path, monkeypatch):
    """An icon theme has a hundred thousand files in a few hundred folders."""

    resolved: list[str] = []
    real = os.path.realpath
    monkeypatch.setattr(os.path, "realpath", lambda p: resolved.append(p) or real(p))
    root = tmp_path / "icons"
    (root / "T/scalable").mkdir(parents=True)
    folders = apply._Folders()
    for n in range(100):
        folders.make(root / "T/scalable/apps" / str(n % 2), root)
    assert sorted((root / "T/scalable/apps").iterdir()) == [
        root / "T/scalable/apps/0",
        root / "T/scalable/apps/1",
    ]
    # The root once, and the two folders that existed already; created ones need none.
    assert len(resolved) <= 4


def test_restored_files_keep_their_time_and_are_not_read_again(machines, capsys, monkeypatch):
    from keepsake import plan as planning

    old, new, archive = machines
    assert restore(archive) == cli.EXIT_OK
    index = "icons/Theme/index.theme"
    assert int((new.data / index).stat().st_mtime) == int((old.data / index).stat().st_mtime)

    def no_reading(*_args):
        raise AssertionError("a file with the same size and time was read")

    monkeypatch.setattr(planning, "_same_content", no_reading)
    capsys.readouterr()
    plan = run_json(capsys, "diff", str(archive))
    assert all(d["new"] == d["changed"] == 0 for d in plan["data"])


@pytest.mark.parametrize(("content", "expected"), [("[Icon Theme]\n", 0), ("[Icon Thema]\n", 1)])
def test_a_file_with_another_time_is_compared_by_content(machines, capsys, content, expected):
    _old, new, archive = machines
    index = new.data / "icons/Theme/index.theme"
    index.parent.mkdir(parents=True)
    index.write_text(content)  # the same size either way
    os.utime(index, (1_000_000, 1_000_000))
    capsys.readouterr()
    plan = run_json(capsys, "diff", str(archive))
    (icons,) = [d for d in plan["data"] if d["path"] == "icons"]
    assert icons["changed"] == expected


def test_leaving_categories_out_keeps_the_plan_as_it_is(machines):
    from keepsake import archive as archives
    from keepsake import operations

    _old, _new, path = machines
    with archives.Archive(path) as source:
        plan, _ = operations.compute_plan(source)
    categories = {c.category for c in plan.config} | {d.category for d in plan.data}
    assert {"appearance", "window-management"} <= categories
    left = plan.without({"appearance"})
    assert {c.category for c in left.config} | {d.category for d in left.data} == categories - {
        "appearance"
    }
    # The plan shown in the GUI keeps everything, to be restored again after a failure.
    assert {c.category for c in plan.config} | {d.category for d in plan.data} == categories
    assert all(any(d is e for e in plan.decisions) for d in left.decisions)


def test_restored_shortcuts_say_they_need_a_new_login(tmp_path):
    shortcuts = running.Result(tmp_path, config_files=["kglobalshortcutsrc"], shortcuts="file")
    others = running.Result(tmp_path, config_files=["kwinrc"])
    assert operations.login_note(shortcuts).startswith("Log out and back in now.")
    assert operations.result_report(shortcuts)["login_note"] == operations.login_note(shortcuts)
    assert operations.login_note(others) == (
        "Some changes only take effect after logging out and back in."
    )


def test_a_file_that_categories_share_counts_once(tmp_path, activate, capsys):
    """kdeglobals has settings of the appearance and the shortcuts."""
    old = activate(tmp_path / "old")
    (old / ".config/kdeglobals").write_text("[KDE]\ncontrast=3\n\n[Shortcuts]\nCopy=Ctrl+J\n")
    path = tmp_path / "b.keepsake.tar.gz"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    capsys.readouterr()
    assert cli.main(["restore", "--yes", "--json", str(path)]) == cli.EXIT_OK
    assert json.loads(capsys.readouterr().out)["config_files"] == ["kdeglobals"]
    text = (new / ".config/kdeglobals").read_text()
    assert "contrast=3" in text and "Copy=Ctrl+J" in text


def test_a_backup_from_a_home_that_is_the_root(tmp_path, activate, monkeypatch):
    """Every path begins with "/": none can be told to be in the home folder."""
    old = activate(tmp_path / "old")
    (old / ".config/kdeglobals").write_text("[KDE]\nWallpaper=/usr/share/a.png\n")
    path = tmp_path / "b.keepsake.tar.gz"
    with monkeypatch.context() as patch:
        patch.setattr(Path, "home", lambda: Path("/"))
        assert cli.main(["save", "--no-files", str(path)]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    assert cli.main(["restore", "--yes", str(path)]) == cli.EXIT_OK
    assert "Wallpaper=/usr/share/a.png" in (new / ".config/kdeglobals").read_text()
