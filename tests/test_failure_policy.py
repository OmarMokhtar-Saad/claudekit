"""A4: every blocking PreToolUse hook fails CLOSED on a malformed payload.

A blocking hook that crashes or returns 0 on unparsable stdin is a guard removed by
malformed input. The only exceptions are fail-open by design and are listed with the
reason; anything else found open goes into the shrink-only UNRESOLVED_FAIL_OPEN
baseline (same idiom as UNCOVERED_BASELINE) rather than being silently fixed.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".claude" / "hooks"
REGISTRY = HOOKS / "dispatch-registry.json"
README = HOOKS / "README.md"

# id -> why it fails open. Guarded by test_fail_open_allowlist_entries_really_fail_open.
FAIL_OPEN_BY_DESIGN = {
    "read-window-guard": "read-window-guard.py:18-20 - advisory-grade size guard",
    "bash-payload-gate": "bash-payload-gate.py:41 - size guard, no payload no size",
    "context-budget-gate": "context-budget-gate.py:72-79 - a measuring gate",
    "review-round-cap": "review-round-cap.py:84-86 - returns 0 without a parsable payload",
}

# Shrink-only: blocking hooks found open in discovery and NOT fixed by this plan.
UNRESOLVED_FAIL_OPEN: set = {"panel-guard", "team-edit-gate"}

# Hooks that are inert outside the strict profile; fail-closed is asserted where they run.
STRICT_ONLY = {"brief-contract-gate"}

MALFORMED = "{not json"


def _blocking_rows():
    rows = json.loads(REGISTRY.read_text(encoding="utf-8"))["events"]["PreToolUse"]
    return [r for r in rows if r["tier"] == "blocking"]


def _run(row):
    scratch = Path(os.environ.get("TMPDIR", "/tmp"))
    cwd = Path(_tmpdir())
    (cwd / ".claude" / "hooks").mkdir(parents=True)
    profile = "strict" if row["id"] in STRICT_ONLY else "standard"
    env = dict(os.environ, ECC_HOOK_PROFILE=profile, CLAUDE_PROJECT_DIR=str(cwd),
               CLAUDEKIT_HOOK_LOG=str(cwd / "hooks.log"))
    del scratch
    argv = [row["runner"], str(HOOKS / row["file"])] + list(row.get("args", []))
    return subprocess.run(argv, input=MALFORMED, text=True, capture_output=True,
                          cwd=str(cwd), env=env, timeout=60)


def _tmpdir():
    import tempfile
    return tempfile.mkdtemp(prefix="failure-policy-")


@pytest.mark.parametrize("row", _blocking_rows(), ids=lambda r: r["id"])
def test_blocking_hooks_fail_closed_on_malformed_stdin(row):
    if row["id"] in FAIL_OPEN_BY_DESIGN:
        pytest.skip("fail-open by design: %s" % FAIL_OPEN_BY_DESIGN[row["id"]])
    proc = _run(row)
    if row["id"] in UNRESOLVED_FAIL_OPEN:
        assert proc.returncode != 2, "now fails closed: remove from UNRESOLVED_FAIL_OPEN"
        return
    assert proc.returncode == 2, "%s exited %s on malformed stdin: %s" % (
        row["id"], proc.returncode, proc.stderr[-300:])


def test_fail_open_allowlist_entries_really_fail_open():
    by_id = {r["id"]: r for r in _blocking_rows()}
    for hook_id in FAIL_OPEN_BY_DESIGN:
        assert hook_id in by_id, "allowlisted id is not a blocking row: %s" % hook_id
        assert _run(by_id[hook_id]).returncode == 0, "%s no longer fails open: drop it" % hook_id


def test_baseline_only_shrinks():
    by_id = {r["id"] for r in _blocking_rows()}
    assert UNRESOLVED_FAIL_OPEN <= by_id
    assert not (UNRESOLVED_FAIL_OPEN & set(FAIL_OPEN_BY_DESIGN))
    assert len(UNRESOLVED_FAIL_OPEN) <= 2, "baseline may only shrink; fix the hook instead"


def test_readme_documents_failure_policy():
    text = README.read_text(encoding="utf-8")
    match = re.search(r"^### Failure policy\n(.*?)(?=^#{1,3} )", text, re.S | re.M)
    assert match, "README needs a '### Failure policy' heading"
    body = match.group(1)
    for hook_id in FAIL_OPEN_BY_DESIGN:
        assert hook_id in body, hook_id
    assert "fails open on a malformed payload by design" in body
