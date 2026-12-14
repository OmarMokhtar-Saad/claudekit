"""The oracle script run end to end."""

import shutil
import subprocess
import sys

import pytest
from validator_helpers.gate_scripts import REPO_ROOT, load_gate

SCRIPT = REPO_ROOT / "scripts" / "check-validator-vs-bash.py"

# One shell process per ALLOWED payload, so this is far slower than the differential gate.
FAST = 2

pytestmark = pytest.mark.skipif(shutil.which("bash") is None,
                                reason="the oracle needs a real bash to be an oracle")

oracle = load_gate("check_validator_vs_bash_cli", SCRIPT)


class TestTheScriptRuns:
    def test_the_cli_refuses_to_execute_without_opt_in(self):
        """It executes fuzzed shell. Running that by default on a developer machine, where
        containment is lexical, is not a decision this script gets to make."""
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--max-len", str(FAST)],
            capture_output=True, text=True, cwd=REPO_ROOT,
        )
        assert result.returncode == 0
        assert "SKIP" in result.stdout and "--allow-execution" in result.stdout

    def test_cli_exits_zero_on_the_shipped_validator(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--max-len", str(FAST), "--json",
             "--allow-execution"],
            capture_output=True, text=True, cwd=REPO_ROOT,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert '"status": "pass"' in result.stdout

    def test_a_short_corpus_is_refused(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--max-len", "1", "--allow-execution"],
            capture_output=True, text=True, cwd=REPO_ROOT,
        )
        assert result.returncode == 1
        assert "proves nothing" in result.stdout
