"""Shared setup for the ci_checks tests: load a script, build a fake repo tree."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Dict

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


def load_script(monkeypatch: pytest.MonkeyPatch, name: str) -> ModuleType:
    """Import `scripts/<name>.py` (hyphenated or not); undone at test teardown."""
    monkeypatch.syspath_prepend(str(SCRIPTS))
    # A prefix keeps e.g. `ci-checks` from shadowing the `ci_checks` test package.
    modname = f"ci_script_{name.replace('-', '_')}" if "-" in name else name
    spec = importlib.util.spec_from_file_location(modname, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, modname, module)
    spec.loader.exec_module(module)
    return module


def make_root(tmp_path: Path, files: Dict[str, str]) -> Path:
    """Write `files` (relative path -> text) under a fake repo root."""
    root = tmp_path / "repo"
    root.mkdir()
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root
