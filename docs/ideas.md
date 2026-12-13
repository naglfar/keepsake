# Ideas and open points

Collected along the way; not planned in any particular order.

## Open

- **Wallpapers outside the data directories.** A wallpaper in `~/Pictures` is only a path
  in the layout; it could be saved along with the layout.
- **Apps behind launchers.** Pinned task manager entries, launcher widgets and favourites
  name `.desktop` files (`applications:org.kde.kate.desktop`). After a restore onto a fresh
  install, those whose app is missing show as broken entries. The restore could list them,
  the same way it lists missing KDE Store entries (found in the live test).
- **KNewStuff bug: `knewstuff-dialog6 --url`.** Its entry page stays empty since
  KNewStuff 6.6: `AtticaProvider::loadEntryDetails` (`src/attica/atticaprovider.cpp`)
  emits the entry it was asked for instead of the loaded content (regression from
  `698e8d64`, "make AtticaProvider reentrant"). Keepsake uses Discover instead, which looks
  entries up by search. Worth reporting or fixing upstream.
- **Bundled entries with an installer.** KRunner plugins and service menus could be
  installed from a bundle by running their `InstallationCommand` on the saved files, with
  an explicit confirmation per entry; left out for now, as that runs scripts from the
  archive.

## Noted, not planned

- **Wallpapers pointing to missing files.** Found on a real system: a desktop's
  wallpaper pointed to `/tmp/tmpXXXXXXXX/test.png`, left behind by
  `plasma-workspace/appiumtests/wallpapers/installtest.py` when it ran inside a live
  session (its mock cannot take the `org.kde.plasmashell` bus name from the real shell,
  so the real shell applies the test image). A check for missing wallpaper files would
  help the consistency of the running system more than the backup, so it is left out
  for now.
