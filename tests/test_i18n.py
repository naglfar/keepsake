import json

import pytest
from catalogue import write_mo

from keepsake import cli, i18n
from keepsake.i18n import fill_numbered, i18nc, i18ncp, i18np, mark

HEADER = {
    "": "Content-Type: text/plain; charset=UTF-8\nPlural-Forms: nplurals=2; plural=(n != 1);\n"
}


@pytest.fixture
def german(tmp_path):
    write_mo(
        tmp_path / "de/LC_MESSAGES/keepsake.mo",
        HEADER
        | {
            "Saved to {path}": "Nach {path} gesichert",
            "{n} file\0{n} files": "{n} Datei\0{n} Dateien",
            "verb\x04Open": "Öffnen",
            "verb\x04{n} left\0{n} left": "{n} übrig\0{n} übrige",
            "Broken {name}": "Kaputt {nmae}",
        },
    )
    i18n.use(["fr", "de_DE"], tmp_path)


def test_english_without_a_translation():
    assert i18n.i18n("Saved to {path}", path="x") == "Saved to x"
    assert [i18np("{n} file", "{n} files", n) for n in (0, 1, 2)] == [
        "0 files",
        "1 file",
        "2 files",
    ]
    assert i18nc("verb", "Open") == "Open" and mark("Later") == "Later"


def test_translated(german):
    assert i18n.i18n("Saved to {path}", path="a{b}") == "Nach a{b} gesichert"
    assert [i18np("{n} file", "{n} files", n) for n in (1, 2)] == ["1 Datei", "2 Dateien"]
    assert i18nc("verb", "Open") == "Öffnen" and i18nc("state", "Open") == "Open"
    assert i18ncp("verb", "{n} left", "{n} left", 2) == "2 übrige"
    assert i18n.i18n("Unknown {x}", x=1) == "Unknown 1"


def test_a_mistake_in_a_translation_shows_the_english_text(german):
    assert i18n.i18n("Broken {name}", name="x") == "Broken x"


def test_a_damaged_catalogue_is_english(tmp_path):
    path = tmp_path / "de/LC_MESSAGES/keepsake.mo"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a catalogue")
    i18n.use(["de"], tmp_path)
    assert i18n.i18n("Back") == "Back"


@pytest.mark.parametrize(
    ("value", "wanted"),
    [
        ("de_DE:en_US:fr", ["de_DE"]),  # nothing after English is needed
        ("en_US.UTF-8:de", []),
        ("en_GB:de", ["en_GB", "de"]),  # has catalogues of its own
        ("C", []),
        ("pt_BR.UTF-8", ["pt_BR"]),
    ],
)
def test_the_languages_of_the_session(monkeypatch, value, wanted):
    monkeypatch.setenv("LANGUAGE", value)
    assert i18n.languages() == wanted


def test_numbered_placeholders_are_filled_at_once():
    assert fill_numbered("%2 of %1, %3", ["%2", 5]) == "5 of %2, %3"
    assert fill_numbered("%1 %2", [3.0, 1.5]) == "3 1.5"


def test_json_stays_english(monkeypatch, capsys):
    used = []
    monkeypatch.setattr(i18n, "use", lambda wanted: used.append(list(wanted)))
    monkeypatch.setenv("LANGUAGE", "de")
    assert cli.main(["categories", "--json"]) == 0
    assert used == [["de"], []] and json.loads(capsys.readouterr().out)
