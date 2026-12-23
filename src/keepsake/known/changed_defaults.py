"""What a changed default means to the user, in words.

A restore asks what to do where the user had left a setting at its default and that
default is another one now. A config key and two values are no question anybody can answer,
so ``changed_defaults.toml`` says what a setting is about and what one notices of each of
its defaults. The values themselves tell which change it is: the old default is in the
backup, the new one is this system's, so no versions are needed."""

import tomllib
from dataclasses import dataclass, field
from functools import cache
from importlib import resources


@dataclass(frozen=True)
class Setting:
    title: str | None = None
    where: str | None = None
    """The page and section of System Settings that has it, such as "Pointers"."""
    values: dict[str, str] = field(default_factory=dict)
    """A default → what one notices of it."""
    obsolete: dict[str, str] = field(default_factory=dict)
    """A former default that is not worth keeping → why."""


def find(file: str, group: str, key: str) -> Setting | None:
    return _table().get((file, group, key))


def is_settled(file: str, group: str, key: str, old: str, new: str) -> bool:
    """Whether there is nothing to decide between these two defaults: one is obsolete, so
    that of this system applies in any case."""
    setting = find(file, group, key)
    return setting is not None and (old in setting.obsolete or new in setting.obsolete)


@cache
def _table() -> dict[tuple[str, str, str], Setting]:
    text = (resources.files("keepsake.known") / "changed_defaults.toml").read_text()
    return {
        (s["file"], s["group"], s["key"]): Setting(
            s.get("title"), s.get("where"), s.get("values", {}), s.get("obsolete", {})
        )
        for s in tomllib.loads(text)["setting"]
    }
