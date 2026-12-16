"""team-edit-gate fails closed on a malformed payload (ce2-new row 1)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "team-edit-gate.py"


def _run(stdin, tmp_path, profile="standard"):
    env = dict(os.environ, ECC_HOOK_PROFILE=profile,
               LOG_FILE=str(tmp_path / "hooks.log"),
               CLAUDE_PROJECT_DIR=str(tmp_path))
    return subprocess.run([sys.executable, str(HOOK)], input=stdin, text=True,
                          capture_output=True, cwd=tmp_path, env=env, timeout=30)


@pytest.mark.parametrize("stdin", [
    "[]", "null", "42", '"x"', "true", "{not json",
    '{"tool_input": "x"}', '{"tool_input": [1]}', '{"tool_input": 5}',
    '{"tool_input": []}', '{"tool_input": ""}', '{"tool_input": 0}',
    '{"tool_input": false}',
])
def test_malformed_payload_blocks(stdin, tmp_path):
    r = _run(stdin, tmp_path)
    assert r.returncode == 2, r.stderr
    assert r.stderr.strip()
    assert "Traceback" not in r.stderr
    assert len(r.stderr.strip().splitlines()) <= 3


@pytest.mark.parametrize("stdin", [
    "", "{}", '{"tool_input": null}', '{"tool_input": {}}',
    '{"tool_input": {"file_path": "/tmp/x.py"}}',
])
def test_well_formed_noop_payloads_still_pass(stdin, tmp_path):
    r = _run(stdin, tmp_path)
    assert r.returncode == 0, r.stderr
    assert r.stderr == ""


def test_minimal_profile_degrades_to_would_block(tmp_path):
    r = _run("[]", tmp_path, profile="minimal")
    assert r.returncode == 0
    assert "WOULD-BLOCK" in (tmp_path / "hooks.log").read_text()
