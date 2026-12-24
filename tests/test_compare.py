import json
import os
from pathlib import Path

import pytest

from keepsake import archive, cli, compare, plasma

KCFG = """\
<?xml version="1.0" encoding="UTF-8"?>
<kcfg xmlns="http://www.kde.org/standards/kcfg/1.0">
  <kcfgfile arg="true"/>
  <group name="Windows">
    <entry name="Delay" type="Int"><default>{default}</default></entry>
  </group>
</kcfg>
"""


def machine(root: Path, monkeypatch: pytest.MonkeyPatch, delay_default: int) -> Path:
    """A home with its own XDG folders, made the active one."""
    home = root / "home"
    for folder in (".config", ".local/share", ".local/state"):
        (home / folder).mkdir(parents=True)
    (root / "system/config.kcfg").mkdir(parents=True)
    (root / "system/config.kcfg/kwin.kcfg").write_text(KCFG.format(default=delay_default))
    for key, value in (
        ("HOME", home),
        ("XDG_CONFIG_HOME", home / ".config"),
        ("XDG_DATA_HOME", home / ".local/share"),
        ("XDG_STATE_HOME", home / ".local/state"),
        ("XDG_DATA_DIRS", root / "system"),
    ):
        monkeypatch.setenv(key, str(value))
    return home


def save(home: Path, target: Path) -> Path:
    assert cli.main(["save", str(target)]) == cli.EXIT_OK
    return target.with_name(target.name + archive.SUFFIX)


@pytest.fixture
def backups(tmp_path, monkeypatch):
    """Two backups of two homes that differ in settings, data files and categories."""
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = machine(tmp_path / "old", monkeypatch, delay_default=300)
    (old / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\nPlacement=Smart\n")
    (old / ".config/konsolerc").write_text("[MainWindow]\nMenuBar=Disabled\n")
    schemes = old / ".local/share/color-schemes"
    schemes.mkdir()
    (schemes / "Same.colors").write_text("[General]\nName=Same\n")
    (schemes / "Edited.colors").write_text("[General]\nName=Edited\n")
    (schemes / "Gone.colors").write_text("[General]\nName=Gone\n")
    first = save(old, tmp_path / "first")

    new = machine(tmp_path / "new", monkeypatch, delay_default=300)
    (new / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=FocusFollowsMouse\nDelay=300\n")
    schemes = new / ".local/share/color-schemes"
    schemes.mkdir()
    (schemes / "Same.colors").write_text("[General]\nName=Same\n")
    (schemes / "Edited.colors").write_text("[General]\nName=Edite!\n")  # same size
    # Edited another time: archives keep whole seconds, and the test runs within one.
    os.utime(schemes / "Edited.colors", (2_000_000, 2_000_000))
    (schemes / "New.colors").write_text("[General]\nName=New\n")
    second = save(new, tmp_path / "second")
    return first, second


def test_a_backup_against_itself_has_no_differences(backups):
    first, _ = backups
    with archive.Archive(first) as a, archive.Archive(first) as b:
        found = compare.compare(a, b)
    plan = found.plan
    assert not any(c.changes for c in plan.config)
    assert all(not d.writes and not d.removed for d in plan.data)
    assert plan.is_empty()
    assert plan.notes == [] and plan.missing_apps == [] and plan.migrations is None
    assert found.only_in_base == [] and found.store_only_in_base == []


def test_differences_read_from_the_base_to_the_newer(backups):
    first, second = backups
    with archive.Archive(second) as newer, archive.Archive(first) as base:
        found = compare.compare(newer, base)
    changes = {(c.file, k.key): (k.current, k.target) for c in found.plan.config for k in c.changes}
    assert changes[("kwinrc", "FocusPolicy")] == ("ClickToFocus", "FocusFollowsMouse")
    assert changes[("kwinrc", "Placement")] == ("Smart", None)
    assert changes[("kwinrc", "Delay")] == (None, "300")
    (schemes,) = [d for d in found.plan.data if d.path == "color-schemes"]
    status = {w.member.path.rsplit("/", 1)[-1]: w.status for w in schemes.writes}
    assert status == {"Edited.colors": "changed", "New.colors": "new"}
    assert schemes.removed == ["color-schemes/Gone.colors"]
    # The newer one looked at Konsole, too, and found it at its defaults.
    assert changes[("konsolerc", "MenuBar")] == ("Disabled", None)
    assert found.only_in_base == []


def test_a_category_the_newer_did_not_look_at_is_only_in_the_base(backups, tmp_path, capsys):
    first, _ = backups
    one = tmp_path / f"one{archive.SUFFIX}"
    assert cli.main(["save", "-c", "window-management", str(one)]) == cli.EXIT_OK
    with archive.Archive(one) as newer, archive.Archive(first) as base:
        found = compare.compare(newer, base)
    assert "konsole" in found.only_in_base
    assert all(c.file != "konsolerc" for c in found.plan.config)
    capsys.readouterr()
    assert cli.main(["diff", str(one), "--base", str(first)]) == cli.EXIT_OK
    assert "Only in the base backup: konsole, appearance" in capsys.readouterr().out


def test_same_content_with_another_time_is_the_same_file(backups, tmp_path, monkeypatch):
    first, _ = backups
    home = Path(os.environ["HOME"])  # the second machine is active
    schemes = home / ".local/share/color-schemes"
    for name in ("Gone.colors", "New.colors"):
        (schemes / name).unlink(missing_ok=True)
    (schemes / "Gone.colors").write_text("[General]\nName=Gone\n")
    (schemes / "Edited.colors").write_text("[General]\nName=Edited\n")
    for path in schemes.iterdir():
        os.utime(path, (1_000_000, 1_000_000))
    later = save(home, tmp_path / "later")
    with archive.Archive(later) as newer, archive.Archive(first) as base:
        found = compare.compare(newer, base, ["appearance"])
    (data,) = [d for d in found.plan.data if d.path == "color-schemes"]
    assert data.writes == [] and data.removed == [] and data.unchanged >= 3


def test_defaults_of_the_base_are_compared(tmp_path, monkeypatch):
    monkeypatch.setattr(plasma, "version", lambda: "6.8.4")
    old = machine(tmp_path / "old", monkeypatch, delay_default=300)
    (old / ".config/kwinrc").write_text("[Windows]\nDelay=300\n")  # its default
    first = save(old, tmp_path / "first")
    new = machine(tmp_path / "new", monkeypatch, delay_default=150)
    (new / ".config/kwinrc").write_text("[Windows]\nFocusPolicy=ClickToFocus\n")
    second = save(new, tmp_path / "second")
    with archive.Archive(first) as newer, archive.Archive(second) as base:
        found = compare.compare(newer, base, ["window-management"])
    (decision,) = found.plan.decisions
    assert (decision.key, decision.old_default, decision.new_default) == ("Delay", "300", "150")


def test_cli_diff_with_a_base(backups, capsys):
    first, second = backups
    assert cli.main(["diff", str(second), "--base", str(first)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "base: archive from" in out
    assert "[Windows] FocusPolicy: 'ClickToFocus' -> 'FocusFollowsMouse'" in out
    assert "1 new, 1 changed, 2 unchanged, 1 only in the base" in out
    assert "Only in the base backup" not in out
    assert cli.main(["diff", str(second), "--base", str(first), "--json"]) == cli.EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["base"]["only_in"] == []
    assert report["base"]["plasma"] == "6.8.4"
    assert report["migrations"] is None


def test_comparing_says_nothing_about_this_systems_plasma(backups, monkeypatch, capsys):
    first, second = backups  # both saved with 6.8.4
    monkeypatch.setattr(plasma, "version", lambda: "5.27.12")
    assert cli.main(["diff", str(second), "--base", str(first)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "This backup is from Plasma" not in out and "This backup comes from Plasma" not in out
