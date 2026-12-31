# AppImage

One file with its own Python, Qt 6 and KF6, so Keepsake (GUI and CLI) also runs where the
distribution has no KF6 or PySide6, such as Plasma 5.27 on Kubuntu 24.04.

```
packaging/appimage/build-in-docker.sh   # → dist/Keepsake-<version>-x86_64.AppImage
```

The first build takes about 30 minutes, after that about a minute (`build/appimage/` keeps the
stages). Result: 75 MB, runs on glibc ≥ 2.34 (Ubuntu 22.04, Debian 12 and newer).
Tried on Kubuntu 24.04 (Plasma 5.27, live system) and Fedora (Plasma 6.8).

## Usage

Without arguments the GUI starts, with arguments the CLI.
Launching via symlinks named `keepsake` or `keepsake-gui` works accordingly.

## Updates

Keepsake does not look for new versions itself, on purpose: hardly anyone would click a button for
it, and it does not go online by itself. The AppImage says where they are (`UPDATES` in
`build.sh`, shown by `--appimage-updateinformation`), which programs such as Gear Lever,
AppImageLauncher and AppImageUpdate read. This is in all versions after 1.0.0b2.

- **Each release needs three files:** the AppImage, its `.zsync` file and `SHA256SUMS`. The build
  makes the first two. Without the `.zsync` file, no update is found.
- **Mark betas as pre-releases on GitHub** once 1.0.0 is out. Only the latest release that is
  not one is offered.

## How it works

PySide6 from PyPI brings its own Qt, and a Kirigami built against the **same Qt version**
loads into it. `build.sh` runs inside an AlmaLinux 9 container:

1. installs a relocatable Python (`uv python install`) with `pyside6-essentials==$QT`;
2. fetches the official Qt of that version with `aqtinstall`, for headers only;
3. builds the KF6 parts the GUI needs against it (Kirigami, Kirigami Addons,
   qqc2-desktop-style, the Breeze style and their frameworks) and copies them into the
   wheel's `PySide6/Qt/{lib,qml,plugins}`, with RPATHs set by patchelf;
4. removes what Keepsake does not use: PySide's tools, unused Qt modules and Quick
   Controls styles, pip, Tk and IDLE, and strips the symbols. The build stops if a
   remaining library needs a removed one;
5. packs it with appimagetool and the static runtime (no libfuse2 needed).

Stumbling blocks along the way:

- qqc2-desktop-style's QML imports `org.kde.sonnet`, so Sonnet is built (no backends).
- Breeze requires KCMUtils only for its settings module; the build makes it optional.
- `libxcb-cursor` and `libgomp` are bundled, the rest is on every desktop.
- Icons come from the host: the user's icon theme, and Breeze, which Plasma always has.

## Versions

Kept by hand at the top of `build.sh`. `QT` is the PySide6 version, so it must exist
on PyPI. `KF` requires a minimum Qt version, `KIRIGAMI_ADDONS` and `PLASMA` a minimum KF
version (and Breeze its own minimum Qt); the `*_VERSION` variables at the top of each
project's `CMakeLists.txt` say which.

The stage markers carry the versions and the build options: a new `QT` or `KF` rebuilds all
of KF6, a new `KIRIGAMI_ADDONS` or `PLASMA`, or another option, only that part.

## In Keepsake

- Programs Keepsake starts (kconf_update, installers, Discover, systemctl, kscreen-doctor)
  get the environment without the AppImage's paths (`host.environment()`), so a Qt 5
  `kconf_update` does not load the bundled libraries.
- The GUI uses the `xdgdesktopportal` platform theme, for the system's file dialog. On
  Kubuntu 24.04 the portal picks GTK's dialog for every application; KDE's comes with
  `[preferred] default=kde;gtk;` in `~/.config/xdg-desktop-portal/kde-portals.conf`.
- The general and the small font are read from kdeglobals when the GUI starts
  (`gui/fonts.py`), as plasma-integration, which does this elsewhere, is not in it.
- Setting names come from the host's System Settings modules, which are read as files, as
  its KCM plugins cannot be loaded into the bundled Qt. Packed ones need the host's
  `libzstd.so.1`, as the bundled Python has no Zstandard.

## Open

- KDE Craft could do the same build, but its PySide6 leaves out QtQml and QtQuick on Linux.
