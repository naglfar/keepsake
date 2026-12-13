import json
import tarfile
from pathlib import Path

import pytest

from keepsake import cli, plasma, store

REGISTRY = """\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE khotnewstuff3>
<hotnewstuffregistry>
 <stuff category="132">
  <name>Tela-icon-theme</name>
  <providerid>https://api.kde-look.org/ocs/v1/</providerid>
  <id>1279924</id>
  <version>2023</version>
  <installedfile>{home}/.local/share/icons/Tela-green/*</installedfile>
 </stuff>
 <stuff category="132">
  <name>Tela-icon-theme</name>
  <providerid>api.kde-look.org</providerid>
  <id>1279924</id>
  <installedfile>{home}/.local/share/icons/Tela-green-dark/*</installedfile>
 </stuff>
 <stuff category="132">
  <name>Removed long ago</name>
  <providerid>api.kde-look.org</providerid>
  <id>42</id>
  <installedfile>{home}/.local/share/icons/Gone/*</installedfile>
 </stuff>
</hotnewstuffregistry>
"""

COLORS = """\
<?xml version="1.0" encoding="UTF-8"?>
<hotnewstuffregistry>
 <stuff>
  <name>Sweet KDE</name>
  <providerid>api.kde-look.org</providerid>
  <id>1294011</id>
  <installedfile>{home}/.local/share/color-schemes/Sweet.colors</installedfile>
 </stuff>
</hotnewstuffregistry>
"""


def make_home(root: Path, *, store_items: bool) -> Path:
    data = root / ".local/share"
    (root / ".config").mkdir(parents=True)
    (root / ".config/kdeglobals").write_text("[General]\nColorScheme=Sweet\n")
    (root / ".config/kglobalshortcutsrc").write_text("[kwin]\nExpose=Meta+W\n")
    for theme in ("Mine", "Tela-green", "Tela-green-dark"):
        (data / "icons" / theme).mkdir(parents=True)
        (data / "icons" / theme / "index.theme").write_text(f"[Icon Theme]\nName={theme}\n")
    (data / "color-schemes").mkdir()
    (data / "color-schemes/Sweet.colors").write_text("[General]\nName=Sweet\n")
    if store_items:
        (data / "knewstuff3").mkdir()
        (data / "knewstuff3/icons.knsregistry").write_text(REGISTRY.format(home=root))
        (data / "knewstuff3/colorschemes.knsregistry").write_text(COLORS.format(home=root))
    return root


def use(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(home / "none"))


@pytest.fixture
def old(tmp_path, monkeypatch):
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    home = make_home(tmp_path / "old", store_items=True)
    use(monkeypatch, home)
    return home


def test_registry_is_read(old):
    items = store.installed(old / ".local/share", old)
    assert [(i.knsrc, i.id, i.name) for i in items] == [
        ("colorschemes.knsrc", "1294011", "Sweet KDE"),
        ("icons.knsrc", "1279924", "Tela-icon-theme"),
    ]
    tela = items[1]
    # Both installations of the same entry are merged; the stale entry is left out.
    assert tela.installed == (".local/share/icons/Tela-green", ".local/share/icons/Tela-green-dark")
    assert tela.url == "kns://icons.knsrc/api.kde-look.org/1279924"
    assert store.data_paths(items, old / ".local/share", old) == {
        "color-schemes/Sweet.colors",
        "icons/Tela-green",
        "icons/Tela-green-dark",
    }


def save(tmp_path: Path, *args: str) -> Path:
    assert cli.main(["save", "-c", "appearance", str(tmp_path / "backup"), *args]) == cli.EXIT_OK
    return tmp_path / "backup.keepsake.tar.gz"


def test_store_files_are_left_out(old, tmp_path):
    archive = save(tmp_path)
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        recorded = json.load(tar.extractfile("store.json"))
    assert "categories/appearance/data/icons/Mine/index.theme" in names
    assert not any("Tela" in n or "Sweet.colors" in n for n in names)
    assert {r["id"] for r in recorded} == {"1294011", "1279924"}


def test_bundle_store_keeps_the_files(old, tmp_path):
    archive = save(tmp_path, "--bundle-store")
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        recorded = json.load(tar.extractfile("store.json"))
    assert "categories/appearance/data/icons/Tela-green/index.theme" in names
    assert "categories/appearance/data/color-schemes/Sweet.colors" in names
    assert len(recorded) == 2


def plan_store(capsys, archive: Path, *args: str) -> dict[str, str]:
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "--dry-run", "--json", *args]) == cli.EXIT_OK
    return {e["name"]: e["status"] for e in json.loads(capsys.readouterr().out)["store"]}


def test_restore_lists_missing_entries(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path)
    use(monkeypatch, make_home(tmp_path / "new", store_items=False))
    assert plan_store(capsys, archive) == {"Sweet KDE": "missing", "Tela-icon-theme": "missing"}

    assert cli.main(["restore", str(archive), "--yes", "--no-reload"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Tela-icon-theme: kns://icons.knsrc/api.kde-look.org/1279924" in out
    # The theme's files were never in the archive, so nothing of it was written.
    assert (
        not (tmp_path / "new/.local/share/icons/Tela-green/index.theme")
        .read_text()
        .count("Tela-green-old")
    )


def test_installed_entries_are_recognised(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path)
    use(monkeypatch, make_home(tmp_path / "new", store_items=True))
    assert set(plan_store(capsys, archive).values()) == {"installed"}


def test_bundled_entries_come_from_the_archive(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path, "--bundle-store")
    use(monkeypatch, make_home(tmp_path / "new", store_items=False))
    assert set(plan_store(capsys, archive).values()) == {"in-archive"}


def test_category_filter_limits_store_entries(old, tmp_path, monkeypatch, capsys):
    assert cli.main(["save", str(tmp_path / "all")]) == cli.EXIT_OK
    use(monkeypatch, make_home(tmp_path / "new", store_items=False))
    archive = tmp_path / "all.keepsake.tar.gz"
    assert plan_store(capsys, archive, "-c", "shortcuts") == {}
    assert len(plan_store(capsys, archive, "-c", "appearance")) == 2


def test_ask_opens_the_store_dialog_per_entry(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path)
    use(monkeypatch, make_home(tmp_path / "new", store_items=False))
    opened = []
    answers = iter(["", "n"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    monkeypatch.setattr(store, "dialog", lambda: "/usr/bin/knewstuff-dialog6")
    monkeypatch.setattr(store, "open_dialog", lambda item: opened.append(item.url) or True)
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "ask"]
    assert cli.main(args) == cli.EXIT_OK
    assert opened == ["kns://colorschemes.knsrc/api.kde-look.org/1294011"]


def test_skip_says_nothing(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path)
    use(monkeypatch, make_home(tmp_path / "new", store_items=False))
    capsys.readouterr()
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "skip"]
    assert cli.main(args) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Install these from the KDE Store" not in out
    assert "Restored" not in out  # only store entries were missing: nothing to write
