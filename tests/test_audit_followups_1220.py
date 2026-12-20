"""Audit 2026-12-20 follow-ups: planner model, implementer scope, reviewer rounds."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_plan_implementer_one_task_per_spawn():
    text = _read(".claude/agents/plan-implementer.md")
    assert "One task per spawn" in text
    assert "path:a-b" in text


def test_implementer_reference_batch_limit():
    text = _read(".claude/agents/_shared/implementer-reference.md")
    assert "10 files" not in text
    assert "at most 3 steps" in text


def test_reviewer_round_rule():
    text = _read(".claude/agents/reviewer.md")
    for needle in ("Round 2+", "Raise NO new non-blocking findings", "FOLLOW_UPS:"):
        assert needle in text


def test_review_command_checks_round():
    lines = _read(".claude/commands/review.md").splitlines()
    hits = [ln for ln in lines if "CONDITIONAL/REVISE" in ln and "round" in ln
            and ".plan.json" in ln]
    assert hits


def test_planner_model_matches_policy():
    policy = json.loads(_read(".claude/model-policy.json"))
    want = policy["capability_tiers"]["most-capable"]["model"]
    front = _read(".claude/agents/planner.md").split("---")[1]
    got = re.search(r"^model:\s*(\S+)", front, re.M).group(1)
    assert got == want


def test_policy_doc_ceiling_note_after_end_marker():
    text = _read(".ai/TOKEN_MODEL_POLICY.md")
    end = text.index("<!-- CLAUDEKIT:TOKEN-MODEL-POLICY v3 END -->")
    assert "Declared model is a ceiling" in text[end:]
