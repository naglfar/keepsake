#!/bin/sh
# Installs Keepsake's desktop file, icons and AppStream metadata, so it shows in the launcher, the taskbar
# knows it, and icon themes can replace its icon.
#
#   tools/install_desktop.sh                  # into ~/.local/share
#   tools/install_desktop.sh /usr             # into /usr/share (packaging: DESTDIR works)
#   tools/install_desktop.sh --uninstall [prefix]
#
# The application id is the desktop file's name in data/; the icons are installed under it.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
uninstall=
if [ "${1:-}" = --uninstall ]; then
    uninstall=1
    shift
fi
if [ -n "${1:-}" ]; then
    share=${DESTDIR:-}$1/share
else
    share=${DESTDIR:-}${XDG_DATA_HOME:-$HOME/.local/share}
fi

desktop=$(ls "$root"/data/*.desktop)
id=$(basename "$desktop" .desktop)
icons=$root/src/keepsake/gui/icons

# target path, source file
files="applications/$id.desktop $desktop
metainfo/$id.metainfo.xml $root/data/$id.metainfo.xml
icons/hicolor/scalable/apps/$id.svg $icons/keepsake.svg
icons/hicolor/22x22/apps/$id.svg $icons/keepsake-22.svg
icons/hicolor/16x16/apps/$id.svg $icons/keepsake-16.svg"

echo "$files" | while read -r target source; do
    if [ -n "$uninstall" ]; then
        rm -fv "$share/$target"
    else
        install -Dvm644 "$source" "$share/$target"
    fi
done

# Only the launcher's caches; without the tools, they catch up on their own.
if [ -z "${DESTDIR:-}" ]; then
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$share/applications" || true
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -qtf "$share/icons/hicolor" || true
fi
