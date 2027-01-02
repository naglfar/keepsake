#!/usr/bin/env python3
"""Generate the defaults of Kid3's settings with its own library.

Kid3 writes every one of its settings and defines their defaults in C++, many of them as long
lists. So a small program (kid3_defaults.cpp) asks the classes that have them, in an empty home
folder. Kid3 itself is not started. Needs a compiler, the headers of Qt 6 and KConfig, and Kid3
of the same version as the sources.

Usage: PYTHONPATH=src tools/kid3_defaults.py <folder of Kid3's sources> <version> [output.json]
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from keepsake.kconfig import KConfigFile

PROGRAM = Path(__file__).with_suffix(".cpp")
LIBRARY = Path("/usr/lib/kid3")
DEFAULT_OUTPUT = Path(__file__).parent.parent / "src/keepsake/known/kid3.json"
SWITCHES = "#define HAVE_QTDBUS 1\n#define HAVE_QML 1\n"
"""What the headers want to know of the build, as distributions have it."""
TAGS = {"StandardTags": "true", "AdditionalTags": "true", "CoverArt": "true", "Properties": ""}
ELSEWHERE = {
    "ConfigStore": {"ConfigVersion": "8"},
    "Discogs": {"Server": "www.discogs.com", **TAGS},
    "MusicBrainz": {"Server": "musicbrainz.org", **TAGS},
    "Freedb": {"Server": "gnudb.gnudb.org:80", "CgiPath": "/~cddb/cddb.cgi", "Properties": ""},
}
"""In src/core/config/configstore.cpp and in the plugins (src/plugins/*/*config.cpp)."""


def ask(sources: Path, folder: Path) -> KConfigFile:
    """What Kid3 writes if nothing has been changed."""
    (folder / "config.h").write_text(SWITCHES)
    headers = {path.parent for path in (sources / "src/core").rglob("*.h")}
    qt = ["pkg-config", "--cflags", "--libs", "Qt6Core", "Qt6Gui", "Qt6Network"]
    flags = subprocess.run(qt, capture_output=True, text=True, check=True).stdout.split()
    subprocess.run(
        [
            "g++", "-std=c++20", "-fPIC", str(PROGRAM), f"-I{folder}",
            *(f"-I{path}" for path in sorted(headers)), *flags,
            "-I/usr/include/KF6/KConfigCore", "-I/usr/include/KF6/KConfig", "-lKF6ConfigCore",
            f"-L{LIBRARY}", "-lkid3-core", f"-Wl,-rpath,{LIBRARY}", "-o", str(folder / "ask"),
        ],
        check=True,
    )  # fmt: skip
    home = folder / "home"
    home.mkdir()
    result = folder / "kid3rc"
    environment = {
        "HOME": str(home), "XDG_RUNTIME_DIR": str(home), "LANG": "C",
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent", "QT_QPA_PLATFORM": "offscreen",
        "PATH": os.defpath,
    }  # fmt: skip
    subprocess.run([folder / "ask", result], env=environment, check=True, timeout=30)
    return KConfigFile.read(result)


def table(document: KConfigFile, version: str) -> dict:
    found = {
        group[0]: {key: entry.value or "" for (key, _), entry in document.entries(group).items()}
        for group in document.groups()
    }
    return {
        "component": "Kid3",
        "source": f"Kid3 {version}",
        "groups": {
            f"kid3rc/{group}": {
                key: [[version, value, "Bool" if value in ("true", "false") else "String"]]
                for key, value in sorted(keys.items())
            }
            for group, keys in sorted((found | ELSEWHERE).items())
        },
    }


def main() -> int:
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        return 2
    output = Path(sys.argv[3]) if len(sys.argv) == 4 else DEFAULT_OUTPUT
    with tempfile.TemporaryDirectory(prefix="keepsake-kid3-") as folder:
        made = table(ask(Path(sys.argv[1]).resolve(), Path(folder)), sys.argv[2])
    output.write_text(json.dumps(made, indent=1, ensure_ascii=False) + "\n")
    print(f"{sum(map(len, made['groups'].values()))} settings in {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
