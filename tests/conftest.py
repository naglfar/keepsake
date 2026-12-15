import pytest

from keepsake import kcm_sources, migrations, plasma, session, store


@pytest.fixture(autouse=True)
def no_real_screens(monkeypatch):
    """Keep tests independent of the monitors of the machine running them."""
    monkeypatch.setattr(plasma, "screens", lambda: None)
    monkeypatch.setattr(plasma, "input_devices", lambda: None)


@pytest.fixture(autouse=True)
def no_real_state(monkeypatch, tmp_path):
    """Backups of restored files and the last-save record go to a temporary place unless
    a test sets its own."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "default-state"))


@pytest.fixture(autouse=True)
def no_real_session(monkeypatch):
    """Never touch the desktop session running the tests: no shell restart, no DBus."""
    monkeypatch.setattr(session, "plasmashell_running", lambda: False)
    monkeypatch.setattr(session, "reconfigure_kwin", lambda: False)
    monkeypatch.setattr(session, "notify", lambda *_args: False)
    monkeypatch.setattr(session, "call", lambda *_args: False)
    monkeypatch.setattr(migrations, "binary", lambda: None)  # never the real kconf_update
    # Never load the system's System Settings plugins.
    monkeypatch.setattr(kcm_sources, "read", lambda: {})


@pytest.fixture(autouse=True)
def programs(monkeypatch):
    """Never start real programs (store installers, Discover). Calls are recorded here."""
    calls: list[list[str]] = []

    def run_installer(command):
        calls.append(list(command))
        return True

    def open_in_discover(item):
        calls.append(["plasma-discover", item.url])
        return True

    monkeypatch.setattr(store, "run_installer", run_installer)
    monkeypatch.setattr(store, "open_in_discover", open_in_discover)
    monkeypatch.setattr(store, "discover", lambda: None)
    return calls
