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


def test_input_keeps_per_device_settings_and_extra_buttons(tmp_path):
    from keepsake.manifest import load_builtin
    from keepsake.selection import select

    config = tmp_path / "config"
    config.mkdir()
    (config / "kcminputrc").write_text(
        "[ButtonRebinds][Mouse]\nExtraButton1=Key,Pause\n\n"
        "[Libinput][1133][16493][Logitech M705]\nPointerAcceleration=1.000\nScrollFactor=1\n\n"
        "[Mouse]\ncursorTheme=Breeze\nXLbInptPointerAcceleration=1\n\n"
        "[Tmp]\nUpdate=1\n"
    )
    selection = select(load_builtin(6), config, tmp_path / "data", ["input"])
    (item,) = [c for c in selection.config if c.file == "kcminputrc"]
    assert item.document.get(("Libinput", "1133", "16493", "Logitech M705"), "ScrollFactor") == "1"
    assert item.document.get(("ButtonRebinds", "Mouse"), "ExtraButton1") == "Key,Pause"
    assert item.document.get(("Mouse",), "cursorTheme") is None  # belongs to appearance
    assert ("Tmp",) not in item.document.groups()


def test_applications_leave_out_window_state_and_recent_files(tmp_path):
    from keepsake.manifest import load_builtin
    from keepsake.selection import select

    config = tmp_path / "config"
    config.mkdir()
    (config / "dolphinrc").write_text(
        "MenuBar=Disabled\nDisplayPort-0 HDMI-A-0=HDMI-A-0\n\n"
        "[General]\nShowFullPath=true\n2 screens: Width=900\nViewPropsTimestamp=2024\n\n"
        "[MainWindow]\nState=AAA\nMenuBar=Disabled\nsplitterSizes=1,2\n"
        "RestorePositionForNextInstance=false\n\n"
        "[Recent Files]\nFile1=/home/me/secret.pdf\n"
    )
    loaded = load_builtin(6)
    assert loaded.category("dolphin").section == "applications"
    assert loaded.category("dolphin").apps == ("org.kde.dolphin.desktop",)
    (item,) = select(loaded, config, tmp_path / "data", ["dolphin"]).config
    assert item.document.get((), "MenuBar") == "Disabled"
    assert item.document.get(("General",), "ShowFullPath") == "true"
    assert item.document.get(("MainWindow",), "MenuBar") == "Disabled"
    for group, key in (
        ((), "DisplayPort-0 HDMI-A-0"),
        (("General",), "2 screens: Width"),
        (("General",), "ViewPropsTimestamp"),
        (("MainWindow",), "State"),
        (("MainWindow",), "splitterSizes"),
        (("MainWindow",), "RestorePositionForNextInstance"),
        (("Recent Files",), "File1"),
    ):
        assert item.document.get(group, key) is None


def test_application_manifests_are_loaded_with_the_desktop(tmp_path):
    from keepsake.manifest import ManifestError, load_applications, with_categories

    loaded = manifest.load_builtin(6)
    sections = {c.id: c.section for c in loaded.categories}
    assert sections["appearance"] == "plasma"
    assert sections["dolphin"] == "applications"

    clash = tmp_path / "clash.toml"
    clash.write_text('format = 1\n[[category]]\nid = "appearance"\ntitle = "Mine"\n')
    with pytest.raises(ManifestError, match="duplicate category ids: appearance"):
        with_categories(loaded, load_applications(clash))


def test_shared_excludes_stay_in_their_file(tmp_path):
    from keepsake.manifest import load_applications

    other = tmp_path / "other.toml"
    other.write_text(
        'format = 1\n[[category]]\nid = "editor"\ntitle = "Editor"\n'
        'config = [{ file = "editorrc" }]\n'
    )
    (category,) = load_applications(other)
    assert category.section == "applications"
    assert category.config[0].exclude_groups == ()  # kde.toml's [applications] not applied


def test_plasma5_and_plasma6_share_their_categories():
    five, six = manifest.load_builtin(5), manifest.load_builtin(6)
    assert (five.plasma, six.plasma) == (5, 6)
    # A Plasma 5 backup restored on Plasma 6 finds every category again.
    assert [c.id for c in five.categories] == [c.id for c in six.categories]
    files = {e.file for c in five.categories for e in c.config}
    assert {"touchpadxlibinputrc", "kcminputrc", "dolphinrc"} <= files
