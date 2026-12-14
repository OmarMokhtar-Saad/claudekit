"""review-risk.py lens and prompt: signal-to-lens map, rotation, NO-LENS, prompt text, and the
lens lines parsed from the real reviewer-reference.md."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".claude" / "operations" / "scripts" / "review-risk.py"
RNG = "HEAD~1..HEAD"
spec = importlib.util.spec_from_file_location("review_risk_lens", SCRIPT)
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)


def run(args, cwd):
    env = dict(os.environ, ECC_HOOK_PROFILE="standard", CLAUDE_PROJECT_DIR=str(cwd))
    return subprocess.run([sys.executable, str(SCRIPT)] + args, cwd=cwd, env=env,
                          capture_output=True, text=True)


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t"] + list(args),
                   cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """Two commits; the second deletes a file (high risk, regression lens first)."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("x = 1\n")
    git(tmp_path, "add", "."), git(tmp_path, "commit", "-qm", "one")
    (tmp_path / "a.py").unlink()
    git(tmp_path, "commit", "-qam", "two")
    return tmp_path


@pytest.mark.parametrize("signals,lens", [
    (["keywords"], "security"), (["sensitive-path", "delete"], "security"),
    (["delete"], "regression"), (["no-tests"], "regression"), (["contract-path"], "regression"),
    ([], "correctness"), (["size"], "correctness"),
])
def test_first_round_lens_map(signals, lens):
    assert rr.first_round_lens(signals) == lens


def test_rotation_never_reuses_a_lens_then_no_lens(repo):
    run(["classify", "--range", RNG], repo)
    seen = []
    for n in (1, 2, 3):
        out = run(["lens", "--range", RNG, "--round", str(n)], repo)
        assert out.returncode == 0
        seen.append(out.stdout.strip())
    assert seen[0] == "regression" and len(set(seen)) == 3
    over = run(["lens", "--range", RNG, "--round", "4"], repo)
    assert over.returncode == 3 and over.stdout.strip() == "NO-LENS"


def test_downgraded_budget_caps_rounds(repo):
    run(["classify", "--range", RNG, "--risk", "low"], repo)
    assert run(["lens", "--range", RNG, "--round", "2"], repo).returncode == 0
    assert run(["lens", "--range", RNG, "--round", "3"], repo).returncode == 3


def test_prompt_is_exact_and_rejects_findings(repo):
    out = run(["prompt", "--lens", "security", "--range", RNG], repo)
    lines = out.stdout.splitlines()
    assert out.returncode == 0 and len(lines) == 3
    assert lines[0] == "lens: security" and lines[2] == "range: " + RNG
    assert lines[1].startswith("mandate: ") and "differential-security-review" in lines[1]
    bad = run(["prompt", "--lens", "security", "--range", RNG, "--findings", "x"], repo)
    assert bad.returncode == 2


def test_unknown_lens_exits_2(repo):
    out = run(["prompt", "--lens", "vibes", "--range", RNG], repo)
    assert out.returncode == 2 and out.stderr.startswith("ERROR:")


def test_lens_lines_parse_from_real_reference():
    assert set(rr.load_lenses()) == set(rr.LENS_ORDER)
