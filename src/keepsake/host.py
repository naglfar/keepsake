"""This system: which one it is, and the environment for its programs that Keepsake starts.

Run from an AppImage, Keepsake has its own Python and Qt. The programs it starts
(kconf_update and the update scripts, store installers, Discover, systemctl,
kscreen-doctor) are the system's: variables that point into the bundle would make a Qt 5
kconf_update or a Perl or Python update script load the wrong libraries.
"""

import hashlib
import hmac
import os
from pathlib import Path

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


MACHINE_ID = Path("/etc/machine-id")


def identity() -> str | None:
    """Which system this is, for backups to note where they were made; None if unknown. A new
    installation is another system, also on the same computer. The machine id itself should not
    be passed on (see machine-id(5)), so it is only the key to a hash of Keepsake's own."""
    try:
        machine = MACHINE_ID.read_text().strip()
    except (OSError, ValueError):
        return None
    if len(machine) != 32:  # "uninitialized" while an image is prepared
        return None
    return hmac.new(machine.encode(), b"org.amilias.keepsake", hashlib.sha256).hexdigest()[:32]
