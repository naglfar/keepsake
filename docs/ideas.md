# Ideas and open points

How the finished parts work is described in [details.md](details.md) and
[appimage.md](appimage.md); an idea that has been built is removed here.

## For a first official release

There is no date for it: it should be useful first, so what is missing comes before the
release.

### What is saved

- **Commands with a shortcut.** Only the key is saved (`kglobalshortcutsrc`, `[services]
  [net.local.<name>.desktop]`), not the command: System Settings writes it to a `.desktop`
  file in `~/.local/share/applications`, those taken over from Plasma 5 are in
  `~/.local/share/kglobalaccel`. On a new system the key does nothing, and nothing says so.
  - Save these files, only those with `X-KDE-GlobalAccel-CommandShortcut=true`.
  - Adjust the home folder in `Exec`, as in settings.
  - Show the name and the command instead of the file's name.
  - Name commands whose program or script is missing, as for launchers.
  - Open: whether the running shortcut service takes a new command at once.
- **Scripts of these commands,** on by default, to be left out when saving. Users expect them
  to come along. Built as "additional files", not only for shortcuts, as moving to a new
  system needs single files from the home folder anyway (see "Beyond Plasma").
  - Saving looks for files in the home folder in the command, also after an interpreter
    (`python3 ~/scripts/light.py`), and lists them. Very large files and those outside the
    home folder, where a restore could not write, are only named.
  - Only the script itself: what else it loads or needs cannot be told reliably, and its
    folder may be a whole project. The dialog should say so.
  - They return to the same place in the home folder and stay executable. If another version
    is there, it stays unless the user chooses the one in the backup. Undo covers them.
  - So far a backup never decides where something is written, only the manifest does. Here the
    path comes from the backup, so: only files that a saved command names, only below the
    home folder, never over something else without asking.
- **Notifications** (`plasmanotifyrc`), without "Do not disturb until" and the notes on which
  applications have been seen.
- **Power management and screen lock** (`powerdevilrc`, `kscreenlockerrc`). The most likely not
  to suit another computer. May name commands to run, so scripts as above.
- **Search, session and sound** (`krunnerrc`, `ksmserverrc`, `klipperrc`, `plasmaparc`).
- **Left out on purpose,** to be named in the README: region and language (a language missing
  on the new system leaves the session with an invalid one), network, Bluetooth and
  KWallet (credentials, or tied to the device), file indexing, autostart and default
  applications (name folders and programs that may be missing), the arrangement of screens
  and background services.

For each new file: which entries are only state, which update scripts belong to it, what is
different in Plasma 5, whether it works at once or after the next login.

### Before the release

- **Small faults** from the fifth review, see "Minor and still open" in
  [reviews-and-tests.md](reviews-and-tests.md). The first to fix is M4, as users see it: a file
  that two categories share is counted twice.
- **Test in virtual machines** with the finished AppImage, as described in
  [reviews-and-tests.md](reviews-and-tests.md): the fixes of the last two reviews and everything
  saved since have only been tested automatically.
- **README.** Pictures, how to install it (the AppImage, or from a checkout), a status that
  fits, and what is not saved. Next to "Only restore archives you made yourself", also that
  backups are private and not meant to be passed on.
- **AppStream metainfo** under the app id (`org.amilias.keepsake`), for Discover and later
  Flathub, which verifies the id with
  `https://amilias.org/.well-known/org.flathub.VerifiedApps.txt`.
- **CI.** The tests and ruff on each push, with Python 3.11 and the current one. Later a job
  that loads the GUI offscreen in a container of the oldest supported distribution, to
  notice a missing QML module before a user does.
- **The lowest versions for the GUI without the AppImage.** Started from a checkout or a
  distribution package, it uses Kirigami, Kirigami Addons and PySide6 of the system. The
  AppImage brings its own, so older systems have a way, and native packages are only worth
  it where KF6 is current. So: set the floor to what it is developed and tried with (around
  KF 6.30, Kirigami Addons 1.14), write it into the README, and replace the two stand-ins
  for older versions: `CountBadge.qml` with `Kirigami.Badge` (Kirigami 6.26), the
  collapsible cards in `GeneralPage.qml` with `FormCard.FormDelegateCollapsible` (Kirigami
  Addons 1.14).
  Versions in December 2026 (Repology), Kirigami / Kirigami Addons: Arch, Manjaro,
  Tumbleweed, Gentoo, KDE neon, Fedora 44 6.33 / 1.16; Debian 14 6.32 / 1.16; Fedora 43
  6.30 / 1.12; Kubuntu 26.04 LTS 6.24 / 1.11; Debian 13 6.13 / 1.7; Kubuntu 24.04 and
  Leap 15.6 only KF5. The LTS releases take the AppImage.

## To keep up to date

- **Migrations.** Which `.upd` files belong to a category is listed in the manifests;
  Plasma and applications add new ones.
- **Changed defaults, names of settings, KTextEditor's defaults.** With a new Plasma, run
  `tools/changed_defaults.py`, `tools/check_setting_names.py` and
  `tools/ktexteditor_defaults.py`.

## Later: what is saved and restored

- **Wallpapers outside the data directories.** A wallpaper in `~/Pictures` is only a path
  in the layout; it could be saved along with the layout.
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
  - KRunner C++ plugins keep theirs in `~/.config/krunnerplugins/<plugin id>rc` (KF6
    convention), with the id from the installed files: an exact match, ticked by default.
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
- **Settings of KWin scripts and effects.** They are saved and restored, and the GUI has the
  name of each script and effect. But the defaults of their single values are unknown, so
  every value counts as "no default known", and one left at its default looks like a
  change, also when comparing backups. The values show by their raw keys. Open:
  - Defaults: read `contents/config/main.xml` (the kcfg format `defaults.py` already
    reads) of every installed script and effect, in `~/.local/share/kwin/{scripts,effects}`
    and `/usr/share/kwin/...`, for the group `[Script-<id>]` / `[Effect-<id>]`. Saving
    then records them in `defaults.json` too.
  - Names: from the script's settings dialog (`contents/ui/config.ui`, widgets named
    `kcfg_<Key>`), with the script's name from `metadata.json` as the section.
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
    `known/setting_names.toml`. Not in it: single window rules and the settings of effects.
  - A setting is found by its key name alone (the binding does not say which file), so a
    generic name like `delay` could name an unrelated key of another Plasma file. Names
    with two different labels are left out already.
  - Values are named for combo boxes, radio buttons and title bar buttons; a checkbox's
    true and false show as "on" and "off", and theme ids (cursor theme `breeze_cursors`)
    are not yet looked up by their theme's name.

## Later: interface and packaging

- **A layout page in the GUI,** to place single panels and widgets, such as those of missing
  screens. The CLI can do it (`layout show`, `layout restore`).
- **An export to pass on.** Backups are private: they hold paths, names of devices and
  activities, and the coordinates for night light. If sharing a setup turns out to be a
  real wish, an export of its own could filter such data out, rather than leaving it out of
  the backups.
- **Comparing backups.** `diff --base` and "Compare with…" show it as "from → to". Open: both
  values side by side, and comparing the backups of one machine over time (a history).
- **Dates and sizes** look the same in every language (`2026-12-23 16:45`, `98.3 MiB`), and
  argparse's errors about wrong arguments are English.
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
