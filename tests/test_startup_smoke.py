"""Opt-in session-start smoke (plan H4): CK_SMOKE_CMD, never CLAUDE.md, never blocks."""
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "session-start.sh"


def run(tmp_path, smoke=None):
    (tmp_path / ".claude").mkdir(exist_ok=True)
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(tmp_path)
    env["ECC_HOOK_PROFILE"] = "standard"
    env.pop("CK_SMOKE_CMD", None)
    if smoke is not None:
        env["CK_SMOKE_CMD"] = smoke
    return subprocess.run(
        ["bash", str(HOOK)], cwd=tmp_path, capture_output=True, text=True, env=env,
        stdin=subprocess.DEVNULL, timeout=60,
    )


def test_no_git_log_in_output(tmp_path):
    out = run(tmp_path, "true").stdout
    assert not [ln for ln in out.splitlines() if re.match(r"^[0-9a-f]{7,} ", ln)], out


def test_smoke_failure_prints_one_line(tmp_path):
    out = run(tmp_path, "exit 3").stdout
    assert [ln for ln in out.splitlines() if "[ck smoke]" in ln] == ["[ck smoke] FAILED: exit 3"]


def test_smoke_unset_prints_nothing(tmp_path):
    assert "[ck smoke]" not in run(tmp_path).stdout
    assert "[ck smoke]" not in run(tmp_path, "true").stdout


def test_smoke_timeout_does_not_block(tmp_path):
    start = time.time()
    result = run(tmp_path, "sleep 30")
    assert time.time() - start < 15
    assert result.returncode == 0


def test_claude_md_smoke_line_is_ignored(tmp_path):
    marker = tmp_path / "ran.marker"
    (tmp_path / "CLAUDE.md").write_text(f"Smoke: touch {marker}\n", encoding="utf-8")
    out = run(tmp_path).stdout
    assert not marker.exists()
    assert "[ck smoke]" not in out
