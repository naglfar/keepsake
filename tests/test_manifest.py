from pathlib import Path

import pytest

from keepsake import manifest


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "manifest.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_builtin_plasma6_loads():
    loaded = manifest.load_builtin(6)
    assert loaded.plasma == 6
    assert "kconf_updaterc" in loaded.never
    assert "$Version" in loaded.never_groups
    assert loaded.category("appearance").config[0].file == "kdeglobals"


def test_builtin_unknown_version():
    with pytest.raises(manifest.ManifestError, match="Plasma 4"):
        manifest.load_builtin(4)


def test_groups_default_to_whole_file(tmp_path):
    path = write(
        tmp_path,
        """
        format = 1
        plasma = 6
        [[category]]
        id = "a"
        title = "A"
        config = [{ file = "kwinrc", exclude_groups = ["Tiling"] }]
        """,
    )
    entry = manifest.load(path).category("a").config[0]
    assert entry.groups is None
    assert entry.exclude_groups == ("Tiling",)


@pytest.mark.parametrize("bad", ["/etc/passwd", "../.bashrc", "icons/../../.bashrc"])
def test_paths_must_stay_inside_base(tmp_path, bad):
    path = write(
        tmp_path,
        f"""
        format = 1
        plasma = 6
        [[category]]
        id = "a"
        title = "A"
        data = ["{bad}"]
        """,
    )
    with pytest.raises(manifest.ManifestError, match="relative"):
        manifest.load(path)


def test_duplicate_category_ids(tmp_path):
    path = write(
        tmp_path,
        """
        format = 1
        plasma = 6
        [[category]]
        id = "a"
        title = "A"
        [[category]]
        id = "a"
        title = "Again"
        """,
    )
    with pytest.raises(manifest.ManifestError, match="duplicate"):
        manifest.load(path)


def test_unsupported_format(tmp_path):
    path = write(tmp_path, "format = 2\nplasma = 6\ncategory = []\n")
    with pytest.raises(manifest.ManifestError, match="format 2"):
        manifest.load(path)


def test_key_filters(tmp_path):
    path = write(
        tmp_path,
        """
        format = 1
        plasma = 6
        [[category]]
        id = "a"
        title = "A"
        config = [{ file = "kcminputrc", keys = ["cursor*"], exclude_keys = ["cursorSize"] }]
        """,
    )
    entry = manifest.load(path).category("a").config[0]
    assert entry.keys == ("cursor*",)
    assert entry.exclude_keys == ("cursorSize",)
