"""Information about the running Plasma installation."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from keepsake.kconfig import KConfigFile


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


def screens() -> list[dict] | None:
    """Enabled screens in Plasma's order (by priority), or None if unknown.

    The position in this list is what ``lastScreen`` in the panel layout refers to.
    Only the connector, size and scale are kept; serial numbers are left out on purpose.
    """
    executable = shutil.which("kscreen-doctor")
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, "-j"], capture_output=True, text=True, timeout=10, check=False
        )
        outputs = json.loads(result.stdout)["outputs"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None
    enabled = [o for o in outputs if o.get("enabled") and o.get("connected", True)]
    enabled.sort(key=lambda o: o.get("priority") or 1_000)
    return [
        {
            "name": o.get("name"),
            "width": (o.get("size") or {}).get("width"),
            "height": (o.get("size") or {}).get("height"),
            "scale": o.get("scale"),
        }
        for o in enabled
    ]


def activities(config_home: Path) -> dict[str, Any]:
    """The activities known to kactivitymanagerd: ``{"ids": {id: name}, "current": id}``."""
    path = config_home / "kactivitymanagerdrc"
    if not path.is_file():
        return {"ids": {}, "current": None}
    document = KConfigFile.read(path)
    ids = {key: entry.value for (key, _), entry in document.entries(("activities",)).items()}
    return {"ids": ids, "current": document.get(("main",), "currentActivity")}
