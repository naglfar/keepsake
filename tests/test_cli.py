import json

import pytest

from keepsake import cli


def test_categories_json(capsys):
    assert cli.main(["categories", "--json"]) == cli.EXIT_OK
    ids = [c["id"] for c in json.loads(capsys.readouterr().out)["categories"]]
    assert "appearance" in ids


def test_categories_text(capsys):
    assert cli.main(["categories"]) == cli.EXIT_OK
    assert "appearance" in capsys.readouterr().out


def test_unknown_plasma_version_is_an_error(capsys):
    assert cli.main(["categories", "--plasma", "4"]) == cli.EXIT_ERROR
    assert "Plasma 4" in capsys.readouterr().err


def test_missing_archive(tmp_path, capsys):
    assert cli.main(["restore", "--dry-run", str(tmp_path / "none.tar.gz")]) == cli.EXIT_ERROR
    assert "not a readable archive" in capsys.readouterr().err


def test_command_is_required():
    with pytest.raises(SystemExit) as exit_info:
        cli.main([])
    assert exit_info.value.code == 2
