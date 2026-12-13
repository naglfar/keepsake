import json
import sqlite3
from pathlib import Path

import pytest

from keepsake import cli, favourites, plasma, session

OLD_ACTIVITY = "aaaaaaaa-0000-0000-0000-000000000001"
NEW_ACTIVITY = "bbbbbbbb-0000-0000-0000-000000000002"

LAYOUT = """\
[Containments][1]
activityId={activity}
location=0
plugin=org.kde.plasma.folder

[Containments][2]
location=4
plugin=org.kde.panel

[Containments][2][Applets][3]
plugin=org.kde.plasma.kickoff

[Containments][2][Applets][3][Configuration][General]
favoritesPortedToKAstats=true
"""


def make_home(root: Path, activity: str, links: list[tuple[str, str, str]]) -> Path:
    config = root / ".config"
    config.mkdir(parents=True)
    (config / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
        LAYOUT.format(activity=activity)
    )
    (config / "kactivitymanagerdrc").write_text(
        f"[activities]\n{activity}=Default\n\n[main]\ncurrentActivity={activity}\n"
    )
    (config / "kactivitymanagerd-statsrc").write_text(
        f"[Favorites-org.kde.plasma.kickoff.favorites.instance-3-{activity}]\n"
        "ordering=applications:org.kde.kate.desktop,applications:org.kde.konsole.desktop\n\n"
        "[Favorites-org.kde.plasma.kickoff.favorites.instance-3-global]\n"
        "ordering=applications:org.kde.kate.desktop\n\n"
        "[Other]\nkept=yes\n"
    )
    folder = root / ".local/share/kactivitymanagerd/resources"
    folder.mkdir(parents=True)
    connection = sqlite3.connect(folder / "database")
    connection.execute(
        "CREATE TABLE ResourceLink (usedActivity TEXT, initiatingAgent TEXT, "
        "targettedResource TEXT, PRIMARY KEY(usedActivity, initiatingAgent, targettedResource))"
    )
    connection.executemany("INSERT INTO ResourceLink VALUES (?, ?, ?)", links)
    connection.commit()
    connection.close()
    return root


def use(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(home / "system"))


APPS = "org.kde.plasma.favorites.applications"


@pytest.fixture
def archive(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = make_home(
        tmp_path / "old",
        OLD_ACTIVITY,
        [
            (":global", APPS, "applications:org.kde.kate.desktop"),
            (OLD_ACTIVITY, APPS, "applications:org.kde.konsole.desktop"),
            (":global", "org.kde.plasma.kickoff", "something else"),
        ],
    )
    use(monkeypatch, old)
    args = ["save", "-c", "panels", "-c", "favourites", str(tmp_path / "backup")]
    assert cli.main(args) == cli.EXIT_OK
    return tmp_path / "backup.keepsake.tar.gz"


def test_only_favourite_links_are_read(tmp_path):
    home = make_home(
        tmp_path, OLD_ACTIVITY, [(":global", APPS, "a"), (":global", "org.kde.other", "b")]
    )
    assert favourites.read(home / ".local/share") == [favourites.Link(APPS, "a")]
    assert favourites.read(tmp_path / "nowhere") is None


def test_favourites_are_restored_with_activities_mapped(archive, tmp_path, monkeypatch, capsys):
    new = make_home(
        tmp_path / "new",
        NEW_ACTIVITY,
        [
            (":global", APPS, "applications:org.kde.kate.desktop"),
            (":global", APPS, "applications:org.kde.discover.desktop"),
        ],
    )
    use(monkeypatch, new)
    calls = []
    monkeypatch.setattr(session, "call", lambda *args: calls.append(args[3:]) or True)

    capsys.readouterr()
    assert cli.main(["restore", str(archive), "-n", "--json"]) == cli.EXIT_OK
    planned = json.loads(capsys.readouterr().out)["favourites"]
    assert planned["unchanged"] == 1
    assert [x["resource"] for x in planned["add"]] == ["applications:org.kde.konsole.desktop"]
    assert planned["add"][0]["activity"] == NEW_ACTIVITY
    assert [x["resource"] for x in planned["remove"]] == ["applications:org.kde.discover.desktop"]

    assert cli.main(["restore", str(archive), "--yes", "--no-reload"]) == cli.EXIT_OK
    assert calls == [
        (
            "UnlinkResourceFromActivity",
            "sss",
            APPS,
            "applications:org.kde.discover.desktop",
            ":global",
        ),
        (
            "LinkResourceToActivity",
            "sss",
            APPS,
            "applications:org.kde.konsole.desktop",
            NEW_ACTIVITY,
        ),
    ]
    # The order of each launcher follows, with the activity in the group name mapped.
    stats = (new / ".config/kactivitymanagerd-statsrc").read_text()
    assert f"instance-3-{NEW_ACTIVITY}]" in stats
    assert OLD_ACTIVITY not in stats
    assert "[Other]\nkept=yes" in stats
    backups = list((new / ".local/state/keepsake/backups").iterdir())
    logged = json.loads((backups[0] / "favourites.json").read_text())
    assert len(logged["added"]) == 1 and len(logged["removed"]) == 1


def test_missing_favourite_apps_are_listed(archive, tmp_path, monkeypatch, capsys):
    use(monkeypatch, make_home(tmp_path / "new", NEW_ACTIVITY, []))
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "-n", "--json"]) == cli.EXIT_OK
    missing = {m["app"]: m["places"] for m in json.loads(capsys.readouterr().out)["missing_apps"]}
    assert missing == {
        "org.kde.kate.desktop": ["favourites"],
        "org.kde.konsole.desktop": ["favourites"],
    }


def test_favourites_without_panels(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = make_home(tmp_path / "old", OLD_ACTIVITY, [(":global", APPS, "applications:a.desktop")])
    use(monkeypatch, old)
    assert cli.main(["save", "-c", "favourites", str(tmp_path / "fav")]) == cli.EXIT_OK
    use(monkeypatch, make_home(tmp_path / "new", NEW_ACTIVITY, []))
    capsys.readouterr()
    archive = str(tmp_path / "fav.keepsake.tar.gz")
    assert cli.main(["restore", archive, "-n", "--json"]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert [x["resource"] for x in report["favourites"]["add"]] == ["applications:a.desktop"]
    assert {c["file"] for c in report["config"]} == {"kactivitymanagerd-statsrc"}
    # The layout is not restored, so the favourite is the only launcher checked.
    assert [m["places"] for m in report["missing_apps"]] == [["favourites"]]
