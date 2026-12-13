import os
from pathlib import Path

import pytest

from keepsake.kconfig import DEFAULT_GROUP, KConfigFile, LineKind, format_entry, format_group
from keepsake.paths import config_home

SAMPLE = b"""\
# a comment
TopLevel=1

[General]
ColorScheme=BreezeDark
Name=Plain
Name[de]=Deutsch
Path[$e]=$HOME/x
Gone[$d]

[Containments][1][Applets][5]
plugin=org.kde.plasma.kickoff

[Locked][$i]
Value=x
broken line without equals
[unterminated
AfterBroken=still Locked
"""


@pytest.fixture
def doc() -> KConfigFile:
    return KConfigFile.parse(SAMPLE)


def test_round_trip_is_byte_identical(doc):
    assert doc.dump() == SAMPLE


@pytest.mark.parametrize(
    "data",
    [b"", b"[A]\nk=v", b"[A]\r\nk=v\r\n", b"\n\n", b"k=v\rstill k\n", b"[A]\n\xff\xfe=\x80\n"],
)
def test_round_trip_edge_cases(data):
    assert KConfigFile.parse(data).dump() == data


def test_groups(doc):
    assert doc.groups() == [
        DEFAULT_GROUP,
        ("General",),
        ("Containments", "1", "Applets", "5"),
        ("Locked",),
    ]


def test_values_and_flags(doc):
    general = ("General",)
    assert doc.get(DEFAULT_GROUP, "TopLevel") == "1"
    assert doc.get(general, "ColorScheme") == "BreezeDark"
    assert doc.get(general, "Name") == "Plain"
    assert doc.get(general, "Name", "de") == "Deutsch"
    assert doc.entries(general)[("Path", None)].expand
    assert doc.entries(general)[("Gone", None)].deleted
    assert doc.get(general, "Gone") is None
    assert doc.get(("Containments", "1", "Applets", "5"), "plugin") == "org.kde.plasma.kickoff"


def test_immutable_group_and_invalid_lines(doc):
    locked = doc.entries(("Locked",))
    assert locked[("Value", None)].immutable
    # The unterminated header is ignored, so the following entry stays in [Locked].
    assert locked[("AfterBroken", None)].immutable
    invalid = [line.raw for line in doc.lines if line.kind is LineKind.INVALID]
    assert invalid == [b"broken line without equals\n", b"[unterminated\n"]


def test_later_entry_wins():
    doc = KConfigFile.parse(b"[A]\nk=1\n[B]\nx=y\n[A]\nk=2\n")
    assert doc.get(("A",), "k") == "2"


def test_option_order():
    # testOptionOrder: options and locale may come in either order.
    doc = KConfigFile.parse(b"[group3]\nentry2=unlocalized\nentry2[$i][de_DE]=t2\n")
    entry = doc.entries(("group3",))[("entry2", "de_DE")]
    assert entry.value == "t2"
    assert entry.immutable
    assert format_entry(entry) == b"entry2[de_DE][$i]=t2"


def test_file_immutable():
    doc = KConfigFile.parse(b"[$i]\n[A]\nk=v\n")
    assert doc.immutable
    assert doc.entries(("A",))[("k", None)].immutable


def test_escaped_group_names():
    doc = KConfigFile.parse(b"[\\x24foo]\nk=v\n[$Version]\nupdate_info=x\n")
    assert doc.groups() == [("$foo",), ("$Version",)]
    assert format_group(("$foo",)) == b"[\\x24foo]"
    assert format_group(("$Version",)) == b"[$Version]"
    assert format_group(("A", "$i")) == b"[A][\\x24i]"


def test_set_existing_keeps_layout(doc):
    doc.set(("General",), "ColorScheme", "BreezeLight")
    assert doc.dump() == SAMPLE.replace(b"BreezeDark", b"BreezeLight")


def test_set_new_key_goes_to_end_of_group(doc):
    doc.set(("General",), "New", " spaced ")
    lines = doc.dump().split(b"\n")
    assert lines[lines.index(b"Gone[$d]") + 1] == b"New=\\sspaced\\s"
    assert doc.get(("General",), "New") == " spaced "


def test_set_replaces_deleted_marker(doc):
    doc.set(("General",), "Gone", "back")
    assert b"Gone=back\n" in doc.dump()
    assert b"Gone[$d]" not in doc.dump()


def test_set_new_group_appends_header():
    doc = KConfigFile.parse(b"[A]\nk=v")
    doc.set(("B", "C"), "x", "1")
    assert doc.dump() == b"[A]\nk=v\n\n[B][C]\nx=1\n"


def test_set_in_empty_file():
    doc = KConfigFile.parse(b"")
    doc.set(("General",), "Foo", "Bar")
    assert doc.dump() == b"[General]\nFoo=Bar\n"


def test_set_keeps_crlf():
    doc = KConfigFile.parse(b"[A]\r\nk=v\r\n")
    doc.set(("A",), "n", "1")
    assert doc.dump() == b"[A]\r\nk=v\r\nn=1\r\n"


def test_set_default_group_goes_to_top():
    doc = KConfigFile.parse(b"[A]\nk=v\n")
    doc.set(DEFAULT_GROUP, "top", "1")
    assert doc.dump() == b"top=1\n[A]\nk=v\n"


def test_remove(doc):
    assert doc.remove(("General",), "Name", "de")
    assert doc.get(("General",), "Name", "de") is None
    assert doc.get(("General",), "Name") == "Plain"
    assert not doc.remove(("General",), "Missing")


def test_remove_group_with_subgroups():
    doc = KConfigFile.parse(b"[A]\nk=v\n\n[A][B]\nx=1\n\n[C]\ny=2\n")
    assert doc.remove_group(("A",))
    assert doc.dump() == b"[C]\ny=2\n"


def test_remove_group_without_subgroups():
    doc = KConfigFile.parse(b"[A]\nk=v\n[A][B]\nx=1\n")
    doc.remove_group(("A",), subgroups=False)
    assert doc.dump() == b"[A][B]\nx=1\n"


def _real_config_files() -> list[Path]:
    if not os.environ.get("KEEPSAKE_TEST_REAL_CONFIG"):
        return []
    return sorted(
        p
        for p in config_home().iterdir()
        if p.is_file() and (p.name.endswith("rc") or p.name == "kdeglobals")
    )


@pytest.mark.skipif(
    not os.environ.get("KEEPSAKE_TEST_REAL_CONFIG"),
    reason="set KEEPSAKE_TEST_REAL_CONFIG=1 to check the files in $XDG_CONFIG_HOME",
)
@pytest.mark.parametrize("path", _real_config_files(), ids=lambda p: p.name)
def test_real_config_files(path):
    """Every file round-trips, and every entry is formatted exactly as KConfig wrote it."""
    data = path.read_bytes()
    doc = KConfigFile.parse(data)
    assert doc.dump() == data
    for line in doc.lines:
        if line.kind is LineKind.ENTRY and line.entry:
            assert format_entry(line.entry) == line.raw.strip()
