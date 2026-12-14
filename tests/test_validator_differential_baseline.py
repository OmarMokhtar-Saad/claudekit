"""Baseline resolution and the CLI run of the differential gate."""

import subprocess
import sys

from validator_helpers.gate_scripts import REPO_ROOT, load_gate

SCRIPT = REPO_ROOT / "scripts" / "check-validator-differential.py"
FAST = 3

check = load_gate("check_validator_differential_baseline", SCRIPT)


class TestBaselineResolution:
    def test_a_push_to_main_falls_back_to_the_parent(self, monkeypatch):
        """On a push, the checked-out commit is one origin/main ALREADY points at, so the merge
        base is HEAD. Review found the first version of this guard turned that into a permanent
        red build on every push to main - a false FAIL, which is how a gate gets deleted."""
        calls = {"rev-parse HEAD": "aaa", "merge-base origin/main HEAD": "aaa",
                 "rev-parse HEAD~1": "bbb"}

        def fake_git(_repo, *args):
            return calls.get(" ".join(args))

        monkeypatch.setattr(check, "_git", fake_git)
        ref, how = check.resolve_baseline("auto", REPO_ROOT)
        assert ref == "bbb", (ref, how)
        assert "push, not PR" in how

    def test_a_pull_request_uses_the_merge_base(self, monkeypatch):
        calls = {"rev-parse HEAD": "aaa", "merge-base origin/main HEAD": "ccc"}

        def fake_git(_repo, *args):
            return calls.get(" ".join(args))

        monkeypatch.setattr(check, "_git", fake_git)
        ref, how = check.resolve_baseline("auto", REPO_ROOT)
        assert (ref, how) == ("ccc", "merge-base with origin/main")

    def test_an_unloadable_baseline_skips_with_the_cause(self, monkeypatch):
        """A baseline that cannot be imported or constructed - a syntax error at that commit, a
        changed __init__ signature - is not a finding about the current tree. A raw traceback
        naming neither side reads as flakiness."""
        monkeypatch.setattr(check, "_baseline_source", lambda ref, root: "def broken(:\n")
        report = check.run("HEAD~1", FAST, REPO_ROOT)
        assert report["status"] == "skipped", report
        assert "not loadable" in report["reason"]


    def test_explicit_ref_is_passed_through(self):
        ref, how = check.resolve_baseline("HEAD", REPO_ROOT)
        assert (ref, how) == ("HEAD", "explicit")

    def test_auto_resolves_to_a_real_commit(self):
        ref, how = check.resolve_baseline("auto", REPO_ROOT)
        assert how != "explicit"
        resolved = subprocess.run(["git", "cat-file", "-t", ref],
                                  capture_output=True, text=True, cwd=REPO_ROOT)
        assert resolved.stdout.strip() == "commit", (ref, how, resolved.stderr)

    def test_a_baseline_that_is_head_is_flagged(self):
        """The false-PASS route review round 1 found: on a push to main, `origin/main` already
        points at the commit being tested, so the merge base IS HEAD and the gate would diff
        the tree against a copy of itself and pass forever. The label alone did not reveal it -
        `how` said "merge-base with origin/main" - so the check is on the resolved SHA."""
        report = check.run("HEAD", FAST, REPO_ROOT)
        assert report["baseline_is_head"] is True, report
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--baseline", "HEAD", "--max-len", str(FAST),
             "--require-baseline"],
            capture_output=True, text=True, cwd=REPO_ROOT,
        )
        assert result.returncode == 1, result.stdout
        assert "compare the tree against a copy of itself" in result.stdout

    def test_a_short_corpus_is_refused(self):
        """`--max-len 1` is a corpus of single tokens; passing it proves nothing."""
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--max-len", "1"],
            capture_output=True, text=True, cwd=REPO_ROOT,
        )
        assert result.returncode == 1, result.stdout
        assert "proves nothing" in result.stdout

    def test_a_missing_baseline_skips_rather_than_passes(self):
        """A baseline that does not exist must not be reported as a clean run."""
        report = check.run("0000000000000000000000000000000000000000", FAST, REPO_ROOT)
        assert report["status"] == "skipped", report


class TestTheScriptRuns:
    def test_cli_exits_zero_against_its_own_head(self):
        """End to end, as CI invokes it."""
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--baseline", "HEAD", "--max-len", str(FAST),
             "--json"],
            capture_output=True, text=True, cwd=REPO_ROOT,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert '"status"' in result.stdout
