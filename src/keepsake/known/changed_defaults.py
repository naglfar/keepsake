"""What a changed default means to the user, in words.

A restore asks what to do where the user had left a setting at its default and that
default is another one now. A config key and two values are no question anybody can answer,
so ``changed_defaults.toml`` says what a setting is about and what one notices of each of
its defaults. The values themselves tell which change it is: the old default is in the
backup, the new one is this system's, so no versions are needed. The table is in English;
``translated()`` has it in the user's language."""

import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from functools import cache
from importlib import resources

from keepsake.i18n import Message, i18nc

TITLE = "a setting whose default has changed"
WHERE = "a page of System Settings and the heading on it, as KDE's translation has them"
VALUE = "what a default does, shown after “As in the backup:” or “This system's default:”"
"""The contexts of the texts, for translators."""


@dataclass(frozen=True)
class Setting:
    title: str | None = None
    where: str | None = None
    """The page and section of System Settings that has it, such as "Pointers"."""
    values: dict[str, str] = field(default_factory=dict)
    """A default → what one notices of it."""
    obsolete: dict[str, str] = field(default_factory=dict)
    """A former default that is not worth keeping → why; not shown to the user."""

    def translated(self) -> "Setting":
        return replace(
            self,
            title=self.title and i18nc(TITLE, self.title),
            where=self.where and i18nc(WHERE, self.where),
            values={value: i18nc(VALUE, text) for value, text in self.values.items()},
        )


def texts() -> Iterator[Message]:
    """The texts to be translated, for ``tools/collect_texts.py``."""
    for (file, _group, key), setting in _table().items():
        place = f"{file}: {key}"
        if setting.title:
            yield Message(setting.title, TITLE, place)
        if setting.where:
            yield Message(setting.where, WHERE, place)
        for text in setting.values.values():
            yield Message(text, VALUE, place)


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
