"""Escaping tests. Expected byte strings are taken from KConfig's autotests/kconfigtest.cpp."""

import pytest

from keepsake.kconfig.escape import Kind, escape, to_text, unescape


def test_all_byte_values():
    # testQByteArrayUtf8
    value = to_text(bytes(range(256)))
    expected = (
        b"\\x00\\x01\\x02\\x03\\x04\\x05\\x06\\x07\\x08\\t\\n\\x0b\\x0c\\r\\x0e\\x0f"
        b"\\x10\\x11\\x12\\x13\\x14\\x15\\x16\\x17\\x18\\x19\\x1a\\x1b\\x1c\\x1d\\x1e\\x1f"
        b" !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\\\]^_`"
        b"abcdefghijklmnopqrstuvwxyz{|}~\\x7f"
        + b"".join(b"\\x%02x" % b for b in range(0x80, 0x100))
    )
    assert escape(value, Kind.VALUE) == expected
    assert unescape(expected) == (value, True)


@pytest.mark.parametrize(
    ("value", "serialized"),
    [
        # testQStringUtf8
        ("Téléchargements".encode(), "Téléchargements".encode()),
        ("$¢ह€𐍈".encode(), "$¢ह€𐍈".encode()),
        (b"\xc2\xe0\xa4\xf0\x90\x8d", b"\\xc2\\xe0\\xa4\\xf0\\x90\\x8d"),
        (b"\xc1\xbf", b"\\xc1\\xbf"),  # 2 byte overlong
        (b"\xe0\x9f\xbf", b"\\xe0\\x9f\\xbf"),  # 3 byte overlong
        (b"\xf0\x8f\xbf\xbf", b"\\xf0\\x8f\\xbf\\xbf"),  # 4 byte overlong
        (b"\xf4\x90\x80\x80", b"\\xf4\\x90\\x80\\x80"),  # outside the Unicode range
        (b"\xc2\x80", b"\xc2\x80"),
        (b"\xe0\xa0\x80", b"\xe0\xa0\x80"),
        (b"\xf0\x90\x80\x80", b"\xf0\x90\x80\x80"),
        (b"\xf4\x8f\xbf\xbf", b"\xf4\x8f\xbf\xbf"),
    ],
)
def test_utf8(value, serialized):
    assert escape(to_text(value), Kind.VALUE) == serialized
    assert unescape(serialized) == (to_text(value), True)


@pytest.mark.parametrize(
    ("value", "serialized"),
    [(" hello", b"\\shello"), ("hello ", b"hello\\s"), (" hello ", b"\\shello\\s"), (" ", b"\\s")],
)
def test_surrounding_spaces_are_protected(value, serialized):
    assert escape(value, Kind.VALUE) == serialized
    assert unescape(serialized) == (value, True)


def test_group_names_keep_spaces():
    assert escape(" a ", Kind.GROUP) == b" a "


def test_brackets_and_equals():
    assert escape("a=[b]", Kind.KEY) == b"a\\x3d\\x5bb\\x5d"
    assert escape("a=[b]", Kind.GROUP) == b"a=\\x5bb\\x5d"
    assert escape("a=[b]", Kind.VALUE) == b"a=[b]"


def test_desktop_file_escapes_are_kept():
    assert unescape(b"a\\;b\\,c") == ("a\\;b\\,c", True)


def test_invalid_escape_is_kept_and_reported():
    assert unescape(b"a\\qb") == ("a\\qb", False)


def test_trailing_backslash():
    assert unescape(b"a\\") == ("a\\", True)


@pytest.mark.parametrize(("raw", "text"), [(b"\\x4", "x"), (b"a\\xzz", "ax"), (b"\\x41b", "Ab")])
def test_hex_edge_cases(raw, text):
    assert unescape(raw)[0] == text
