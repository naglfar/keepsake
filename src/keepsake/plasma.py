"""Information about the running Plasma installation."""

import re
import shutil
import subprocess


def version() -> str | None:
    """The installed Plasma version, such as ``"6.8.4"``, or None if unknown."""
    executable = shutil.which("plasmashell")
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, "--version"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"\b(\d+\.\d+(?:\.\d+)?)\b", result.stdout)
    return match.group(1) if match else None


def major(full_version: str | None) -> int | None:
    if not full_version:
        return None
    head = full_version.split(".", 1)[0]
    return int(head) if head.isdigit() else None
