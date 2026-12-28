from keepsake import host

IDENTITY = host.identity  # the real one, which the other tests do not use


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


def test_the_system_is_noted_without_its_machine_id(tmp_path, monkeypatch):
    path = tmp_path / "machine-id"
    monkeypatch.setattr(host, "MACHINE_ID", path)
    assert IDENTITY() is None
    path.write_text("uninitialized\n")
    assert IDENTITY() is None
    path.write_text("0123456789abcdef0123456789abcdef\n")
    first = IDENTITY()
    assert first == IDENTITY()
    assert first is not None and "0123456789" not in first
    path.write_text("0123456789abcdef0123456789abcdee\n")
    assert IDENTITY() != first
