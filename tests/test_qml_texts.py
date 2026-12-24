"""The texts in QML, checked in the source: the tests run without Qt."""

import re
from pathlib import Path

import pytest

from keepsake import gui

PAGES = sorted((Path(gui.__file__).parent / "qml").glob("*.qml"))
STRING = r'"((?:[^"\\\n]|\\.)*)"'
NAMES = {"Keepsake", "Keepsake ", " — Keepsake", "Plasma ", " · Plasma "}
"""Names, the same in every language."""


def calls(source: str) -> list[tuple[int, int, str]]:
    """Each call of a translation function: where it starts and ends, and which it is."""
    found = []
    for match in re.finditer(r"\b(i18n\w*)\(", source):
        depth, end = 1, match.end()
        while depth:
            if source[end] == '"':  # a string may contain brackets
                end = re.compile(STRING).match(source, end).end()
                continue
            depth += {"(": 1, ")": -1}.get(source[end], 0)
            end += 1
        found.append((match.start(), end, match[1]))
    return found


def code(page: Path) -> str:
    return re.sub(r"(?m)(^|\s)//.*$", "", page.read_text())


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_text_can_be_translated(page):
    source = code(page)
    translated = calls(source)
    left = [
        m[1]
        for m in re.finditer(STRING, source)
        if re.search(r"[A-Z][a-z]|[a-z] [a-z]", m[1])
        and m[1] not in NAMES
        and not any(start < m.start() < end for start, end, _ in translated)
    ]
    assert left == []


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_texts_are_whole_and_name_their_number(page):
    source = code(page)
    for start, end, function in calls(source):
        call = source[start:end]
        texts = [m[1] for m in re.finditer(STRING, call)]
        wanted = {"i18n": 1, "i18nc": 2, "i18np": 2, "i18ncp": 3}[function]
        # xgettext reads the arguments one by one; a text joined with + would be cut off.
        literals = re.match(rf"i18n\w*\((?:\s*{STRING}\s*[,)]){{{wanted}}}", call)
        assert literals, call
        if function.endswith("p"):  # languages with more forms need the number in each
            assert all("%1" in text for text in texts[wanted - 2 : wanted]), call
