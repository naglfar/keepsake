from keepsake import favorites, operations, views
from keepsake.favorite_names import FavoriteNames
from keepsake.named_files import Shown

ACTIVITY = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"


def group(end: str) -> tuple[str, ...]:
    return (f"Favorites-org.kde.plasma.kickoff.favorites.instance-3-{end}",)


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
        "Application launcher #3, all activities", "Order", "Kate, gone.desktop"
    )
    assert launcher(ACTIVITY) == "Application launcher #3, activity Work"
    assert launcher(OTHER) == "Application launcher #3, another activity"
    assert names.order(("Something",), "ordering", value) == Shown()
    assert names.order(group("global"), "other", value) == Shown()


def test_the_page_lists_the_favorites_first_and_by_name(tmp_path, monkeypatch):
    data, config = a_home(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    (config / favorites.STATS).write_text(
        f"[{group('global')[0]}]\nordering=applications:org.kde.kate.desktop\n"
    )
    agent = favorites.AGENT_PREFIX + "applications"
    links = [
        favorites.Link(agent, f"applications:{app}.desktop") for app in ("zoo", "org.kde.kate")
    ]
    monkeypatch.setattr(favorites, "read", lambda _data_home: links)
    job = operations.prepare_save(["favorites"])
    rows = views.system_entries(job, None, None, "favorites")["rows"]
    assert [(r["key"], r["value"], r.get("file")) for r in rows] == [
        ("Kate", None, "org.kde.kate.desktop"),
        ("zoo.desktop", None, ""),
        ("Order", "Kate", None),
    ]
    # Found by either name.
    assert "kate" in rows[0]["search"]
    assert "org.kde.kate.desktop" in rows[0]["search"]
    # The heading of a setting opens its file; a favorite is in no file to open.
    assert [(r["url"], r["place"]) for r in rows] == [
        ("", ""),
        ("", ""),
        ((config / favorites.STATS).as_uri(), f"~/.config/{favorites.STATS}"),
    ]
    assert rows[2]["place"] in rows[2]["section"]
