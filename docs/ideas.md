# Ideas and open points

Collected along the way; not planned in any particular order.

## Open

- **Store registry for bundled files.** With `--bundle-store`, the files come back but
  KNewStuff does not know them (no updates, no uninstall). Merging the saved
  `<stuff>` records into the new system's `*.knsregistry` would fix that.
- **Wallpapers outside the data directories.** A wallpaper in `~/Pictures` is only a path
  in the layout; it could be saved along with the layout.
- **Apps behind launchers.** Pinned task manager entries, launcher widgets and favourites
  name `.desktop` files (`applications:org.kde.kate.desktop`). After a restore onto a fresh
  install, those whose app is missing show as broken entries. The restore could list them,
  the same way it lists missing KDE Store entries (found in the live test).
- **Store dialog in the live test.** `knewstuff-dialog6 --url kns://…` opened with the
  right entry, but loading failed for every entry tried with Qt HTTP/2 errors
  (`Received GOAWAY`, `RST_STREAM with unknown error code`) and the dialog showed "invalid
  or unknown state". The URL format matches `knewstuff-dialog`'s own help; still to check
  whether the same URL works on a normal system, to tell a network or store problem from
  one in Keepsake.

## Noted, not planned

- **Wallpapers pointing to missing files.** Found on a real system: a desktop's
  wallpaper pointed to `/tmp/tmpXXXXXXXX/test.png`, left behind by
  `plasma-workspace/appiumtests/wallpapers/installtest.py` when it ran inside a live
  session (its mock cannot take the `org.kde.plasmashell` bus name from the real shell,
  so the real shell applies the test image). A check for missing wallpaper files would
  help the consistency of the running system more than the backup, so it is left out
  for now.
