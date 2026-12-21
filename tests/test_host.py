from keepsake import host


def test_outside_an_appimage_programs_get_keepsakes_environment(monkeypatch):
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.setenv("QT_PLUGIN_PATH", "/somewhere")
    assert host.environment() is None


def test_from_an_appimage_programs_get_none_of_the_bundles_paths(monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/home/me/Keepsake.AppImage")
    monkeypatch.setenv("APPDIR", "/tmp/.mount_Keep")
    monkeypatch.setenv("PYTHONHOME", "/tmp/.mount_Keep/usr/python")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/tmp/.mount_Keep/plugins")
    monkeypatch.setenv("XDG_CONFIG_HOME", "/home/me/.config")
    found = host.environment()
    assert found is not None
    assert not {"APPIMAGE", "APPDIR", "PYTHONHOME", "QT_PLUGIN_PATH"} & found.keys()
    assert found["XDG_CONFIG_HOME"] == "/home/me/.config"
