#!/bin/sh
# Builds the AppImage in a container: build/appimage/ keeps the intermediate stages (a
# second run continues from them), dist/ gets the AppImage.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$root/build/appimage" "$root/dist"
docker build -t keepsake-appimage "$root/packaging/appimage"
docker run --rm \
    --user "$(id -u):$(id -g)" -e HOME=/work -e UV_CACHE_DIR=/work/.cache/uv \
    -v "$root:/src:ro" -v "$root/build/appimage:/work" -v "$root/dist:/out" \
    keepsake-appimage bash /src/packaging/appimage/build.sh
