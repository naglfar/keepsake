import ast
import json
import re
import string
from pathlib import Path

import pytest
from catalog import write_po

from keepsake import archive, cli, i18n, labels, manifest, views
from keepsake.i18n import fill_numbered, i18nc, i18ncp, i18np, mark
from keepsake.known import changed_defaults, setting_names


@pytest.fixture
def german(tmp_path):
    write_po(
        tmp_path / "de.po",
        {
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


@pytest.mark.parametrize("content", [b"msgid no quotes\nmsgstr", b'msgid "Back"\nmsgstr "\xff"'])
def test_a_damaged_translation_is_english(tmp_path, content):
    (tmp_path / "de.po").write_bytes(content)
    i18n.use(["de"], tmp_path)
    assert i18n.i18n("Back") == "Back"


def test_what_a_po_file_may_contain(tmp_path):
    (tmp_path / "pl.po").write_text(
        """# comment
msgid ""
msgstr ""
"Plural-Forms: nplurals=3; plural=(n==1 ? 0 : n%10>=2 && n%10<=4 && "
"(n%100<10 || n%100>=20) ? 1 : 2);\\n"

#: some/file.py
msgid ""
"Two "
"lines \\"quoted\\""
msgstr "Dwie \\"linie\\""

msgid "{n} file"
msgid_plural "{n} files"
msgstr[0] "{n} plik"
msgstr[1] "{n} pliki"
msgstr[2] "{n} plików"

#, fuzzy
msgid "Guessed"
msgstr "Zgadywane"

msgid "Not yet"
msgstr ""

#~ msgid "Gone"
#~ msgstr "Nie ma"
"""
    )
    i18n.use(["pl_PL"], tmp_path)
    assert i18n.i18n('Two lines "quoted"') == 'Dwie "linie"'
    counted = [i18np("{n} file", "{n} files", n) for n in (1, 3, 5, 22)]
    assert counted == ["1 plik", "3 pliki", "5 plików", "22 pliki"]
    assert [i18n.i18n(t) for t in ("Guessed", "Not yet", "Gone")] == ["Guessed", "Not yet", "Gone"]


@pytest.mark.parametrize(
    ("value", "wanted"),
    [
        ("de_DE:en_US:fr", ["de_DE"]),  # nothing after English is needed
        ("en_US.UTF-8:de", []),
        ("en_GB:de", ["en_GB", "de"]),  # has catalogs of its own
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


def test_a_backup_is_the_same_in_every_language(tmp_path, activate, monkeypatch, capsys):
    write_po(
        tmp_path / "loc/de.po",
        {"Plasma style": "Plasma-Stil", "your settings": "deinen Einstellungen"},
    )
    monkeypatch.setattr(i18n, "FOLDER", tmp_path / "loc")
    monkeypatch.setenv("LANGUAGE", "de")
    old = activate(tmp_path / "old")
    theme = old / ".local/share/plasma/look-and-feel/Mine/contents/defaults"
    theme.parent.mkdir(parents=True)
    theme.write_text("[plasmarc][Theme]\nname=gone\n")
    (old / ".config/kdeglobals").write_text("[KDE]\nLookAndFeelPackage=Mine\n")
    (old / ".config/plasmarc").write_text("[Theme]\nname=other\n")
    file = tmp_path / "x.tar.gz"
    assert cli.main(["save", str(file)]) == 0
    with archive.Archive(file) as saved:
        assert saved.meta["global_themes"] == {"Mine": {"Plasma style": "gone"}}

    activate(tmp_path / "new")
    capsys.readouterr()
    cli.main(["restore", str(file), "--dry-run"])
    assert "Plasma-Stil “other”" in capsys.readouterr().out
    cli.main(["restore", str(file), "--dry-run", "--json"])
    found = json.loads(capsys.readouterr().out)["missing_designs"]
    assert [(d["kind"], d["used_by"]) for d in found if d["name"] == "other"] == [
        ("Plasma style", ["your settings"])
    ]


SOURCES = sorted(Path(i18n.__file__).parent.rglob("*.py"))
TEXTS = {"i18n": (0, 1), "i18nc": (1, 2), "i18np": (0, 2), "i18ncp": (1, 3)}
"""Function → which of its arguments are texts."""


def test_every_text_gets_the_values_it_names():
    """A value that is missing would only show when the text is: often while an error is
    reported."""
    checked = 0
    for source in SOURCES:
        for node in ast.walk(ast.parse(source.read_text())):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") in TEXTS):
                continue
            function = node.func.id
            given = {k.arg for k in node.keywords} | ({"n"} if function.endswith("p") else set())
            for argument in node.args[slice(*TEXTS[function])]:
                assert not isinstance(argument, ast.JoinedStr), ast.unparse(node)
                if isinstance(argument, ast.Constant):  # else marked elsewhere
                    named = {name for _, name, _, _ in string.Formatter().parse(argument.value)}
                    assert named - {None} == given - ({"n"} - named), ast.unparse(node)
                    checked += 1
    assert checked > 100


def test_the_texts_of_the_tables_are_translated(tmp_path, monkeypatch):
    write_po(
        tmp_path / "de.po",
        {
            f"{manifest.TITLE}\x04Appearance": "Erscheinungsbild",
            f"{changed_defaults.TITLE}\x04Clicking files or folders": "Klick auf Dateien",
            f"{changed_defaults.VALUE}\x04a single click opens them": "ein Klick öffnet sie",
            f"{setting_names.OWN}\x04Dark global theme": "Dunkles globales Design",
            "Title bar buttons on the left": "Knöpfe links",
        },
    )
    i18n.use(["de"], tmp_path)
    assert views.title("appearance") == "Erscheinungsbild"
    click = changed_defaults.find("kdeglobals", "KDE", "SingleClick")
    assert click is not None and click.title == "Clicking files or folders"
    assert click.translated().title == "Klick auf Dateien"
    assert click.translated().values["true"] == "ein Klick öffnet sie"
    names = labels.Labels({}, labels.Translator([]))
    dark = names.get("DefaultDarkLookAndFeel", "kdeglobals", "KDE")
    assert dark is not None and dark.text == "Dunkles globales Design"
    assert names.get("ButtonsOnLeft").text == "Knöpfe links"


def test_the_tables_name_their_texts_for_translators():
    found = [*manifest.texts(), *changed_defaults.texts(), *setting_names.texts()]
    texts = {m.text for m in found}
    assert {"Appearance", "a single click opens them", "Dark global theme"} <= texts
    assert "Dolphin" not in texts  # a name
    assert all(m.text and m.context for m in found)


def test_texts_have_no_semicolons():
    """Two short sentences read easier. Only the English texts: Greek asks questions with it."""
    entries = i18n._entries((i18n.FOLDER / "de.po").read_text())
    texts = [entry.get("msgid", "") + entry.get("msgid_plural", "") for entry in entries]
    assert not [text for text in texts if ";" in text]


@pytest.mark.parametrize("path", sorted(i18n.FOLDER.glob("*.po")), ids=lambda p: p.stem)
def test_translations_keep_the_placeholders(path):
    """A lost one hides a number or a name from the user, a misspelt one all the text."""
    entries = i18n._entries(path.read_text())
    assert len(entries) > 100
    for entry in entries:
        if not entry.get("msgid"):
            continue
        for field in (f for f in entry if f.startswith("msgstr") and entry[f]):
            wanted, found = (
                sorted(set(re.findall(r"%\d|\{\w*\}", text)))
                for text in (entry["msgid"], entry[field])
            )
            assert found == wanted, entry[field]


@pytest.mark.parametrize(
    ("typed", "agreed"),
    [("j", True), ("Ja ", True), ("y", True), ("yes", True), ("n", False), ("", False)],
)
def test_questions_take_translated_and_english_answers(tmp_path, monkeypatch, typed, agreed):
    write_po(
        tmp_path / "de.po", {"answers accepted: a letter, a comma and a word\x04y,yes": "j,ja"}
    )
    i18n.use(["de"], tmp_path)
    monkeypatch.setattr("builtins.input", lambda _question: typed)
    assert cli._agreed("Apply?") is agreed
    assert cli._agreed("Show?", unless_no=True) is (agreed or typed == "")


def test_the_help_is_translated_as_a_whole(tmp_path, monkeypatch, capsys):
    write_po(
        tmp_path / "de.po",
        {
            "options": "Optionen",
            "show this help message and exit": "diese Hilfe anzeigen",
            "apply without asking": "ohne Rückfrage anwenden",
            "before how a command is called\x04usage: ": "Aufruf: ",
        },
    )
    monkeypatch.setattr(i18n, "FOLDER", tmp_path)
    monkeypatch.setenv("LANGUAGE", "de")
    monkeypatch.setenv("NO_COLOR", "1")
    with pytest.raises(SystemExit):
        cli.main(["restore", "--help"])
    out = capsys.readouterr().out
    assert out.startswith("Aufruf: keepsake restore")
    for text in ("Optionen:", "diese Hilfe anzeigen", "ohne Rückfrage anwenden"):
        assert out.count(text) == 1
    assert "options:" not in out


def test_only_names_of_programs_stay_as_they_are():
    titles = {m.text for m in manifest.texts() if m.context == manifest.TITLE}
    assert {"Appearance", "System Monitor", "Other applications"} <= titles
    assert "Yakuake" not in titles
