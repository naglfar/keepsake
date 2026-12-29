# Ideas and open points

How the finished parts work is described in [details.md](details.md) and
[appimage.md](appimage.md); an idea that has been built is removed here.

## For a first official release

There is no date for it: it should be useful first, so what is missing comes before the
release.

### What is saved

- **Left out on purpose:** passwords and accounts (networks, the contents of KWallet, online accounts,
  the key of KDE Connect), Bluetooth, as the system pairs the devices, and what needs root (login
  screen, printers, date and time, users, firewall). The arrangement of screens is saved, but only
  shown.
- **All pages of System Settings** on Plasma 6.8 were compared with what is saved on 28 December 2026,
  and what was missing has been added. To repeat with a new version of Plasma.

For each new file: which entries are only state, which update scripts belong to it, what is
different in Plasma 5, whether it works at once or after the next login.

### Before the release

- **Virtual machines:** the test of 29 December found three problems, which are fixed. Left are Fcitx
  after an undo, and what `tools/vm_test.py` cannot see, step 7 in
  [reviews-and-tests.md](reviews-and-tests.md).
- **With each release that changes what is saved:** make the pictures in `docs/images` anew
  (`tools/demo.py`), and a backup for `tests/backups/` with `tools/make_test_backup.py`.
- **Two betas**, 1.0.0b1 of 2026-12-25 and 1.0.0b2, are for others to try. For 1.0.0: the version in
  `pyproject.toml`, the version and date in `data/org.amilias.keepsake.metainfo.xml`, release notes,
  and the AppImage with its `.zsync` file.
- **Tidy up the dialog for saving.** It has grown long: a row for each category, and the switches
  at the end are out of sight. To think about: how to make it shorter. The switch "Include fonts,
  scripts, sounds and wallpapers" is to become one for each of these, as they have too little in
  common by now. The same goes for `save --no-files` on the command line.
- **Look for a new version.** A button in "About Keepsake", for those who use the AppImage
  without a program that updates it. Only on a click, as Keepsake does not go online by itself,
  and only in the AppImage: packages are updated with the system.

## To keep up to date

- **Migrations.** Which `.upd` files belong to a category is listed in the manifests;
  Plasma and applications add new ones.
- **Changed defaults, names of settings, defaults of KTextEditor and KWin's effects.** With a new Plasma, run
  `tools/changed_defaults.py`, `tools/check_setting_names.py`, `tools/kwin_effects.py` and
  `tools/ktexteditor_defaults.py`.

## Later: what is saved and restored

- **Folders of a slideshow.** A single wallpaper comes along, the folders of a slideshow are
  only paths.
- **Input settings for another device.** Mouse and touchpad settings are per device
  (`[Libinput][<vendor>][<product>][<name>]`) and come back for the same device. A backup
  records the devices KWin reported when saving (virtual or not, pointer, keyboard,
  touchpad). A restore could offer the settings of a saved device that is missing here to
  a connected one of the same kind: only real devices, mouse to mouse, touchpad to
  touchpad; virtual copies (input-remapper) and a keyboard's pointer interface shown as
  such. Identical devices share one group: there is no serial number in it.
- **Settings of store entries.** Some entries write a config of their own outside the
  manifests (krunner-keepassxc: `~/.config/krunner-keepassxc/config`). No metadata names
  it, and taking all of `~/.config` would also take caches, machine-specific files and
  secrets. Instead, offer files found per entry on the store page, to tick:
  - A folder or `…rc` named like the entry's plugin file or program
    (`de.naglfar.krunner-keepassxc.desktop` → `krunner-keepassxc/`): a candidate.
  - `.config/` and `$XDG_CONFIG_HOME` paths in a bundled entry's install scripts: a
    candidate, except what the installer creates itself again (systemd units,
    autostart entries).
  Restored after the entry is installed. As a fallback, single files from `~/.config`
  added by hand, which also serves the "other Linux settings" later.
- **Flatpak applications.** Each has a config folder of its own
  (`~/.var/app/<app id>/config`), so KDE applications installed that way are not covered;
  KConfigEditor lists them separately for that reason. See also the test case without
  Plasma below.
- **Designs that are not looked for** (what is, see "Designs" in [details.md](details.md)):
  `widgetStyle` and window decorations other than Aurorae, as they are compiled plugins; the
  splash screen (`ksplashrc`); the window and desktop switchers a global
  theme names (`[kwinrc][WindowSwitcher] LayoutName`). A design the old distribution set as
  its default, not the user, is not in the user's files and so not named (see "Defaults of
  the distribution").
- **Installed applications.** The original request also asked for "your apps": a list of
  installed packages and Flatpaks, offered for installation on restore (Flatpak directly,
  distribution packages through PackageKit or as a list). Ties in with the launcher check.
- **Konsave import.** Read `.knsv` archives as a migration path.

## Later: what is known about a setting

- **Defaults of the distribution and of the global theme.** KConfig
  knows a layer between a program's defaults and the user's files: the folders in
  `XDG_CONFIG_DIRS`, the first of which wins. Distributions and administrators set
  defaults there. Keepsake only knows the `.kcfg` files. Found while comparing with
  [KConfigEditor](https://invent.kde.org/system/kconfigeditor), which browses settings by
  the same `.kcfg` files.
  - On Manjaro the variable reads `~/.config/kdedefaults`, `/etc/xdg`,
    `/usr/share/manjaro-kde-settings/xdg`. `/etc/xdg` had nothing that mattered.
  - `kdedefaults` holds what the global theme sets and need not be saved, but for the color scheme
    (`moved_scheme.py`). At login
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
  - A restore puts a setting back to its default by removing it, so the distribution's default
    applies again, as it should. But a value set since that is Plasma's default, against that
    of the distribution, counts as "at the default" and stays.
  - Idea: `defaults.load` lays these folders over the values from the `.kcfg` files. The
    backup's `defaults.json` then holds the defaults that really applied, and a restore on
    a system with others asks through the existing question about changed defaults
    (`plan.DefaultDecision`).
  - Open: values from `kdedefaults` must not lead to such questions, as Plasma writes them
    itself once `LookAndFeelPackage` is restored; they are needed only to judge the origin,
    so `defaults.json` has to mark where a default came from. Keys without a `.kcfg` entry
    have no known type. `XDG_CONFIG_DIRS` is set by the session, so it is missing in a
    cron job or over SSH: then `~/.config/kdedefaults` and `/etc/xdg` have to do. In a
    Flatpak they are the host's.
  - A key an administrator has locked there (`[$i]`) ignores the user's value; a restore
    could say that such a setting will have no effect.
- **More defaults for "changed by you".** A value's origin is known from KConfigXT
  defaults, from how its writer writes (KConfigXT and KMainWindow only store what
  differs), and for KTextEditor from a table generated from its sources per version.
  Still unknown: settings an application writes from its own code (Kate's `[General]`,
  Konsole, Gwenview). Possible ways: more generated tables for frequent cases, or
  measured baselines: a CI job starts each application once with an empty profile in a
  fresh container per distribution and keeps what it wrote, which works for any
  application without reading its sources. Doing that on the user's machine instead
  would be version-exact but too risky (services started, sessions restored).
- **KTextEditor's defaults on Plasma 5.** They are only known for KF6; KF5 values are judged
  by them too. The generator could read the KF5 tags as well.
- **Names of settings.** The GUI names Plasma settings as System Settings does, from the
  QML of the installed modules (`labels.py`, `kcm_sources.py`). Gaps:
  - Settings whose key no module tells are only named if they are in
    `known/setting_names.toml`. Not in it: single window rules, and the settings of effects
    whose dialog is not made with Qt Designer or that have none (cube, overview, zoom).
  - A setting is found by its key name alone (the binding does not say which file), so a
    generic name like `delay` could name an unrelated key of another Plasma file. Names
    with two different labels are left out already.
  - Values are named for combo boxes, radio buttons and title bar buttons; a checkbox's
    true and false show as "on" and "off". A design that is not on this system shows by its id,
    also if the backup has it.

## Later: interface and packaging

- **A layout page in the GUI,** to place single panels and widgets, such as those of missing
  screens. The CLI can do it (`layout show`, `layout restore`).
  It also replaces the hint on the category's page that everything is saved although the
  list there only has the entries of the layout file.
- **A password for a backup,** optional. Backups hold private data and lie on sticks and in the
  cloud. With an encryption that notices changes, nobody without the password could read a
  backup or change it unnoticed, and as the user brings the password along, it works on a new
  computer. Without the password the backup is lost, so never by default. Until then, `gpg` or
  `age` can encrypt the file. Not signatures with a key for each computer: whoever can change
  the files there has the key as well, and on a new computer it is missing, so that a warning
  about an unknown signer would come with every honest backup.
- **An export to pass on.** Backups are private: they hold paths, names of devices and
  activities, and the coordinates for night light. If sharing a setup turns out to be a
  real wish, an export of its own could filter such data out, rather than leaving it out of
  the backups.
- **Comparing backups.** `diff --base` and "Compare with…" show it as "from → to". Open: both
  values side by side, and comparing the backups of one machine over time (a history).
- **Dates and sizes** look the same in every language (`2026-12-23 16:45`, `98.3 MiB`), and
  argparse's errors about wrong arguments are English.
- **Packages of distributions.** Only then do the lowest versions of Kirigami and Kirigami Addons
  matter, as the AppImage and a Flatpak bring their own. By the sources, the window may run from
  Kirigami Addons 1.7 on (Debian 13), which is not tried. A CI job that loads it offscreen in a
  container of the oldest one would notice a missing QML module. `Kirigami.Badge` (6.26) and
  `FormCard.FormDelegateCollapsible` (Addons 1.14) could replace our own, but gain little.
- **CI.** A workflow for GitHub is ready on the local branch `ci/github-actions`: the tests with
  Python 3.11 and the current one, ruff, translations and metadata. Worth it once others
  contribute.
- **Flathub** verifies the application id with
  `https://amilias.org/.well-known/org.flathub.VerifiedApps.txt`, and wants the screenshots in the
  metainfo from a tag or commit rather than from `main`.
- **Flatpak.** For image-based systems such as KDE Linux, next to the AppImage. `/usr` is the
  runtime there: .kcfg files, .knsrc files, kconf_update scripts, color schemes, .desktop
  files, the modules of System Settings and gettext catalogs have to be read from the host
  (`--filesystem=host-os:ro`, seen at `/run/host/usr/share`; `kcm_sources.read()` takes that
  as its `root`), and kscreen-doctor, systemctl, busctl, plasmashell and kconf_update run on
  the host through `flatpak-spawn --host`.
- **Updates of the AppImage** and other points of the build: "Open" in
  [appimage.md](appimage.md).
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
- **KNewStuff bug: `knewstuff-dialog6 --url`.** Its entry page stays empty since
  KNewStuff 6.6: `AtticaProvider::loadEntryDetails` (`src/attica/atticaprovider.cpp`)
  emits the entry it was asked for instead of the loaded content (regression from
  `698e8d64`, "make AtticaProvider reentrant"). Keepsake uses Discover instead, which looks
  entries up by search. A fix is prepared locally (branch `work/fix-entry-details` in the
  KNewStuff checkout), waiting for a merge request.

## Beyond Plasma (later, keep the way open)

Requests to take other settings along are likely: shell rc files, `~/.gitconfig`,
application folders in `~/.config` that are not KConfig. Not planned yet, but the design
should not block it:

- **File formats.** What is restored by setting are KConfig files, and one of Qt's
  (`kconfig/by_qt.py`). Others are copied as a whole (`data`, with patterns if only some files of
  a folder count). For more formats by setting (JSON, INI dialects), an entry should be able to name its.
- **Roots.** Settings are relative to `$XDG_CONFIG_HOME`. Files that are copied as they are can also
  be named from the home folder (`~/` in `data`), which would do for dotfiles.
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
    when there is no Plasma session). A restore then also puts only those settings back to
    their default whose default the backup records, as for another major version of Plasma;
    the version of KDE Frameworks could decide instead.
  - Stopping the shell, reconfiguring KWin, DBus notifications and kactivitymanagerd must
    all be skipped without errors or warnings that alarm.
  - The GUI runs outside Plasma (Kirigami, desktop style, file dialog via the portal).
  - The AppImage takes its icons from the host. Without Breeze there, which only Plasma
    brings for sure, the window has none at all. Tried, and left out as long as this is not
    supported: build `breeze-icons` (`-DSKIP_INSTALL_ICONS=ON -DWITH_ICON_GENERATION=OFF`),
    KIconThemes with `-DUSE_BreezeIcons=ON`, and call `KIconTheme::initTheme()` (through
    ctypes) before the application is created, or icons of one color stay dark on a dark
    window. It adds 3 MB.
  - KDE applications from Flathub keep their settings under
    `~/.var/app/<app id>/config` and `.../data`, not in `~/.config`; a manifest entry
    would need to know both places, and which one the installed application uses.
- **Name and scope.** Keepsake would stay the tool; Plasma remains the first and best
  supported desktop.

## Decided against, or left until it is needed

- **Taking themes of the distribution along.** Built and dropped; the code, with CLI and GUI,
  is on the local branch `feat/bundle-themes`. Where a copy lasts, it helps little: the
  colors in use are saved anyway, and well-known icon themes are large and packaged by many
  distributions. Where it would help, for a Plasma style or global theme of the old
  distribution, it is tied to the version of Plasma, gets no updates and will break some
  day. A copy in the user's folder also hides a package installed later. Naming what to
  install is enough.
- **Panels from Plasma 6 on Plasma 5.** They are left out by default, see "Restoring" in
  [details.md](details.md).
- **Opening large archives.** Reading the member list of a backup with an icon theme
  (about 120,000 entries) takes about two seconds, mostly Python's `tarfile` parsing the
  headers. An index of the members written into the archive when saving brings that down
  to 0.7 s; it is done on the branch `perf/archive-index`, and left there until the gain
  seems worth the extra code. Another option: data folders of many small files stored as
  one inner archive.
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
