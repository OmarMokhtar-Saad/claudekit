"""The autouse `_no_live_session` fixture hides the live session's env from every test.

Behavioral: a real pytest subprocess is started with every LIVE_SESSION_ENV name set (as a
subagent's run inherits them) and the inner test asserts it sees none of them, while the
decoy `<slot>.wait` it could have deleted survives.
"""

import os
import subprocess
import sys
from pathlib import Path

from conftest import LIVE_SESSION_ENV

TESTS = Path(__file__).resolve().parent

INNER = '''
import os

import pytest

from conftest import LIVE_SESSION_ENV, scoped_env


def test_live_env_hidden():
    leaked = [n for n in LIVE_SESSION_ENV if n in os.environ]
    assert not leaked, leaked


def test_own_value_still_settable(monkeypatch):
    monkeypatch.setenv("CK_WORK_ID", "mine")
    assert os.environ["CK_WORK_ID"] == "mine"


@pytest.fixture()
def layered():
    with scoped_env(CK_LEAK_PROBE="scoped"):
        yield


def test_monkeypatch_over_scoped_env(layered, monkeypatch):
    monkeypatch.setenv("CK_LEAK_PROBE", "patched")


def test_nothing_leaked_to_the_next_test():
    # an autouse fixture taking `monkeypatch` undoes it last and restores "scoped" here
    assert "CK_LEAK_PROBE" not in os.environ
'''


def test_live_session_env_is_hidden_from_tests(tmp_path):
    wait = tmp_path / "slot.wait"
    wait.write_text('{"session": "live"}')
    inner = tmp_path / "test_inner.py"
    inner.write_text(INNER)
    path = os.pathsep.join(p for p in (str(TESTS), os.environ.get("PYTHONPATH")) if p)
    env = dict(os.environ, PYTHONPATH=path)
    env.update({name: "live-value" for name in LIVE_SESSION_ENV})
    env["CK_HANDOFF_SLOT"] = str(tmp_path / "slot")
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "conftest", "-p", "no:cacheprovider",
         # own --basetemp: a default one prunes the shared pytest-of-<user>/pytest-N dirs,
         # deleting tmp_path of tests still running in the outer (xdist) session
         "--rootdir", str(tmp_path), "--basetemp", str(tmp_path / "inner-tmp"), str(inner)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "4 passed" in out.stdout
    assert wait.exists()


def test_fixture_hides_names_in_process():
    assert not [n for n in LIVE_SESSION_ENV if n in os.environ]
