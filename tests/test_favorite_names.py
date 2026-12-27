from keepsake import favorites, operations, views
from keepsake.favorite_names import FavoriteNames
from keepsake.kconfig import KConfigFile
from keepsake.layout import LAYOUT
from keepsake.named_files import Shown

ACTIVITY = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"


def group(end: str, number: int = 3) -> tuple[str, ...]:
    return (f"Favorites-org.kde.plasma.kickoff.favorites.instance-{number}-{end}",)


def a_layout(**plugins: str) -> str:
    """With a widget for each number, as in ``n3="org.kde.plasma.kickoff"``."""
    return "".join(
        f"[Containments][1][Applets][{number[1:]}]\nplugin={plugin}\n\n"
        for number, plugin in plugins.items()
    )


def a_home(tmp_path):
    """The data and the config folder of a home with Kate and one activity."""
    data, config = tmp_path / ".local/share", tmp_path / ".config"
    (data / "applications").mkdir(parents=True)
    config.mkdir()
    (data / "applications/org.kde.kate.desktop").write_text("[Desktop Entry]\nName=Kate\n")
    (config / "kactivitymanagerdrc").write_text(f"[activities]\n{ACTIVITY}=Work\n")
    return data, config


def test_a_favorite_has_the_name_of_its_application(tmp_path):
    data, config = a_home(tmp_path)
    names = FavoriteNames([data], config)
    kate = ("Kate", "org.kde.kate.desktop")
    assert names.app("applications:org.kde.kate.desktop") == kate
    assert names.app("org.kde.kate.desktop") == kate
    # Not installed here: there is only the file to show, once.
    assert names.app("applications:gone.desktop") == ("gone.desktop", "")


def test_a_favorite_can_be_a_file(tmp_path):
    data, config = a_home(tmp_path)
    names = FavoriteNames([data], config)
    kate = data / "applications/org.kde.kate.desktop"
    assert names.app(f"file://{kate}") == ("Kate", str(kate))
    assert names.app("file:///srv/my%20notes.txt") == ("my notes.txt", "/srv/my notes.txt")
    assert names.app("file:///nowhere/a.desktop") == ("a.desktop", "/nowhere/a.desktop")


def test_the_order_names_launcher_activity_and_applications(tmp_path):
    names = FavoriteNames([a_home(tmp_path)[0]], tmp_path / ".config")
    value = "applications:org.kde.kate.desktop,applications:gone.desktop"

    def launcher(end: str) -> str | None:
        return names.order(group(end), "ordering", value).group

    assert names.order(group("global"), "ordering", value) == Shown(
        "Application Launcher #3, all activities", "Order", "Kate, gone.desktop"
    )
    assert launcher(ACTIVITY) == "Application Launcher #3, activity Work"
    assert launcher(OTHER) == "Application Launcher #3, another activity"
    assert names.order(("Something",), "ordering", value) == Shown()
    assert names.order(group("global"), "other", value) == Shown()


def test_the_order_has_the_name_of_its_launcher(tmp_path):
    data, config = a_home(tmp_path)
    widget = data / "plasma/plasmoids/com.example.menu"
    widget.mkdir(parents=True)
    (widget / "metadata.json").write_text('{"KPlugin": {"Id": "com.example.menu", "Name": "Mine"}}')
    (config / LAYOUT).write_text(
        a_layout(n3="org.kde.plasma.kicker", n4="com.example.menu", n5="com.example.gone")
    )

    def shown(number: int, names: FavoriteNames) -> tuple[str | None, bool]:
        found = names.order(group("global", number), "ordering", "")
        return found.group, found.last

    here = FavoriteNames([data], config)
    assert shown(3, here) == ("Application Menu #3, all activities", False)
    assert shown(4, here) == ("Mine #4, all activities", False)
    assert shown(5, here) == ("com.example.gone #5, all activities", False)
    # Plasma keeps the order of a launcher that was removed.
    assert shown(6, here) == ("Application launcher #6 (not in use), all activities", True)
    # A restore brings another layout, with numbers of its own.
    restored = KConfigFile.parse(a_layout(n6="org.kde.plasma.kickoff").encode())
    there = FavoriteNames([data], config, restored)
    assert shown(6, there) == ("Application Launcher #6, all activities", False)
    assert shown(3, there)[1]


def test_launchers_leave_out_what_is_not_installed(tmp_path):
    data, config = a_home(tmp_path)
    names = FavoriteNames([data], config)
    kate = data / "applications/org.kde.kate.desktop"
    for there in ("org.kde.kate.desktop", "preferred://browser", f"file://{kate}"):
        assert names.installed(there)
    for gone in ("applications:gone.desktop", "file:///nowhere/a.desktop"):
        assert not names.installed(gone)


def test_the_page_lists_the_favorites_first_and_by_name(tmp_path, monkeypatch):
    data, config = a_home(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    (config / favorites.STATS).write_text(
        f"[{group('global', 2)[0]}]\nordering=applications:zoo.desktop\n\n"
        f"[{group('global')[0]}]\nordering=applications:org.kde.kate.desktop\n"
    )
    (config / LAYOUT).write_text(a_layout(n3="org.kde.plasma.kickoff"))
    agent = favorites.AGENT_PREFIX + "applications"
    links = [
        favorites.Link(agent, f"applications:{app}.desktop") for app in ("a.gone", "org.kde.kate")
    ]
    monkeypatch.setattr(favorites, "read", lambda _data_home: links)
    job = operations.prepare_save(["favorites"])
    rows = views.system_entries(job, None, None, "favorites")["rows"]
    assert [(r["key"], r["value"], r.get("file")) for r in rows] == [
        ("Kate", None, "org.kde.kate.desktop"),
        ("a.gone.desktop", None, ""),
        ("Order", "Kate", None),
        ("Order", "zoo.desktop", None),
    ]
    assert [r["section"].split("  ")[0] for r in rows] == [
        "Favorites",
        "Favorites whose application is missing",
        "Application Launcher #3, all activities",
        "Application launcher #2 (not in use), all activities",
    ]
    # Found by either name.
    assert "kate" in rows[0]["search"]
    assert "org.kde.kate.desktop" in rows[0]["search"]
    # The heading of a setting opens its file; a favorite is in no file to open.
    assert [(r["url"], r["place"]) for r in rows[:3]] == [
        ("", ""),
        ("", ""),
        ((config / favorites.STATS).as_uri(), f"~/.config/{favorites.STATS}"),
    ]
    assert rows[2]["place"] in rows[2]["section"]


def test_a_plan_names_launchers_by_the_layout_they_are_in(tmp_path, monkeypatch):
    data, config = a_home(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    (config / LAYOUT).write_text(a_layout(n3="org.kde.plasma.kickoff"))
    new = KConfigFile.parse(
        a_layout(n3="org.kde.plasma.weather", n4="org.kde.plasma.kicker").encode()
    )

    def change(number: int, before: str | None, after: str | None) -> dict:
        place = {"group": list(group("global", number)), "key": "ordering", "note": None}
        return {**place, "from": before, "to": after}

    changes = [change(3, "a.desktop", None), change(4, None, "a.desktop")]
    views.name_special({"config": [{"file": favorites.STATS, "changes": changes}]}, [data], new)
    assert [(c["group_name"], c["last"]) for c in changes] == [
        ("Application Launcher #3, all activities", False),
        ("Application Menu #4, all activities", False),
    ]
