# Ideas and open points

Collected along the way; not planned in any particular order.

## Open

- **Migrations across versions.** A restore runs again the kconf_update scripts and the
  shell's layout scripts that the backup missed, for the restored categories; which
  `.upd` files belong to a category is listed in the manifests and needs keeping up to
  date as Plasma and applications add new ones.
- **Supported versions.** Keepsake is meant for moving away from old LTS releases, so it
  has to run there, at least for saving.
  - Core and CLI need Python 3.11 and nothing else, which every current distribution has.
    There is a manifest for Plasma 5.27 (Kubuntu 24.04 LTS) and Plasma 6. The GUI needs
    KF6, so on a Plasma 5 system saving is done with the CLI (or a Flatpak later).
  - KTextEditor's defaults are only known for KF6; KF5 values are judged by them too.
    The generator could read the KF5 tags as well.
  - Started from a checkout or a distribution package, the GUI uses Kirigami, Kirigami
    Addons and PySide6 of the system. The AppImage (and a Flatpak later) brings its own,
    independent of the distribution's age, so older systems have a way of their own and
    native packages are only worth it where KF6 is current. So: set the floor of the
    native GUI to what it is developed and tried with (around KF 6.30, Kirigami Addons
    1.14), write it into the README and the package dependencies, and replace the two
    stand-ins for older versions with the real thing: `CountBadge.qml` with
    `Kirigami.Badge` (Kirigami 6.26), the collapsible launcher card in `GeneralPage.qml`
    with `FormCard.FormDelegateCollapsible` (Kirigami Addons 1.14).
    Versions in December 2026 (Repology), Kirigami / Kirigami Addons: Arch, Manjaro,
    Tumbleweed, Gentoo, KDE neon, Fedora 44 6.33 / 1.16; Debian 14 6.32 / 1.16; Fedora 43
    6.30 / 1.12; Kubuntu 26.04 LTS 6.24 / 1.11; Debian 13 6.13 / 1.7; Kubuntu 24.04 and
    Leap 15.6 only KF5. The LTS releases take the AppImage.
  - In a Flatpak, `/usr` is the runtime: .kcfg files, .knsrc files, kconf_update
    scripts, colour schemes and .desktop files have to be read from the host
    (`--filesystem=host-os:ro`, seen at `/run/host/usr/share`), and kscreen-doctor,
    systemctl, busctl, plasmashell and kconf_update run on the host through
    `flatpak-spawn --host`. The Flatpak brings its own Qt 6 and KF6, so it also runs on a
    Plasma 5 system. Plan B if it turns out too unwieldy: a small save window with
    QtWidgets and PySide6 from PyPI, which needs no Kirigami from the system.
  - An AppImage brings its own Qt and KF6 too, without a sandbox: built, open points in
    [appimage.md](appimage.md).
  - Fonts in the AppImage: without plasma-integration, kdeglobals' fonts are not read.
    Qt's generic theme gives `Sans Serif 9` instead of Noto Sans 10, and as small font its
    fallback `DejaVu LGC Sans 12`, which Kubuntu 24.04 shows in a spaced, narrow face
    (the sidebar's "Plasma 5.27.12"). Fix: from an AppImage, read `font`,
    `smallestReadableFont` and `fixed` from `[General]` in kdeglobals (with `/etc/xdg`,
    Plasma's defaults when missing; `QFont.fromString` reads Qt 5 and Qt 6 strings), set
    the general font with `QApplication.setFont()`, and hand the small and fixed fonts to
    the QML through the backend, as qqc2-desktop-style asks the platform theme for them.
  - A CI job in a container of the oldest supported distribution that loads the GUI
    offscreen would catch such things before a user does.
- **Names of settings.** The GUI names Plasma settings as System Settings does, from the
  QML of the installed modules (`labels.py`, `kcm_sources.py`). Gaps:
  - Modules still written with QtWidgets (screen edges, some of KWin's) compile their
    `.ui` files into code: no labels there. The same holds for a Plasma 5 system as a
    whole. A table generated from the KCM sources (as for KTextEditor) could fill it.
  - In the AppImage (and a Flatpak), the host's plugins cannot be loaded (another Qt): the
    lists of settings show config keys. The QML can be read from the plugin files without
    loading them: a scan for `import QtQuick`, plain or packed with Zstandard, found the
    same 239 settings on Plasma 6.8 in 0.05 s. It needs a Zstandard module for Python
    before 3.14, and the modules' names from their `kcm_*.desktop` files or the plugins'
    metadata. It would replace the helper process everywhere. (Next.)
  - A setting is found by its key name alone (the binding does not say which file), so a
    generic name like `delay` could name an unrelated key of another Plasma file. Names
    with two different labels are left out already.
  - Values are named for combo boxes, radio buttons and title bar buttons; a checkbox's
    true and false show as "on" and "off", and theme ids (cursor theme `breeze_cursors`)
    are not yet looked up by their theme's name.
- **Translating Keepsake itself.** Setting names already come in the session's language
  (from System Settings' catalogues), Keepsake's own texts are English only, so a German
  Plasma shows a mix ("Default changed: Linksklick"). Make CLI and QML translatable with
  a gettext domain of its own (`keepsake`; `qsTr` or KI18n's `i18n` in QML), once the
  GUI's texts settle.
- **Wallpapers outside the data directories.** A wallpaper in `~/Pictures` is only a path
  in the layout; it could be saved along with the layout.
- **GUI, next steps.** The prototype has a save and a restore page. Open: a layout page
  to place panels and widgets of missing screens (the base is `layout show/restore`),
  the per-key diff, choosing categories on restore, and packaging (a Flatpak would bring
  its own PySide6 and Kirigami; KDE Linux and other image-based systems have no
  distribution package to install). With packaging comes an AppStream metainfo file
  under the app id (`org.amilias.keepsake`), for Discover and Flathub; Flathub verifies
  the id with `https://amilias.org/.well-known/org.flathub.VerifiedApps.txt`.
- **KNewStuff bug: `knewstuff-dialog6 --url`.** Its entry page stays empty since
  KNewStuff 6.6: `AtticaProvider::loadEntryDetails` (`src/attica/atticaprovider.cpp`)
  emits the entry it was asked for instead of the loaded content (regression from
  `698e8d64`, "make AtticaProvider reentrant"). Keepsake uses Discover instead, which looks
  entries up by search. A fix is prepared locally (branch `work/fix-entry-details` in the
  KNewStuff checkout), waiting for a merge request.
- **Store client.** Download entries directly through the store's OCS API
  (`content/data/<id>` gives `downloadlink`, `downloadname`, `downloadmd5sum`), unpack them
  by the `.knsrc` `Uncompress` rules and register them: a small KNewStuff in Python, for
  archives without bundled files on systems without Discover. The MD5 sum only guards
  against broken downloads, it comes from the same server.
- **Compare install scripts with the store.** Before running a bundled entry's installer,
  fetch the current store version and compare its install scripts with the saved ones;
  show the script either way, with "identical to the installed version" when they match.
  Install scripts often stay the same across versions, so this adds a check even when the
  entry was updated since. Builds on the store client.
- **Settings of store entries.** Some entries write a config of their own outside the
  manifests (krunner-keepassxc: `~/.config/krunner-keepassxc/config`). No metadata names
  it, and taking all of `~/.config` would also take caches, machine-specific files and
  secrets. Instead, offer files found per entry on the store page, to tick:
  - KRunner C++ plugins keep theirs in `~/.config/krunnerplugins/<plugin id>rc` (KF6
    convention), with the id from the installed files: an exact match, ticked by default.
  - A folder or `…rc` named like the entry's plugin file or program
    (`de.naglfar.krunner-keepassxc.desktop` → `krunner-keepassxc/`): a candidate.
  - `.config/` and `$XDG_CONFIG_HOME` paths in a bundled entry's install scripts: a
    candidate, except what the installer creates itself again (systemd units,
    autostart entries).
  Restored after the entry is installed. As a fallback, single files from `~/.config`
  added by hand, which also serves the "other Linux settings" later.

- **Installed applications.** The original request also asked for "your apps": a list of
  installed packages and Flatpaks, offered for installation on restore (Flatpak directly,
  distribution packages through PackageKit or as a list). Ties in with the launcher check.
- **Designs missing on the new system** (next, after the test in a VM). The settings name
  a colour scheme, a Plasma theme, icons and a cursor; a global theme names them once more
  in its `contents/defaults`. Those installed by a distribution's package are not in the
  backup, and nothing says so: on a real Manjaro system the user's own global theme in
  `~/.local/share/plasma/look-and-feel` is saved, but refers to the colour scheme
  `BreathDark` and the Plasma theme `breath-dark` from `plasma6-themes-breath`. On another
  distribution it arrives without them.
  - The restore should name what is missing before it starts, as it does for launchers
    (`plan.missing_apps`, `launchers.missing`, shown by the CLI and GeneralPage.qml): not
    in the data folders of this system, nor among what the backup brings (files, and store
    entries ticked for installation).
  - Where the names are, in the user's files and as `[file][group] key` in the global
    theme's `contents/defaults`, and what has to exist for them:

    | Setting | Below the data folders |
    |---|---|
    | `kdeglobals [KDE] LookAndFeelPackage`, `DefaultLightLookAndFeel`, `DefaultDarkLookAndFeel` | `plasma/look-and-feel/<name>/` |
    | `kdeglobals [General] ColorScheme` | `color-schemes/<name>.colors` |
    | `plasmarc [Theme] name` | `plasma/desktoptheme/<name>/` (`default` is built in) |
    | `kdeglobals [Icons] Theme` | `icons/<name>/index.theme`, also in `~/.icons` |
    | `kcminputrc [Mouse] cursorTheme` | `icons/<name>/cursors/`, also in `~/.icons` |
    | `kwinrc [org.kde.kdecoration2] theme` | for Aurorae (`__aurorae__svg__<name>`) `aurorae/themes/<name>/` |
    | `ksplashrc [KSplash] Theme` (not saved today) | `plasma/look-and-feel/<name>/` |

    `widgetStyle` and other decorations are compiled plugins and harder to look for.
  - To find out first: what Plasma does without them. `startplasma` skips a colour scheme
    whose file it does not find, and applying a scheme copies its colours into
    `kdeglobals`, which is saved, so the colours may well survive; the Plasma theme
    probably falls back to the default. The VM can show it.
  - Perhaps later: save such designs along, which would make a move complete. Icon themes
    can be very large, and the licence has to allow it.
- **Defaults of the distribution and of the global theme** (after the entry above). KConfig
  knows a layer between a program's defaults and the user's files: the folders in
  `XDG_CONFIG_DIRS`, the first of which wins. Distributions and administrators set
  defaults there. Keepsake only knows the `.kcfg` files. Found while comparing with
  [KConfigEditor](https://invent.kde.org/system/kconfigeditor), which browses settings by
  the same `.kcfg` files.
  - On Manjaro the variable reads `~/.config/kdedefaults`, `/etc/xdg`,
    `/usr/share/manjaro-kde-settings/xdg`. `/etc/xdg` had nothing that mattered.
  - `kdedefaults` holds what the global theme sets and need not be saved. At login
    `startplasma` compares its file `package` with `LookAndFeelPackage` and writes the
    folder anew if they differ (`startkde/startplasma.cpp`, `KLookAndFeelManager` in mode
    `Defaults`; read in the source, not tried). So a restored global theme shows fully only
    after the next login.
  - Untouched defaults of the old distribution should not be restored: they are its style,
    not the user's settings.
  - What is wrong today is only the origin shown for a value, for 3 of 1,290 saved entries
    on that system: a number of desktops set by Manjaro is "unknown" instead of default; a
    window switcher put back to Plasma's default, against the global theme's, counts as
    default and is hidden; a Konsole profile chosen instead of Manjaro's is "unknown".
    All three are restored.
  - Idea: `defaults.load` lays these folders over the values from the `.kcfg` files. The
    backup's `defaults.json` then holds the defaults that really applied, and a restore on
    a system with others asks through the existing question about changed defaults
    (`plan.DefaultDecision`). Older backups stay readable.
  - Open: values from `kdedefaults` must not lead to such questions, as Plasma writes them
    itself once `LookAndFeelPackage` is restored; they are needed only to judge the origin,
    so `defaults.json` has to mark where a default came from. Keys without a `.kcfg` entry
    have no known type. `XDG_CONFIG_DIRS` is set by the session, so it is missing in a
    cron job or over SSH: then `~/.config/kdedefaults` and `/etc/xdg` have to do. In a
    Flatpak they are the host's.
  - A key an administrator has locked there (`[$i]`) ignores the user's value; a restore
    could say that such a setting will have no effect.
- **Flatpak applications.** Each has a config folder of its own
  (`~/.var/app/<app id>/config`), so KDE applications installed that way are not covered;
  KConfigEditor lists them separately for that reason. See also the test case without
  Plasma below.
- **More defaults for "changed by you".** A value's origin is known from KConfigXT
  defaults, from how its writer writes (KConfigXT and KMainWindow only store what
  differs), and for KTextEditor from a table generated from its sources per version.
  Still unknown: settings an application writes from its own code (Kate's `[General]`,
  Konsole, Gwenview). Possible ways: more generated tables for frequent cases, or
  measured baselines: a CI job starts each application once with an empty profile in a
  fresh container per distribution and keeps what it wrote, which works for any
  application without reading its sources. Doing that on the user's machine instead
  would be version-exact but too risky (services started, sessions restored).
- **A CLI that is easier to read** (later). The output is plain text throughout: the plan of
  a restore is a long, even list, in which warnings and the line that says what is being
  done are easy to miss. Noticed when `grep` happened to colour the first word of each
  line. Bold headlines ("Undoing the restore of …"), warnings in yellow, errors in red,
  and paths or unchanged items dimmed would do. Only in a terminal, not with `--json` or
  into a pipe, and off with `NO_COLOR` (https://no-color.org); the 16 basic colours, which
  follow the terminal's scheme; and nothing told by colour alone. A few escape codes in
  one place are enough, without a new dependency.
- **Konsave import.** Read `.knsv` archives as a migration path.
- **Compare two archives.** Done as `diff --base` and "Compare with…" in the GUI: the
  restore plan with another backup as its base (`compare.py`). Open: a side by side view
  of both values instead of "from → to", and comparing a backup with an older one of
  the same machine over time (a history of saves).
- **Opening large archives.** Reading the member list of a backup with an icon theme
  (about 120,000 entries) takes about two seconds, mostly Python's `tarfile` parsing the
  headers. An index of the members written into the archive when saving brings that down
  to 0.7 s; it is done on the branch `perf/archive-index`, and left there until the gain
  seems worth the extra code. Another option: data folders of many small files stored as
  one inner archive.
- **Input settings for another device.** Mouse and touchpad settings are per device
  (`[Libinput][<vendor>][<product>][<name>]`) and come back for the same device. A backup
  records the devices KWin reported when saving (virtual or not, pointer, keyboard,
  touchpad). A restore could offer the settings of a saved device that is missing here to
  a connected one of the same kind: only real devices, mouse to mouse, touchpad to
  touchpad; virtual copies (input-remapper) and a keyboard's pointer interface shown as
  such. Identical devices share one group: there is no serial number in it.
- **Settings of KWin scripts and effects.** Saved and restored already: their groups
  (`[Script-<id>]`, `[Effect-<id>]`) and `[Plugins] <id>Enabled` come with kwinrc in
  "Window management", the scripts themselves with `kwin/scripts` and `kwin/effects`.
  But their defaults are unknown, so every value counts as "cannot be compared" and a
  value left at its default looks like a change, also when comparing backups. And the
  GUI shows the raw keys. Open:
  - Defaults: read `contents/config/main.xml` (the kcfg format `defaults.py` already
    reads) of every installed script and effect, in `~/.local/share/kwin/{scripts,effects}`
    and `/usr/share/kwin/...`, for the group `[Script-<id>]` / `[Effect-<id>]`. Saving
    then records them in `defaults.json` too.
  - Names: from the script's settings dialog (`contents/ui/config.ui`, widgets named
    `kcfg_<Key>`), with the script's name from `metadata.json` as the section.

## Beyond Plasma (later, keep the way open)

Requests to take other settings along are likely: shell rc files, `~/.gitconfig`,
application folders in `~/.config` that are not KConfig. Not planned yet, but the design
should not block it:

- **File formats.** Config entries are KConfig files today. A manifest entry should be
  able to name its format (`kconfig`, or `file` for a whole file copied as it is), so
  other formats can come later (JSON, INI dialects) without a new manifest version.
- **Roots.** Targets are relative to `$XDG_CONFIG_HOME` or `$XDG_DATA_HOME`; dotfiles need
  a third root, the home directory. The archive layout (`categories/<id>/config|data/`)
  would get a matching `home/`.
- **Manifests from several places.** Built in: the Plasma manifest per major version and
  application manifests (`manifests/applications/*.toml`, each with its own shared
  excludes), loaded together. Still to come: manifests for other desktops, and the
  user's own (`~/.config/keepsake/*.toml`). A user's manifest is trusted like the user;
  archives still never choose targets.
- **Secrets.** Dotfiles carry tokens and keys far more often than Plasma settings
  (`~/.ssh`, `.netrc`, credentials in rc files). Hard exclusions and a warning before
  saving such files are needed before this is opened up.
- **Test case: KDE applications without Plasma.** Kate or Dolphin under GNOME (or any
  other desktop) should be saved and restored too. To check on such a system:
  - With no `plasmashell`, the Plasma version is unknown and the Plasma 6 manifest is
    taken; its categories are mostly empty and should not get in the way (or be hidden
    when there is no Plasma session).
  - Stopping the shell, reconfiguring KWin, DBus notifications and kactivitymanagerd must
    all be skipped without errors or warnings that alarm.
  - The GUI runs outside Plasma (Kirigami, desktop style, file dialog via the portal).
  - KDE applications from Flathub keep their settings under
    `~/.var/app/<app id>/config` and `.../data`, not in `~/.config`; a manifest entry
    would need to know both places, and which one the installed application uses.
- **Name and scope.** Keepsake would stay the tool; Plasma remains the first and best
  supported desktop.

## Noted, not planned

- **Wallpapers pointing to missing files.** Found on a real system: a desktop's
  wallpaper pointed to `/tmp/tmpXXXXXXXX/test.png`, left behind by
  `plasma-workspace/appiumtests/wallpapers/installtest.py` when it ran inside a live
  session (its mock cannot take the `org.kde.plasmashell` bus name from the real shell,
  so the real shell applies the test image). A check for missing wallpaper files would
  help the consistency of the running system more than the backup, so it is left out
  for now.
- **Large KConfig files.** Looking up a key in a KConfig document walks its lines, so
  planning and writing a file grows with the square of its changed keys. A real home
  takes 0.09 s; a single file with 3,000 / 10,000 changed keys took 1.0 / 10.5 s. A
  prototype with a key index per document, dropped whenever a line is inserted or
  removed, brought that down to 0.07 / 0.24 s in about 40 lines. The lines of an existing
  document are changed only in `kconfig/document.py` (other modules build new documents),
  so the index would stay in one place. Worth it only once files that large turn up, a
  big `plasma-org.kde.plasma.desktop-appletsrc` being the likeliest.
