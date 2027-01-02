# Keepsake in detail

What the [README](../README.md) leaves out: how a restore behaves, the parts of a backup
that need more than settings, the graphical interface, and the development tools.

## Restoring

A restore backs up every file it changes to `~/.local/state/keepsake/backups/<time>/`
first (under `files/`), lists the files and folders it creates in `absent.json`, and
records each changed key in `restore.json`: together, what it takes to undo it.
`run.json` numbers the runs, as the time in the folder's name is the local one and can jump
back. `source.json` says which backup it was from and which categories were restored, so that the
list of automatic backups can tell them apart.

A restore brings back the state of the backup, not only the settings in it. What the backup
does not have was at its default when it was made; if you have set it since, it goes back to
the default. The plan lists these settings like all others ("At the default in the backup").
Left as they are:

- files such as color schemes that were added since,
- settings of a mouse, touchpad or tablet that was not there when the backup was made (or may
  not have been: only KWin on Wayland lists them),
- shortcuts at their default, such as those of actions that a newer version has brought; one
  that goes back to its default does not get a key that your own shortcut in the backup uses,
- with a backup from another major version of Plasma (or an unknown one), settings that it is
  not known to have had: only those whose default the backup records go back. Within a major
  version, a setting that a later release has brought counts as at its default,
- from another system, the settings of a program, a search plugin or an audio format that has a file
  of its own (`*.notifyrc`, `krunnerplugins/*rc`, `kcmaudiocd_encoder_*_rc`), if the backup does not
  have that file: it may not have been installed there,
- the panels, if the backup has none,
- the version of its settings that an application notes for itself,
- what the backup did not look at: its `keepsake.json` lists the files, groups and keys under
  `scope`, so a later Keepsake that saves more does not take a gap for a default.

An application that had no settings at all when the backup was made, but has some now, is left
out unless you choose it (its switch in the GUI, `--category kate`): most likely you did not
use it yet, and only wanted something else back.

It stops the Plasma shell while writing, so the shell cannot overwrite the restored layout
with its old state, and starts it again afterwards, also when the restore fails or is
interrupted, or its terminal is closed. If it stops part-way, it says how much was written, and
`stopped.json` in the backup folder records it. `--no-reload` only writes the files.

A backup from an older Plasma has missed the update scripts (kconf_update's `.upd` files)
that a newer one ran on its own settings; the restore runs them again on the restored
ones. The files their `File=` lines name are backed up first. A `Script=` line runs a
program that may change other files too, which no line names: before such scripts run,
the restore backs up every file directly in `~/.config` and `~/.local/state` (a link
where it leads), keeps the copies of those that changed, and lists the ones that
appeared in `absent.json`. Changes in their subfolders or elsewhere are not backed up,
and `keepsake undo` does not take them back. Among current scripts, some change
`~/.config/gtk-3.0/gtk.css`, Dolphin's files under `~/.local/share` and Klipper's
clipboard history there.

Running KDE applications take over restored colors, fonts, icons, the application style
and the cursor at once: Keepsake sends the same signals as System Settings. Those with a
color scheme of their own keep it. Of these, the AppImage's own
window takes over the colors only, also when System Settings changes them.

KDE's shortcut service keeps all global shortcuts in memory and writes them all to
`kglobalshortcutsrc` whenever one changes. So a restore and an undo also set the changed
ones there (over D-Bus, with `busctl`), and they work at once; those of applications the
service does not know yet work after the next login. Only your own shortcuts are taken
over: one at its default gets the default of the new system, which may have more keys. A
key your shortcut needs is taken from another action that has it by a new default, and the
restore says so. With `--no-reload`, or if the service does not answer, only the file is
written, and Plasma may overwrite it until you log out.

An update script of KWin for backups of Plasma 5 takes the shortcuts of "Present Windows" away as a
whole, also those you have chosen, although KWin has that effect again. So after the update scripts,
and after an undo, Keepsake adds shortcuts again that were there and are not at their default.
They work after the next login.

Only one restore, undo or layout change runs at a time, whether in the window or in a terminal:
another one is refused until it is done (`~/.local/state/keepsake/lock`).

`keepsake undo` takes the latest restore back: it puts back the files from `files/`, moves
what the restore created into a new backup folder, and turns the launcher favorites back;
`-n` shows what it would do first. A run with nothing left to take back is passed over,
for the one before it. What you or an application have added since to a folder the restore
created stays there, with the folder. A settings file that is a link is put back where the
link leads, also outside your home folder, unless the folder there is gone. It works the
same for a layout change (`keepsake layout restore`), and for an undo, so `keepsake undo`
again brings the restore back. An older restore is undone by naming its folder: `keepsake
undo ~/.local/state/keepsake/backups/<time>`; what changed in the same files since then is
kept in the undo's own backup, and later restores that did so are named first. The window
lists these backups under "Automatic backups" on the start page, and the question before
an undo shows the files on request. If an undo stops part-way,
`keepsake undo` finishes it, and both count as one from then on. What installers of KDE
Store entries did is not undone.

Where you kept a default that is different on the new system, the restore asks whether to keep
it as in the backup or take that system's default (also if you have set something else in the
meantime); `--changed-defaults=keep|adopt` answers that for scripts. What each one changes is
explained in Keepsake's own words (`src/keepsake/known/changed_defaults.toml`); where the old
default has no effect any more, there is no question. A backup from a newer Plasma than the
running one is restored only after a warning (`--allow-newer` with `--yes`), and no update
scripts are run on it: those of an older Plasma are not made for its settings.

If it even comes from a newer major version, the panel layout is left out unless you choose
it (its switch in the GUI, `--category panels`). Tried with a backup of 6.8.4 on 5.27.12: the
panel was gone after the restore, and `undo` brought it back. Why was not looked into, as
Plasma has no way back from 6 to 5 and the layout would have to be converted.

A color scheme is a special case. At login, Plasma compares a checksum of it with the one in
`kdeglobals`. If they differ, as after a restore on a system with another version of the scheme, it
applies the scheme again and moves its name to `kdedefaults/kdeglobals`, the file with what the
global theme sets. So a name there that is not that of the global theme is saved as your choice. A
restore notes which scheme applied before, and an undo names it if another one does by then.

## Settings for one system only

Some settings only fit the system they were made on, such as those for its graphics card, for
one of its screens, or for a program it has. They are saved like all others, and restored on the
same system. With a backup from another one they stay as they are here, unless you want them (a
switch on the page of the category, which lists them below it, or `--system-specific`). Which ones
these are is in the manifests (`system_specific`).

A backup notes which system it is from: a hash made from `/etc/machine-id`, not that id itself.
A new installation is another system, also on the same computer, as programs and folders may be
missing. Backups made by 1.0.0b1 and 1.0.0b2 do not have the note, so they count as from another
system.

## Desktops and panels

Each activity has desktops of its own, and the Plasma shell deletes those of an activity that does
not exist. So activities are saved with their name, icon and description. One without a match here is
made, others take the saved name. A match has the same id, else the same name, or is the only one or
the current one on both systems. Activities made here since the backup stay. The service for activities
only reads them when it starts, so a restore and an undo start it again while the shell is stopped.
Which activity is the current one is state. Backups made by 1.0.0b1 and 1.0.0b2 have only the names
of the activities: from them none is made, and the plan warns about desktops that would be lost.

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

The arrangement of the screens is not restored: KWin has it in memory and writes its file
(`kwinoutputconfig.json`) anew when the session ends. A backup only notes size, scale, position,
refresh rate, rotation and HDR of the screens that were on, which the window shows for
information.

## Backups of earlier versions

A backup file is never changed. Keepsake sees to the differences when it opens one, of which
there are three kinds:

- **Categories** are only a view. The manifest of the Keepsake that opens a backup says which
  setting belongs to which category (`grouping.py`), by file, group and key, not by the folder in
  the archive. The same goes for what was looked at when saving, which tells what goes back to its
  default. So categories can be split, merged or renamed without a table of what was moved.
  The other way round, an earlier version leaves out categories it does not know, and says so.
- **The format** has a number (`format` in `keepsake.json`), which only goes up if an earlier
  version would misread the backup. What is merely new in it is optional when read. With format 2,
  opening a backup gets a step from 1 to 2, later one from 2 to 3, run one after the other, so that
  the rest of the code only knows the latest. A backup of a newer format is refused with the
  advice to update.
- **What KDE changes** depends on the version of Plasma, not of Keepsake, and is translated with
  the restore (`power.py`, `search.py`, `migrations.py`).

`tests/backups/` has backups made by 1.0.0b1 to 1.0.0b4, and gets one of each release that
changed the format or the categories (`tools/make_test_backup.py`). Each must be restored in full by
all later versions (`tests/test_old_backups.py`).

## Files that cannot be read

A file or folder that belongs in the backup but may not be read, such as one that belongs to
root, does not stop the rest: `save` and the start page name it, and a restore treats it as
not looked at. The other way round, a restore leaves out a settings file here that it cannot
read, and says so.

## Power, screen lock and session

Plasma 5 keeps the profiles of the power management in `powermanagementprofilesrc`, Plasma 6
under other names in `powerdevilrc`. PowerDevil takes the old file over once, at the first login
to Plasma 6. On a new system that has already happened when a backup is restored, so Keepsake
translates the settings itself (`power.py`, after PowerDevil's `powerdevilmigrateconfig.cpp`),
and the plan shows them as Plasma 6 has them. Where a profile of Plasma 5 has no group for
something, it is off, and is restored as off.

Both services are told to read their settings again after a restore or an undo, as System
Settings does. The wallpaper of the lock screen and scripts that the power management runs come
along, see "Files that settings name". Settings the computer does not support, such as for a lid, do nothing.
Of login and logout, the applications open at the last logout are not saved, which is only state.

## Search, clipboard and volume keys

Saved are the settings of KRunner and its search plugins, and the web search keywords. Search
plugins that are not KDE's come along if they keep their settings in `krunnerplugins/`, as is
common for those in C++. The clipboard and the volume keys are in the category "Other settings". Not saved
is what is only state: the history of the search and the clipboard, and which devices are muted.

Web search keywords the user added or changed are files, in `kservices5/searchproviders` with
Plasma 5 and in `kf6/searchproviders` with Plasma 6, where a restore puts them.

Plasma 6 does not look at whether Plasma 5 kept a history of searches, so Keepsake translates
that (`search.py`): a history that was switched off stays off. The old names of clipboard
settings are left as they are, as Plasma takes them over each time it starts. The clipboard is
told to read its settings again, which works since Plasma 6.3. Before that, they apply at the
next login. Its actions are not in `klipperrc` but in `plasmashellrc`, as it runs in the Plasma
shell, and apply at once, as the shell is started again anyway. Commands in them that are
missing here are named in the plan.

## Small settings

- **File search** (Baloo): whether it is on, and whether it searches contents. The folders are
  those of one system. Not saved are the lists of files that are never indexed, as Baloo brings
  them up to date by itself. Without file search here, it starts with the next login.
- **Spell checking** (`KDE/Sonnet.conf`): the languages, and the words the user has added. Qt
  writes this file and not KConfig, and escapes values in another way. So they are saved and
  restored just as they are in the file. Applications read it when they start.
- **Recent files:** of which applications they are remembered, and for how long, not the files.
- **Software updates, background services, user feedback** are for one system only.
  A service that is switched on starts at once (Plasma 6), one that is switched off ends with
  the session. What services keep in `kded5rc` besides that is state.
- **Audio CDs:** all but the drive.
- **Region and language** (`plasma-localerc`, and the unit for file sizes in `kdeglobals`): restored everywhere, but only what is installed. With
  a locale that is missing, programs fall back to plain English, so the one here stays and
  the plan names it. A language without translations here does no harm. It counts at the next login.
- **Folders** for documents and the like (`user-dirs.dirs`): restored everywhere, but only folders
  that exist, as `xdg-user-dirs-update` would replace others by the home folder at login. Missing ones
  in the home folder are created if you want that (a switch on the page of the category "Power and
  session", or `--create-folders`), and an undo takes them away again if they are still empty.
  What only this system has a folder for stays as it is.
- **KWallet** (`kwalletrc`): its settings, for one system only. Neither passwords nor which
  applications may read them.
- **Proxy** (`kioslaverc`): for one system only. Its address can have a password in plain text.
  That is saved like the rest, but the dialog for saving, the command line and the setting itself
  say so. Other groups of the file may have passwords for network folders and are left out.
- **Automatic mounting** (`kded_device_automounterrc`): for one system only. Which devices were
  seen is state.
- **Tiles for windows and the brightness for HDR in Windows applications** (`[Tiling]` and
  `[Windows_HDR]` in `kwinrc`) belong to one screen, so they are for one system only. KWin reads the
  tiles at login. Tiles for a screen or virtual desktop that is not in the backup stay.
- **Actions for devices** (`solid/actions`): files that name a program, as commands with a global
  shortcut do. A script in the home folder comes along, and the plan names what is missing.
- **Entries of the context menu** (`kio/servicemenus`, with Dolphin): the same. Also which entries are
  shown (`kservicemenurc`). Files of an entry from the KDE Store are in both, as its installer puts them
  there. They stay executable, as KDE does not run them otherwise. Nothing is said about a line that
  needs a shell.
- **Places** in the sidebar of Dolphin and the file dialog (`user-places.xbel`): the order, names, icons
  and hidden ones are those of the backup. Places that only this system has stay, below the others.
  From another system, a place on a disk that is missing here is only restored if you want it. One in
  the home folder always is, as the folder may come later. KDE's own places for documents and the
  like lead to the folders of this system if they are called something else here.
- **Add-ons installed by hand:** task switchers, window decorations, wallpaper plugins, templates for
  panels, display styles for sensors. Those from the KDE Store are references, as with widgets.
- **Color themes of Kate** (`org.kde.syntax-highlighting`): those made in Kate, and added languages for
  syntax highlighting. KWrite and other editors of KDE use them too.
- **What is set up in Kate:** snippets (`ktexteditor_snippets`), external tools and the settings for
  language servers, formatting and debuggers (`~/.config/kate`), keyboard macros, file types
  (`katemoderc`), and the bookmarks of its file browser, which are added like those of Dolphin. Also
  the sessions that have a name, with the paths of their files.
- **Language of single applications** (`klanguageoverridesrc`, with the region): chosen in their Help
  menu. Without the translation here, the application uses the next language.
- **Previews and network folders** (with Dolphin): how previews of videos and photos look
  (`ffmpegthumbsrc`, `jpegcreatorrc`), and the folders that were added in `remote:/` (`remoteview`),
  which have no passwords.
- **Kid3, Konqueror, Krusader and Tellico:** without what was typed or open last. Of Krusader also your
  own actions and bookmarks, of Tellico the templates and data sources, but not the collections. Kid3
  keeps the password for a proxy in plain text, and so does the backup.
- **Other applications:** programs that offer less than about 100 settings share a page: Elisa,
  Filelight, KCalc, KolourPaint, KRename, KSystemLog, Okteta and Yakuake. What counts is what a program
  offers, not how much is in the file of one user. Elisa's database with the ratings and how often a
  song was played is not saved. The screen that Yakuake opens on is for one system only, and its
  terminal has the profiles of Konsole.
- **Icons on the desktop and in panels** (`plasma_icons`, with the panels): Plasma keeps a file for each,
  a copy of the application's or a link, with the name and picture you gave it. The picture and a script
  that it starts are saved as well. If you only restore a single panel or widget, this file is not
  restored, and Plasma makes it anew from the address.
- **Options of window decorations** (`auroraerc`, with Appearance): the size of the buttons for each
  decoration from the KDE Store, and what Plastik has. They are kept also for those not in use.
- **Bookmarks** of Dolphin, the file dialog, Konqueror and Kate's file browser: the order, folders and names are those of the
  backup, and bookmarks that only this system has are added in their folders. Nothing is removed. Dolphin
  shares the file of the file dialog (`kfile/bookmarks.xml`) if there is one, and else has its own
  (`dolphin/bookmarks.xml`). A restore puts them where Dolphin reads them.
- **Display style for all folders** in Dolphin (`dolphin/view_properties/global`): icons or a list, the
  order, hidden files. Newer versions of Dolphin keep it in an extended attribute of that folder. A
  backup reads that too, and a restore writes the file, which Dolphin reads first. The styles of single
  folders are not saved, as they belong to folders that may not exist elsewhere.
- **Questions before deleting** (`[Confirmations]` in `kiorc`, with Dolphin): all KDE applications use
  them. What opening a script does (`[Executable scripts]`) is for one system only, as it may be set to
  run scripts without asking.
- **Fields in Dolphin's information panel** (`baloofileinformationrc`): with the version that Dolphin
  notes there, as it sets all fields back without it.
- **Pages of the System Monitor** (`plasma-systemmonitor/*.page`): those that were added or changed,
  with their order, the hidden ones and the one to start with (`systemmonitorrc`). Pages from the KDE
  Store are saved as well, as they are changed in the same file. A page names its sensors, such as
  those of a disk or a network card. Where one is missing, System Monitor offers to replace it.
- **Trash** (`ktrashrc`): how large it gets and how long it keeps files, for each disk. The
  settings are filed under the path of the trash, which is adjusted to the home folder here. Those
  for other disks are for one system only.
- **Free space and file dialog** (`freespacenotifierrc`, `[KFileDialog Settings]` in `kdeglobals`):
  without recent files and sizes of the window.
- **Remote desktop** (`krdpserverrc`): for one system only, as it opens the desktop to others. Without
  the certificate, and without the switch for starting it at login, which systemd has.
- **Input methods** (Fcitx 5, `~/.config/fcitx5`): what you type with, shortcuts and settings, but
  not what the input methods have learned. Fcitx writes its list anew when it ends, so a running one
  is told of a restore and an undo. If an undo takes away the files, it gets
  your keyboard layouts, as it begins with. Its own reset can crash it, so that is not used. Fcitx leaves out input methods that are not installed here.
- **Legacy X11 applications:** what they may read (`[Xwayland]` in `kwinrc`). KWin itself writes
  the scale next to it, so that is not saved.

## Notifications

`plasmanotifyrc` has the settings of Plasma and those for single applications, and
`<program>.notifyrc` whether single events of a program show a popup or play a sound. As any
program can have such a file, the manifest names them with a pattern (`*.notifyrc`): it only
matches files directly in `~/.config`, whatever an archive has. Not saved is what is only
state: until when Do Not Disturb is on, whether it has muted the sounds, and which applications
have ever sent a notification. A sound file of your own comes along, see
"Files that settings name".

## Commands with a global shortcut

A command given a shortcut in System Settings, such as a script, is in two places: its key in
`kglobalshortcutsrc`, and the command in a desktop file in `~/.local/share/applications` (or in
`~/.local/share/kglobalaccel`, if Plasma took it over from KHotkeys). Keepsake saves both
with the shortcuts (`commands.py`). The folder is the one of all applications, so only files
marked with `X-KDE-GlobalAccel-CommandShortcut=true` are saved. A restore takes no others from
an archive either, replaces only a command by a command, and writes none that has the name
of an application of the system, which it would hide.

The home folder in the command is adjusted. The script itself comes along if it is in the
home folder, see "Files that settings name". If it or its program is missing after all, the plan names the command with the launchers that will not work. The running
shortcut service is told of a new command as System Settings does it, so the key works at once.
If it does not find the command within a few seconds, it works after the next login.

## Fonts and GTK applications

- **Your own fonts** in `~/.local/share/fonts` and `~/.fonts` are saved as they are and restored
  to the same place. `save --leave-out fonts`, or a switch when saving, leaves them out.
- **Missing fonts:** the plan names the fonts that restored settings ask for and that are neither
  here nor in the backup, also those in Konsole's profiles, and `save` names the ones in use that
  come from a package. The setting is restored all the same. Until the font is installed, another
  one is used. Keepsake asks `fc-list` for the fonts, and without it says nothing about them.
- **How fonts are drawn** (`~/.config/fontconfig`): System Settings writes `fonts.conf` there, and
  you may have rules of your own. All of it is saved. The order of the colors in a pixel
  (`rgba`) is that of the screen: from another system, the one here stays, unless
  you want its system-specific settings. Links in that folder that lead out of it are not restored.
- **GTK theme:** Plasma hands colors, fonts and icons on to GTK applications by itself, but
  not the theme you chose, so that is saved (`gtk-3.0/settings.ini`). A restore has Plasma's
  service for GTK set it everywhere, or it takes effect for GTK 3 only if that service does not run.
  If the theme is missing, the current one stays. Your own themes in `~/.local/share/themes`
  and `~/.themes` come along, those from the KDE Store as other things from there.

These folders are always looked for in `~`, also if `XDG_CONFIG_HOME` leads elsewhere.

## Programs and autostart

- **Default applications** (`mimeapps.list`) come back also for applications that are missing here,
  which the plan names. Such an entry does nothing until the application is installed, and then it
  counts at once. Until then, the application that opens the file here stays, written behind it.
  From another system, associations here that the backup does not have are kept.
- **Your own file types** are in `~/.local/share/mime/packages`, where programs put theirs as
  well. Only files named after the one type in them are saved, as System Settings makes them. After a
  restore or undo, Keepsake runs `update-mime-database`, without which no application knows them.
- **Terminal and web browser** are in `kdeglobals`, but belong here and not to the appearance.
- **Autostart:** programs and scripts at login (`~/.config/autostart`), scripts before it and at
  logout (`env` and `shutdown` in `~/.config/plasma-workspace`), also what is switched off there.
  As they run without asking, all of them are system-specific: from another system,
  they are only restored if you want it, and so are the scripts in your home folder that only they
  name. For a script at logout, System Settings makes a link. Its content is saved, and restored as a
  file. A link that is here stays. What is added here since the backup stays, too.
  A script that only the autostart uses comes along with it. If it has another version here, you are
  only asked about it if the autostart is restored.
- **Your own applications** are in `~/.local/share/applications`, where programs put theirs as well.
  Saved are commands you typed into "Open With" and what the menu editor has written, both known by
  the entries KDE writes, and those that stand in for an application of the system. The latter are
  only restored where the system has that application, too, and from another system only if you want
  it: they have the command of the old system, which may not work here. One of a program with the same
  name stays.
- **The application menu:** what you moved, hid or deleted in the menu editor
  (`~/.config/menus/applications-kmenuedit.menu`), with the folders it names.
- **Permissions of Flatpak applications** (`~/.local/share/flatpak/overrides`), as on their page in
  System Settings. What you allowed when an application asked is in a database and is not saved.
- **KDE Connect:** the settings for each device, with the commands it may run. The device keeps its
  id, so they count again once it is paired with the new system. The key of this computer and the
  list of trusted devices are never saved, nor are scripts that such commands name. Restored
  settings count from the next login.

## Files that settings name

Some settings are only the path of a file: a script with a global shortcut, one that the power
management or the clipboard runs, the sound of a notification, the wallpaper of the desktop or
the lock screen, the picture of an icon in a panel. Such files are saved with the category of the setting (`home_files.py`) if
they are in the home folder.

When saving, there is a switch for each sort of file, and on the command line `save --leave-out`
with `fonts`, `scripts`, `sounds` or `wallpapers`, which can be repeated. That also leaves out
your own folders for them, such as `~/.local/share/wallpapers`. `--no-files` is all four, the
pictures of icons, and the files you have added.

- Of a command, it is the program, and after an interpreter such as `python3` the script. What
  else a command names stays out, as it may be anything. What a script itself needs cannot be
  told, so it has to be copied by hand.
- Files over 32 MiB, those that cannot be read, and anything in `~/.ssh`, `~/.gnupg` and
  `~/.pki` stay out, also when a link leads there. `save` names them.
- They are restored to the same place in the home folder, and scripts stay executable. If
  another version is there, it stays, unless you want the one from the backup
  (`--replace-files`, or a switch on the page of the category). Undo covers them as all other
  files.
- A file that settings of several categories name comes along with each of them.
- The home folder is adjusted in the settings, but not inside a script.

Wallpapers and sounds are also saved from elsewhere, as those that came with the old system are
hardly on another (`system_files.py`), but only what you have chosen: anything preselected is a
default, and the new system has its own. A copy comes into your own folders:

- **Wallpapers** into `~/.local/share/wallpapers`: a picture up to 32 MiB, or a folder with one for
  each resolution up to 64 MiB. The setting leads there, also if the new system has one at the same
  path, as that may be another picture. Only if the setting here already names that path, all
  stays as it is, such as on the same system. Plasma's own Next stays out, as every system has it.
- **The sound of an event** into `~/.local/share/sounds`, in the same way. If the setting only has
  a name, as often in Plasma 5, it is copied only if the new system has no such sound.
- **The sound theme in use** also there, if the new system has none of that name. Ocean stays out.
  Themes you have installed yourself belong to the appearance, as other designs do.

Wallpapers and sounds that are missing after a restore are named with the missing designs.

This is the only case in which a path comes from the backup, and in a made-up one the settings
that name it are made up as well. So besides being named by a setting that is restored too, a
file has to be in a harmless place: only below the home folder, not through a link that leads out
of it, and no script where the session would run or read it by itself, such as in autostart,
directly in `~/.config`, as `~/.bashrc` or among the applications. Some are only restored on request,
by an option or a switch on the page of the category:

- a program with the name of one the system has, as it might run in its place (`--allow-same-name`),
- from another system, a script in a hidden folder, such as `~/.bashrc.d` or `~/.config/mpv`
  (`--allow-hidden`): many programs run what is in theirs, and Keepsake cannot know them all. Not in
  `~/.local/bin`, which is meant for scripts.

Sounds and pictures need a matching ending and are never executable. What a restore leaves out for such a reason is named under "Good to know".

## Files you add yourself

Programs that Keepsake does not know can matter as much for how your desktop works: the settings of
a KRunner plugin, of a KWin effect, of a tool for mouse buttons. `keepsake files add` puts files and
folders of the home folder on a list (`~/.config/keepsake/files.json`), and each backup has them from
then on. `files list` says what they hold, `files remove` takes one off the list
(`added_files.py`). They are saved whole and as they are, with links and permissions. The
page "Added files" of the window does the same.

**Nearly anything can be added,** as it is your choice, with these limits:

- Not the home folder, `~/.config`, `~/.local` and the like: they hold the files of all programs. Nor
  what belongs to Keepsake, and backups, as each would hold all those before it.
- Files that Keepsake looks after itself are left out of a folder, whichever categories you choose:
  no file is written by two parts of a restore. `files add` names them. Links are followed for that,
  as for a repository with dotfiles. A script that a setting uses may be in both.
- Of several files given at once, those that cannot be added are named, and the others are added.
- Asked about first are folders over 100 MB, files that may run by themselves (`~/.bashrc`,
  `~/.config/systemd`) and those with keys (`~/.ssh`): **a backup is not encrypted.**

**Suggestions:** `files list` and the page name what you may want to add, and leave the choice to you
(`suggestions.py`). That is what belongs to a program from a short list if it is installed
(InputActions, Input Remapper, Touchégg, libinput-gestures), what is in `~/.config` with the name of
a search plugin or of an effect or script of KWin, and what the installer of something from the KDE
Store names there. The installers are only read, not run. Also suggested are two folders with what you
have made yourself: `~/.config/systemd/user`, if it has more than links to services of the system, and
`~/.local/bin`, if it has scripts other than those that `pip` and the like write to start a program.
Services that are links into another folder are saved as links, without that folder. For a program
from the list, Keepsake also says if it is not installed here, such as after a restore on a new
system.

`save -c` leaves all of them out, as does `save --leave-out added`. In the window, a switch in the
dialog for saving does, whichever categories are chosen. The overview names those that are missing
or cannot be read.

**When restoring,** the paths come from the backup, and the files can hold commands. So:

- On the same system, what is missing comes back without a question.
- If files of an entry are different here, you are asked for each entry, and told how many are newer
  here than in the backup: you may have worked on them since. An entry is restored as a whole or not
  at all, so that a folder is no mix of old and new files.
- From another system, you are always asked.
- With `--yes`, entries that need a question are left out and named, unless you choose them with
  `--added <path>` or `--all-added`.
- What may run by itself or holds keys is always asked about one by one, and has to be named
  with `--added`. A link here that leads to such a place counts as well.
- In the window, each has a switch. It is on where the command line would not ask.
- `--no-added` leaves out all. So does `restore -c`, but for those chosen with `--added` or
  `--all-added`.

Files that only this system has in such a folder stay. The home folder of the old system is not
replaced in them, as their form is not known, but the plan says how many files name it. A link may
lead anywhere, but nothing is written through one that leads out of its folder. Programs are not
restarted. What was restored is on the list here as well from then on, and so is what was the same
here already, but for what may run by itself or holds keys: that has to be named with `--added`. If
there is nothing at all to restore, the list stays as it is. What is on the list already stays there.
An undo takes back the files, and from the list only what the restore had put there.
So the list itself is not in a backup, and need not be: it would also name what was not restored.

If the backup has the same file in a category, that comes first. If only a later version of Keepsake
looks after it, it is restored as an added one. 1.0.0b3 and earlier pass over them.

## Launchers and applications

Launcher favorites (Kickoff, Kicker) are a category of their own: Plasma stores them in
kactivitymanagerd's database, which Keepsake only reads; the restore changes them through
kactivitymanagerd's DBus interface.

All launchers share the favorites; each has only its own order of them, under the number of
its widget. Plasma forgets neither favorites whose application was removed nor the order of
launchers that were, but does not show them. Keepsake saves them as well, and shows them
below the others under a heading that says so.

The plan lists launchers that will not work on the new system: task manager entries,
Quicklaunch, icon widgets and favorites whose application is missing (naming an
installed app of the same name, such as a Flatpak), or whose `.desktop` file points to a
program that is not installed. Keepsake installs no applications.

## Designs

Settings hold only the names of the global theme, color scheme, Plasma style, icons,
cursors and window decoration. Those installed by a package of the distribution are not in
the backup. `save` lists the ones in use, except those that come with Plasma, so they can
be installed on the new system.

When restoring, the plan lists the ones that are neither on the new system nor among
the files the restore writes, with what Plasma does without them; Keepsake installs none.
Both also look at what a global theme names in its `contents/defaults`; the backup records
that, as the global theme itself may be missing on the new system. The plan also says when a
store entry of the backup contains the design.

Most fall back to Breeze, and the colors in use are kept, as Plasma copies them into the
settings. Two have no usable substitute: without the icon theme, the Plasma shell shows only the
icons that applications bring themselves, and without an Aurorae decoration, KWin may draw no title
bars at all. If one of these is missing, a restore leaves the current one, and it can be chosen
in System Settings once it is installed; from a store entry in the backup, it is taken over if
that is installed along with the restore. It is best to install what is missing before the restore: Plasma reads a
global theme at login only when its name has changed. Application styles and other window
decorations are compiled plugins and are not checked.

## KDE Store

Themes, widgets and other things installed from the KDE Store are saved as references,
not as files. A restore lists those the new system lacks and, in a terminal, offers to
show each in Discover, where installing stays your click; without Discover, it gives the
store's web page.

`save --bundle-store` puts their files into the archive too, and the restore asks whether
to install them from there (`--store=install` for scripts). The new system's `.knsrc`
files decide where they go, and they are registered with KNewStuff, so Discover can update
and remove them later. Where KNewStuff runs an installer after copying (KRunner plugins,
Dolphin service menus), the restore does too, showing the command and asking for each
entry first. Bundled entries can contain scripts, which is why only your own archives
should be restored.

## Graphical interface

A browser in the style of Discover: a sidebar with the categories, and the settings of
each, key by key. It starts on this system, which can be searched and saved. Opening a
backup switches the same pages to what a restore would change here: per category, with a
switch to leave it out, the changed defaults to decide on, and the store items to install.
"Compare with…" shows the open backup against another one instead, only to look at.

With a backup open, the sidebar counts the entries on each page: blue if all are restored,
yellow such as 5/6 if some stay behind, and a red question mark if a differing default has to be
decided on first. A category the user has left out has no count, one that Keepsake has left out
is yellow, such as 0/11.

Each category page shows where its settings are and how each relates to its default, and below
them the folders with files that are copied as a whole. An error of Keepsake's own opens a
dialog with the versions and the traceback, to copy into a report; the home folder is written
as `~` in it, but names of files can be in there.

Plasma settings are shown by the names System Settings gives them, in the session's
language ("Left click" under "Window Behavior › Unfocused Inner Window Actions" rather
than `CommandWindow1`). They are read from the QML of the installed System Settings
modules and translated with the system's gettext catalogs. The plugins that contain the
QML are only read as files, not loaded, so this works the same from the AppImage. Most of
the QML is packed with Zstandard: Python unpacks it since 3.14, before that the system's
`libzstd.so.1` does; without either, fewer settings have names.

Many settings are on a page of System Settings that does not say which config key they have,
such as the fonts. `src/keepsake/known/setting_names.toml` names the common ones, for Plasma 5
and 6: where possible with KDE's own text and the catalog it is in, so that KDE's translation
applies, otherwise with an English one of Keepsake's. It also names values, such as
`BottomRight`, where KDE's text for them cannot be read. The default below a setting is shown
the same way as its value. `tools/check_setting_names.py` compares the table with a version of
Plasma.

KWin's effects and scripts are named by their own metadata, both where they are switched on
(`[Plugins] scaleEnabled`) and above their settings (`[Effect-scale]`). What the settings are
called is read from their dialog (`contents/ui/config.ui`), and their defaults from
`contents/config/main.xml`. The effects built into KWin install neither: for those there is a
table, `src/keepsake/known/kwin_effects.json`. Global themes, icons, cursors and other designs show
by the name in their own files, if they are on this system. All other settings keep their config
key.

`tools/install_desktop.sh` adds the GUI to the application launcher: it installs the
desktop file from `data/` and the icon into `~/.local/share` (`tools/install_desktop.sh
/usr` installs system-wide, with `DESTDIR` for packaging; `--uninstall` removes them). The
icon is installed under the application id, `org.amilias.keepsake`, so an icon theme with
an icon of that name replaces it.

## Translations

Keepsake's texts go through `i18n()`, `i18np()` (plural), `i18nc()` and `i18ncp()` (with a
context), named as in KDE's programs, from `src/keepsake/i18n.py` in Python and
`gui/translation.py` in QML. The translations are gettext's `.po` files in
`src/keepsake/po/`, one for CLI and GUI. Keepsake reads them directly, which takes a few
milliseconds, so nothing has to be compiled and a checkout shows them, too. Rules for texts:

- Whole sentences with placeholders, `{name}` in Python and `%1` in QML; not joined from
  parts, as other languages order them differently. Independent facts may be listed with
  " · " between them.
- No semicolons: two short sentences or a comma with "so" or "but" read easier.
- A number that decides the form goes through `i18np()`; no "s" is appended.
- Two numbers need two sentences, as a text has plural forms for one number only.
- A single word gets a context that says what it is.
- American spelling, as in KDE's texts next to them ("color", "favorites"). Keys, options
  and names in the code are not texts and stay as they are.
- A text defined when a module loads is marked with `mark()` and translated where it is
  shown. What a backup records stays English, such as the kinds of designs.
- The TOML tables stay English. The module that reads a table translates its texts and lists
  them in `texts()`, as xgettext cannot read TOML. Texts KDE translates come from its own
  catalogs and are not listed.
- The JSON output stays English.
- A question in the terminal takes the translated answers and always the English ones, too.
  Options and their values (`--store=skip`) are not translated.

After changing a text, run `tools/collect_texts.py`: it writes all texts to `keepsake.pot`
beside the translations and brings these up to date. Texts that are new or marked `fuzzy`
(guessed from a similar one) are shown in English until somebody translates them and removes
the mark. For a new language, copy `keepsake.pot`, such as to `fr.po`, and fill in its header.

The German translation follows KDE's: "Sie", "Kontrollleiste", "Arbeitsfläche", "Globales
Design", "Knopf", and a space before "…".

## Command line output

In a terminal, headlines and results are bold, warnings yellow, errors red, and what does
not change is dimmed (`src/keepsake/style.py`). A pipe, a file and `--json` get plain text,
and `NO_COLOR=1` turns it off.

With `--json`, a command prints exactly one JSON object, in English, whatever comes of it.
`report` says what it is:

| `report` | From | What it holds |
|---|---|---|
| `categories` | `categories` | the known categories |
| `save` | `save` | what was saved, or would be with `-n` |
| `plan` | `diff`, `restore -n` | what a restore would change |
| `comparison` | `diff --base` | what differs between two backups |
| `result` | `restore`, `undo`, `layout restore` | what was done; `changed` is false if there was nothing to do, and `error` says why it stopped part-way |
| `undo-plan` | `undo -n` | what undoing would change |
| `files` | `files list`, `files add`, `files remove` | the files you have added, or removed from the list, and what is suggested |
| `layout`, `layout-plan` | `layout show`, `layout restore -n` | desktops and panels, and what would be added |
| `error` | all | why nothing was done |

The result of a restore also names what is left for you: `store_missing`, in `added` the files you
had added that it did not restore, and in `left_out` the categories it left alone and why. Fields may
be added later, so ignore those you do not know.

The exit code is 0 if all went well (also if there was nothing to do), 1 after an error, 2 for
wrong arguments and 130 when interrupted. Errors are printed to stderr as well.

## Development

Without uv: `python -m venv .venv && .venv/bin/pip install -e . pytest`.

`packaging/appimage/build-in-docker.sh` builds an AppImage (GUI and CLI) in a container, into
`dist/`; see [appimage.md](appimage.md).

`tools/demo.py` opens the window with made-up settings, a backup and some earlier restores, in
a temporary home folder: to try a change to the GUI without touching your own settings.
Restoring and undoing work there. With `--shots` it saves pictures of all views to
`build/demo/` instead. `--dark`, `--language de`, `--size 700x760` and `--backup newer` (from a
newer Plasma than the demo's) change what is shown.

`KEEPSAKE_TEST_REAL_CONFIG=1 uv run pytest` additionally checks that every KConfig file in
your `$XDG_CONFIG_HOME` round-trips and that each entry is formatted exactly as KConfig
wrote it. The files are only read.

`tests/test_undo_model.py` takes a small home through restores, undos and changes by the
user, with failures put in, and checks that nothing is lost. By default it tries a sample;
`KEEPSAKE_TEST_MODEL=500 uv run pytest tests/test_undo_model.py` tries every failure and 500
random sequences, in about three minutes.

KTextEditor (Kate, KWrite, Ark) writes all its settings and keeps their defaults in C++.
Keepsake ships a table of them per version, generated from a KTextEditor checkout:
`python3 tools/ktexteditor_defaults.py <path to ktexteditor>`. Run it again for a new KF
release. `python3 tools/kwin_effects.py <path to kwin>` makes the one with the defaults and names
of KWin's built-in effects, for a new Plasma. `python3 tools/kid3_defaults.py <Kid3's sources>
<version>` makes the one for Kid3, which also writes all its settings. It needs a compiler and that
version of Kid3.

After a new Plasma version, `python3 tools/changed_defaults.py <folder of KDE checkouts>
v5.27.0 <new version> v23.08.0 <new Dolphin version>` lists the changed defaults that have no
explanation yet.

The icon, a keepsake box holding Plasma desktops, is in `src/keepsake/gui/icons/`: the
full drawing (`keepsake.svg`, 48 px grid) and simpler ones for 22 and 16 px, as Breeze
icons have. `keepsake-isometric.svg` is a version for larger places (the start screen, a
project page), made by `tools/isometric_icon.py`.
