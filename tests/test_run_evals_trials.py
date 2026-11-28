"""Offline tests for run-evals trials / pass@k / idle timeout (D2).

Every run goes through a stub binary named by CK_CLAUDE_BIN. The stub writes a
marker file; each test asserts the marker exists, proving the stub ran and a
real `claude` (which costs money) did not.
"""
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ["ECC_HOOK_PROFILE"] = "minimal"

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts" / "run-evals.py"


def _load():
    spec = importlib.util.spec_from_file_location("run_evals_trials", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ALTERNATING_STUB = """#!{py}
import json, os, sys
d = {dir!r}
open(os.path.join(d, "marker"), "w").write("ran")
cnt = os.path.join(d, "count")
n = int(open(cnt).read()) if os.path.exists(cnt) else 0
open(cnt, "w").write(str(n + 1))
sys.stdin.read()
text = "PASSME" if n % 2 == 0 else "nothing"
print(json.dumps({{"result": text, "total_cost_usd": 0.01}}))
"""

HANG_STUB = """#!{py}
import os, sys, time
d = {dir!r}
open(os.path.join(d, "marker"), "w").write("ran")
open(os.path.join(d, "pid"), "w").write(str(os.getpid()))
print("one line", flush=True)
time.sleep(60)
"""


def _setup(tmp_path, monkeypatch, stub_text):
    defs = tmp_path / "defs"
    defs.mkdir()
    (defs / "t.json").write_text(json.dumps({
        "id": "t-eval", "description": "d", "agent": "planner",
        "tier": "most-capable", "allowed_tools": "Read", "fixture": "calc",
        "prompt": "go",
        "checks": [{"type": "regex_present", "pattern": "PASSME", "why": "x"}],
        "max_cost_usd": 1.0}))
    state = tmp_path / "state"
    state.mkdir()
    stub = tmp_path / "stub.py"
    stub.write_text(stub_text.format(py=sys.executable, dir=str(state)))
    stub.chmod(0o755)
    monkeypatch.setenv("CK_EVAL_DEFS", str(defs))
    monkeypatch.setenv("CK_CLAUDE_BIN", str(stub))
    return state


def _run_cli(*args, env=None, timeout=120):
    return subprocess.run([sys.executable, str(RUNNER), *args], capture_output=True,
                          text=True, timeout=timeout, env=env or os.environ.copy())


def test_pass_at_k_and_pass_pow_k_math(tmp_path, monkeypatch):
    state = _setup(tmp_path, monkeypatch, ALTERNATING_STUB)
    r = _run_cli("--trials", "4", "--k", "2", "--json")
    assert (state / "marker").exists(), "stub did not run"
    data = json.loads(r.stdout)
    ev = data["evals"][0]
    assert ev["trials"] == 4 and ev["passes"] == 2
    assert abs(ev["pass_at_k"] - (1 - 1 / 6)) < 1e-9   # 1 - C(2,2)/C(4,2)
    assert abs(ev["pass_pow_k"] - 0.25) < 1e-9         # (2/4)^2
    mod = _load()
    assert mod.pass_at_k(4, 3, 2) == 1.0               # n-c < k
    assert mod.pass_at_k(4, 3, 2) == 1.0 and mod.pass_at_k(5, 4, 2) == 1.0


def test_flakiness_counts_mixed_only():
    mod = _load()
    assert mod.is_flaky(["pass", "fail", "pass"])
    assert not mod.is_flaky(["pass", "pass"])
    assert not mod.is_flaky(["fail", "fail"])
    stats = [mod.eval_stats("a", "m", [{"status": "pass", "duration_s": 1},
                                       {"status": "fail", "duration_s": 1}], 2),
             mod.eval_stats("b", "m", [{"status": "pass", "duration_s": 1},
                                       {"status": "pass", "duration_s": 1}], 2)]
    assert mod.models_summary(stats)["m"]["flaky_fraction"] == 0.5


def test_model_override_per_model_report(tmp_path, monkeypatch):
    state = _setup(tmp_path, monkeypatch, ALTERNATING_STUB)
    r = _run_cli("--trials", "2", "--model", "custom-model-x")
    assert (state / "marker").exists()
    assert "model | eval | trials | passes | pass@k | pass^k | flaky | mean duration_s" \
        in r.stdout
    assert "custom-model-x | t-eval | 2 | 1 |" in r.stdout


def test_json_schema_keys(tmp_path, monkeypatch):
    state = _setup(tmp_path, monkeypatch, ALTERNATING_STUB)
    r = _run_cli("--trials", "2", "--json")
    assert (state / "marker").exists()
    data = json.loads(r.stdout)
    assert set(data) >= {"evals", "models"}
    ev = data["evals"][0]
    for key in ("eval", "model", "trials", "passes", "pass_at_k", "pass_pow_k",
                "flaky", "results"):
        assert key in ev, key
    assert set(ev["results"][0]) == {"status", "duration_s"}
    assert ev["results"][0]["status"] in ("pass", "fail")


def test_idle_timeout_records_idle_timeout_status(tmp_path, monkeypatch):
    state = _setup(tmp_path, monkeypatch, HANG_STUB)
    mod = _load()
    d = mod.load_definitions()[0]
    ws = mod.build_workspace(d)
    try:
        t0 = time.monotonic()
        payload, err, status = mod.run_agent_status(d, ws, idle_timeout=1)
    finally:
        import shutil
        shutil.rmtree(ws, ignore_errors=True)
    assert (state / "marker").exists()
    assert status == "idle_timeout" and payload is None
    assert time.monotonic() - t0 < 30
    pid = int((state / "pid").read_text())
    time.sleep(0.2)
    try:
        os.kill(pid, 0)
        alive = True
    except ProcessLookupError:
        alive = False
    assert not alive, "stub process group survived the idle kill"


def test_idle_timeout_off_by_default(tmp_path, monkeypatch):
    state = _setup(tmp_path, monkeypatch, ALTERNATING_STUB)
    mod = _load()
    d = mod.load_definitions()[0]
    ws = mod.build_workspace(d)
    try:
        payload, err, status = mod.run_agent_status(d, ws)
    finally:
        import shutil
        shutil.rmtree(ws, ignore_errors=True)
    assert (state / "marker").exists()
    assert status == "ok" and err is None
    assert "--idle-timeout" not in " ".join(sys.argv)
    assert _flag_default(mod) is None


def _flag_default(mod):
    return mod._flag_value([], "--idle-timeout", float, None)


def test_stub_marker_written(tmp_path, monkeypatch):
    state = _setup(tmp_path, monkeypatch, ALTERNATING_STUB)
    r = _run_cli("--only", "t-eval")
    assert (state / "marker").read_text() == "ran"
    assert "[PASS] t-eval" in r.stdout
