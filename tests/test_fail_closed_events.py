"""The set of events where a crashing hook BLOCKS is declared here, derived from the
dispatcher and proven against the real registry.

`blocking_events` in dispatch-registry.json was decorative: nothing read it and
`dispatch.sh` hard-codes the case arm. These constants are tied to the registry keys,
the registry's `blocking_events`, and the dispatcher's case arms, and the behavior is
run: a crashing blocking-tier handler yields exit 2 on a FAIL_CLOSED event and exit 0
on a FAIL_OPEN one. Real PreToolUse rows are crashed one by one (step B2).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS_DIR = os.path.join(ROOT, ".claude", "hooks")
DISPATCH = os.path.join(HOOKS_DIR, "dispatch.sh")
LIB = os.path.join(HOOKS_DIR, "lib.sh")
REGISTRY = os.path.join(HOOKS_DIR, "dispatch-registry.json")
README = os.path.join(HOOKS_DIR, "README.md")

FAIL_CLOSED = {"PreToolUse"}
FAIL_OPEN = {
    "PostToolUse": "the tool already ran; telemetry or rewrite only",
    "PostToolUseFailure": "the tool already failed; telemetry only",
    "UserPromptSubmit": "a crashed advisory must not wedge a session",
    "SessionStart": "a crashed advisory must not wedge a session",
    "PreCompact": "blocking semantics unverified (dispatch-registry.json)",
    "Stop": "a crashed reflection check must not trap the operator in an un-endable turn",
    "SubagentStop": "a crashed reflection check must not trap the operator in an "
                    "un-endable turn",
}


def _registry():
    with open(REGISTRY, encoding="utf-8") as fh:
        return json.load(fh)


def _case_blocking_arms(source):
    block = re.search(r'case "\$EVENT" in\n(.*?)\nesac', source, re.S)
    assert block, "the EVENT case statement moved -- update this test"
    arms = set()
    for pattern, body in re.findall(r'^\s*([A-Za-z][A-Za-z|]*)\)(.*?)(?=^\s*[A-Za-z*][A-Za-z|]*\)|\Z)',
                                    block.group(1), re.M | re.S):
        if "EVENT_BLOCKING=1; EVENT_KNOWN=1" in body:
            arms.update(pattern.split("|"))
    return arms


def _sandbox(tmp_path, dispatch_src=DISPATCH, lib_src=LIB):
    directory = str(tmp_path)
    shutil.copy(dispatch_src, os.path.join(directory, "dispatch.sh"))
    shutil.copy(lib_src, os.path.join(directory, "lib.sh"))
    shutil.copy(os.path.join(HOOKS_DIR, "dispatch_resolve.py"),
                os.path.join(directory, "dispatch_resolve.py"))
    return directory


def _write_registry(directory, event, rows):
    doc = {"schema_version": 1, "blocking_events": ["PreToolUse"],
           "events": {event: rows}}
    with open(os.path.join(directory, "dispatch-registry.json"), "w",
              encoding="utf-8") as fh:
        json.dump(doc, fh)


def _write_handler(directory, name, runner, mode):
    """mode: ok | exit1 | exit127 | kill9 | raise."""
    path = os.path.join(directory, name)
    if runner == "python3":
        bodies = {
            "ok": "import sys\nsys.stdin.read()\n",
            "exit1": "import sys\nsys.exit(1)\n",
            "exit127": "import sys\nsys.exit(127)\n",
            "kill9": "import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n",
            "raise": "raise RuntimeError('crash')\n",
        }
    else:
        bodies = {
            "ok": "#!/usr/bin/env bash\ncat >/dev/null\nexit 0\n",
            "exit1": "#!/usr/bin/env bash\ncat >/dev/null\nexit 1\n",
            "exit127": "#!/usr/bin/env bash\ncat >/dev/null\nexit 127\n",
            "kill9": "#!/usr/bin/env bash\ncat >/dev/null\nkill -9 $$\n",
        }
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(bodies[mode])
    os.chmod(path, 0o755)


def _run(directory, event, tool_name="Bash"):
    environ = dict(os.environ)
    environ["ECC_HOOK_PROFILE"] = "standard"
    environ["CLAUDEKIT_SESSION_ID"] = "pytest-fail-closed"
    environ.setdefault("CLAUDE_PROJECT_DIR", ROOT)
    payload = json.dumps({"tool_name": tool_name,
                          "tool_input": {"command": "echo hi"}})
    return subprocess.run(
        ["bash", os.path.join(directory, "dispatch.sh"), event],
        input=payload, capture_output=True, text=True, env=environ,
        cwd=directory, timeout=60)


def _crash_row(directory, event, mode="exit1", tier="blocking", handler_mode=None):
    row = {"id": "crasher", "file": "crasher.sh", "runner": "bash",
           "tier": tier, "matcher": ""}
    _write_handler(directory, "crasher.sh", "bash", handler_mode or mode)
    _write_registry(directory, event, [row])
    return _run(directory, event)


# ------------------------------------------------------------- declaration ----

def test_declared_sets_cover_registry_events():
    assert FAIL_CLOSED | FAIL_OPEN.keys() == set(_registry()["events"])
    assert not FAIL_CLOSED & FAIL_OPEN.keys()


def test_declared_set_matches_registry_blocking_events():
    assert FAIL_CLOSED == set(_registry()["blocking_events"])


def test_declared_set_matches_the_dispatcher_case_arms():
    with open(DISPATCH, encoding="utf-8") as fh:
        assert _case_blocking_arms(fh.read()) == FAIL_CLOSED


def test_mutant_post_tool_use_in_a_blocking_arm_is_detected():
    with open(DISPATCH, encoding="utf-8") as fh:
        source = fh.read()
    mutant = source.replace(
        "    PreToolUse) EVENT_BLOCKING=1; EVENT_KNOWN=1 ;;",
        "    PreToolUse|PostToolUse) EVENT_BLOCKING=1; EVENT_KNOWN=1 ;;", 1)
    assert mutant != source, "anchor moved -- update this mutant"
    assert _case_blocking_arms(mutant) != FAIL_CLOSED


def test_mutant_undeclared_registry_event_is_detected():
    events = set(_registry()["events"]) | {"ZzNewEvent"}
    assert FAIL_CLOSED | FAIL_OPEN.keys() != events


def test_readme_names_every_declared_event():
    with open(README, encoding="utf-8") as fh:
        text = fh.read()
    start = text.index("Failure policy")
    section = text[start:]
    for event in sorted(FAIL_CLOSED | FAIL_OPEN.keys()):
        assert event in section, f"README Failure policy omits {event}"


# ---------------------------------------------------------------- behavior ----

@pytest.mark.parametrize("event", sorted(FAIL_OPEN))
def test_crashing_blocking_handler_does_not_block_a_fail_open_event(tmp_path, event):
    directory = _sandbox(tmp_path)
    result = _crash_row(directory, event)
    assert result.returncode == 0, (event, result.returncode, result.stderr[-300:])


@pytest.mark.parametrize("event", sorted(FAIL_CLOSED))
def test_crashing_blocking_handler_blocks_a_fail_closed_event(tmp_path, event):
    directory = _sandbox(tmp_path)
    result = _crash_row(directory, event)
    assert result.returncode == 2, (event, result.returncode, result.stderr[-300:])


# ------------------------------------------------- real-registry crash matrix ----

def _real_blocking_rows():
    rows = _registry()["events"]["PreToolUse"]
    return [r for r in rows if r.get("tier") == "blocking"]


def _crash_modes(row):
    modes = ["exit1", "exit127", "kill9"]
    if row["runner"] == "python3":
        modes.append("raise")
    return modes


MATRIX = [(r["id"], m) for r in _real_blocking_rows() for m in _crash_modes(r)]


def _row_by_id(hid):
    return next(r for r in _real_blocking_rows() if r["id"] == hid)


def _tool_for(row):
    matcher = row.get("matcher") or ""
    return matcher.split("|")[0] if matcher else "Bash"


def _run_real_row(tmp_path, row, mode, tier=None, lib_src=LIB):
    directory = _sandbox(tmp_path, lib_src=lib_src)
    sandbox_row = dict(row)
    if tier:
        sandbox_row["tier"] = tier
    _write_handler(directory, row["file"], row["runner"], mode)
    _write_registry(directory, "PreToolUse", [sandbox_row])
    return _run(directory, "PreToolUse", tool_name=_tool_for(row))


@pytest.mark.parametrize("hid,mode", MATRIX)
def test_crashing_real_blocking_row_blocks(tmp_path, hid, mode):
    row = _row_by_id(hid)
    result = _run_real_row(tmp_path, row, mode)
    assert result.returncode == 2, (hid, mode, result.returncode, result.stderr[-300:])
    assert "BLOCKED" in result.stderr or hid in result.stderr, result.stderr[-300:]


@pytest.mark.parametrize("hid", [r["id"] for r in _real_blocking_rows()])
def test_control_healthy_real_row_allows(tmp_path, hid):
    result = _run_real_row(tmp_path, _row_by_id(hid), "ok")
    assert result.returncode == 0, (hid, result.returncode, result.stderr[-300:])


@pytest.mark.parametrize("hid", [r["id"] for r in _real_blocking_rows()])
def test_control_crash_on_advisory_tier_is_clamped(tmp_path, hid):
    result = _run_real_row(tmp_path, _row_by_id(hid), "exit1", tier="advisory")
    assert result.returncode == 0, (hid, result.returncode, result.stderr[-300:])


def test_mutant_fail_open_error_decision_breaks_the_matrix(tmp_path):
    with open(LIB, encoding="utf-8") as fh:
        source = fh.read()
    anchor = "*) printf '2'"
    assert anchor in source, "lib.sh anchor moved -- update this mutant"
    mutant = tmp_path / "lib_mutant.sh"
    mutant.write_text(source.replace(anchor, "*) printf '0'", 1), encoding="utf-8")
    sandbox = tmp_path / "sb"
    sandbox.mkdir()
    row = _row_by_id("command-guard")
    result = _run_real_row(sandbox, row, "exit1", lib_src=str(mutant))
    assert result.returncode != 2
