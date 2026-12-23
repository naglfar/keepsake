import io
import json
import tarfile
from pathlib import Path

import pytest

from keepsake import cli, operations, plasma, store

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

RUNNERS = """\
<?xml version="1.0" encoding="UTF-8"?>
<hotnewstuffregistry>
 <stuff>
  <name>Some runner</name>
  <providerid>api.kde-look.org</providerid>
  <id>777</id>
  <installedfile>{home}/.local/share/krunner-sources/runner/*</installedfile>
 </stuff>
</hotnewstuffregistry>
"""

KNSRC = {
    "icons.knsrc": "[KNewStuff3]\nTargetDir=icons\nUncompress=true\n",
    "colorschemes.knsrc": "[KNewStuff3]\nTargetDir=color-schemes\n",
    "krunner.knsrc": "[KNewStuff3]\nContentWarning=Executables\nTargetDir=krunner-sources\n"
    "InstallationCommand=keepsake-test-installer install %f\n",
}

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


def make_home(root: Path, *, store_items: bool, knsrc: tuple[str, ...] = tuple(KNSRC)) -> Path:
    data = root / ".local/share"
    (root / ".config").mkdir(parents=True)
    (root / ".config/kdeglobals").write_text("[General]\nColorScheme=Sweet\n")
    (root / ".config/kglobalshortcutsrc").write_text("[kwin]\nExpose=Meta+W\n")
    (data / "icons").mkdir(parents=True)
    (data / "icons/Mine").mkdir()
    (data / "icons/Mine/index.theme").write_text("[Icon Theme]\nName=Mine\n")
    (root / "system/knsrcfiles").mkdir(parents=True)
    for name in knsrc:
        (root / "system/knsrcfiles" / name).write_text(KNSRC[name])
    if store_items:
        for theme in ("Tela-green", "Tela-green-dark"):
            (data / "icons" / theme).mkdir(parents=True)
            (data / "icons" / theme / "index.theme").write_text(f"[Icon Theme]\nName={theme}\n")
        (data / "color-schemes").mkdir()
        (data / "color-schemes/Sweet.colors").write_text("[General]\nName=Sweet\n")
        (data / "krunner-sources/runner").mkdir(parents=True)
        (data / "krunner-sources/runner/install.sh").write_text("#!/bin/sh\n")
        (data / "knewstuff3").mkdir()
        (data / "knewstuff3/icons.knsregistry").write_text(REGISTRY.format(home=root))
        (data / "knewstuff3/colorschemes.knsregistry").write_text(COLORS.format(home=root))
        (data / "knewstuff3/krunner.knsregistry").write_text(RUNNERS.format(home=root))
    return root


def use(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(home / "system"))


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
        ("krunner.knsrc", "777", "Some runner"),
    ]
    tela = items[1]
    # Both installations of the same entry are merged; the stale entry is left out.
    assert tela.installed == (".local/share/icons/Tela-green", ".local/share/icons/Tela-green-dark")
    assert tela.url == "kns://icons.knsrc/1279924"
    assert tela.web_url == "https://store.kde.org/p/1279924"
    assert store.data_paths(items, old / ".local/share", old) == {
        "color-schemes/Sweet.colors",
        "icons/Tela-green",
        "icons/Tela-green-dark",
        "krunner-sources/runner",
    }


def test_install_root_comes_from_the_knsrc_file(old):
    dirs, data = [old / "system"], old / ".local/share"
    assert store.install_root("icons.knsrc", dirs, data, old) == (data / "icons", "")
    assert store.install_root("krunner.knsrc", dirs, data, old) == (data / "krunner-sources", "")
    root, reason = store.install_root("yakuake.knsrc", dirs, data, old)
    assert root is None and "does not exist" in reason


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
    assert {r["id"] for r in recorded} == {"1294011", "1279924", "777"}


def test_bundle_store_keeps_the_files_apart(old, tmp_path, capsys):
    archive = save(tmp_path, "--bundle-store")
    with tarfile.open(archive) as tar:
        names = tar.getnames()
    assert "store/icons.knsrc/1279924/.local/share/icons/Tela-green/index.theme" in names
    assert "store/colorschemes.knsrc/1294011/.local/share/color-schemes/Sweet.colors" in names
    assert "store/krunner.knsrc/777/.local/share/krunner-sources/runner/install.sh" in names
    # Never in the category data.
    assert not any(n.startswith("categories/") and "Tela" in n for n in names)


def plan_store(capsys, archive: Path, *args: str) -> dict[str, str]:
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "--dry-run", "--json", *args]) == cli.EXIT_OK
    return {e["name"]: e["status"] for e in json.loads(capsys.readouterr().out)["store"]}


def test_restore_lists_missing_entries(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path)
    use(monkeypatch, make_home(tmp_path / "new", store_items=False))
    assert set(plan_store(capsys, archive).values()) == {"missing"}

    assert cli.main(["restore", str(archive), "--yes", "--no-reload"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Tela-icon-theme: kns://icons.knsrc/1279924  https://store.kde.org/p/1279924" in out
    assert not (tmp_path / "new/.local/share/icons/Tela-green").exists()


def test_installed_entries_are_recognized(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path)
    use(monkeypatch, make_home(tmp_path / "new", store_items=True))
    assert set(plan_store(capsys, archive).values()) == {"installed"}


def test_bundled_entries_are_installed(old, tmp_path, monkeypatch, capsys, programs):
    archive = save(tmp_path, "--bundle-store")
    new = make_home(tmp_path / "new", store_items=False)
    use(monkeypatch, new)
    assert plan_store(capsys, archive) == {
        "Sweet KDE": "bundled",
        "Tela-icon-theme": "bundled",
        "Some runner": "bundled",
    }
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "install"]
    assert cli.main(args) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Installed from the archive: Sweet KDE, Tela-icon-theme\n" in out
    assert "Installers started for: Some runner" in out
    data = new / ".local/share"
    assert (data / "icons/Tela-green-dark/index.theme").read_text().endswith("Tela-green-dark\n")
    # Registered with the new home, so Discover can update and remove it.
    items = {i.id: i for i in store.installed(data, new)}
    assert set(items) == {"1294011", "1279924", "777"}
    # The installer of this system's .knsrc ran on the restored files, as KNewStuff does.
    runner = data / "krunner-sources/runner"
    assert programs == [["keepsake-test-installer", "install", f"{runner}/"]]
    assert (runner / "install.sh").exists()
    registry = (data / "knewstuff3/icons.knsregistry").read_text()
    assert f"{new}/.local/share/icons/Tela-green/*" in registry
    assert str(old) not in registry
    assert "<name>Tela-icon-theme</name>" in registry  # the rest of the record is kept

    assert set(plan_store(capsys, archive).values()) == {"installed"}


def test_bundled_entries_need_a_knsrc_here(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path, "--bundle-store")
    use(monkeypatch, make_home(tmp_path / "new", store_items=False, knsrc=("colorschemes.knsrc",)))
    capsys.readouterr()
    assert cli.main(["restore", str(archive), "--dry-run", "--json"]) == cli.EXIT_OK
    entries = {e["name"]: e for e in json.loads(capsys.readouterr().out)["store"]}
    assert entries["Sweet KDE"]["status"] == "bundled"
    assert entries["Tela-icon-theme"]["status"] == "missing"
    assert "icons.knsrc does not exist" in entries["Tela-icon-theme"]["reason"]


def hostile(tmp_path: Path, installed: str, member: str) -> Path:
    """An archive whose store entry claims files outside the icon folder."""
    path = tmp_path / "hostile.keepsake.tar.gz"
    with (
        tarfile.open(tmp_path / "backup.keepsake.tar.gz") as src,
        tarfile.open(path, "w:gz") as dst,
    ):
        for info in src.getmembers():
            data = src.extractfile(info).read() if info.isfile() else None
            if info.name == "store.json":
                items = json.loads(data)
                for item in items:
                    if item["id"] == "1279924":
                        item["installed"] = [installed]
                data = json.dumps(items).encode()
                info.size = len(data)
            if info.name.startswith("store/icons.knsrc/") and info.isfile():
                info.name = f"store/icons.knsrc/1279924/{member}"
            dst.addfile(info, io.BytesIO(data) if data is not None else None)
    return path


@pytest.mark.parametrize(
    ("installed", "member"),
    [
        (".config/autostart", ".config/autostart/evil.desktop"),
        (".local/share/icons/Tela", ".config/autostart/evil.desktop"),
        (".local/share/icons/Tela", ".local/share/icons/Tela/../../../../.bashrc"),
        # The install folder itself: removing it in Discover would take every theme along with it.
        (".local/share/icons", ".local/share/icons/Tela-green/index.theme"),
    ],
)
def test_bundled_files_stay_in_the_install_folder(
    old, tmp_path, monkeypatch, capsys, installed, member
):
    save(tmp_path, "--bundle-store")
    archive = hostile(tmp_path, installed, member)
    new = make_home(tmp_path / "new", store_items=False)
    use(monkeypatch, new)
    # A ".." member is dropped when the archive is read; what is left of the entry (its
    # folders Tela-green…) lies outside the path it claims, as in the other cases.
    assert plan_store(capsys, archive)["Tela-icon-theme"] == "missing"
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "install"]
    assert cli.main(args) == cli.EXIT_OK
    assert not (new / ".config/autostart").exists()
    assert not (new / ".bashrc").exists()


def test_register_ignores_installed_paths_of_the_record(tmp_path):
    record = (
        "<stuff><name>X</name><providerid>api.kde-look.org</providerid><id>1</id>"
        f"<installedfile>{tmp_path}/.ssh/*</installedfile></stuff>"
    )
    item = store.StoreItem(
        "icons.knsrc",
        "api.kde-look.org",
        "1",
        "X",
        installed=(".local/share/icons/X",),
        record=record,
    )
    registry = store.register(tmp_path / ".local/share", item, tmp_path).read_text()
    assert ".ssh" not in registry
    assert f"{tmp_path}/.local/share/icons/X" in registry


def test_failed_installer_leaves_the_entry_unregistered(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path, "--bundle-store")
    new = make_home(tmp_path / "new", store_items=False)
    use(monkeypatch, new)
    monkeypatch.setattr(store, "run_installer", lambda _command: False)
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "install"]
    assert cli.main(args) == cli.EXIT_OK
    assert "Some runner: the installer failed" in capsys.readouterr().out
    assert "777" not in {i.id for i in store.installed(new / ".local/share", new)}


def answer(monkeypatch, *answers: str) -> None:
    replies = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(replies))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)


def test_ask_confirms_files_and_each_installer(old, tmp_path, monkeypatch, capsys, programs):
    archive = save(tmp_path, "--bundle-store")
    new = make_home(tmp_path / "new", store_items=False)
    use(monkeypatch, new)
    answer(monkeypatch, "y", "y")  # the files, then the runner's installer
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "ask"]
    assert cli.main(args) == cli.EXIT_OK
    out = capsys.readouterr().out
    runner = new / ".local/share/krunner-sources/runner"
    assert f"keepsake-test-installer install {runner}/" in out
    assert programs == [["keepsake-test-installer", "install", f"{runner}/"]]
    assert (new / ".local/share/color-schemes/Sweet.colors").exists()


def test_declined_entries_are_offered_in_discover(old, tmp_path, monkeypatch, capsys, programs):
    archive = save(tmp_path, "--bundle-store")
    new = make_home(tmp_path / "new", store_items=False)
    use(monkeypatch, new)
    monkeypatch.setattr(store, "discover", lambda: "/usr/bin/plasma-discover")
    # Files: no; installer: no; then Discover for each declined entry: yes, no, quit.
    answer(monkeypatch, "n", "n", "", "n", "q")
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "ask"]
    assert cli.main(args) == cli.EXIT_OK
    assert not (new / ".local/share/color-schemes/Sweet.colors").exists()
    assert not (new / ".local/share/krunner-sources").exists()
    assert programs == [["plasma-discover", "kns://colorschemes.knsrc/1294011"]]


def test_skip_says_nothing(old, tmp_path, monkeypatch, capsys):
    archive = save(tmp_path)
    use(monkeypatch, make_home(tmp_path / "new", store_items=False))
    capsys.readouterr()
    args = ["restore", str(archive), "--yes", "--no-reload", "--store", "skip"]
    assert cli.main(args) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Install these from the KDE Store" not in out
    assert "Restored" not in out  # only store entries were missing: nothing to write


def test_installer_gets_folders_with_a_trailing_slash(old):
    dirs = [old / "system"]
    bare = store.StoreItem(
        "krunner.knsrc", "p", "1", "X", installed=(".local/share/krunner-sources/x",)
    )
    assert store.installer(bare, dirs, old, folder=True)[-1].endswith("krunner-sources/x/")
    assert store.installer(bare, dirs, old)[-1].endswith("krunner-sources/x")


def test_an_entry_that_claims_its_whole_folder_is_not_bundled(old):
    whole = store.StoreItem("icons.knsrc", "p", "1", "All", installed=(".local/share/icons",))
    theme = store.StoreItem("icons.knsrc", "p", "2", "One", installed=(".local/share/icons/Mine",))
    bundled, unbundled = operations.bundles([whole, theme])
    assert [i.name for i, _ in bundled] == ["One"]
    assert unbundled == [(whole, "not installed below its usual folder")]
