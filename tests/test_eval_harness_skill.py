"""Content tests for the eval-harness skill prose (D2, E6)."""
import os
from pathlib import Path

os.environ["ECC_HOOK_PROFILE"] = "minimal"

SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "eval-harness" / "SKILL.md"


def test_skill_has_pass_formulas():
    text = SKILL.read_text(encoding="utf-8")
    assert "1 - C(n-c,k)/C(n,k)" in text
    assert "(c/n)^k" in text


def test_skill_has_structural_lint_template():
    text = SKILL.read_text(encoding="utf-8")
    assert "## Structural lint with remediation" in text
    for field in ("**rule**", "**why**", "**remediation**"):
        assert field in text
    assert text.index("## Structural lint with remediation") < text.index("## Anti-Patterns")


AGENTS_SKILL = SKILL.parents[3] / ".agents" / "skills" / "eval-harness" / "SKILL.md"
RUNNER = SKILL.parents[3] / "scripts" / "run-evals.py"


def test_skill_has_preregistration_section():
    text = SKILL.read_text(encoding="utf-8")
    assert "## Pre-registration" in text
    assert text.index("## Pre-registration") < text.index("## Four-Phase EDD Workflow")
    for name in ("--prereg-lock", "--prereg", "--prereg-verify", "METRIC_ADDED", "SPEC_CHANGED"):
        assert name in text
    assert "--prereg-lock" in RUNNER.read_text(encoding="utf-8")


def test_agents_skill_has_preregistration_section():
    assert "## Pre-registration" in AGENTS_SKILL.read_text(encoding="utf-8")
