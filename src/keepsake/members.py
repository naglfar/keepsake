"""What an archive holds, as it is read: settings, files, and what the user had added. Without the
reading itself (archive.py), as modules use them that the archive needs in turn."""

import tarfile
from dataclasses import dataclass, field

from keepsake.kconfig import KConfigFile


@dataclass(frozen=True)
class ConfigMember:
    category: str
    file: str
    document: KConfigFile


@dataclass(frozen=True)
class DataMember:
    category: str
    path: str
    """Relative to ``$XDG_DATA_HOME``, or for ``Archive.files`` to the home folder, as it was
    on the old system."""
    info: tarfile.TarInfo


@dataclass
class AddedMember:
    """A file or folder the user had added. That the path is a proper one is checked, but not
    what is there."""

    path: str
    """Relative to the home folder."""
    folder: bool
    members: list[DataMember] = field(default_factory=list)
    """Those of a folder begin with itself; their paths are relative to the home folder, too."""
