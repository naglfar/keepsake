# Keepsake: back up and restore KDE Plasma settings

A keepsake box for your Plasma desktop. Back up your settings, compare them, and restore
them when you need to.

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/restore-dark.png">
  <img src="docs/images/restore-light.png" alt="What a backup from another computer would restore, by category, with the settings that need a decision">
</picture>

<br>
<br>

Keepsake saves your KDE Plasma settings and those of KDE applications, including scripts, sounds
and wallpapers they use. You can restore them on the same system or a new one: install the next release
from scratch and get your desktop back, without carrying over stale or hardware-specific state.
Backups can also be compared with each other or with the running system.<br>
Automatic backups are created before Keepsake makes any change to your system.

It supports Plasma 5.27 and Plasma 6, and a backup from Plasma 5 can be restored on Plasma 6.

> **Before the first restore,** look at the plan: Keepsake shows every change it will apply.
> If the result is not as expected, you can immediately undo the change to get the previous state back.

## How it differs from other tools

Most general backup tools copy `~/.config` and hope for the best.
Keepsake works one level deeper and is tailored to KDE Plasma:

- **Settings, not files.** Config files are read with a KConfig-compatible parser,
  so a restore changes individual keys instead of replacing whole files.
  Settings specific to the old machine (screen layouts, window positions,
  bookkeeping such as `kconf_updaterc`) get left out.
- **A complete picture, not just your changes.** A backup knows which settings were at their default.
  A restore brings back the state you had, instead of mixing it with what is there now.
- **Changed defaults are a decision.** A backup records Plasma's defaults. If you kept
  a default that is different on the new system, the restore asks whether to keep the
  setting as it was or adopt the new system's default.
- **A plan before every change.** A restore is first computed as a plan, shown key by
  key, and only then written. The files it touches are backed up beforehand.
- **Migrations are run again.** Settings from an older Plasma go through the same
  update scripts Plasma runs for updates.
- **Command line included.** Everything works without the GUI, with `--json`, dry runs and
  meaningful exit codes, so backups can be scripted and scheduled.

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/category-dark.png">
  <img src="docs/images/category-light.png" alt="The changes to window management, with two defaults that differ on this system">
</picture>


## What Keepsake saves

- **Plasma:** appearance with your own fonts and the GTK theme, window management with effects and window rules, shortcuts, also those
  for your own commands, panels and widgets, launcher favorites, keyboard and mouse, notifications,
  activities, power management, screen lock and session, region and language, search, clipboard and volume keys, spell checking, recent files and software updates,
  default applications, your own applications and file types, changes to the application menu, permissions of Flatpak applications, KDE Connect, input methods (Fcitx 5), autostart, trash, the folders for documents and the like, KWallet's settings and proxy
- **Applications:** Dolphin, Konsole, Kate, KWrite, Okular, Gwenview, Spectacle, Ark, System Monitor,
  Kid3, Konqueror, Krusader, Tellico, and smaller ones such as KCalc, Elisa and Yakuake
- **From the KDE Store:** a list of what is installed, optionally including the files for local installation
- **Files the settings use:** scripts from your home folder, wallpapers and sounds
- **Files you add yourself:** settings of any other program

**Not restored, or not saved at all,** either on purpose or not yet implemented:

- the arrangement and scaling of screens: contained in the backup, but only for information purposes
- networks, bluetooth and the contents of KWallet: not saved
- themes, icons and fonts from distribution packages: Keepsake will show those in use, make sure they exist on the new system
- settings for applications not listed above, unless you add their files

If you found a setting Keepsake should include but doesn't yet, please
[tell me](https://github.com/naglfar/keepsake/issues/new?template=missing_setting.yml).

## Installation

Download the AppImage from the [releases](https://github.com/naglfar/keepsake/releases), make it
executable and start it. It contains everything the window needs and runs on x86_64 systems from
about 2022 on, such as Ubuntu 22.04 or Debian 12.

Without arguments it opens the GUI, with arguments it goes to the CLI. To have both
by name, link it into a folder of your `PATH`:

```bash
ln -s "$PWD"/Keepsake-*.AppImage ~/.local/bin/keepsake
```

```bash
ln -s "$PWD"/Keepsake-*.AppImage ~/.local/bin/keepsake-gui
```

To run it from a checkout instead, see [Development](#development).

## CLI Usage

```bash
keepsake save backup                            # write backup.keepsake.tar.gz
keepsake save -c appearance backup              # only some categories (keepsake categories)
keepsake diff backup.keepsake.tar.gz            # what a restore would change, key by key
keepsake diff new.keepsake.tar.gz --base old.keepsake.tar.gz   # compare two backups
keepsake restore -n backup.keepsake.tar.gz      # the restore plan, nothing is changed
keepsake restore backup.keepsake.tar.gz         # restore, asking before it writes
keepsake files add ~/.config/some-program       # save this with each backup as well
keepsake files list                             # what you have added, and suggestions
keepsake undo                                   # take the last restore back
keepsake-gui                                    # the graphical interface
```

**Only restore backups you made yourself:** a backup is trusted like your own home folder, and
can contain scripts.

**Keep your backups private.** They are not encrypted and hold personal data: paths, names of
devices and activities, scripts, the location for night light if you have it set, and whatever is in
the files you add.

Restoring single panels and widgets, stuff from the KDE Store, undoing a restore and the
GUI are described in [docs/details.md](docs/details.md).

## Development

Needs Python 3.11 or newer and [uv](https://docs.astral.sh/uv/); the GUI also needs
PySide6, Kirigami, Kirigami Addons and `qqc2-desktop-style` from your distribution, best in
current versions (PySide6 from PyPI brings its own Qt, into which the system's Kirigami cannot be loaded).

```bash
uv run keepsake --help
PYTHONPATH=src /usr/bin/python3 -m keepsake.gui
uv run pytest
uv run ruff check
```

## License

Keepsake is free software, licensed under the GNU General Public License, version 3 or
(at your option) any later version. See [LICENSE](LICENSE).

## Reference

The INI format is specified by KConfig's own implementation, `src/core/kconfigini.cpp`
in [KConfig](https://invent.kde.org/frameworks/kconfig). Its autotests are the source for
the parser's test cases.
