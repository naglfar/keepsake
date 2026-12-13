import pytest

from keepsake import plasma


@pytest.fixture(autouse=True)
def no_real_screens(monkeypatch):
    """Keep tests independent of the monitors of the machine running them."""
    monkeypatch.setattr(plasma, "screens", lambda: None)
