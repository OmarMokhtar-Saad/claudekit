"""read-dedupe audit fixes: A-F8 (env switch value) and A-F9b (failed reads not counted)."""

import json
from pathlib import Path

import pytest
from audit_state_helpers import HOOKS, hook_env, mutant_copy, run_py

HOOK = HOOKS / "read-dedupe.py"
TARGET = "/proj/src/file.py"


def _payload(response=None, session="s1"):
    body = {"session_id": session, "tool_name": "Read", "tool_input": {"file_path": TARGET}}
    if response is not None:
        body["tool_response"] = response
    return json.dumps(body)


def _three(tmp_path, payload, hook=HOOK, **extra):
    env = hook_env(tmp_path, **extra)
    return [run_py(hook, payload, env) for _ in range(3)]


def _hint(result):
    if not result.stdout.strip():
        return ""
    return json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]


def test_no_read_dedupe_zero_does_not_silence(tmp_path):
    results = _three(tmp_path, _payload(), CK_NO_READ_DEDUPE="0")
    assert TARGET in _hint(results[2])


def test_no_read_dedupe_one_still_silences(tmp_path):
    results = _three(tmp_path, _payload(), CK_NO_READ_DEDUPE="1")
    assert all(r.stdout == "" and r.returncode == 0 for r in results)


def test_no_read_dedupe_zero_mutant_is_caught(tmp_path):
    old = 'os.environ.get("CK_NO_READ_DEDUPE") == "1"'
    mutant = mutant_copy(HOOK, tmp_path, old, 'os.environ.get("CK_NO_READ_DEDUPE")')
    project = tmp_path / "proj"
    project.mkdir()
    results = _three(project, _payload(), hook=mutant, CK_NO_READ_DEDUPE="0")
    assert _hint(results[2]) == "", "mutant must silence on 0 (so the real-hook test is red)"


FAILED = [
    {"is_error": True, "content": "File does not exist."},
    {"error": "boom"},
    "File does not exist. Current working directory is /x",
    "<tool_use_error>File has not been read yet</tool_use_error>",
]


@pytest.mark.parametrize("response", FAILED, ids=["is_error", "error_key", "str_missing",
                                                  "str_tool_use_error"])
def test_failed_reads_do_not_count(tmp_path, response):
    """UNVERIFIED shape (Step 0 outcome C: the real failed-Read payload was not captured)."""
    results = _three(tmp_path, _payload(response))
    assert all(r.returncode == 0 and r.stdout == "" for r in results)
    state = json.loads(next(Path(tmp_path).glob(".claude/hooks/.state/*.json")).read_text()) \
        if list(Path(tmp_path).glob(".claude/hooks/.state/*.json")) else {"paths": {}}
    assert state["paths"].get(TARGET, {}).get("reads", 0) == 0


def test_successful_dict_response_still_counts(tmp_path):
    ok = {"type": "text", "file": {"content": "x"}}
    results = _three(tmp_path, _payload(ok))
    assert TARGET in _hint(results[2])


def test_failed_reads_mutant_is_caught(tmp_path):
    old = '    if tool in READ_TOOLS:\n        if _failed(payload):\n            return None\n'
    mutant = mutant_copy(HOOK, tmp_path, old, '    if tool in READ_TOOLS:\n')
    project = tmp_path / "proj"
    project.mkdir()
    results = _three(project, _payload(FAILED[0]), hook=mutant)
    assert TARGET in _hint(results[2]), "mutant counts failed reads (real-hook test is red)"
