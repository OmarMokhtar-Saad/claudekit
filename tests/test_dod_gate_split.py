"""Pins for the split of dod-stop-gate.py: size, helper detection, purity, anchors."""
import ast
import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".claude" / "hooks"
GATE = HOOKS / "dod-stop-gate.py"
NEW = ["dod_paths", "dod_report", "dod_loaders"]
ALL = ["dod_cmd", "dod_checks"] + NEW
MUTABLE = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)


def _gen_docs():
    spec = importlib.util.spec_from_file_location("_gd_split", REPO / "scripts" / "gen-docs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tree(name):
    return ast.parse((HOOKS / (name + ".py")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ALL)
def test_a_dod_module_stays_within_300_lines(name):
    lines = (HOOKS / (name + ".py")).read_text().count("\n")
    assert lines <= 300, f"{name}.py is {lines} lines"


def test_the_gate_stays_small():
    lines = GATE.read_text().count("\n")
    assert lines <= 240, f"dod-stop-gate.py is {lines} lines"


@pytest.mark.parametrize("name", NEW)
def test_a_new_module_is_a_helper_not_a_hook(name):
    g = _gen_docs()
    files = g._hook_files()
    path = HOOKS / (name + ".py")
    assert g._is_helper_module(path, files)
    assert path.name not in {p.name for p in files if not g._is_helper_module(p, files)}


@pytest.mark.parametrize("name", NEW)
def test_a_new_module_has_no_module_level_mutable_state(name):
    for node in _tree(name).body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            assert not isinstance(node.value, MUTABLE), f"{name}: line {node.lineno}"


@pytest.mark.parametrize("name", NEW)
def test_a_new_module_does_not_import_the_gate_or_checks(name):
    for node in ast.walk(_tree(name)):
        mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
        assert not {"dod-stop-gate", "dod_checks"} & set(mods), name


def test_agent_tools_is_declared_once_in_the_gate():
    assert GATE.read_text().count('AGENT_TOOLS = ("Agent", "Task")') == 1
