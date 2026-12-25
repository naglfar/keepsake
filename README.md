# Keepsake

A keepsake box for your Plasma desktop. Back up your settings, compare them, and restore
them when you need to.

Keepsake saves your KDE Plasma settings (appearance, panels and widgets, shortcuts,
notifications, power management, search, clipboard, KWin behavior, launcher favorites,
themes from the KDE Store) and those of KDE applications (Dolphin, Konsole, Kate, KWrite,
Okular, Gwenview, Spectacle, Ark), along with the scripts, sounds and wallpapers in your
home folder that they use. Backups can be compared with each other or with the running
system, and restored on the same system or a new one: install the next release from
scratch and get your desktop back, without carrying over stale or hardware-specific
state. It supports Plasma 5.27 and Plasma 6, and a backup from Plasma 5 restores on
Plasma 6.

> **Status:** early development. Saving and restoring work and have been tried on live
> Plasma sessions.

## How it differs

Most settings backups copy `~/.config` and hope for the best. Keepsake works one level
deeper:

- **Settings, not files.** Config files are read with a KConfig-compatible parser that
  loses nothing, so a restore changes individual keys instead of replacing whole files,
  and leaves out what belongs to the old machine (screen layouts, window positions,
  bookkeeping such as `kconf_updaterc`).
- **The state of the backup.** What was at its default when you made the backup goes back to
  the default, even if you have changed it since. The plan lists it like any other change.
  Files you have added since, such as color schemes, stay.
- **A plan before every change.** A restore is first computed as a plan, shown key by
  key, and only then written. The files it touches are backed up beforehand.
- **Changed defaults are a decision.** A backup records Plasma's defaults. If you kept
  a default that is different on the new system, the restore asks whether to keep the
  setting as it was or take that system's default.
- **Migrations are run again.** Settings from an older Plasma go through the same
  update scripts a fresh system already ran.
- **Command line first.** Everything works without the GUI, with `--json`, dry runs and
  meaningful exit codes, so backups can be scripted and scheduled.

## Usage

```bash
keepsake save backup                            # write backup.keepsake.tar.gz
keepsake save -c appearance backup              # only some categories (keepsake categories)
keepsake diff backup.keepsake.tar.gz            # what a restore would change, key by key
keepsake diff new.keepsake.tar.gz --base old.keepsake.tar.gz   # compare two backups
keepsake restore -n backup.keepsake.tar.gz      # the restore plan, nothing is changed
keepsake restore backup.keepsake.tar.gz         # restore, asking before it writes
keepsake undo                                   # take the last restore back
keepsake-gui                                    # the graphical interface
```

Only restore archives you made yourself: an archive is trusted like your own home
directory. Restoring single panels and widgets, the KDE Store, undoing a restore and the
GUI are described in [docs/details.md](docs/details.md).

## Development

Needs Python 3.11 or newer and [uv](https://docs.astral.sh/uv/); the GUI also needs
PySide6, Kirigami, Kirigami Addons and `qqc2-desktop-style` from your distribution
(PySide6 from PyPI brings its own Qt, into which the system's Kirigami cannot be loaded).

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
