"""B5: test-protect-gate.py denies protected roles editing tests/criteria without a plan."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".claude" / "hooks"
GATE = HOOKS / "test-protect-gate.py"
RECORDER = REPO / ".claude" / "operations" / "scripts" / "review-record.py"
PLAN = "# Plan: demo\n- **Files:** `tests/test_x.py`\n- **Tier:** 3\n"


@pytest.fixture
def proj(tmp_path):
    (tmp_path / ".claude" / "plans").mkdir(parents=True)
    (tmp_path / ".claude" / "operations" / "scripts").mkdir(parents=True)
    shutil.copy(RECORDER, tmp_path / ".claude" / "operations" / "scripts" / "review-record.py")
    # Narrow Tier 3 so plan-gate alone would allow tests/: written directly, not via the hook.
    (tmp_path / ".claude" / "plan-gate.globs").write_text("src/*\n")
    return tmp_path


def _run(proj, payload, raw=None):
    env = dict(os.environ, ECC_HOOK_PROFILE="standard", CLAUDE_PROJECT_DIR=str(proj))
    data = raw if raw is not None else json.dumps(payload)
    return subprocess.run([sys.executable, str(GATE)], input=data, capture_output=True,
                          text=True, cwd=str(proj), env=env, timeout=60)


def _edit(path, agent="tester", **extra):
    payload = {"tool_name": "Edit", "tool_input": {"file_path": path}}
    if agent:
        payload["agent_type"] = agent
    payload.update(extra)
    return payload


def _approve(proj):
    plan = proj / ".claude" / "plans" / "plan-demo.md"
    plan.write_text(PLAN)
    subprocess.run([sys.executable, str(proj / ".claude/operations/scripts/review-record.py"),
                    "plan-write", str(plan), "--score", "95", "--decision", "APPROVED",
                    "--owner-approved"], cwd=str(proj), check=True, capture_output=True)


def test_tester_denied_without_files_entry(proj):
    r = _run(proj, _edit(str(proj / "tests" / "test_x.py")))
    assert r.returncode == 2
    assert "test-protect-gate" in r.stderr


def test_tester_allowed_when_plan_lists_path(proj):
    _approve(proj)
    assert _run(proj, _edit("tests/test_x.py")).returncode == 0
    assert _run(proj, _edit("tests/test_other.py")).returncode == 2


def test_other_agent_allowed(proj):
    assert _run(proj, _edit("tests/test_x.py", agent="explore")).returncode == 0


def test_main_session_no_agent_type_allowed(proj):
    assert _run(proj, _edit("tests/test_x.py", agent=None)).returncode == 0


def test_malformed_stdin_exits_2(proj):
    r = _run(proj, None, raw="{not json")
    assert r.returncode == 2
    assert r.stderr


def test_non_test_path_allowed(proj):
    assert _run(proj, _edit("src/app.py")).returncode == 0


def test_evals_definition_denied_for_tester(proj):
    assert _run(proj, _edit("evals/definitions/case.yaml")).returncode == 2


def test_agent_type_from_meta_json_fallback(proj):
    transcript = proj / "agent-1.jsonl"
    transcript.write_text("")
    (proj / "agent-1.meta.json").write_text(json.dumps({"agentType": "tester"}))
    payload = _edit("tests/test_x.py", agent=None, transcript_path=str(transcript))
    assert _run(proj, payload).returncode == 2


def test_dispatched_tester_edit_denied_end_to_end(tmp_path, proj):
    sys.path.insert(0, str(REPO / "tests"))
    from test_dispatch_merge import _registry, _sandbox
    from test_dispatch_merge import _run as dispatch_run
    (tmp_path / "sb").mkdir()
    directory = _sandbox(tmp_path / "sb")
    shutil.copy(GATE, os.path.join(directory, "test-protect-gate.py"))
    row = json.loads((HOOKS / "dispatch-registry.json").read_text())
    row = next(r for r in row["events"]["PreToolUse"] if r["id"] == "test-protect-gate")
    _registry(directory, [row])
    env = {"CLAUDE_PROJECT_DIR": str(proj)}
    tester = json.dumps(_edit("tests/test_x.py"))
    r = dispatch_run(directory, "PreToolUse", payload=tester, env=env)
    assert r.returncode == 2
    assert "test-protect-gate" in r.stderr
    other = json.dumps(_edit("tests/test_x.py", agent="explore"))
    assert dispatch_run(directory, "PreToolUse", payload=other, env=env).returncode == 0
