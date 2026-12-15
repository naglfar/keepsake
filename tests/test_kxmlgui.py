from keepsake import kxmlgui

UI = """<?xml version="1.0"?>
<!DOCTYPE gui SYSTEM "kpartgui.dtd">
<gui name="dolphin" version="50" xmlns="http://www.kde.org/standards/kxmlgui/1.0">
 <MenuBar><Menu name="file"><Action name="new_window"/></Menu></MenuBar>
 <ActionProperties scheme="Default">
  <Action name="create_dir" shortcut="F10"/>
  <Action name="renamefile" shortcut="F2; F1"/>
  <Action name="hamburger_menu" shortcut=""/>
  <Action name="no_shortcut" priority="0"/>
 </ActionProperties>
</gui>
"""


def test_only_changed_shortcuts_are_read(tmp_path):
    folder = tmp_path / "kxmlgui5/dolphin"
    folder.mkdir(parents=True)
    (folder / "dolphinui.rc").write_text(UI)
    found = kxmlgui.in_folders(tmp_path, ["kxmlgui5/dolphin", "konsole"])
    assert [(s.file, s.action, s.shortcut) for s in found] == [
        ("dolphin/dolphinui.rc", "create_dir", "F10"),
        ("dolphin/dolphinui.rc", "renamefile", "F2; F1"),
        ("dolphin/dolphinui.rc", "hamburger_menu", ""),
    ]


def test_a_broken_file_is_skipped(tmp_path):
    (tmp_path / "kxmlgui5/x").mkdir(parents=True)
    (tmp_path / "kxmlgui5/x/xui.rc").write_text("<gui")
    assert kxmlgui.in_folders(tmp_path, ["kxmlgui5/x"]) == []
