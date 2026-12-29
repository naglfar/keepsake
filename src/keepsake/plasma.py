"""Information about the running Plasma installation."""

import functools
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

from keepsake import host, paths
from keepsake.kconfig import KConfigFile

SYSFS_DRM = Path("/sys/class/drm")
_EDID_HEADER = bytes([0, 255, 255, 255, 255, 255, 255, 0])


@functools.cache
def version() -> str | None:
    """The installed Plasma version, such as ``"6.8.4"``, or None if unknown. Asked once:
    ``plasmashell --version`` starts a whole application before it answers, and the GUI
    needs the version for nearly everything it shows."""
    executable = shutil.which("plasmashell")
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env=host.environment(),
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


Relation = Literal["older", "same", "newer", "unknown"]


def feature(full_version: str | None) -> tuple[int, int] | None:
    """Major and minor version: bugfix releases change no settings format."""
    parts = (full_version or "").split(".")
    if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    return int(parts[0]), int(parts[1])


def relation(saved: str | None, current: str | None) -> Relation:
    """How the Plasma a backup was saved with relates to this system's. An older one is
    brought up to date by the migrations; a newer one cannot be: Plasma has no way to
    convert settings back."""
    old, new = feature(saved), feature(current)
    if old is None or new is None:
        return "unknown"
    return "older" if old < new else "newer" if old > new else "same"


def screens() -> list[dict] | None:
    """Enabled screens in Plasma's order (by priority), or None if unknown.

    The position in this list is what ``lastScreen`` in the panel layout refers to.
    Kept per screen: connector, size, scale and the monitor model from its EDID
    (manufacturer, product code, name). Added, only for information, its position, refresh rate,
    rotation (as KScreen counts it) and whether HDR is on. Serial numbers are left out on purpose.
    """
    executable = shutil.which("kscreen-doctor")
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, "-j"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env=host.environment(),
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
            "x": (o.get("pos") or {}).get("x"),
            "y": (o.get("pos") or {}).get("y"),
            "rate": next(
                (
                    m.get("refreshRate")
                    for m in o.get("modes") or []
                    if m.get("id") == o.get("currentModeId")
                ),
                None,
            ),
            "rotation": o.get("rotation"),
            "hdr": o.get("hdr"),
            **monitor(o.get("name") or ""),
        }
        for o in enabled
    ]


INPUT_KINDS = ("pointer", "keyboard", "alphaNumericKeyboard", "touchpad", "tabletTool", "tabletPad")


def input_devices() -> list[dict[str, Any]] | None:
    """The input devices KWin knows right now, with what they are; None without KWin.

    The config file only names devices by vendor, product and name; whether one is
    virtual (input-remapper and the like create copies under the same name) or a
    keyboard's pointer interface is only known to KWin."""
    base = ["busctl", "--user", "--json=short"]
    try:
        names = _json(
            [
                *base,
                "get-property",
                "org.kde.KWin",
                "/org/kde/KWin/InputDevice",
                "org.kde.KWin.InputDeviceManager",
                "devicesSysNames",
            ]
        )["data"]
        devices = []
        for sys_name in names:
            props = _json(
                [
                    *base,
                    "call",
                    "org.kde.KWin",
                    f"/org/kde/KWin/InputDevice/{sys_name}",
                    "org.freedesktop.DBus.Properties",
                    "GetAll",
                    "s",
                    "org.kde.KWin.InputDevice",
                ]
            )["data"][0]

            def value(key: str, props: dict = props) -> Any:
                return (props.get(key) or {}).get("data")

            device = {
                "name": value("name"),
                "vendor": value("vendor"),
                "product": value("product"),
                "virtual": bool(value("isVirtual")),
            }
            device.update({kind: bool(value(kind)) for kind in INPUT_KINDS})
            devices.append(device)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, IndexError):
        return None
    return devices


def _json(command: list[str]) -> Any:
    if shutil.which(command[0]) is None:
        raise OSError(f"{command[0]} not found")
    result = subprocess.run(
        command, capture_output=True, text=True, timeout=10, check=True, env=host.environment()
    )
    return json.loads(result.stdout)


def monitor(connector: str) -> dict[str, str]:
    """``{"model": "AUS 10417", "label": "ASUS VP28U"}`` from the connector's EDID, as far
    as known. The EDID's serial number and manufacturing date are not read."""
    if not connector:
        return {}
    for path in sorted(SYSFS_DRM.glob(f"card*-{connector}/edid")):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if len(data) < 128 or data[:8] != _EDID_HEADER:
            continue
        packed = int.from_bytes(data[8:10], "big")
        vendor = "".join(chr(((packed >> shift) & 0x1F) + 64) for shift in (10, 5, 0))
        product = int.from_bytes(data[10:12], "little")
        result = {"model": f"{vendor} {product}"}
        for offset in (54, 72, 90, 108):  # display descriptors; 0xFC is the monitor name
            block = data[offset : offset + 18]
            if block[:3] == b"\0\0\0" and block[3] == 0xFC:
                label = block[5:].split(b"\n")[0].decode("ascii", "replace").strip()
                if label:
                    result["label"] = label
        return result
    return {}


def activities(config_home: Path) -> dict[str, Any]:
    """The activities known to kactivitymanagerd: ``{"ids": {id: name}, "current": id}``."""
    path = config_home / "kactivitymanagerdrc"
    document = KConfigFile.read_or_empty(path)
    ids = {key: entry.value for (key, _), entry in document.entries(("activities",)).items()}
    # State has a file of its own by now.
    state = KConfigFile.read_or_empty(paths.state_home() / "kactivitymanagerdstaterc")
    noted = [d.get(("main",), "currentActivity") for d in (state, document)]
    # It may be one that is gone.
    return {"ids": ids, "current": next((n for n in noted if n in ids), None)}
