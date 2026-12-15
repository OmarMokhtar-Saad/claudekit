"""F2: brief-contract-gate.py (PreToolUse Agent|Task, strict profile only)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / ".claude" / "hooks" / "brief-contract-gate.py"
REGISTRY = REPO / ".claude" / "hooks" / "dispatch-registry.json"

GOOD = (
    "## Objective\nFix it.\n\n## Done when\nTests pass.\n\n## Scope\nOne file.\n\n"
    "## Report\nAt most 300 words; longer goes to a scratchpad file.\n"
)


def _run(payload, profile="strict", raw=None):
    env = dict(os.environ, ECC_HOOK_PROFILE=profile)
    data = raw if raw is not None else json.dumps(payload)
    return subprocess.run([sys.executable, str(HOOK)], input=data, text=True,
                          capture_output=True, timeout=30, env=env)


def _agent(prompt, subagent="tester", tool="Agent"):
    return {"tool_name": tool,
            "tool_input": {"subagent_type": subagent, "prompt": prompt}}


def test_brief_contract_gate_row_registered():
    rows = json.loads(REGISTRY.read_text("utf-8"))["events"]["PreToolUse"]
    matches = [r for r in rows if r["file"] == "brief-contract-gate.py"]
    assert len(matches) == 1
    assert matches[0]["matcher"] == "Agent|Task"
    assert matches[0]["tier"] == "blocking"


def _example_briefs():
    """Agent brief examples in kit commands: fenced blocks carrying the headings."""
    briefs = []
    for path in sorted((REPO / ".claude" / "commands").glob("*.md")):
        text = path.read_text("utf-8")
        for block in re.findall(r"```[^\n]*\n(.*?)```", text, re.S):
            if "## Objective" in block:
                briefs.append(("tester", block))
    return briefs


def test_kit_command_briefs_pass_strict_gate():
    for subagent, brief in _example_briefs():
        res = _run(_agent(brief, subagent))
        assert res.returncode == 0, (brief, res.stderr)
    # The /review critic prompt is exempt (panel-guard owns that zero-context contract).
    panel = (REPO / ".claude" / "agents" / "_shared" / "REVIEW_PANEL.md").read_text("utf-8")
    assert "Plan: <absolute plan path>. Review it." in panel
    for critic in ("plan-design-critic", "plan-readiness-critic"):
        res = _run(_agent("Plan: /abs/plan-x.md. Review it.", critic))
        assert res.returncode == 0, res.stderr


def test_complete_brief_passes_strict():
    for tool in ("Agent", "Task"):
        res = _run(_agent(GOOD, tool=tool))
        assert res.returncode == 0, res.stderr


def test_missing_heading_exit2_names_it():
    res = _run(_agent(GOOD.replace("## Scope\nOne file.\n\n", "")))
    assert res.returncode == 2
    assert "## Scope" in res.stderr
    assert "## Objective" not in res.stderr


def test_missing_return_cap_line_exit2():
    brief = GOOD.replace("At most 300 words; longer goes to a scratchpad file.", "Report back.")
    res = _run(_agent(brief))
    assert res.returncode == 2
    assert "at most N words" in res.stderr


def test_non_agent_tool_ignored():
    res = _run({"tool_name": "Bash", "tool_input": {"command": "ls"}})
    assert res.returncode == 0


def test_malformed_payload_exit2():
    assert _run(None, raw="{not json").returncode == 2
    assert _run({"tool_name": "Agent", "tool_input": "oops"}).returncode == 2


def test_standard_profile_silent_exit0():
    for profile in ("standard", "minimal"):
        res = _run(_agent("no headings at all"), profile=profile)
        assert res.returncode == 0
        assert res.stderr == "" and res.stdout == ""


@pytest.mark.parametrize("spelling", ["Strict", " STRICT "])
def test_non_canonical_strict_spelling_stands_down(spelling):
    res = _run(_agent("no headings at all"), profile=spelling)
    assert res.returncode == 0
    assert res.stderr == "" and res.stdout == ""
