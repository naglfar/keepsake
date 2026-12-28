#!/bin/bash
# Builds Keepsake's AppImage inside the container of the Dockerfile next to this script:
#
#   packaging/appimage/build-in-docker.sh
#
# The Qt comes from the PySide6 wheel; the KF6 parts the GUI needs are built here against
# the official Qt of the same version (headers from aqtinstall), as a Kirigami built for
# exactly that Qt version loads into the wheel's Qt. Each stage leaves a marker in /work
# named with its version, so a second run continues where the first one stopped and a
# changed version below rebuilds what depends on it.
#
# /src: the Keepsake checkout (read-only), /work: build folder, /out: the AppImage.
set -euo pipefail

QT=6.12.1
KF=6.33.0
KIRIGAMI_ADDONS=1.16.2
PLASMA=6.8.4
PYTHON=3.12

# Where programs such as Gear Lever find a newer version. "latest" is GitHub's latest release,
# which is never one marked as a pre-release.
UPDATES="gh-releases-zsync|naglfar|keepsake|latest|Keepsake-*x86_64.AppImage.zsync"

WORK=/work
PREFIX=$WORK/kf6
QTDIR=$WORK/qt/$QT/gcc_64
APPDIR=$WORK/AppDir
JOBS=$(nproc)

# The versions are kept by hand; docs/appimage.md says when to raise them.
stage() { [ -e "$WORK/.done-$1" ]; }
done_() { touch "$WORK/.done-$1"; }
log() { printf '\n=== %s\n' "$*"; }

mkdir -p "$WORK/src" "$WORK/build"
cd "$WORK"  # aqtinstall writes its log into the current folder

if ! stage "qt@$QT"; then
    log "Qt $QT headers (aqtinstall)"
    rm -rf "$WORK/qt" "$WORK"/.done-qt@*
    aqt install-qt linux desktop "$QT" linux_gcc_64 -O "$WORK/qt" -m qtshadertools
    done_ "qt@$QT"
fi

# Every KF6 part is built against Qt and the frameworks before it, so a new Qt or KF
# version starts the KF6 prefix over. Kirigami Addons and Breeze only rebuild themselves.
STACK="qt-$QT kf-$KF"
if [ "$(cat "$PREFIX/.stack" 2>/dev/null)" != "$STACK" ]; then
    [ -e "$PREFIX" ] && log "Qt or KF changed: building KF6 from scratch"
    rm -rf "$PREFIX" "$WORK"/.done-kf-*
    mkdir -p "$PREFIX"
    echo "$STACK" >"$PREFIX/.stack"
fi

# name, repository path on invent.kde.org, tag, extra CMake options
build() {
    local name=$1 repo=$2 tag=$3
    shift 3
    # The options are part of the marker: a changed one rebuilds the project.
    local version="$tag"
    [ $# -gt 0 ] && version+="-$(printf '%s\n' "$@" | cksum | cut -d ' ' -f 1)"
    stage "kf-$name@$version" && return 0
    rm -f "$WORK/.done-kf-$name@"*
    log "$name $tag"
    rm -rf "$WORK/src/$name" "$WORK/build/$name"
    git clone -q --depth 1 --branch "$tag" "https://invent.kde.org/$repo.git" "$WORK/src/$name"
    if [ "$name" = breeze ]; then
        # KCMUtils is only for the style's settings module, which kstyle/ already leaves
        # out without it; it would bring KIO and more.
        sed -i '/set_package_properties(KF6KCMUtils/,/)/ s/TYPE REQUIRED/TYPE OPTIONAL/' \
            "$WORK/src/$name/CMakeLists.txt"
    fi
    cmake -S "$WORK/src/$name" -B "$WORK/build/$name" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_PREFIX_PATH="$QTDIR;$PREFIX" \
        -DCMAKE_INSTALL_PREFIX="$PREFIX" \
        -DKDE_INSTALL_LIBDIR=lib \
        -DKDE_INSTALL_QMLDIR=lib/qml \
        -DKDE_INSTALL_PLUGINDIR=lib/plugins \
        -DKDE_INSTALL_QTPLUGINDIR=lib/plugins \
        -DBUILD_TESTING=OFF -DBUILD_QCH=OFF -DBUILD_PYTHON_BINDINGS=OFF \
        -DBUILD_DESIGNERPLUGIN=OFF -DBUILD_WITH_QT6=ON \
        "$@"
    cmake --build "$WORK/build/$name" -j "$JOBS"
    cmake --install "$WORK/build/$name"
    done_ "kf-$name@$version"
}

F=frameworks
build ecm "$F/extra-cmake-modules" "v$KF"
build ki18n "$F/ki18n" "v$KF"
build kcoreaddons "$F/kcoreaddons" "v$KF" -DENABLE_INOTIFY=ON
build kconfig "$F/kconfig" "v$KF"
build kwidgetsaddons "$F/kwidgetsaddons" "v$KF"
build kguiaddons "$F/kguiaddons" "v$KF" -DWITH_WAYLAND=OFF -DWITH_X11=OFF
build kcolorscheme "$F/kcolorscheme" "v$KF"
build kcodecs "$F/kcodecs" "v$KF"
build kconfigwidgets "$F/kconfigwidgets" "v$KF"
build kwindowsystem "$F/kwindowsystem" "v$KF" -DKWINDOWSYSTEM_X11=OFF -DKWINDOWSYSTEM_WAYLAND=OFF
build karchive "$F/karchive" "v$KF" -DWITH_OPENSSL=OFF  # encrypted archives: not needed
build kiconthemes "$F/kiconthemes" "v$KF" -DUSE_BreezeIcons=OFF
build kglobalaccel "$F/kglobalaccel" "v$KF"
build kcrash "$F/kcrash" "v$KF" -DWITH_X11=OFF
build kirigami "$F/kirigami" "v$KF"
# qqc2-desktop-style builds without Sonnet, but its QML imports org.kde.sonnet.
build sonnet "$F/sonnet" "v$KF" -DSONNET_NO_BACKENDS=ON  # Keepsake checks no spelling
build qqc2-desktop-style "$F/qqc2-desktop-style" "v$KF"
build kirigami-addons libraries/kirigami-addons "v$KIRIGAMI_ADDONS"
# The Breeze widget style, which qqc2-desktop-style draws with; without it, Fusion.
build breeze plasma/breeze "v$PLASMA" -DWITH_DECORATIONS=OFF -DBUILD_QT5=OFF || {
    echo "breeze failed: the AppImage falls back to the Fusion style" >&2
}

if ! stage "python@$PYTHON-qt$QT"; then
    log "Python $PYTHON, PySide6 $QT, Keepsake"
    rm -rf "$APPDIR" "$WORK/python"
    uv python install "$PYTHON" --install-dir "$WORK/python"
    mkdir -p "$APPDIR/usr"
    cp -a "$(ls -d "$WORK"/python/cpython-"$PYTHON".*-linux-x86_64-gnu | head -1)" "$APPDIR/usr/python"
    # uv marks its Pythons as managed by it; this copy is ours.
    find "$APPDIR/usr/python/lib" -maxdepth 2 -name EXTERNALLY-MANAGED -delete
    uv pip install -q --python "$APPDIR/usr/python/bin/python3" \
        "pyside6-essentials==$QT" "shiboken6==$QT"
    rm -f "$WORK"/.done-python@*
    done_ "python@$PYTHON-qt$QT"
fi

# Keepsake itself is installed on every run, so a rebuild picks up changes in /src. uv
# installs it, as the AppDir's own pip is removed further down.
log "Keepsake from /src"
rm -rf "$WORK/keepsake-src"
mkdir -p "$WORK/keepsake-src"
(cd /src && tar --exclude=.venv --exclude=build --exclude=.git -cf - .) | tar -xf - -C "$WORK/keepsake-src"
uv pip install -q --python "$APPDIR/usr/python/bin/python3" --no-deps --reinstall \
    "$WORK/keepsake-src"

log "KF6 into the wheel's Qt"
SITE=$("$APPDIR/usr/python/bin/python3" -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
QTOUT=$SITE/PySide6/Qt
cp -a "$PREFIX"/lib/lib*.so* "$QTOUT/lib/"
cp -a "$PREFIX"/lib/qml/. "$QTOUT/qml/"
cp -a "$PREFIX"/lib/plugins/. "$QTOUT/plugins/"
# Qt's xcb plugin needs libxcb-cursor since Qt 6.5; not every system has it.
cp -a /usr/lib64/libxcb-cursor.so.0* "$QTOUT/lib/"
# Kirigami uses OpenMP; its runtime is not on every desktop.
cp -a /usr/lib64/libgomp.so.1* "$QTOUT/lib/"

# Every library and plugin finds the others next to Qt's libraries, without
# LD_LIBRARY_PATH (which would leak into the programs Keepsake starts).
ours() {  # the copied KF6 files, as paths inside the wheel's Qt
    (cd "$PREFIX/lib" && find . -maxdepth 1 -name 'lib*.so*' -type f -printf 'lib/%P\n')
    (cd "$PREFIX/lib/qml" && find . -name '*.so' -type f -printf 'qml/%P\n')
    (cd "$PREFIX/lib/plugins" && find . -name '*.so' -type f -printf 'plugins/%P\n')
    (cd "$QTOUT" && ls lib/libxcb-cursor.so.0.* lib/libgomp.so.1.*)
}
ours | while IFS= read -r path; do
    elf=$QTOUT/$path
    strip --strip-unneeded "$elf"  # the Release build keeps its symbols
    rel=$(realpath --relative-to="$(dirname "$elf")" "$QTOUT/lib")
    patchelf --set-rpath "\$ORIGIN/$rel" "$elf"
done

# The wheel has all of Qt and its tools, and Python comes with pip, Tk and IDLE; Keepsake
# needs a fraction of that. Removed here on every run, as the AppDir is kept between runs.
log "Trimming"
PY=$APPDIR/usr/python
STDLIB=$PY/lib/python$PYTHON
PYSIDE=$SITE/PySide6
rm -rf "${SITE:?}"/pip "${SITE:?}"/pip-*.dist-info \
    "${STDLIB:?}"/{ensurepip,idlelib,tkinter,turtledemo,lib2to3} \
    "${STDLIB:?}"/lib-dynload/{_tkinter,_test,_ctypes_test,xxlimited}* \
    "${PY:?}"/lib/{tcl,tk,itcl,thread,libtcl}* "${PY:?}"/{include,share} \
    "${PY:?}"/bin/{idle3,pip,2to3,pydoc3}*
# PySide's tools (designer, qmlls, ...), stubs and binding headers.
find "$PYSIDE" -maxdepth 1 -type f -executable ! -name '*.so*' -delete
rm -rf "${PYSIDE:?}"/{typesystems,include,glue,scripts} "${PYSIDE:?}"/*.pyi \
    "${QTOUT:?}"/{metatypes,libexec}
# Qt modules the GUI does not import, with their bindings, plugins and QML.
for m in Designer Help LabsStyleKit OpenGLWidgets PrintSupport QmlFeatures QuickTest \
    QuickWidgets Sql SvgWidgets Test UiTools Xml; do
    rm -f "${PYSIDE:?}/Qt$m.abi3.so"
done
for m in Designer DesignerComponents Help Labs Lottie PrintSupport QmlCompiler \
    QmlDesignSupport QmlLocalStorage QmlXmlListModel QuickEffects QuickParticles \
    QuickShapesDesignHelpers QuickTest QuickTimeline QuickVectorImage QuickWidgets Sql \
    SvgWidgets Test UiTools WaylandCompositor WaylandEglCompositorHwIntegration EglFS EglFs \
    QuickControls2{FluentWinUI3,Fusion,Imagine,Material,Native,Universal}; do
    rm -f "${QTOUT:?}"/lib/libQt6"$m"*.so*
done
rm -rf "${QTOUT:?}"/plugins/{designer,egldeviceintegrations,generic,networkinformation} \
    "${QTOUT:?}"/plugins/{printsupport,qmltooling,sqldrivers,vectorimageformats} \
    "${QTOUT:?}"/plugins/wayland-graphics-integration-server \
    "${QTOUT:?}"/qml/QtQuick/{Effects,LocalStorage,Particles,Pdf,Scene2D,Scene3D,Timeline} \
    "${QTOUT:?}"/qml/QtQuick/{VectorImage,VirtualKeyboard,tooling} \
    "${QTOUT:?}"/qml/QtQuick/Controls/{FluentWinUI3,Fusion,Imagine,Material,Native,Universal} \
    "${QTOUT:?}"/qml/{QtWayland,QtTest} "${QTOUT:?}"/qml/Qt/labs \
    "${QTOUT:?}"/qml/QtQml/{DesignSupport,StateMachine,XmlListModel} \
    "${QTOUT:?}"/qml/QtQuick/Shapes/DesignHelpers
# Plugins for modules the wheel never had (Pdf, VirtualKeyboard) or removed above.
rm -f "${QTOUT:?}"/plugins/imageformats/libqpdf.so \
    "${QTOUT:?}"/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so \
    "${QTOUT:?}"/plugins/platforms/libqeglfs.so
find "$QTOUT/translations" -type f ! -name 'qt_*' ! -name 'qtbase_*' ! -name 'qtdeclarative_*' -delete
strip --strip-unneeded "$PY/bin/python$PYTHON" "$PY"/lib/libpython*.so*
# A library still in the AppImage must not need one removed above.
missing=$(find "$APPDIR" -name '*.so*' -type f -exec readelf -d {} + 2>/dev/null |
    sed -n 's/.*Shared library: \[\(lib\(Qt6\|KF6\|Kirigami\)[^]]*\)\]/\1/p' | sort -u |
    while IFS= read -r lib; do [ -e "$QTOUT/lib/$lib" ] || echo "$lib"; done)
if [ -n "$missing" ]; then
    echo "Trimmed too much, still needed: $missing" >&2
    exit 1
fi

log "AppDir"
cp /src/data/org.amilias.keepsake.desktop "$APPDIR/"
# Under the name that AppImage catalogs look for.
mkdir -p "$APPDIR/usr/share/metainfo"
cp /src/data/org.amilias.keepsake.metainfo.xml \
    "$APPDIR/usr/share/metainfo/org.amilias.keepsake.appdata.xml"
cp /src/src/keepsake/gui/icons/keepsake.svg "$APPDIR/org.amilias.keepsake.svg"
ln -sf org.amilias.keepsake.svg "$APPDIR/.DirIcon"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# No environment variables: they would leak into kconf_update, Discover and the other
# programs Keepsake starts. -I keeps the user's PYTHONPATH and site-packages out.
here=$(dirname "$(readlink -f "$0")")
python="$here/usr/python/bin/python3"

# Started through a link named keepsake or keepsake-gui, it is that program; otherwise the
# GUI without arguments and the CLI with them. The runtime sets ARGV0 to the name used.
case $(basename "${ARGV0:-$0}") in
    keepsake-gui) exec "$python" -I -m keepsake.gui "$@" ;;
    keepsake) exec "$python" -I -m keepsake "$@" ;;
esac
if [ $# -eq 0 ]; then
    exec "$python" -I -m keepsake.gui
fi
exec "$python" -I -m keepsake "$@"
EOF
chmod +x "$APPDIR/AppRun"
find "$APPDIR" -name __pycache__ -prune -exec rm -rf {} +

if [ ! -x "$WORK/appimagetool" ]; then
    log "appimagetool"
    curl -fsSL -o "$WORK/appimagetool" \
        https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
    chmod +x "$WORK/appimagetool"
fi

log "Packing"
VERSION=$("$APPDIR/usr/python/bin/python3" -c "import keepsake; print(keepsake.__version__)")
NAME=Keepsake-$VERSION-x86_64.AppImage
mkdir -p /out
cd /out  # the .zsync file is written into the current folder
rm -f "$NAME.zsync"
ARCH=x86_64 VERSION=$VERSION "$WORK/appimagetool" --appimage-extract-and-run --no-appstream \
    --updateinformation "$UPDATES" "$APPDIR" "$NAME"
# Without it, no program finds the update. appimagetool only prints a line if it cannot make it.
[ -s "$NAME.zsync" ] || { echo "$NAME.zsync is missing" >&2; exit 1; }
ls -lh /out
