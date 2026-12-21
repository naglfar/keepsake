# Build environment for Keepsake's AppImage: glibc 2.34, as the PySide6 wheels
# (manylinux_2_34) and KDE's own AppImage CI image (craft-appimage-alma9).
FROM almalinux:9

RUN dnf install -y dnf-plugins-core epel-release \
    && dnf config-manager --set-enabled crb \
    && dnf install -y \
        gcc-toolset-14-gcc-c++ git patchelf file which xz bzip2 findutils \
        python3.11 python3.11-pip \
        gettext-devel zlib-devel bzip2-devel xz-devel libzstd-devel \
        mesa-libGL-devel mesa-libEGL-devel libxkbcommon-devel fontconfig-devel \
        freetype-devel libX11-devel libxcb-devel wayland-devel vulkan-headers \
        xcb-util-cursor \
    && dnf clean all

# CMake and Ninja newer than the distribution's; aqtinstall fetches Qt's headers.
RUN python3.11 -m pip install --no-cache-dir cmake ninja aqtinstall uv

ENV PATH=/opt/rh/gcc-toolset-14/root/usr/bin:$PATH
