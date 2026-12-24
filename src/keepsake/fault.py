"""What to report about a fault of Keepsake's own, for the window: someone who started it from
the menu does not see the terminal."""

import os
import platform
import traceback
from pathlib import Path

from keepsake import __version__


def details(error: BaseException, plasma: str | None) -> str:
    """The versions that matter and where in the code it happened, in English as the code is.
    The home folder is written as ``~``, as its name is often the user's."""
    about = [
        f"Keepsake: {version()}",
        f"Plasma: {plasma or 'unknown'}",
        f"Python: {platform.python_version()}",
        f"System: {system()}",
    ]
    text = "\n".join(about) + "\n\n" + "".join(traceback.format_exception(error)).rstrip()
    home = str(Path.home())
    return text.replace(home, "~") if home != "/" else text


def version() -> str:
    """Keepsake's version, and whether it is the AppImage: that brings its own libraries."""
    return __version__ + (" (AppImage)" if os.environ.get("APPIMAGE") else "")


def system() -> str:
    """The distribution, such as "Manjaro Linux"."""
    try:
        return platform.freedesktop_os_release().get("PRETTY_NAME", "unknown")
    except OSError:
        return "unknown"
