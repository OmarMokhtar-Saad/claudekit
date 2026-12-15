"""Execute the ci.yml guard step bodies against fixture trees.

test_ci_job_layout.py pins one line per step as text, so flipping an `exit 1` to `exit 0`
or loosening the SHA regex stayed green. These tests run the step's `run:` block.
"""
import re
import subprocess
import textwrap

from test_ci_job_layout import _named_steps

PERMISSION_STEP = "No --dangerously-skip-permissions in shipped assets"
PIN_STEP = "Every workflow action is SHA-pinned"
MCP_STEP = "MCP template carries no floating versions"
SHA = "a" * 40


def _run_block(step_name):
    step = _named_steps("checks")[step_name]
    _, _, tail = step.partition("        run: |\n")
    assert tail, step_name
    return textwrap.dedent(tail)


def _run(step_name, cwd):
    return subprocess.run(["bash", "-e", "-c", _run_block(step_name)], cwd=str(cwd),
                          capture_output=True, text=True)


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_flipped_exit_1_in_the_permission_bypass_guard_goes_unnoticed(tmp_path):
    """Flipping `exit 1` to `exit 0` in the step left every test green."""
    bad = tmp_path / "bad"
    _write(bad, ".claude/agents/x.md", "run: claude -p --dangerously-skip-permissions\n")
    result = _run(PERMISSION_STEP, bad)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Forbidden" in result.stdout

    clean = tmp_path / "clean"
    _write(clean, ".claude/agents/x.md", "nothing here\n")
    result = _run(PERMISSION_STEP, clean)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK:" in result.stdout

    exempt = tmp_path / "exempt"
    _write(exempt, ".claude/commands/loop-start.md",
           "claude -p --dangerously-skip-permissions\n")
    assert _run(PERMISSION_STEP, exempt).returncode == 0


def _workflow(tmp_path, name, uses):
    root = tmp_path / name
    _write(root, ".github/workflows/w.yml", "jobs:\n  j:\n    steps:\n      - uses: %s\n" % uses)
    return root


def test_a_flipped_exit_1_in_the_sha_pin_guard_goes_unnoticed(tmp_path):
    """Flipping `exit 1` or loosening {40} to {4} in the pin regex stayed green."""
    floating = _run(PIN_STEP, _workflow(tmp_path, "tag", "actions/checkout@v4"))
    assert floating.returncode == 1, floating.stdout + floating.stderr
    pinned = _run(PIN_STEP, _workflow(tmp_path, "pin", "actions/checkout@%s # v1" % SHA))
    assert pinned.returncode == 0, pinned.stdout + pinned.stderr
    short = _run(PIN_STEP, _workflow(tmp_path, "short", "actions/checkout@abcd"))
    assert short.returncode == 1, short.stdout + short.stderr
    assert _run(PIN_STEP, _workflow(tmp_path, "local", "./local")).returncode == 0


def test_a_flipped_exit_1_in_the_mcp_latest_guard_goes_unnoticed(tmp_path):
    """Flipping `exit 1` to `exit 0` in the step left every test green."""
    bad = tmp_path / "bad"
    _write(bad, "templates/mcp/a.json", '{"args": ["npx", "pkg@latest"]}\n')
    result = _run(MCP_STEP, bad)
    assert result.returncode == 1, result.stdout + result.stderr
    good = tmp_path / "good"
    _write(good, "templates/mcp/a.json", '{"args": ["npx", "pkg@1.2.3"]}\n')
    result = _run(MCP_STEP, good)
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search("OK", result.stdout)
