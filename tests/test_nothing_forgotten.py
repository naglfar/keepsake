"""The last resort of the tests (conftest.py): no real program is started, and none is ended."""

import os
import signal
import subprocess

import pytest

pytest_plugins = "pytester"


@pytest.mark.parametrize(
    "line",
    [
        "subprocess.run(['true'])",
        "subprocess.Popen('true')",
        "subprocess.check_output(['true'])",
        "os.kill(os.getppid(), 0)",
    ],
)
def test_a_test_that_would_fails(pytester, request, line):
    """Even if the code under test takes it for an error."""
    pytester.makeconftest(request.path.with_name("conftest.py").read_text())
    pytester.makepyfile(
        f"""
        import os, subprocess

        def test_it():
            try:
                {line}
            except BaseException:
                pass
        """
    )
    pytester.runpytest_inprocess("-p", "no:cacheprovider").assert_outcomes(passed=1, errors=1)


def test_what_a_test_has_written_may_run(tmp_path):
    script = tmp_path / "script"
    script.write_text("#!/bin/sh\nexit 3\n")
    script.chmod(0o755)
    assert subprocess.run([script]).returncode == 3
    os.kill(os.getpid(), signal.SIGCONT)
