"""The dispatch tests run a COPY of the hooks in a sandbox project, not the live checkout."""
import json
import subprocess

from _dispatch_sandbox import ROOT, sandbox
from test_context_budget_gate import HATCHES, run_dispatch, transcript, usage_line

LIVE_LOG = ROOT / ".claude" / "hooks" / "hooks.log"
LIVE_SPEND = ROOT / ".claude" / "hooks" / ".state" / "agent-spend-agent-e2e.jsonl"


def _mtime(path):
    return path.stat().st_mtime_ns if path.exists() else None


def test_dispatch_blocks_log_to_the_sandbox_not_the_live_hooks_log(tmp_path):
    """The dispatch tests used the live dispatch.sh, so [BLOCK] lines went to the live hooks.log."""
    result = run_dispatch(tmp_path, subagent_type="general-purpose")
    assert result.returncode == 2, result.stderr
    proj, _, _ = sandbox(tmp_path)
    log = proj / ".claude" / "hooks" / "hooks.log"
    assert log.exists(), "dispatch.sh wrote its log somewhere other than the sandbox"
    assert "[BLOCK] event=PreToolUse tool=Agent" in log.read_text(encoding="utf-8")


def test_planner_edit_dispatch_leaves_its_spend_file_in_the_sandbox(tmp_path):
    """The e2e test used CLAUDE_PROJECT_DIR=ROOT and created a git tag plus this file in the
    live checkout."""
    before = _mtime(LIVE_SPEND)
    parent = transcript(tmp_path, usage_line(1000), name="parent.jsonl")
    own_dir = tmp_path / "parent" / "subagents"
    own_dir.mkdir(parents=True)
    (own_dir / "agent-e2e.jsonl").write_text(usage_line(5000) + "\n")
    proj, dispatch, env = sandbox(tmp_path)
    for key in HATCHES:
        env.pop(key, None)
    env["ECC_HOOK_PROFILE"] = "full"
    payload = json.dumps({
        "session_id": "pytest-contract-dispatch",
        "transcript_path": str(parent),
        "agent_id": "e2e",
        "agent_type": "planner",
        "tool_name": "Edit",
        "tool_input": {"file_path": str(proj / "src" / "claudekit" / "x.py"),
                       "old_string": "a", "new_string": "b"},
    })
    result = subprocess.run(["bash", str(dispatch), "PreToolUse"], input=payload,
                            capture_output=True, text=True, env=env, cwd=str(proj))
    assert result.returncode == 2, result.stderr
    assert (proj / ".claude" / "hooks" / ".state" / "agent-spend-agent-e2e.jsonl").exists()
    assert _mtime(LIVE_SPEND) == before, "the live checkout's spend file changed"


def test_sandbox_project_cannot_take_a_checkpoint(tmp_path):
    """The sandbox has no .claude/plans and is no git repo, so no tag is possible there."""
    proj, _, env = sandbox(tmp_path)
    assert not (proj / ".claude" / "plans").exists()
    env["GIT_CEILING_DIRECTORIES"] = str(tmp_path.parent)
    probe = subprocess.run(["git", "-C", str(proj), "rev-parse", "--git-dir"],
                           capture_output=True, text=True, env=env)
    assert probe.returncode != 0, "the sandbox is inside a git repo"
    payload = json.dumps({"tool_name": "Edit",
                          "tool_input": {"file_path": str(proj / "src" / "claudekit" / "x.py")}})
    gate = subprocess.run(["bash", str(proj / ".claude" / "hooks" / "checkpoint-gate.sh")],
                          input=payload, capture_output=True, text=True, env=env, cwd=str(proj))
    assert gate.returncode == 0, gate.stderr
