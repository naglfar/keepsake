# Ideas and open points

Collected along the way; not planned in any particular order.

## Open

- **Store registry for bundled files.** With `--bundle-store`, the files come back but
  KNewStuff does not know them (no updates, no uninstall). Merging the saved
  `<stuff>` records into the new system's `*.knsregistry` would fix that.
- **Wallpapers outside the data directories.** A wallpaper in `~/Pictures` is only a path
  in the layout; it could be saved along with the layout.
- **Live test.** `restore` and `layout restore` stop and start the Plasma shell, and
  `restore --store ask` opens `knewstuff-dialog6`; both have only been tested with
  `--no-reload` in isolated homes and with the dialog mocked so far.

## Noted, not planned

- **Wallpapers pointing to missing files.** Found on a real system: a desktop's
  wallpaper pointed to `/tmp/tmpXXXXXXXX/test.png`, left behind by
  `plasma-workspace/appiumtests/wallpapers/installtest.py` when it ran inside a live
  session (its mock cannot take the `org.kde.plasmashell` bus name from the real shell,
  so the real shell applies the test image). A check for missing wallpaper files would
  help the consistency of the running system more than the backup, so it is left out
  for now.
