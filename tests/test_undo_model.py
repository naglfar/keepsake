"""Restore and undo as a whole: whatever happens, nothing the user had is lost.

The other tests each check one case. Here a small home goes through restores, undos and
changes by the user, with a failure put in at every place where something is written, and
the same few rules have to hold each time.

By default only some of the failures and a few random sequences are tried. All of them, and
as many sequences as given, take minutes: ``KEEPSAKE_TEST_MODEL=500 uv run pytest
tests/test_undo_model.py``."""

import json
import os
import random
import shutil
import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pytest
from shortcut_service import ShortcutService

from keepsake import (
    apply,
    backup_folder,
    cli,
    disk,
    favorites,
    migrations,
    operations,
    session,
    undo,
)

SEQUENCES = int(os.environ.get("KEEPSAKE_TEST_MODEL", "0"))

Tree = dict[str, tuple]
"""What is in the home: path → ("folder",), ("link", target) or ("file", content)."""

FAVORITES = "(launcher favorites)"
SHORTCUTS = "(shortcuts in the session)"
KWINRC = ("file", "linked inside home", "linked outside home")
"""How the settings file the restore changes is kept."""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def favorite(name: str) -> favorites.Link:
    return favorites.Link("org.kde.plasma.favorites.applications", f"applications:{name}")


class World:
    """A home folder with one file for each way a restore can treat it, and a folder outside
    of it that settings may be linked to."""

    def __init__(self, base: Path, monkeypatch, activate, kwinrc: str = "file") -> None:
        self.monkeypatch = monkeypatch
        self.home = home = activate(base / "home")
        self.outside = base / "outside"
        self.outside.mkdir()
        self.config, self.data = home / ".config", home / ".local/share"
        self.state = home / ".local/state"
        self.added: Tree = {}
        """What the user has added: undo must leave it as it is."""
        self.linked: Tree = {}
        """Settings files the user has made a link: undo must write through it, unless it
        takes the file away altogether."""
        self.written = 0

        place = {
            "file": self.config,
            "linked inside home": home / "dotfiles",
            "linked outside home": self.outside,
        }[kwinrc]
        write(place / "kwinrc", "[Windows]\nFocusPolicy=ClickToFocus\n")
        if place != self.config:
            (self.config / "kwinrc").symlink_to(place / "kwinrc")
        write(self.data / "color-schemes/A.colors", "[General]\nName=A before\n")
        write(self.data / "color-schemes/Own.colors", "[General]\nName=Own\n")
        self.favorites = {favorite("kate"), favorite("discover")}
        self._add_update_script()
        write(self.config / "kglobalshortcutsrc", "[kwin]\nExpose=Meta+E,Meta+F9,Expose\n")
        keys = {("kwin", "Expose"): "Meta+F9", ("kwin", "Overview"): "Meta+X"}
        self.service = ShortcutService(monkeypatch, self.config, keys)
        self.service.write()
        for name, value in {
            "read": lambda _data_home: list(self.favorites),
            "link": lambda link: self.favorites.add(link) or True,
            "unlink": lambda link: self.favorites.discard(link) or True,
        }.items():
            monkeypatch.setattr(favorites, name, value)

    def _add_update_script(self) -> None:
        """A Script= line the backup missed, which does all a script may do to files no
        File= line names: change, delete and create them, and put one in a link's place."""
        write(self.config / "kconf_updaterc", "[kwin.upd]\ndone=a,b\n")
        write(
            self.home / "system/kconf_update/kwin.upd",
            "Version=6\nId=b\nFile=kwinrc\nScript=kwin-b,sh\n",
        )
        for name in ("changed", "deleted", "untouched"):
            write(self.config / f"{name}rc", f"[General]\n{name}=before\n")
        write(self.home / "dotfiles/linkedrc", "[General]\nlinked=before\n")
        (self.config / "linkedrc").symlink_to("../dotfiles/linkedrc")

        def replay(_missed) -> list[str]:
            write(self.config / "changedrc", "[General]\nchanged=by the script\n")
            (self.config / "deletedrc").unlink(missing_ok=True)
            write(self.config / "createdrc", "created")
            write(self.state / "createdstaterc", "created")
            write(self.config / "new", "in place of the link")
            (self.config / "new").rename(self.config / "linkedrc")
            return []

        self.monkeypatch.setattr(migrations, "replay", replay)

    def run(self, *args: object) -> int:
        return cli.main([*map(str, args), "--yes"])

    def backups(self) -> list[Path]:
        return backup_folder.backups(self.state)

    def tree(self) -> Tree:
        """All there is now, but for Keepsake's own backups."""
        found: Tree = {FAVORITES: tuple(sorted(link.resource for link in self.favorites))}
        found[SHORTCUTS] = tuple(f"{a[1]}: {self.service.now(*a)}" for a in self.service.keys)
        found |= {p: what for p, what in self._walk() if "/state/keepsake" not in p}
        return found

    def _walk(self) -> Iterator[tuple[str, tuple]]:
        for top in (self.home, self.outside):
            for current, folders, names in os.walk(top):
                for path in (os.path.join(current, name) for name in folders + names):
                    if os.path.islink(path):
                        yield path, ("link", os.readlink(path))
                    elif os.path.isdir(path):
                        yield path, ("folder",)
                    else:
                        yield path, ("file", Path(path).read_text())

    def lost(self, before: Tree) -> list[str]:
        """What was there before and is nowhere now, neither in place nor in a backup."""
        now = {(os.path.basename(p) if w[0] == "link" else "", w) for p, w in self._walk()}
        return [
            path
            for path, what in before.items()
            if what[0] in ("file", "link")
            and (os.path.basename(path) if what[0] == "link" else "", what) not in now
        ]

    # -- the user -------------------------------------------------------------------------

    def text(self) -> str:
        self.written += 1
        return f"by the user, {self.written}"

    def add(self, path: Path) -> None:
        write(path, self.text())
        self.added[str(path)] = ("file", path.read_text())

    def move_and_link(self, path: Path, folder: Path) -> None:
        """Keep a settings file in ``folder``, linked from where it was."""
        if not path.is_symlink() and not os.path.lexists(folder / path.name):
            folder.mkdir(exist_ok=True)
            path.rename(folder / path.name)
            path.symlink_to(folder / path.name)
            self.linked[str(path)] = ("link", str(folder / path.name))


@pytest.fixture
def saved(tmp_path, activate, monkeypatch) -> Path:
    """The backup that is restored: it changes, creates and takes over something of each."""
    old = activate(tmp_path / "old")
    write(old / ".config/kwinrc", "[Windows]\nFocusPolicy=FocusFollowsMouse\n")
    write(old / ".config/kwinrulesrc", "[1]\nDescription=rule\n")
    write(old / ".config/kconf_updaterc", "[kwin.upd]\ndone=a\n")
    # A key that Overview has here, as if by a newer default.
    write(old / ".config/kglobalshortcutsrc", "[kwin]\nExpose=Meta+X,Meta+F9,Expose\n")
    for name in "AB":
        write(old / f".local/share/color-schemes/{name}.colors", f"[General]\nName={name}\n")
    write(old / ".local/share/aurorae/themes/T/x.svg", "x")
    write(old / ".local/share/aurorae/themes/T/sub/y.svg", "y")
    links = [favorite("kate"), favorite("konsole")]
    monkeypatch.setattr(favorites, "read", lambda _data_home: links)
    chosen = ["-c", "window-management", "-c", "appearance", "-c", "favorites", "-c", "shortcuts"]
    assert cli.main(["save", *chosen, str(tmp_path / "b")]) == cli.EXIT_OK
    return tmp_path / "b.keepsake.tar.gz"


# -- failures -----------------------------------------------------------------------------

PLACES: dict[str, tuple[object, str]] = {
    "write": (disk, "atomic_write"),
    "write settings": (apply, "_write_config"),
    "write data": (apply, "_write_data"),
    "write log": (backup_folder, "write_log"),
    "copy": (shutil, "copy2"),
    "rename": (os, "rename"),
    "replace": (os, "replace"),
    "symlink": (os, "symlink"),
    "unlink": (Path, "unlink"),
    "put back": (undo, "_put_back"),
    "take away": (undo, "_move_into"),
    "link favorite": (favorites, "link"),
    "unlink favorite": (favorites, "unlink"),
    "update scripts": (migrations, "replay"),
    "set shortcut": (session, "call"),
}
"""Where a restore or an undo may fail or be interrupted."""


def full_disk() -> None:
    raise OSError(28, "No space left on device")


ERRORS: dict[str, Callable[[], None]] = {
    "full disk": full_disk,
    # The signal, not its exception: Keepsake holds it back where it must not be stopped.
    "Ctrl+C": lambda: signal.raise_signal(signal.SIGINT),
}

Failure = tuple[str, int, str, str]
"""Place, number of the call there, "before" or "after" it, error."""


BEYOND_UNDO = {
    ("restore", "write", "full disk"): "no room to record what was done just before",
    ("restore", "write log", "full disk"): "no room to record what was done just before",
    ("restore", "replace", "full disk"): "no room to record what was done just before",
}
"""Stage, place and error after which undo does not get all the way back: what update scripts
made, or favorites that were changed, may stay. Nothing is lost then either."""


@contextmanager
def failing(monkeypatch, failure: Failure | None) -> Iterator[dict[str, int]]:
    """Let the failure happen in the block. Gives the calls counted at each place; "failed"
    is among them once it has happened."""
    calls: dict[str, int] = {}

    def watched(place: str, function: Callable) -> Callable:
        def call(*args, **kwargs):
            number = calls.get(place, 0)
            calls[place] = number + 1
            when = failure[2] if failure and (place, number) == failure[:2] else ""
            if when == "before":
                calls["failed"] = 1
                ERRORS[failure[3]]()
            result = function(*args, **kwargs)
            if when == "after":
                calls["failed"] = 1
                ERRORS[failure[3]]()
            return result

        return call

    with monkeypatch.context() as patched:
        for place, (owner, name) in PLACES.items():
            patched.setattr(owner, name, watched(place, getattr(owner, name)))
        yield calls


def unnamed(report: dict, before: Tree, after: Tree) -> list[str]:
    """What an undo changed without having named it in its dry run."""
    named = {*report["put_back"], *report["remove"]}
    named |= {os.path.realpath(p) for p in report["put_back"]}
    if report["favorites"]:
        named.add(FAVORITES)
    if any(p.endswith("/kglobalshortcutsrc") for p in named):
        named.add(SHORTCUTS)
    return [
        path
        for path in {*before, *after}
        if before.get(path) != after.get(path)
        and path not in named
        and not any(path.startswith(f"{removed}/") for removed in report["remove"])
        # A folder made again for a file that is put back.
        and not (after.get(path) == ("folder",) and any(p.startswith(f"{path}/") for p in named))
    ]


def differences(wanted: Tree, found: Tree) -> str:
    return "; ".join(
        f"{path}: {wanted.get(path)} is {found.get(path)}"
        for path in sorted({*wanted, *found})
        if wanted.get(path) != found.get(path)
    )


@pytest.mark.parametrize("stage", ["restore", "undo", "undo of the undo"])
@pytest.mark.parametrize("kwinrc", KWINRC)
def test_undo_gets_back_from_any_failure(
    saved, tmp_path, activate, monkeypatch, capsys, kwinrc, stage
):
    """A restore that stops is taken back by undo; an undo that stops is finished by it."""

    def prepared(name: str) -> tuple[World, Tree]:
        """A world right before ``stage``, and how it has to look after the undo."""
        world = World(tmp_path / name, monkeypatch, activate, kwinrc)
        wanted = world.tree()
        if stage != "restore":
            assert world.run("restore", saved) == cli.EXIT_OK
        if stage == "undo of the undo":
            wanted = world.tree()
            assert world.run("undo") == cli.EXIT_OK
        return world, wanted

    command = ("restore", saved) if stage == "restore" else ("undo",)
    world, _ = prepared("counted")
    with failing(monkeypatch, None) as calls:
        assert world.run(*command) == cli.EXIT_OK
    failures = [
        (place, number, when, error)
        for place, count in calls.items()
        for number in range(count)
        for when in ("before", "after")
        for error in ERRORS
        if (stage.split()[0], place, error) not in BEYOND_UNDO
    ]
    if not SEQUENCES:
        failures = random.Random(f"{kwinrc} {stage}").sample(failures, 12)
    problems = []
    for index, failure in enumerate(failures):
        world, wanted = prepared(str(index))
        before = world.tree()
        with failing(monkeypatch, failure):
            code = world.run(*command)
        lost = world.lost(before)
        middle = world.tree()
        # Some failures do not matter: an undo that was done all the same is finished.
        if stage == "restore" or code != cli.EXIT_OK:
            world.run("undo")
        lost += world.lost(middle)
        if lost or world.tree() != wanted:
            problems.append(f"{failure}: lost {lost}; {differences(wanted, world.tree())}")
        elif stage != "restore":
            # Both together are one undo, which another one takes back.
            world.run("undo")
            back = world.tree()
            if ("restore", failure[0], failure[3]) in BEYOND_UNDO:
                back[FAVORITES] = before[FAVORITES]  # not recorded, for want of room
            if back != before:
                problems.append(f"{failure}, then back: {differences(before, back)}")
    capsys.readouterr()
    assert not problems, "\n".join(problems)


# -- random sequences ---------------------------------------------------------------------


def user_does_something(world: World, chance: random.Random) -> str:
    tree = world.tree()
    files = [p for p, what in tree.items() if what[0] == "file" and "/system/" not in p]
    files = [p for p in files if not p.endswith("/kglobalshortcutsrc")]  # the session's
    actions = ["add", "add", "edit", "delete", "move and link", "replace link", "log in"]
    action = chance.choice(actions)
    path = Path(chance.choice(sorted(files)))
    if action == "log in":
        world.service.log_in()
    elif action == "add":
        folders = [p for p, what in tree.items() if what[0] == "folder" and "/system" not in p]
        path = Path(chance.choice(sorted(folders)), chance.choice(["", "sub"]), world.text())
        world.add(path)
    elif action == "edit":
        path.write_text(world.text())
        world.added.pop(str(path), None)
    elif action == "delete":
        path.unlink()
        world.added.pop(str(path), None)
    elif action == "move and link":
        path = chance.choice([world.config / "kwinrc", world.config / "changedrc"])
        if path.is_file():
            world.move_and_link(path, chance.choice([world.home / "dotfiles", world.outside]))
    else:
        links = [p for p, what in tree.items() if what[0] == "link" and os.path.isfile(p)]
        if links:
            path = Path(chance.choice(sorted(links)))
            text = path.read_text()
            path.unlink()
            path.write_text(text)
            world.linked.pop(str(path), None)
    return f"{action} {path}"


@pytest.mark.parametrize("seed", range(SEQUENCES or 20))
def test_any_sequence_keeps_the_rules(saved, tmp_path, activate, monkeypatch, capsys, seed):
    chance = random.Random(seed)
    world = World(tmp_path / "world", monkeypatch, activate, chance.choice(KWINRC))
    done: list[str] = []
    undoable: tuple[Path, Tree] | None = None
    """The backup of a step that ran to its end just now, and how it was before."""
    stopped: tuple[str, Tree] | None = None
    """What an undo that stopped just now was undoing, and how it was before: the next one
    finishes it, and both are undone as one."""
    for _ in range(12):
        if chance.random() < 0.45:
            done.append(user_does_something(world, chance))
            undoable = stopped = None
            continue
        named = chance.choice([*world.backups(), None]) if chance.random() < 0.3 else None
        command = chance.choice([("restore", saved), ("undo", named) if named else ("undo",)])
        failure = None
        if chance.random() < 0.3:
            stage = "restore" if command[0] == "restore" else "undo"
            places = [(p, e) for p in PLACES for e in ERRORS if (stage, p, e) not in BEYOND_UNDO]
            place, error = chance.choice(places)
            failure = (place, chance.randrange(8), chance.choice(["before", "after"]), error)
        capsys.readouterr()
        cli.main([*map(str, command), "--dry-run", "--json"])
        report = json.loads(capsys.readouterr().out or "{}")
        before, backups = world.tree(), len(world.backups())
        with failing(monkeypatch, failure) as calls:
            code = world.run(*command)
        after = world.tree()
        failed = "failed" in calls
        made_one = len(world.backups()) > backups
        done.append(f"{command} {failure if failed else ''} → {code}")
        story = "\n".join(done)

        assert world.lost(before) == [], story
        assert {p: after.get(p) for p in world.added} == world.added, story
        if failed or code != cli.EXIT_OK:
            undoable = None
            if command[0] == "undo" and code != cli.EXIT_OK and made_one:
                same = stopped is not None and stopped[0] == report["folder"]
                stopped = stopped if same else (report["folder"], before)
            else:
                stopped = None
            continue
        if command[0] == "undo":
            assert unnamed(report, before, after) == [], story
            world.linked = {p: w for p, w in world.linked.items() if p not in report["remove"]}
            assert {p: after.get(p) for p in world.linked} == world.linked, story
            if undoable is not None and report["folder"] == str(undoable[0]):
                assert differences(undoable[1], after) == "", story
        undoable = (world.backups()[-1], before) if made_one else None
        if made_one and undo._finished(world.backups()[-1]):
            # With what the user did in between, how it was before is no single state.
            undoable = (world.backups()[-1], stopped[1]) if stopped is not None else None
        stopped = None


def test_the_dry_run_report_is_the_plan(saved, tmp_path, activate, monkeypatch):
    """The rules above rest on it: the report names what the undo then does."""
    world = World(tmp_path / "world", monkeypatch, activate)
    assert world.run("restore", saved) == cli.EXIT_OK
    plan = undo.plan_latest_undo(world.state, world.home)
    assert plan is not None
    report = operations.undo_report(plan)
    assert str(world.config / "kwinrc") in report["put_back"]
    assert str(world.data / "aurorae") in report["remove"]
    assert report["favorites"] is not None


def test_an_undo_cut_off_in_the_second_of_the_run_before(saved, tmp_path, activate, monkeypatch):
    """It must not count as that one having stopped, which has the name it would have had."""
    seconds = iter([1, 2, 2, 3, 4])

    class Clock:
        @staticmethod
        def now() -> datetime:
            return datetime(2026, 12, 25, 12, 0, next(seconds))

    monkeypatch.setattr(backup_folder, "datetime", Clock)
    world = World(tmp_path / "one", monkeypatch, activate)
    assert world.run("restore", saved) == cli.EXIT_OK
    restored = world.tree()
    assert world.run("undo") == cli.EXIT_OK
    with failing(monkeypatch, ("write", 0, "after", "Ctrl+C")):
        assert world.run("undo") != cli.EXIT_OK
    world.run("undo")
    assert differences(restored, world.tree()) == ""
