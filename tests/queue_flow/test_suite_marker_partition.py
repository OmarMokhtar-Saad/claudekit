"""-m serial and -m "not serial" are exact complements: nothing else reshapes selection."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = ("pytest_collection_modifyitems", "pytest_deselected", 'get_closest_marker("serial")',
             "get_closest_marker('serial')")
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", ".claude"}


def conftests():
    return [p for p in ROOT.rglob("conftest.py") if not SKIP & set(p.relative_to(ROOT).parts)]


def test_serial_marker_is_registered():
    text = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert re.search(r'addinivalue_line\(\s*"markers",\s*"serial', text)


def test_no_conftest_reshapes_selection():
    for path in conftests():
        text = path.read_text(encoding="utf-8")
        assert not [w for w in FORBIDDEN if w in text], path


def test_pyproject_has_no_marker_addopts():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.strip().startswith("addopts"):
            assert not re.search(r"(^|[\s\"'])-m\b", line), line
    assert "pytest_collection_modifyitems" not in text
