"""P11: test depth follows the plan Tier, from one canonical table.

The change is prompt/doc-only (the table's own exemption row), so wording cannot be
executed. These tests pin the text in the source tree (a-e) and assert that the
INSTALLED artifacts an agent actually loads carry it (f).
"""
import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ENV = dict(os.environ, PYTHONPATH=str(REPO_ROOT / "src"), ECC_HOOK_PROFILE="minimal",
           CLAUDEKIT_HOME=str(REPO_ROOT))

TDD = ".claude/skills/test-driven-development/SKILL.md"
POINTERS = [
    ".claude/agents/tester.md",
    ".claude/skills/writing-plans/SKILL.md",
    ".claude/agents/_shared/planner-reference.md",
    ".claude/agents/_shared/reviewer-reference.md",
]
FIVE = [TDD] + POINTERS
ROW_PREFIXES = [
    "Tier 1 (one file",
    "Tier 2 (several files",
    "Tier 3 (security",
    "Prompt/doc-only (explicit exemption",
]


def _read(rel):
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("needle", ROW_PREFIXES + ["regression pin", "negative/abuse"])
def test_tdd_skill_has_table_row(needle):
    assert needle in _read(TDD)


@pytest.mark.parametrize("rel", POINTERS)
def test_pointer_names_section(rel):
    assert "Test Depth by Tier" in _read(rel)


def test_single_source_of_table():
    total = sum(_read(rel).count("Tier 3 (security") for rel in FIVE)
    assert total == 1
    assert _read(TDD).count("Tier 3 (security") == 1


@pytest.mark.parametrize("rel", FIVE)
@pytest.mark.parametrize("banned", ["risk level", "risk tier"])
def test_no_new_risk_scale(rel, banned):
    assert banned not in _read(rel)


@pytest.mark.parametrize("heading", ["Required Test Types",
                                     "The 8 Edge Cases That Must Be Tested"])
def test_existing_headings_survive(heading):
    assert heading in _read(TDD)


def _install(dest):
    subprocess.run(["git", "init", "-q", "."], cwd=str(dest), check=True)
    proc = subprocess.run(["bash", str(REPO_ROOT / "install.sh"), "--full", "--yes", "."],
                          cwd=str(dest), capture_output=True, text=True, timeout=300,
                          env=ENV)
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    dest = tmp_path_factory.mktemp("depth-install")
    _install(dest)
    return dest


@pytest.mark.parametrize("needle", ROW_PREFIXES)
def test_installed_tdd_skill_carries_table(installed, needle):
    text = (installed / TDD).read_text(encoding="utf-8")
    assert needle in text


@pytest.mark.parametrize("rel", [".claude/agents/tester.md",
                                 ".claude/agents/_shared/reviewer-reference.md"])
def test_installed_pointer_carries_section(installed, rel):
    assert "Test Depth by Tier" in (installed / rel).read_text(encoding="utf-8")
