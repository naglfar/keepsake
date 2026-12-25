"""Settings of the power management: Plasma 6 keeps them in another file than Plasma 5."""

import json
from pathlib import Path

import pytest

from keepsake import archive, cli, plasma, power, session
from keepsake.kconfig import KConfigFile

REREAD = session.reread
"""The real one: tests have a stand-in for it (conftest.py)."""

OLD = """\
[AC]
icon=battery-charging

[AC][DPMSControl]
idleTime=600
lockBeforeTurnOff=1

[AC][HandleButtonEvents]
lidAction=1
powerButtonAction=16
triggerLidActionWhenExternalMonitorPresent=false

[AC][SuspendSession]
idleTime=900000
suspendThenHibernate=true
suspendType=1

[Battery]
icon=battery-060

[Battery][BrightnessControl]
value=40

[Battery][DimDisplay]
idleTime=120000

[Battery][HandleButtonEvents]
powerButtonAction=4

[Battery][RunScript]
idleTime=60000
scriptCommand=/nowhere/tool --now
scriptPhase=2

[Activities][one]
mode=SpecialBehavior

[Activities][one][SpecialBehavior]
noSuspend=true

[Activities][two]
mode=None

[Activities][two][SpecialBehavior]
noSuspend=true
"""


def translated(text: str, locker: str = "") -> tuple[KConfigFile, KConfigFile]:
    return power.translate(
        KConfigFile.parse(text.encode()), None, KConfigFile.parse(locker.encode())
    )


def test_a_profile_of_plasma_5():
    found, _ = translated(OLD)

    def ac(group: str, key: str) -> str | None:
        return found.get(("AC", group), key)

    assert ac("Display", "TurnOffDisplayWhenIdle") == "true"
    assert ac("Display", "TurnOffDisplayIdleTimeoutSec") == "600"
    assert ac("Display", "LockBeforeTurnOffDisplay") == "true"
    # What has no group in Plasma 5 is off, which is not the default of Plasma 6.
    assert ac("Display", "DimDisplayWhenIdle") == "false"
    assert ac("Display", "UseProfileSpecificDisplayBrightness") == "false"
    assert ac("SuspendAndShutdown", "AutoSuspendAction") == "1"
    assert ac("SuspendAndShutdown", "AutoSuspendIdleTimeoutSec") == "900"  # not milliseconds
    assert ac("SuspendAndShutdown", "SleepMode") == "3"
    assert ac("SuspendAndShutdown", "PowerButtonAction") == "16"
    assert ac("SuspendAndShutdown", "InhibitLidActionWhenExternalMonitorPresent") == "true"
    battery = ("Battery", "SuspendAndShutdown")
    assert found.get(("Battery", "Display"), "DisplayBrightness") == "40"
    assert found.get(("Battery", "Display"), "DimDisplayIdleTimeoutSec") == "120"
    assert found.get(battery, "AutoSuspendAction") == "0"
    assert (found.get(battery, "PowerButtonAction"), found.get(battery, "SleepMode")) == ("1", "2")
    assert found.get(("Battery", "RunScript"), "IdleTimeoutCommand") == "/nowhere/tool --now"
    assert not any(group[0] == "LowBattery" for group in found.groups())
    assert found.get(("Activities", "one"), "InhibitSuspend") == "true"
    assert found.get(("Activities", "two"), "InhibitSuspend") is None


@pytest.mark.parametrize(
    ("locker", "autolock", "timeout"),
    [
        ("[Daemon]\nAutolock=false\nTimeout=30\n", None, "15"),
        ("[Daemon]\nTimeout=30\n", None, "30"),
    ],
)
def test_locking_when_inactive_is_left_to_the_screen_locker(locker, autolock, timeout):
    old = "[AC][SuspendSession]\nidleTime=900000\nsuspendType=32\n"
    found, screen = translated(old, locker)
    assert found.get(("AC", "SuspendAndShutdown"), "AutoSuspendAction") == "0"
    assert screen.get(("Daemon",), "Autolock") == autolock
    assert screen.get(("Daemon",), "Timeout") == timeout


def test_odd_values_do_no_harm():
    found, _ = translated(
        "[AC][DimDisplay]\nidleTime=soon\n[AC][RunScript]\nscriptPhase=9\nscriptCommand=x\n"
        "[AC][SuspendSession]\nsuspendType=1e999\n"
    )
    assert found.get(("AC", "Display"), "DimDisplayIdleTimeoutSec") == "0"
    assert ("AC", "RunScript") not in found.groups()


@pytest.fixture
def backup(tmp_path, activate, monkeypatch) -> Path:
    old = activate(tmp_path / "old")
    monkeypatch.setattr(plasma, "version", lambda: "5.27.12")
    (old / ".config/powermanagementprofilesrc").write_text(OLD)
    (old / ".config/powerdevilrc").write_text("[BatteryManagement]\nBatteryLowLevel=20\n")
    (old / ".config/kscreenlockerrc").write_text("[$Version]\nx=1\n\n[Daemon]\nTimeout=7\n")
    path = tmp_path / f"b{archive.SUFFIX}"
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    return path


def test_from_plasma_5_to_6_and_back(backup, tmp_path, activate, monkeypatch, capsys):
    new = activate(tmp_path / "new")
    told = []
    monkeypatch.setattr(session, "reread", lambda files: told.append(sorted(files)))
    capsys.readouterr()
    assert cli.main(["diff", "--json", str(backup)]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert [m["app"] for m in report["missing_apps"]] == ["/nowhere/tool --now"]
    assert not report["skipped"]
    origins = {
        c["key"]: c["origin"]
        for f in report["config"]
        for c in f["changes"]
        if f["file"] == "powerdevilrc"
    }
    assert origins["BatteryLowLevel"] == "changed"
    assert origins["TurnOffDisplayWhenIdle"] == "unknown"  # Plasma 5 writes defaults too

    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    found = KConfigFile.read(new / ".config/powerdevilrc")
    assert found.get(("BatteryManagement",), "BatteryLowLevel") == "20"
    assert found.get(("AC", "Display"), "TurnOffDisplayIdleTimeoutSec") == "600"
    assert "Timeout=7" in (new / ".config/kscreenlockerrc").read_text()
    # The old file would be of no use, or be taken over a second time.
    assert not (new / ".config/powermanagementprofilesrc").exists()
    assert told[-1] == ["kscreenlockerrc", "powerdevilrc"]

    capsys.readouterr()
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    assert "already matches" in capsys.readouterr().out
    assert cli.main(["undo", "--yes"]) == cli.EXIT_OK
    assert not (new / ".config/powerdevilrc").exists()
    assert told[-1] == ["kscreenlockerrc", "powerdevilrc"]


def test_on_plasma_5_the_profiles_are_replaced_as_a_whole(backup, tmp_path, activate, monkeypatch):
    monkeypatch.setattr(plasma, "version", lambda: "5.27.12")
    new = activate(tmp_path / "new")
    file = new / ".config/powermanagementprofilesrc"
    file.write_text("[AC][DimDisplay]\nidleTime=1\n")
    assert cli.main(["restore", "--yes", str(backup)]) == cli.EXIT_OK
    found = KConfigFile.read(file)
    assert found.get(("AC", "SuspendSession"), "idleTime") == "900000"
    assert found.get(("AC", "DimDisplay"), "idleTime") is None


def test_activities_have_other_ids_on_a_new_system(tmp_path, activate, capsys):
    text = "[Activities][{0}]\nInhibitSuspend=true\n"
    ids = "[activities]\n{0}=Default\n\n[main]\ncurrentActivity={0}\n"
    path = tmp_path / f"b{archive.SUFFIX}"
    old = activate(tmp_path / "old")
    (old / ".config/kactivitymanagerdrc").write_text(ids.format("aaa"))
    (old / ".config/powerdevilrc").write_text(text.format("aaa"))
    assert cli.main(["save", str(path)]) == cli.EXIT_OK
    new = activate(tmp_path / "new")
    (new / ".config/kactivitymanagerdrc").write_text(ids.format("bbb"))
    assert cli.main(["restore", "--yes", str(path)]) == cli.EXIT_OK
    found = KConfigFile.read(new / ".config/powerdevilrc")
    assert found.get(("Activities", "bbb"), "InhibitSuspend") == "true"


def test_services_read_their_files_again(monkeypatch):
    calls = []
    monkeypatch.setattr(session, "_run", lambda *command: calls.append(command) or True)
    REREAD(["kwinrc", "powerdevilrc", "powermanagementprofilesrc", "kscreenlockerrc"])
    assert [c[-1] for c in calls] == ["refreshStatus", "configure"]
    assert all("--auto-start=no" in c for c in calls)


def test_names():
    shown = power.shown("powerdevilrc", ("AC", "SuspendAndShutdown"), "LidAction", "1")
    assert (shown.group, shown.value) == ("On AC power", "sleep")
    assert power.shown("powerdevilrc", ("Battery", "x"), "SleepMode", "2").value == "hybrid sleep"
    assert power.shown("powerdevilrc", ("Battery", "x"), "LidAction", "77").value is None
    assert power.shown("kwinrc", ("AC",), "LidAction", "1").group is None
