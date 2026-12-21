"""The environment for programs of this system that Keepsake starts.

Run from an AppImage, Keepsake has its own Python and Qt. The programs it starts
(kconf_update and the update scripts, store installers, Discover, systemctl,
kscreen-doctor) are the system's: variables that point into the bundle would make a Qt 5
kconf_update or a Perl or Python update script load the wrong libraries.
"""

import os

# Set by the AppImage runtime, or pointing Qt, Python or the linker into the bundle.
BUNDLE = (
    "APPDIR",
    "APPIMAGE",
    "ARGV0",
    "OWD",
    "LD_LIBRARY_PATH",
    "PYTHONHOME",
    "PYTHONPATH",
    "QT_PLUGIN_PATH",
    "QML_IMPORT_PATH",
    "QML2_IMPORT_PATH",
)


def environment() -> dict[str, str] | None:
    """For ``subprocess``'s ``env``: None (Keepsake's own) unless run from an AppImage."""
    if "APPIMAGE" not in os.environ:
        return None
    return {k: v for k, v in os.environ.items() if k not in BUNDLE}
