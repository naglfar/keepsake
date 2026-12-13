# Ideas and open points

Collected along the way; not planned in any particular order.

## Open

- **KDE Store references.** Themes, icons and widgets installed from the KDE Store are
  listed with their store id and installed paths in
  `~/.local/share/knewstuff3/*.knsregistry`. Saving them as references instead of their
  files would shrink archives a lot (icon themes are most of a typical archive) and give
  the current version on restore.
- **Wallpapers outside the data directories.** A wallpaper in `~/Pictures` is only a path
  in the layout; it could be saved along with the layout.
- **Live test.** `restore` and `layout restore` stop and start the Plasma shell; this has
  only been tested with `--no-reload` in isolated homes so far.

## Noted, not planned

- **Wallpapers pointing to missing files.** Found on a real system: a desktop's
  wallpaper pointed to `/tmp/tmpXXXXXXXX/test.png`, left behind by
  `plasma-workspace/appiumtests/wallpapers/installtest.py` when it ran inside a live
  session (its mock cannot take the `org.kde.plasmashell` bus name from the real shell,
  so the real shell applies the test image). A check for missing wallpaper files would
  help the consistency of the running system more than the backup, so it is left out
  for now.
