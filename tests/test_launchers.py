from pathlib import Path

from keepsake import launchers
from keepsake.kconfig import KConfigFile

LAYOUT = """\
[Containments][2]
location=4
plugin=org.kde.panel

[Containments][2][Applets][5]
plugin=org.kde.plasma.icontasks

[Containments][2][Applets][5][Configuration][General]
launchers=applications:org.kde.dolphin.desktop,applications:gone.desktop,preferred://browser,\
[a,b]\\napplications:broken.desktop,applications:kde-sub.desktop

[Containments][2][Applets][6]
plugin=org.kde.plasma.icon

[Containments][2][Applets][6][Configuration][General]
url=file://{home}/Desktop/My%20Tool.desktop

[Containments][7]
location=0
plugin=org.kde.plasma.folder

[Containments][7][Applets][8]
plugin=org.kde.plasma.taskmanager

[Containments][7][Applets][8][Configuration][General]
launchers=applications:gone.desktop
"""


def desktop(path: Path, exec_line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[Desktop Entry]\nType=Application\nName=X\n{exec_line}\n")


def test_missing_launchers_are_found(tmp_path):
    apps = tmp_path / "share/applications"
    desktop(apps / "org.kde.dolphin.desktop", "Exec=sh %u")
    desktop(apps / "broken.desktop", "Exec=keepsake-no-such-program %f")
    desktop(apps / "kde/sub.desktop", "TryExec=sh\nExec=keepsake-no-such-program")
    document = KConfigFile.parse(LAYOUT.format(home=tmp_path).encode())

    found = {m.app: m for m in launchers.missing(document, [tmp_path / "share"])}

    assert set(found) == {"gone.desktop", "broken.desktop", f"{tmp_path}/Desktop/My Tool.desktop"}
    assert found["gone.desktop"].places == ["icontasks on panel #2", "taskmanager on desktop #7"]
    assert found["broken.desktop"].reason == "its program keepsake-no-such-program is missing"
    assert found[f"{tmp_path}/Desktop/My Tool.desktop"].places == ["icon on panel #2"]


def test_a_desktop_file_path_that_exists_is_fine(tmp_path):
    desktop(tmp_path / "Desktop/My Tool.desktop", "Exec=sh")
    document = KConfigFile.parse(LAYOUT.format(home=tmp_path).encode())
    found = {m.app for m in launchers.missing(document, [tmp_path / "share"])}
    assert f"{tmp_path}/Desktop/My Tool.desktop" not in found


def test_earlier_data_dirs_win(tmp_path):
    desktop(tmp_path / "home/applications/gone.desktop", "Exec=keepsake-no-such-program")
    desktop(tmp_path / "system/applications/gone.desktop", "Exec=sh")
    ids = launchers.desktop_ids([tmp_path / "home", tmp_path / "system"])
    assert ids["gone.desktop"] == tmp_path / "home/applications/gone.desktop"


def test_a_similar_installed_app_is_named(tmp_path):
    desktop(tmp_path / "flatpak/applications/org.mozilla.firefox.desktop", "Exec=sh")
    document = KConfigFile.parse(
        b"[Containments][2]\nlocation=4\n\n[Containments][2][Applets][5]\n"
        b"plugin=org.kde.plasma.taskmanager\n\n"
        b"[Containments][2][Applets][5][Configuration][General]\n"
        b"launchers=applications:firefox.desktop\n"
    )
    (found,) = launchers.missing(document, [tmp_path / "flatpak"])
    assert found.reason == "not installed, but org.mozilla.firefox.desktop looks like the same app"
