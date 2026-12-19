# Keepsake

Keepsake backs up your KDE Plasma settings and restores them on a fresh install.

The goal: you install the next LTS release from scratch and get your desktop back
(appearance, panels, shortcuts, KWin behaviour, your list of apps) without carrying over
stale or hardware-specific state.

> **Status:** early development. `save`, `diff`, `restore` and `layout` work and have been
> tried on a live Plasma session (KDE Linux, Plasma 6.8.80).

Supported: Plasma 5.27 and Plasma 6, plus settings of KDE applications (Dolphin,
Konsole, Kate, KWrite, Okular, Gwenview, Spectacle, Ark). A backup from an older Plasma
can be restored on a newer one: the migrations Plasma applies to old settings, which on
a fresh system ran before the restore, are run again on the restored ones.

## Usage

```bash
keepsake categories                 # what Keepsake knows about
keepsake save --dry-run backup      # show what would be saved
keepsake save backup                # write backup.keepsake.tar.gz
keepsake save -c appearance backup  # only some categories

keepsake diff backup.keepsake.tar.gz            # key by key, what a restore would change
keepsake diff new.keepsake.tar.gz --base old.keepsake.tar.gz   # two backups compared
keepsake restore -n backup.keepsake.tar.gz      # the restore plan, nothing is changed
keepsake restore backup.keepsake.tar.gz         # restore, asking before it writes
```

A restore backs up every file it changes to `~/.local/state/keepsake/backups/<time>/`
first (under `files/`), lists the files and folders it creates in `absent.json`, and
records each changed key in `restore.json`: together, what it takes to undo it. It stops the Plasma shell
while writing, so the shell cannot overwrite the restored layout with its old state, and
starts it again afterwards, also when the restore fails or is interrupted. If it stops
part-way, it says how much was written, and `stopped.json` in the backup folder records
it. `--no-reload` only writes the files.

Where you used a default that is different on the new system, the restore asks whether to
keep the old behaviour or take the new default; `--changed-defaults=keep|adopt` answers
that for scripts.

Desktops and panels of a screen the new machine does not have are kept for when such a
screen is connected (`--missing-screens=drop` removes them). To place single pieces
elsewhere, take them from the backup on purpose:

```bash
keepsake layout show                            # desktops, panels and widgets right now
keepsake layout show backup.keepsake.tar.gz     # ... and in a backup
keepsake layout restore backup.keepsake.tar.gz --panel 26 --screen 0 --edge top
keepsake layout restore backup.keepsake.tar.gz --widget 40 --to-desktop 0
keepsake layout restore backup.keepsake.tar.gz --widget 69 --to-panel 2
```

An occupied edge is refused rather than covered; widgets put on a desktop keep their
saved position, and Plasma moves them to the nearest free spot if it is taken.

Launcher favourites (Kickoff, Kicker) are a category of their own: Plasma stores them in
kactivitymanagerd's database, which Keepsake only reads; the restore changes them through
kactivitymanagerd's DBus interface.

The plan also lists launchers that will not work on the new system: task manager entries,
Quicklaunch, icon widgets and favourites whose application is missing (naming an
installed app of the same name, such as a Flatpak), or whose `.desktop` file points
to a program that is not installed. Keepsake installs no applications.

Themes, widgets and other things installed from the KDE Store are saved as references,
not as files. A restore lists those the new system lacks and, in a terminal, offers to show
each in Discover (`plasma-discover kns://<knsrc>/<id>`), where installing stays your click;
without Discover, it gives the store's web page.

`save --bundle-store` puts their files into the archive too, and the restore asks whether to
install them from there (`--store=install` for scripts). The new system's `.knsrc` files
decide where they go, and they are registered with KNewStuff, so Discover can update and
remove them later. Where KNewStuff runs an installer after copying (KRunner plugins, Dolphin
service menus), the restore does too, showing the command and asking for each entry first.

Only restore archives you made yourself: an archive is trusted like your own home directory,
and bundled store entries can contain scripts.

Every command accepts `--json` for scripting.

## Graphical interface (prototype)

```bash
keepsake-gui                                    # or: python3 -m keepsake.gui
```

A browser in the style of Discover: a sidebar with the categories, and the settings of
each, key by key. It starts on this system, which can be searched and saved. Opening a
backup switches the same pages to what a restore would change here: per category, with
a switch to leave it out, the changed defaults to decide on, and the store items to
install. It runs on the same core as the command line.

With a backup open, "Compare with…" shows it against another backup instead of this
system, on the same pages and only to look at: what changed from the other one, files and
store entries only in one of them, and defaults that differ between their Plasma versions.

Plasma settings are shown by the names System Settings gives them on the system the
GUI runs on, in the session's language ("Left click" under "Window Behavior › Unfocused
Inner Window Actions" rather than `CommandWindow1`). They are read from the QML of the
installed System Settings modules, by loading the plugins in a separate process
(`python3 -m keepsake.kcm_sources`), and translated with the system's gettext
catalogues. Settings no module shows keep their config key.

`tools/install_desktop.sh` adds it to the application launcher: it installs the desktop
file from `data/` and the icon into `~/.local/share` (or `tools/install_desktop.sh /usr`
for a system-wide install, with `DESTDIR` for packaging; `--uninstall` removes them). The
icon is installed as `org.amilias.keepsake`, the application id, so an icon theme with an
icon of that name replaces it.

It needs PySide6 from your distribution (`python-pyside6`, `python3-pyside6`), Kirigami,
Kirigami Addons and the desktop style (`qqc2-desktop-style`). PySide6 from PyPI does not work: it brings its own Qt, into which
the system's Kirigami cannot be loaded. From a checkout without installing:
`PYTHONPATH=src /usr/bin/python3 -m keepsake.gui`.

## Principles

- **CLI first.** Everything works from the command line and is scriptable
  (`--json`, meaningful exit codes, `--dry-run`). A GUI will be built on the same core
  later, not on top of the CLI output.
- **Settings, not files.** Config files are read with a lossless KConfig-compatible
  parser, so Keepsake can pick individual groups and keys instead of copying whole files.
- **Safe restore.** A restore is first computed as a *plan* (what changes, what is
  skipped and why), which can be shown as a diff, and only then executed with the
  Plasma shell stopped.
- **Portable by design.** Hardware-specific state (screen and output configuration,
  screen-bound containments) and bookkeeping files such as `kconf_updaterc` are never
  restored blindly.
- **Changed defaults are a decision, not an accident.** Where Plasma installs KConfigXT
  definitions, the archive records the old system's defaults for every key in scope,
  set or not. If a key was at its default before and the default differs on the new
  system, the restore plan asks: keep the old behaviour, or take the new default.
- **The manifest decides where files go.** An archive can never choose its own target
  paths.

## Layout

```
src/keepsake/
  cli.py            command line interface
  manifest.py       loading of the category manifest
  paths.py          XDG directories
  kconfig/          lossless KConfig-compatible INI parser and writer
  manifests/        manifests per Plasma major version
tests/
```

## Development

```bash
uv run keepsake --help
uv run pytest
uv run ruff check
```

`KEEPSAKE_TEST_REAL_CONFIG=1 uv run pytest` additionally checks that every KConfig file in
your `$XDG_CONFIG_HOME` round-trips and that each entry is formatted exactly as KConfig
wrote it. The files are only read.

Without uv: `python -m venv .venv && .venv/bin/pip install -e . pytest`.

KTextEditor (Kate, KWrite, Ark) writes all its settings and keeps their defaults in C++.
Keepsake ships a table of them per version, generated from a KTextEditor checkout:
`python3 tools/ktexteditor_defaults.py <path to ktexteditor>`. Run it again for a new KF
release.

The icon, a keepsake box holding Plasma desktops, is in `src/keepsake/gui/icons/`: the
full drawing (`keepsake.svg`, 48 px grid) and simpler ones for 22 and 16 px, as Breeze
icons have. Next to them, `keepsake-isometric.svg` is a version for larger places (the
start screen, a project page), made by `tools/isometric_icon.py`.

## License

Keepsake is free software, licensed under the GNU General Public License, version 3 or
(at your option) any later version. See [LICENSE](LICENSE).

## Reference

The INI format is specified by KConfig's own implementation, `src/core/kconfigini.cpp`
in [KConfig](https://invent.kde.org/frameworks/kconfig). Its autotests are the source for
the parser's test cases.
