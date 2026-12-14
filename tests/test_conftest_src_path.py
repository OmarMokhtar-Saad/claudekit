"""Tests import this checkout's own src/, not the editable install of another checkout."""
import os
from pathlib import Path

import claudekit

SRC = Path(__file__).resolve().parents[1] / "src"


def test_claudekit_imports_from_this_checkout():
    assert SRC in Path(claudekit.__file__).resolve().parents


def test_subprocesses_inherit_this_checkouts_src():
    first = os.environ["PYTHONPATH"].split(os.pathsep)[0]
    assert Path(first).resolve() == SRC.resolve()
