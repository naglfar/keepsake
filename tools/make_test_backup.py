#!/usr/bin/env python3
"""Make the backup of a Keepsake version that later versions are tested with
(tests/test_old_backups.py)::

    PYTHONPATH=src python3 tools/make_test_backup.py tests/backups/1.0.0.keepsake.tar.gz

To be done for each release that has changed the format of backups or the categories, with the
code of that release, and never again for it: what matters is what the version really wrote.
All settings are made up, in a home folder of its own. No program of this system is started.
"""

import os
import sys
import tempfile
from pathlib import Path

CONFIG = {
    "kdeglobals": "[General]\nColorScheme=Mine\n\n[Shortcuts]\nCopy=Meta+C\n",
    "gtk-3.0/settings.ini": "[Settings]\ngtk-theme-name=Adwaita\n",
    "kwinrc": "[Windows]\nFocusPolicy=FocusFollowsMouse\n\n"
    "[org.kde.kdecoration2]\nButtonsOnLeft=X\n",
    "auroraerc": "[Mine]\nButtonSize=2\n",
    "kcminputrc": "[Keyboard]\nRepeatDelay=250\n\n[Mouse]\ncursorTheme=Mine\n",
    "kglobalshortcutsrc": "[kwin]\nExpose=Meta+E,Ctrl+F9,Present Windows\n",
    "plasmanotifyrc": "[Notifications]\nPopupTimeout=7000\n",
    "mine.notifyrc": "[Event/done]\nAction=Popup\n",
    "powerdevilrc": "[AC][RunScript]\nIdleTimeoutCommand={home}/bin/idle.sh\n",
    "kscreenlockerrc": "[Daemon]\nTimeout=15\n",
    "krunnerrc": "[General]\nFreeFloating=true\n",
    "krunnerplugins/minerc": "[General]\nKey=value\n",
    "kuriikwsfilterrc": "[General]\nDefaultWebShortcut=mine\n",
    "klipperrc": "[General]\nMaxClipItems=50\n",
    "baloofilerc": "[General]\nonly basic indexing=true\n",
    "KDE/Sonnet.conf": "[General]\ndefaultLanguage=de_DE\nignore_de_DE=KWin, Müsli\n",
    "kcmcddbrc": "[Lookup]\nCacheLookupEnabled=false\n",
    "plasmashellrc": "[Action_0]\nDescription=Mine\nNumber of commands=1\n\n"
    "[Action_0/Command_0]\nCommandline[$e]={home}/bin/clip.sh %s\n\n"
    "[General]\nNumber of Actions=1\n",
    "ksmserverrc": "[General]\nloginMode=emptySession\n",
    "plasmaparc": "[General]\nVolumeStep=2\n",
    "mimeapps.list": "[Added Associations]\ntext/plain=mine-editor.desktop;\n\n"
    "[Default Applications]\ntext/plain=mine-editor.desktop;\n",
    "autostart/mine.desktop": "[Desktop Entry]\nType=Application\nName=Mine\n"
    "Exec={home}/bin/start.sh\n",
    "plasma-localerc": "[Formats]\nLC_TIME=C.UTF-8\n",
    "user-dirs.dirs": 'XDG_MUSIC_DIR="$HOME/bin"\n',
    "kwalletrc": "[Wallet]\nIdle Timeout=5\n",
    "kioslaverc": "[Proxy Settings]\nhttpProxy=http://proxy.example 8080\n",
    "kded_device_automounterrc": "[General]\nAutomountOnLogin=true\n",
    "kactivitymanagerdrc": "[activities]\nmine-id=Mine\n",
    "ktrashrc": "[{home}/.local/share/Trash]\nDays=30\nUseTimeLimit=true\n",
    "freespacenotifierrc": "[General]\nminimumSpace=500\n",
    "plasmakeyboardrc": "[General]\nsoundEnabled=true\n",
    "krdpserverrc": "[General]\nListenPort=3390\n",
    "fcitx5/profile": "[Groups/0]\nName=Mine\n",
    "kdeconnect/mine_id/kdeconnect_share/config": "[General]\nincoming_path={home}/bin\n",
    "menus/applications-kmenuedit.menu": "<Menu><Directory>mine.directory</Directory></Menu>\n",
    "dolphinrc": "[General]\nShowFullPath=true\n",
    "kservicemenurc": "[Show]\nmine=false\n",
    "baloofileinformationrc": "[Misc]\nversion=13\n\n[Show]\nkfileitem#owner=true\nwidth=false\n",
    "systemmonitorrc": "[General]\npageOrder=mine.page,overview.page\nstartPage=mine.page\n",
    "kiorc": "[Confirmations]\nConfirmTrash=true\n\n[Executable scripts]\nbehaviourOnLaunch=open\n",
    "oxygenrc": "[Windeco]\nButtonSize=ButtonLarge\n",
    "klanguageoverridesrc": "[Language]\nkate=@ByteArray(en_US)\n",
    "systemsettingsrc": "[systemsettings_sidebar_mode]\nHighlightNonDefaultSettings=true\n",
    "ffmpegthumbsrc": "[General]\nfilmstrip=false\n",
    "jpegcreatorrc": "[General]\nrotate=false\n",
    "fileviewsvnpluginrc": "[General]\nshowUpdates=true\n",
    "katemoderc": "[Mine]\nSection=Mine\nWildcards=*.mine\n",
    "kate/externaltools/mine.ini": "[General]\nexecutable={home}/bin/tool\nname=mine\n",
    "kate/lspclient/settings.json": '{"servers": {"mine": {"command": ["mine"]}}}\n',
    "okular-generator-popplerrc": "[General]\nEnhanceThinLines=Shape\n",
    "okular-generator-ghostscriptrc": "[General]\nPlatformFonts=true\n",
    "gwenview_importerrc": "[General]\nAutoRename=false\n",
    "yakuakerc": "[Appearance]\nSkin=mine\n\n[Window]\nHeight=70\nScreen=2\n",
    "kcalcrc": "[General]\nCalculatorMode=science\n",
    "elisarc": "[PlayerSettings]\nShowSystemTrayIcon=true\n",
    "filelightrc": "[filelight_part]\nshowSmallFiles=true\n",
    "krusaderrc": "[Look&Feel]\nMark Dirs=true\n",
}
DATA = {
    "mime/packages/application-x-mine.xml": '<mime-info><mime-type type="application/x-mine">'
    '<glob pattern="*.mine"/></mime-type></mime-info>\n',
    "fonts/mine.ttf": "[Not]\nreally=one\n",
    "color-schemes/Mine.colors": "[General]\nName=Mine\n",
    "kf6/searchproviders/mine.desktop": "[Desktop Entry]\nKeys=mine\nName=Mine\n",
    "solid/actions/mine.desktop": "[Desktop Action open]\nExec={home}/bin/device.sh %f\n"
    "Name=Mine\n\n[Desktop Entry]\nActions=open;\n",
    "kio/servicemenus/mine.desktop": "[Desktop Action mine]\nExec={home}/bin/menu.sh %F\n"
    "Name=Mine\n\n[Desktop Entry]\nActions=mine;\nMimeType=text/plain;\nType=Service\n",
    "user-places.xbel": '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xbel>\n<xbel>\n'
    ' <bookmark href="file://{home}/bin">\n  <title>Mine</title>\n </bookmark>\n</xbel>\n',
    "dolphin/view_properties/global/.directory": "[Dolphin]\nSortRole=size\nVersion=4\n"
    "ViewMode=1\n\n[Settings]\nHiddenFilesShown=true\n",
    "kfile/bookmarks.xml": '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xbel>\n<xbel>\n'
    ' <bookmark href="file://{home}/bin">\n  <title>Mine</title>\n </bookmark>\n</xbel>\n',
    "kate/fsbookmarks.xml": '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xbel>\n<xbel>\n'
    ' <bookmark href="file://{home}/bin">\n  <title>Mine</title>\n </bookmark>\n</xbel>\n',
    "krusader/useractions.xml": "<KrusaderUserActions/>\n",
    "kate/sessions/mine.katesession": "[Document 0]\nURL=file://{home}/bin/run.sh\n",
    "kate/keyboardmacros.json": '{"mine": "abc"}\n',
    "ktexteditor_snippets/data/mine.xml": '<snippets name="Mine"/>\n',
    "remoteview/mine.desktop": "[Desktop Entry]\nName=Mine\nType=Link\n"
    "URL=sftp://server.example/\n",
    "yakuake/skins/mine/title.skin": "[Description]\nSkin=Mine\n",
    "plasma_icons/mine.desktop": "[Desktop Entry]\nExec={home}/bin/run.sh\nIcon=mine\nName=Mine\n"
    "Type=Application\n",
    "kwin/tabbox/mine/metadata.json": '{"KPlugin": {"Id": "mine"}}\n',
    "org.kde.syntax-highlighting/themes/mine.theme": '{"metadata": {"name": "Mine"}}\n',
    "plasma-systemmonitor/mine.page": "[page]\nTitle=Mine\nversion=1\n",
    "flatpak/overrides/org.mine.App": "[Context]\nfilesystems={home}/bin;\n",
    "desktop-directories/mine.directory": "[Desktop Entry]\nName=Mine\n",
    "applications/run.sh.desktop": "[Desktop Entry]\nExec={home}/bin/run.sh %u\nName=run.sh\n"
    "NoDisplay=true\nType=Application\n",
    "applications/mine.desktop": "[Desktop Entry]\nType=Application\nName=Mine\n"
    "Exec={home}/bin/key.sh\nX-KDE-GlobalAccel-CommandShortcut=true\n",
}
SCRIPTS = (
    "bin/idle.sh",
    "bin/clip.sh",
    "bin/key.sh",
    "bin/device.sh",
    "bin/start.sh",
    "bin/run.sh",
    "bin/menu.sh",
)


ADDED = {
    ".config/mine-program/settings.ini": "[General]\nMine=true\n",
    ".config/mine-program/more/notes.txt": "mine\n",
    ".minerc": "mine\n",
}
"""Of other programs."""
ON_THE_LIST = (".config/mine-program", ".minerc")
"""What the user has added of them: a folder and a file."""


def fill(home: Path) -> None:
    for folder, files in ((".config", CONFIG), (".local/share", DATA)):
        for name, text in files.items():
            path = home / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text.replace("{home}", str(home)))
    for name, text in ADDED.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for name in SCRIPTS:
        path = home / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\necho {path.stem}\n")
        path.chmod(0o755)


def main(target: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="keepsake-test-") as folder:
        home = Path(folder)
        nothing = home / "nothing"
        nothing.mkdir()
        os.environ.update(
            HOME=folder,
            PATH=str(nothing),
            LANGUAGE="C",
            XDG_CONFIG_HOME=f"{folder}/.config",
            XDG_DATA_HOME=f"{folder}/.local/share",
            XDG_STATE_HOME=f"{folder}/.local/state",
            XDG_DATA_DIRS=str(nothing),
            XDG_CONFIG_DIRS=str(nothing),
            XDG_RUNTIME_DIR=str(nothing),
            DBUS_SESSION_BUS_ADDRESS=f"unix:path={nothing}/bus",
        )
        # Only now: some modules look at these when they are loaded.
        from keepsake import cli, host, plasma

        host.identity = lambda: "made-up"  # the backup is public
        plasma.version = lambda: "6.8.4"
        plasma.screens = lambda: None
        plasma.input_devices = lambda: None
        fill(home)
        added = [str(home / name) for name in ON_THE_LIST]
        return cli.main(["files", "add", "--yes", *added]) or cli.main(["save", str(target)])


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).absolute()))
