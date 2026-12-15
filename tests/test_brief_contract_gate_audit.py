"""brief-contract-gate audit rows: A-F15, A-F16 (fix) and B-BC5, B-BC3 (mutant gaps)."""
import json
import os
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "brief-contract-gate.py"
HEADS = "## Objective\nFix it.\n\n## Done when\nTests pass.\n\n## Scope\nOne file.\n\n## Report\n"
CAP = "Longer output goes to a scratchpad file.\n"
GOOD = HEADS + CAP


def _run(payload, profile="strict", hook=HOOK):
    env = dict(os.environ, ECC_HOOK_PROFILE=profile)
    return subprocess.run([sys.executable, str(hook)], input=json.dumps(payload), text=True,
                          capture_output=True, timeout=30, env=env)


def _agent(prompt, tool="Agent"):
    return {"tool_name": tool, "tool_input": {"subagent_type": "tester", "prompt": prompt}}


def _mutant(tmp_path, old, new):
    src = HOOK.read_text(encoding="utf-8")
    assert src.count(old) == 1, "mutant anchor drifted: %r" % old
    target = tmp_path / "brief-contract-gate.py"
    target.write_text(src.replace(old, new), encoding="utf-8")
    return target


def test_scratchpadding_is_not_a_return_size_line():
    proc = _run(_agent(HEADS + "scratchpadding is fun\n"))
    assert proc.returncode == 2 and "return-size line" in proc.stderr


def test_scratchpad_as_a_whole_word_passes():
    assert _run(_agent(GOOD)).returncode == 0


def test_headings_only_inside_a_backtick_fence_are_rejected():
    prompt = "```\n" + HEADS + "```\n" + CAP
    assert _run(_agent(prompt)).returncode == 2


def test_headings_only_inside_a_tilde_fence_are_rejected():
    prompt = "~~~\n" + HEADS + "~~~\n" + CAP
    assert _run(_agent(prompt)).returncode == 2


def test_real_headings_with_an_unrelated_fence_pass():
    assert _run(_agent(GOOD + "\n```\nprint(1)\n```\n")).returncode == 0


def test_fenced_only_headings_pass_under_the_default_profile():
    prompt = "```\n" + HEADS + "```\n" + CAP
    assert _run(_agent(prompt), profile="standard").returncode == 0


def test_unclosed_fence_leaves_headings_counted():
    assert _run(_agent("```\n" + GOOD)).returncode == 0


def test_task_tool_is_gated_and_the_mutant_is_killed(tmp_path):
    payload = _agent("no headings", tool="Task")
    assert _run(payload).returncode == 2
    mutant = _mutant(tmp_path, 'GATED = {"Agent", "Task"}', 'GATED = {"Agent"}')
    assert _run(payload, hook=mutant).returncode == 0


def test_scratchpad_alternative_is_needed_and_the_mutant_is_killed(tmp_path):
    payload = _agent(GOOD)
    assert _run(payload).returncode == 0
    mutant = _mutant(tmp_path, '|\\bscratchpad\\b")', '")')
    assert _run(payload, hook=mutant).returncode == 2
