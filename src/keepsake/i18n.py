"""Keepsake's own texts in the session's language, with gettext.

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
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

DOMAIN = "keepsake"
FOLDER = Path(__file__).with_name("locale")
ENGLISH = ("en", "en_US", "C", "POSIX")
"""Languages that need no catalog."""

_catalog = gettext.NullTranslations()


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
    global _catalog
    try:
        _catalog = gettext.translation(DOMAIN, folder or FOLDER, list(wanted))
    except (OSError, ValueError, UnicodeError):  # none, or a damaged one
        _catalog = gettext.NullTranslations()


@dataclass(frozen=True)
class Message:
    """A text from a table (TOML), where ``tools/collect_texts.py`` cannot see a call."""

    text: str
    context: str | None = None


def mark(text: str) -> str:
    """The text itself: marks it for the catalog, to be translated later."""
    return text


def i18n(text: str, /, **values: object) -> str:
    if not text:
        return ""  # gettext has the catalog's header under the empty text
    return _fill(_catalog.gettext(text), text, values)


def i18nc(context: str, text: str, /, **values: object) -> str:
    return _fill(_catalog.pgettext(context, text), text, values)


def i18np(singular: str, plural: str, n: int, /, **values: object) -> str:
    """The number itself is ``{n}`` in both texts."""
    english = singular if n == 1 else plural
    return _fill(_catalog.ngettext(singular, plural, n), english, {"n": n, **values})


def i18ncp(context: str, singular: str, plural: str, n: int, /, **values: object) -> str:
    english = singular if n == 1 else plural
    found = _catalog.npgettext(context, singular, plural, n)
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
