"""Committed eval cassettes must match the fingerprint of their definitions (no API call)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

SNIPPET = """
import json, sys
sys.path.insert(0, {scripts!r})
import evaldefs, evalcassette
out = {{d["id"]: {{"fingerprint": evalcassette.fingerprint(d),
                   "surface": evalcassette.prompt_surface(d)}}
        for d in evaldefs.load_definitions()}}
print(json.dumps(out))
"""


def _computed():
    env = {k: v for k, v in os.environ.items() if not k.startswith("CK_EVAL_")}
    proc = subprocess.run(
        [sys.executable, "-c", SNIPPET.format(scripts=str(ROOT / "scripts"))],
        capture_output=True, text=True, timeout=300, env=env, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.serial
def test_every_committed_cassette_matches_its_definitions_fingerprint():
    """Old behaviour: all 6 cassettes were stale at 510331b2, replay exited 1 and nothing
    failed because the CI replay step is advisory."""
    wanted = {p.stem for p in (ROOT / "evals" / "definitions").glob("*.json")}
    stored = {p.stem: json.loads(p.read_text(encoding="utf-8"))
              for p in (ROOT / "evals" / "cassettes").glob("*.json")}
    assert wanted, "no eval definitions found"
    assert wanted == set(stored), (
        f"missing cassettes {sorted(wanted - set(stored))}, "
        f"orphan cassettes {sorted(set(stored) - wanted)}")
    computed = _computed()
    stale = []
    for eid in sorted(wanted):
        if stored[eid]["fingerprint"] == computed[eid]["fingerprint"]:
            continue
        old, new = stored[eid].get("prompt_surface", {}), computed[eid]["surface"]
        changed = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
        stale.append(f"{eid}: changed {changed}")
    assert not stale, (
        "stale cassettes (fingerprint differs from the definitions):\n  "
        + "\n  ".join(stale)
        + "\nRe-record with: python3 scripts/run-evals.py --record "
        "(an untracked file under .claude/operations/scripts also changes the digest)")
