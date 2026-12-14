"""D1a: `ck eval` forwards every flag to scripts/run-evals.py."""
import subprocess
import sys
from pathlib import Path

import pytest

from claudekit.cli import main as cli

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def captured(monkeypatch):
    calls = []

    def fake_run(cmd, cwd=None, **kw):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(cli, "find_claudekit_root", lambda: REPO)
    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    return calls


def _run(argv, monkeypatch=None):
    import pytest as _p
    mp = _p.MonkeyPatch()
    try:
        mp.setattr(sys, "argv", ["ck", "eval", *argv])
        try:
            return cli.main()
        except SystemExit as e:
            return e.code or 0
    finally:
        mp.undo()


def test_forwards_replay_and_inject(captured):
    assert _run(["--replay", "--inject", "refusal"]) == 0
    argv = captured[0]
    assert "--replay" in argv
    i = argv.index("--inject")
    assert argv[i + 1] == "refusal"


def test_forwards_trials_model_json(captured):
    assert _run(["--trials", "3", "--model", "m1", "--json", "--idle-timeout", "9"]) == 0
    argv = captured[0]
    assert argv[argv.index("--trials") + 1] == "3"
    assert argv[argv.index("--model") + 1] == "m1"
    assert argv[argv.index("--idle-timeout") + 1] == "9"
    assert "--json" in argv


def test_forwards_validate_oracle(captured):
    assert _run(["--validate-oracle"]) == 0
    assert "--validate-oracle" in captured[0]


def test_forwards_prereg_flags(captured):
    assert _run(["--prereg", "p.json", "--prereg-lock", "s.json",
                 "--prereg-verify", "r.json"]) == 0
    argv = captured[0]
    for flag, value in (("--prereg", "p.json"), ("--prereg-lock", "s.json"),
                        ("--prereg-verify", "r.json")):
        assert argv[argv.index(flag) + 1] == value


def test_existing_flags_unchanged(captured):
    assert _run(["--list", "--dry-run", "--only", "x"]) == 0
    argv = captured[0]
    assert argv[0] == sys.executable
    assert argv[1].endswith("run-evals.py")
    assert argv[2:] == ["--list", "--dry-run", "--only", "x"]


@pytest.mark.skipif(
    "--trials" not in (REPO / "scripts" / "run-evals.py").read_text(encoding="utf-8"),
    reason="run-evals.py lacks --trials",
)
def test_dry_run_trials_json_end_to_end():
    import os

    env = dict(os.environ, PYTHONPATH=str(REPO / "src"), CK_RAW_OUTPUT="1")
    proc = subprocess.run(
        [sys.executable, "-c", "from claudekit.cli.main import main; main()", "eval", "--dry-run", "--trials", "3", "--json"],
        cwd=REPO, env=env, capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    # --dry-run prints a text summary and ignores --json (run-evals.py:712); no model call.
    assert "No agents were run" in proc.stdout


def test_forwards_k(captured):
    assert _run(["--k", "5"]) == 0
    argv = captured[0]
    assert argv[argv.index("--k") + 1] == "5"


def test_k_omitted_not_forwarded(captured):
    assert _run(["--dry-run"]) == 0
    assert "--k" not in captured[0]
