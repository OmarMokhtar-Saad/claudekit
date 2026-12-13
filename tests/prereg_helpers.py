"""Shared setup for the eval pre-registration tests (no tests in here).

A `Lab` owns a temp defs dir, a prereg dir and a stub `claude` binary named by
CK_CLAUDE_BIN, so no test can ever reach a paid model. The stub appends a line
to a marker file on every invocation; tests assert on it to prove that either
the stub ran (and no real claude did) or that nothing ran at all.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts" / "run-evals.py"

STUB = """#!{py}
import json, os, sys
d = {dir!r}
cnt = os.path.join(d, "count")
n = int(open(cnt).read()) if os.path.exists(cnt) else 0
open(cnt, "w").write(str(n + 1))
open(os.path.join(d, "marker"), "a").write("ran\\n")
sys.stdin.read()
ok = {allpass!r} or n % 2 == 0
print(json.dumps({{"result": "PASSME" if ok else "nothing", "total_cost_usd": 0.01}}))
"""

SPEC = {"id": "s1", "hypothesis": "h", "primary_metric": "pass_pow_k",
        "direction": "gte", "threshold": 0.8, "sample_size": 2,
        "stop_rule": "stop at 2 trials per eval"}


def _definition(eid):
    return {"id": eid, "description": "d", "agent": "planner",
            "tier": "most-capable", "allowed_tools": "Read", "fixture": "calc",
            "prompt": "go",
            "checks": [{"type": "regex_present", "pattern": "PASSME", "why": "x"}],
            "max_cost_usd": 1.0}


class Lab:
    """Temp defs + prereg dirs and a stub binary. mode: allpass | alternate."""

    def __init__(self, tmp_path, mode="allpass", ids=("t-eval",)):
        self.tmp = Path(tmp_path)
        self.defs = self.tmp / "defs"
        self.defs.mkdir()
        for eid in ids:
            self.write_def(eid, _definition(eid))
        self.prereg = self.tmp / "prereg"
        self.state = self.tmp / "state"
        self.state.mkdir()
        self.stub = self.tmp / "stub.py"
        self.stub.write_text(STUB.format(py=sys.executable, dir=str(self.state),
                                         allpass=(mode == "allpass")))
        self.stub.chmod(0o755)
        self.marker = self.state / "marker"
        self.env = dict(os.environ, ECC_HOOK_PROFILE="minimal",
                        CK_EVAL_DEFS=str(self.defs), CK_EVAL_PREREG=str(self.prereg),
                        CK_CLAUDE_BIN=str(self.stub))

    def write_def(self, eid, definition):
        (self.defs / f"{eid}.json").write_text(json.dumps(definition))

    def read_def(self, eid):
        return json.loads((self.defs / f"{eid}.json").read_text())

    def run(self, *args, timeout=120):
        return subprocess.run([sys.executable, str(RUNNER), *args], env=self.env,
                              capture_output=True, text=True, timeout=timeout)

    def lock(self, **overrides):
        """Lock SPEC (+ overrides) and return the record path."""
        spec = {**SPEC, **overrides}
        path = self.tmp / "spec.json"
        path.write_text(json.dumps(spec))
        proc = self.run("--prereg-lock", str(path))
        assert proc.returncode == 0, proc.stderr
        return self.prereg / f"{spec['id']}.json"

    def runs(self):
        return len(self.marker.read_text().splitlines()) if self.marker.exists() else 0


def assert_no_real_claude(lab, ran=None):
    """The stub is the only binary in play; `ran` True/False asserts it did/didn't run."""
    assert lab.env["CK_CLAUDE_BIN"] == str(lab.stub)
    if ran is True:
        assert lab.runs() > 0
    if ran is False:
        assert lab.runs() == 0


def report_of(proc):
    return json.loads(proc.stdout)


def codes(proc, key="flags"):
    """First token of each entry of the JSON report's prereg.<key> list."""
    return [entry.split()[0] for entry in report_of(proc)["prereg"][key]]
