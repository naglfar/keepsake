"""The QML and names of this system's System Settings modules (KCMs), for labels.py.

Plasma 6 has a module's QML inside its plugin, as a Qt resource; Plasma 5 installs it as
files. The plugins are read here, not loaded: that needs no Qt, runs none of their code,
and works in the AppImage too, whose own Qt cannot load the system's plugins.

In a plugin, each resource is its length in four bytes and then the file, as it is or
compressed, mostly with Zstandard."""

import ctypes
import json
import os
import re
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from keepsake import paths

PLUGINS = (
    "usr/lib/qt6/plugins",
    "usr/lib64/qt6/plugins",
    "usr/lib/*-linux-gnu/qt6/plugins",
    "usr/lib/qt/plugins",
    "usr/lib64/qt5/plugins",
    "usr/lib/*-linux-gnu/qt5/plugins",
)
"""Where distributions have Qt's plugins, below the root of the system."""

WANTED = b"settingName"
"""QML that binds no setting has nothing to tell."""

ZSTANDARD, ZLIB = b"\x28\xb5\x2f\xfd", (b"\x78\x01", b"\x78\x5e", b"\x78\x9c", b"\x78\xda")
METADATA_MARKS = (b"qt-project!\0", b"QTMETADATA !")
"""Before a plugin's metadata: in an ELF note, and as older versions of Qt 6 and Qt 5 do."""
LARGEST = 4 * 1024 * 1024
"""No QML file comes near this; a length above it is none."""


@dataclass
class Module:
    qml: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    """Language → name; "" is the untranslated one."""

    def name(self, languages: list[str]) -> str:
        """The name in the first of ``languages`` it has (``de_DE`` → ``de``)."""
        for language in languages:
            for candidate in (language, language.split("_")[0]):
                if candidate in self.names:
                    return self.names[candidate]
        return self.names.get("", "")


def read(root: Path = Path("/"), data_dirs: list[Path] | None = None) -> dict[str, Module]:
    """The modules by their id (``kcm_cursortheme``). ``root``: where the system is, for a
    sandbox that has it elsewhere."""
    found: dict[str, Module] = {}
    for folder in plugin_folders(root):
        for plugin in sorted((folder / "plasma/kcms").glob("**/*.so")):
            if plugin.stem not in found:
                module = _read_plugin(plugin)
                if module is not None:
                    found[plugin.stem] = module
    # Plasma 5: the plugin has the name, the files beside it the QML.
    for folder in paths.data_dirs() if data_dirs is None else data_dirs:
        for package in sorted((folder / "kpackage/kcms").glob("*/")):
            module = found.setdefault(package.name, Module())
            files = _read_package(package)
            module.qml = module.qml or files.qml
            module.names = module.names or files.names
    return found


def plugin_folders(root: Path) -> Iterator[Path]:
    for folder in os.environ.get("QT_PLUGIN_PATH", "").split(":"):
        if folder and os.path.isabs(folder):
            yield Path(folder)
    for pattern in PLUGINS:
        yield from sorted(root.glob(pattern))


# -- Plasma 5: files ----------------------------------------------------------------------


def _read_package(package: Path) -> Module:
    module = Module()
    for path in sorted((package / "contents/ui").glob("**/*.qml")):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if WANTED in data:
            module.qml.append(data.decode("utf-8", "replace"))
    try:
        metadata = json.loads((package / "metadata.json").read_text())
    except (OSError, ValueError):
        metadata = {}
    module.names = names(metadata)
    return module


# -- Plasma 6: inside the plugin ----------------------------------------------------------


def _read_plugin(plugin: Path) -> Module | None:
    try:
        data = plugin.read_bytes()
    except OSError:
        return None
    qml = [text.decode("utf-8", "replace") for text in _resources(data) if WANTED in text]
    return Module(qml, names(_metadata(data)))


def _resources(data: bytes) -> Iterator[bytes]:
    """The files in the plugin's resources that may be QML."""
    # As it is: text without a zero byte. The zero before it belongs to the length.
    start = 0
    while (hit := data.find(WANTED, start)) >= 0:
        begin, end = data.rfind(b"\0", 0, hit) + 1, data.find(b"\0", hit)
        end = len(data) if end < 0 else end
        for first in range(begin, min(begin + 4, hit)):
            length = _length(data, first)
            if first + length <= len(data) and hit < first + length <= end + 1:
                yield data[first : first + length]
                break
        start = end
    decompress = _zstandard()
    if decompress is not None:
        for match in re.finditer(re.escape(ZSTANDARD), data):
            first = match.start()
            try:
                yield decompress(data[first : first + _length(data, first)])
            except Exception:  # not one after all; each library has errors of its own
                continue
    for match in re.finditer(b"|".join(map(re.escape, ZLIB)), data):
        # qCompress puts the length of the file before the packed data.
        if 0 < _length(data, match.start()) <= LARGEST:
            try:
                yield zlib.decompressobj().decompress(data[match.start() :], LARGEST)
            except zlib.error:
                continue


def _length(data: bytes, first: int) -> int:
    length = int.from_bytes(data[max(0, first - 4) : first], "big")
    return length if length <= LARGEST else 0


def _zstandard() -> Callable[[bytes], bytes] | None:
    """What unpacks Zstandard: Python's own module since 3.14, before that the system's
    library, which systemd and the package managers need as well."""
    try:
        from compression import zstd  # type: ignore[import-not-found]
    except ImportError:
        return _system_zstandard()
    return zstd.decompress


def _system_zstandard() -> Callable[[bytes], bytes] | None:
    try:
        library = ctypes.CDLL("libzstd.so.1")
        size_of, unpack = library.ZSTD_getFrameContentSize, library.ZSTD_decompress
    except (OSError, AttributeError):
        return None
    size_of.argtypes, size_of.restype = (ctypes.c_char_p, ctypes.c_size_t), ctypes.c_ulonglong
    unpack.argtypes = (ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t)
    unpack.restype = ctypes.c_size_t

    def decompress(data: bytes) -> bytes:
        size = size_of(data, len(data))
        if size > LARGEST:  # also its two error codes, which are huge numbers
            raise ValueError("no Zstandard data, or too much")
        buffer = ctypes.create_string_buffer(size or 1)
        if unpack(buffer, size, data, len(data)) != size:
            raise ValueError("damaged Zstandard data")
        return buffer.raw[:size]

    return decompress


def plugin_metadata(plugin: Path) -> object:
    """As it would be in a JSON file: ``{"KPlugin": {"Name": …}}``."""
    try:
        return _metadata(plugin.read_bytes())
    except OSError:
        return {}


def _metadata(data: bytes) -> object:
    """The plugin's metadata: CBOR, after a mark and four bytes for Qt's version."""
    for mark in METADATA_MARKS:
        at = data.find(mark)
        if at >= 0:
            try:
                value, _end = _cbor(data, at + len(mark) + 4)
            except (IndexError, ValueError, RecursionError):
                continue
            # Qt's own part has numbers as keys; 4 is what the plugin says.
            if isinstance(value, dict) and 4 in value:
                return value[4]
    return {}


def names(metadata: object) -> dict[str, str]:
    """The name in each language, as in ``Module.names``."""
    plugin = metadata.get("KPlugin") if isinstance(metadata, dict) else None
    if not isinstance(plugin, dict):
        return {}
    return {
        "" if key == "Name" else key[5:-1]: value
        for key, value in plugin.items()
        if isinstance(key, str)
        and isinstance(value, str)
        and (key == "Name" or (key.startswith("Name[") and key.endswith("]")))
    }


def _cbor(data: bytes, at: int) -> tuple[object, int]:
    """One value of CBOR (RFC 8949) and where the next begins; only what JSON has."""
    kind, info = data[at] >> 5, data[at] & 0x1F
    at += 1
    endless = info == 31
    if info < 24 or endless:
        size = info
    elif info <= 27:
        width = 1 << (info - 24)
        size, at = int.from_bytes(data[at : at + width], "big"), at + width
    else:
        raise ValueError("no CBOR")
    if kind in (0, 1):
        return (size if kind == 0 else -1 - size), at
    if kind in (2, 3):
        if endless or at + size > len(data):
            raise ValueError("no CBOR that Qt writes")
        text = data[at : at + size]
        return (text if kind == 2 else text.decode("utf-8", "replace")), at + size
    if kind in (4, 5):
        items: list[object] = []
        count = size * (2 if kind == 5 else 1)
        while (data[at] != 0xFF) if endless else len(items) < count:
            item, at = _cbor(data, at)
            items.append(item)
        at += endless
        if kind == 4:
            return items, at
        return {
            key: value
            for key, value in zip(items[::2], items[1::2], strict=True)
            if isinstance(key, str | int)
        }, at
    if kind == 6:  # a tag: what it marks follows
        return _cbor(data, at)
    return {20: False, 21: True}.get(info), at
