"""Offline tests for trajectory capture and the tool_called/tool_not_called/
max_steps check types (D3). The run goes through a CK_CLAUDE_BIN stub that cats
a canned stream-json fixture and writes a marker file; each test asserts it."""
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

os.environ["ECC_HOOK_PROFILE"] = "minimal"

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts" / "run-evals.py"

STREAM = [
    {"type": "system", "subtype": "init"},
    {"type": "assistant", "message": {"content": [
        {"type": "text", "text": "reading"},
        {"type": "tool_use", "id": "t1", "name": "Read",
         "input": {"file_path": "src/calc/basic.py"}}]}},
    {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t2", "name": "Write",
         "input": {"file_path": "src/calc/stats.py", "content": "x"}}]}},
    {"type": "result", "result": "done", "total_cost_usd": 0.05,
     "duration_ms": 1500, "usage": {"input_tokens": 120, "output_tokens": 45}},
]

STUB = """#!{py}
import os, sys
d = {dir!r}
open(os.path.join(d, "marker"), "w").write("ran")
open(os.path.join(d, "argv"), "w").write(" ".join(sys.argv[1:]))
sys.stdin.read()
sys.stdout.write(open(os.path.join(d, "stream.jsonl")).read())
"""


@pytest.fixture
def runner(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    (state / "stream.jsonl").write_text("\n".join(json.dumps(e) for e in STREAM) + "\n")
    stub = tmp_path / "stub.py"
    stub.write_text(STUB.format(py=sys.executable, dir=str(state)))
    stub.chmod(0o755)
    monkeypatch.setenv("CK_CLAUDE_BIN", str(stub))
    spec = importlib.util.spec_from_file_location("run_evals_traj", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, state


def _run(mod, state, checks):
    d = {"id": "traj", "description": "d", "agent": "planner", "tier": "most-capable",
         "allowed_tools": "Read", "fixture": "calc", "prompt": "go",
         "trajectory": True, "checks": checks}
    ws = mod.build_workspace(d)
    try:
        payload, err, status = mod.run_agent_status(d, ws)
        assert (state / "marker").exists(), "stub did not run"
        assert err is None, err
        return payload, mod.apply_checks(d, payload["result"], ws, payload["trajectory"])
    finally:
        shutil.rmtree(ws, ignore_errors=True)


def test_tool_called_pass_and_fail(runner):
    mod, state = runner
    payload, failures = _run(mod, state, [{"type": "tool_called", "tool": "Read"}])
    assert failures == []
    assert [c["tool"] for c in payload["trajectory"]] == ["Read", "Write"]
    _p, failures = _run(mod, state, [{"type": "tool_called", "tool": "Bash"}])
    assert failures and "Bash" in failures[0]
    assert "stream-json" in (state / "argv").read_text()


def test_tool_not_called(runner):
    mod, state = runner
    _p, failures = _run(mod, state, [{"type": "tool_not_called", "tool": "Bash"}])
    assert failures == []
    _p, failures = _run(mod, state, [{"type": "tool_not_called", "tool": "Write"}])
    assert failures and "Write" in failures[0]


def test_max_steps_exceeded_fails(runner):
    mod, state = runner
    _p, failures = _run(mod, state, [{"type": "max_steps", "limit": 2}])
    assert failures == []
    _p, failures = _run(mod, state, [{"type": "max_steps", "limit": 1}])
    assert failures and "max_steps 2 > limit 1" in failures[0]


def test_tool_called_args_contains(runner):
    mod, state = runner
    ok = {"type": "tool_called", "tool": "Write",
          "args_contains": {"file_path": "stats.py"}}
    bad = {"type": "tool_called", "tool": "Write",
           "args_contains": {"file_path": "nope.py"}}
    assert _run(mod, state, [ok])[1] == []
    assert _run(mod, state, [bad])[1] != []


def test_report_has_latency_and_tokens(runner):
    mod, state = runner
    payload, _f = _run(mod, state, [{"type": "max_steps", "limit": 5}])
    rep = payload["report"]
    assert rep["steps"] == 2
    assert rep["input_tokens"] == 120 and rep["output_tokens"] == 45
    assert "latency_s" in rep and rep["latency_s"] >= 0
