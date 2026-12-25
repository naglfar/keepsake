"""Keepsake's own texts in the session's language, translated as with gettext.

The functions are named as in KDE's programs: ``i18n(text)``, ``i18np(singular, plural, n)``
where a number decides the form, and ``i18nc``/``i18ncp`` with a context first, for a text
that is too short to be clear ("Open": a verb or a state?). QML has the same functions
(gui/translation.py). Texts are whole sentences with placeholders, never joined from parts,
as other languages order them differently: ``{name}`` in Python, ``%1`` in QML.

A text that is defined when a module loads is only marked, with ``mark(text)``, and
translated with ``i18n()`` where it is shown.

Until ``start()`` everything is English, and ``use([])`` goes back to it: the JSON output
is for programs, which must not depend on the language. The names of settings are KDE's
and come from KDE's catalogs (labels.py).
"""

import gettext
import json
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).with_name("po")
"""The translations: a file each, such as ``de.po``. They are read as they are, not compiled
to gettext's binary form first, so a checkout, a wheel and the AppImage work the same."""
ENGLISH = ("en", "en_US", "C", "POSIX")
"""Languages that need no translation."""


class Translation:
    """The texts of a ``.po`` file, or none for English."""

    def __init__(self, source: str = "") -> None:
        self._texts: dict[tuple[str | None, str], list[str]] = {}
        self._form: Callable[[int], int] = lambda n: int(n != 1)
        for entry in _entries(source):
            forms = [entry[f] for f in sorted(entry) if f.startswith("msgstr")]
            text = entry.get("msgid", "")
            if text and all(forms):
                self._texts[entry.get("msgctxt"), text] = forms
            elif not text and (found := re.search(r"plural=([^;\n]+)", "".join(forms))):
                self._form = gettext.c2py(found[1])  # type: ignore[attr-defined]

    def text(self, context: str | None, text: str) -> str:
        return self._texts.get((context, text), [text])[0]

    def plural(self, context: str | None, singular: str, plural: str, n: int) -> str:
        forms = self._texts.get((context, singular), [])
        index = self._form(n)
        if index < len(forms):
            return forms[index]
        return singular if n == 1 else plural


def _entries(source: str) -> list[dict[str, str]]:
    """The entries of a ``.po`` file: ``msgctxt``, ``msgid``, ``msgid_plural``, ``msgstr`` or
    ``msgstr[0]`` and so on → text. Those gettext has marked as ``fuzzy`` are left out: it
    guessed them from a similar text."""
    entries = []
    for block in re.split(r"\n\s*\n", source):
        if re.search(r"^#,.*\bfuzzy\b", block, re.MULTILINE):
            continue
        entry: dict[str, str] = {}
        field = ""
        for line in block.splitlines():
            if line.startswith("#"):
                continue
            field_, quote, rest = line.partition('"')
            field = field_.strip() or field  # without one, the line continues the last
            # The strings are written as in C; JSON reads all that gettext writes.
            entry[field] = entry.get(field, "") + json.loads(quote + rest)
        entries.append(entry)
    return entries


_translation = Translation()


def languages() -> list[str]:
    """The languages the user wants, best first, up to English: as Keepsake's texts are
    English, a language after it is never needed."""
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        if value := os.environ.get(name):
            found = []
            for language in value.split(":"):
                language = language.split(".")[0]
                if language in ENGLISH:
                    break
                if language:
                    found.append(language)
            return found
    return []


def start() -> None:
    """Use the session's language."""
    use(languages())


def use(wanted: Sequence[str], folder: Path | None = None) -> None:
    """Use the first of these languages there is a translation for; English without one."""
    global _translation
    _translation = Translation()
    for language in wanted:
        plain = language.split("@")[0]
        for name in dict.fromkeys((language, plain, plain.split("_")[0])):  # de_AT, then de
            try:
                _translation = Translation(((folder or FOLDER) / f"{name}.po").read_text("utf-8"))
                return
            except OSError:
                continue
            except ValueError:  # damaged: also text that is not UTF-8
                return


@dataclass(frozen=True)
class Message:
    """A text from a table (TOML), where ``tools/collect_texts.py`` cannot see a call."""

    text: str
    context: str | None = None
    setting: str = ""
    """What it is for, as a note to translators: the settings file and the key."""


def mark(text: str) -> str:
    """The text itself: marks it for the catalog, to be translated later."""
    return text


def i18n(text: str, /, **values: object) -> str:
    if not text:
        return ""
    return _fill(_translation.text(None, text), text, values)


def i18nc(context: str, text: str, /, **values: object) -> str:
    return _fill(_translation.text(context, text), text, values)


def i18np(singular: str, plural: str, n: int, /, **values: object) -> str:
    """The number itself is ``{n}`` in both texts."""
    english = singular if n == 1 else plural
    return _fill(_translation.plural(None, singular, plural, n), english, {"n": n, **values})


def i18ncp(context: str, singular: str, plural: str, n: int, /, **values: object) -> str:
    english = singular if n == 1 else plural
    found = _translation.plural(context, singular, plural, n)
    return _fill(found, english, {"n": n, **values})


def _fill(translated: str, english: str, values: dict[str, object]) -> str:
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError):  # a mistake in the translation
        return english.format(**values)


def fill_numbered(text: str, values: Sequence[object]) -> str:
    """A text from QML with ``%1``, ``%2``, … replaced by the values, all at once: a value
    may itself contain ``%1``, such as the name of a file."""

    def value(match: re.Match[str]) -> str:
        index = int(match[1]) - 1
        if index >= len(values):
            return match[0]
        found = values[index]
        # A number calculated in QML may arrive as 3.0.
        return str(int(found) if isinstance(found, float) and found.is_integer() else found)

    return re.sub(r"%([1-9])", value, text)
