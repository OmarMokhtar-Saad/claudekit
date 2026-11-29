"""D5: transcript-miner --classify buckets tool_result failures into infra vs logic."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MINER = REPO / ".claude" / "operations" / "scripts" / "transcript-miner.py"
FLOW = REPO / ".claude" / "agents" / "flow-analyst.md"
SESSION = "abcdef12-3456-7890-abcd-ef1234567890"


def _result(text, is_error=False, as_list=False):
    inner = [{"type": "text", "text": text}] if as_list else text
    block = {"type": "tool_result", "tool_use_id": "t1", "content": inner}
    if is_error:
        block["is_error"] = True
    return {"type": "user", "message": {"role": "user", "content": [block]}}


def _write(root, entries):
    root.mkdir(parents=True, exist_ok=True)
    path = root / ("%s.jsonl" % SESSION)
    lines = [json.dumps(e) for e in entries]
    lines.insert(1, "{not json")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _run(root, *args):
    env = dict(os.environ, ECC_HOOK_PROFILE="minimal", CLAUDEKIT_TRANSCRIPT_ROOT=str(root))
    return subprocess.run([sys.executable, str(MINER), SESSION, *args],
                          capture_output=True, text=True, timeout=60, env=env)


def test_classify_buckets_timeout_refusal_error(tmp_path):
    root = tmp_path / "t"
    _write(root, [
        _result("command timed out after 120s", is_error=True),
        _result("I cannot assist with that", is_error=True, as_list=True),
        _result("ENOENT: no such file", is_error=True),
        _result("2 FAILED, 3 passed"),
        _result("all good"),
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}},
    ])
    res = _run(root, "--classify")
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data == {"infra": {"timeout": 1, "refusal": 1, "tool_error": 1},
                    "logic": {"wrong_result": 1}, "total": 5}


def test_default_output_unchanged_without_flag(tmp_path):
    root = tmp_path / "t"
    _write(root, [_result("all good")])
    res = _run(root, "--list")
    assert res.returncode == 0
    assert res.stdout.strip() == "%s.jsonl" % SESSION


def test_flow_analyst_mentions_infra_vs_logic():
    text = FLOW.read_text(encoding="utf-8")
    assert "infra vs logic" in text.lower()
    assert "--classify" in text
