"""Tests import this checkout's own src/, not the editable install of another checkout."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import claudekit

SRC = Path(__file__).resolve().parents[1] / "src"


def test_claudekit_imports_from_this_checkout():
    assert SRC in Path(claudekit.__file__).resolve().parents


def test_subprocesses_inherit_this_checkouts_src():
    first = os.environ["PYTHONPATH"].split(os.pathsep)[0]
    assert Path(first).resolve() == SRC.resolve()


NESTED = "tests/test_conftest_src_path.py::test_subprocesses_inherit_this_checkouts_src"


@pytest.mark.parametrize("caller", ["decoy", "unset"])
def test_src_leads_pythonpath_even_when_the_caller_exports_another(tmp_path, caller):
    """The check passed vacuously when the caller already exported this src as PYTHONPATH."""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    if caller == "decoy":
        env["PYTHONPATH"] = str(tmp_path / "decoy")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", NESTED],
        cwd=str(SRC.parent), env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
