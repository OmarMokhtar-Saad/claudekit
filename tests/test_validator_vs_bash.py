"""The bash oracle must fire on a validator that lets a blocklisted command through.

This is the gate for `validator-executor-divergence` - the class every fail-open in the
2026-08-21 batch belonged to, and the one the differential gate structurally cannot see,
because it compares the validator against itself at another commit. Here the second opinion is
bash. These tests point the oracle at a mutant that allows everything and assert it reports the
markers; a gate that has only ever reported clean is not evidence.
"""

import shutil

import pytest
from validator_helpers.gate_scripts import REPO_ROOT, load_gate
from validator_tree_helpers import mutated_validator, replace_once, replace_span  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "check-validator-vs-bash.py"

# One shell process per ALLOWED payload, so this is far slower than the differential gate.
FAST = 2

pytestmark = pytest.mark.skipif(shutil.which("bash") is None,
                                reason="the oracle needs a real bash to be an oracle")

oracle = load_gate("check_validator_vs_bash", SCRIPT)


class TestTheOracleBinds:
    def test_a_validator_with_no_blocklist_is_caught_by_bash(self, tmp_path):
        """The mutant allows what the blocklist exists to stop; bash reaches `rm` and `sudo`
        and the oracle must say so, naming the payload."""
        holed = mutated_validator(tmp_path, lambda files: replace_span(
            files, "BLOCKLIST = {", "}", "BLOCKLIST = set()"))

        report = oracle.run(FAST, REPO_ROOT, 5.0, module_path=holed)
        assert report["status"] == "fail", report
        reached = {name for item in report["findings"] for name in item["reached"]}
        assert "rm" in reached, report["findings"][:3]

    def test_the_shipped_validator_allows_nothing_bash_can_use(self):
        """The state this repo intends to be in. If this fails, a real bypass exists."""
        report = oracle.run(FAST, REPO_ROOT, 5.0)
        assert report["status"] == "pass", report["findings"][:5]

    def test_probes_come_from_the_shipped_module_not_the_one_under_test(self, tmp_path):
        """A mutant that empties BLOCKLIST must not also shrink the corpus meant to catch it."""
        holed = mutated_validator(tmp_path, lambda files: replace_span(
            files, "BLOCKLIST = {", "}", "BLOCKLIST = set()"))
        shipped_report = oracle.run(FAST, REPO_ROOT, 5.0)
        mutant_report = oracle.run(FAST, REPO_ROOT, 5.0, module_path=holed)
        assert mutant_report["payloads"] == shipped_report["payloads"]


    def test_a_validator_that_always_raises_is_not_a_clean_run(self, tmp_path):
        """Review found this reported findings=0, unverified=0, status=pass - identical to a
        thorough clean run, from a gate that asked bash nothing. Exceptions are counted now,
        and executed==0 is a FAIL in the report itself, not only in the CLI."""
        holed = mutated_validator(tmp_path, lambda files: replace_once(
            files, "    def validate(self, command: str)",
            '    def validate(self, command: str):\n        raise RuntimeError("boom")\n\n'
            "    def _unused(self, command: str)"))

        report = oracle.run(FAST, REPO_ROOT, 5.0, module_path=holed)
        assert report["status"] == "fail", report
        assert report["executed"] == 0
        assert report["errored"] > 0

    def test_a_starved_run_is_not_a_clean_run(self, monkeypatch):
        """Liveness is part of the verdict. A refusal rule that grows over-broad would keep
        reporting `pass` on a run that verified almost nothing - the same fake-green shape as
        an empty corpus, which is why `unverified > executed` fails."""
        monkeypatch.setattr(oracle, "refused", lambda payload: payload != "echo hi")
        report = oracle.run(FAST, REPO_ROOT, 5.0)
        assert report["status"] == "fail", report
        assert report["unverified"] > report["executed"]

    def test_a_clean_run_actually_executed_something(self):
        """`pass` must mean bash ran payloads, not that everything was refused."""
        report = oracle.run(FAST, REPO_ROOT, 5.0)
        assert report["executed"] > 0, report

    def test_a_run_that_mostly_failed_to_start_is_not_a_clean_run(self, monkeypatch):
        """The half the first fix missed, and the reason `errored` is a ratio.

        Making dead probes `errored` instead of `executed` closed the all-dead case
        and left `executed=1, unverified=0, errored=337` reporting `pass` -- one live
        bash process out of 338 payloads. `errored` now sits in the denominator and
        carries its own threshold, so "asked almost nothing" fails like "asked
        nothing".
        """
        real = oracle.markers
        state = {"n": 0}

        def mostly_dead(payload, sandbox, timeout):
            state["n"] += 1
            if state["n"] == 1:
                return real(payload, sandbox, timeout)
            return oracle.DID_NOT_RUN

        monkeypatch.setattr(oracle, "markers", mostly_dead)
        report = oracle.run(FAST, REPO_ROOT, 5.0)
        assert report["status"] == "fail", report
        assert report["errored"] > report["executed"], report

    def test_a_few_errors_do_not_fail_an_otherwise_live_run(self, monkeypatch):
        """The threshold is a ratio on purpose.

        A validator that raises on a handful of payloads is a finding about the
        validator, not a broken harness, and was never meant to fail the run. Pinned
        so a later tightening to `errored == 0` has to argue with a test.
        """
        real = oracle.markers
        state = {"n": 0}

        def rarely_dead(payload, sandbox, timeout):
            state["n"] += 1
            return oracle.DID_NOT_RUN if state["n"] % 50 == 0 else real(
                payload, sandbox, timeout)

        monkeypatch.setattr(oracle, "markers", rarely_dead)
        report = oracle.run(FAST, REPO_ROOT, 5.0)
        assert report["errored"] > 0, report
        assert report["status"] == "pass", report

    def test_refusals_and_errors_starve_a_run_together(self, monkeypatch):
        """Two thresholds that each hold can still leave the run mostly unverified.

        Proportions are exact and the outcomes are synthesised rather than delegated:
        a first draft called through to the real `markers` for the "executed" case,
        which refuses payloads itself and pushed BOTH ratios over their thresholds --
        so the test passed against the very logic it was meant to catch. It is pinned
        held clear of the boundary rather than ON it: refusals 46%, errors 6%, so both
        per-cause branches are False while 52% of the corpus never reached bash. A
        first draft used 45%/10% -- exactly the thresholds -- and the corpus is not a
        multiple of the modulus, so drift put error_ratio at 0.102 and the test failed
        on its own precondition. Margins absorb that; the point is the COMBINATION, not
        the last decimal.
        """
        state = {"n": 0}

        def by_the_numbers(payload, sandbox, timeout):
            state["n"] += 1
            slot = state["n"] % 50
            if 1 <= slot <= 23:
                return None                      # refused -> unverified (46%)
            if slot in (24, 25, 26):
                return oracle.DID_NOT_RUN        # harness fault -> errored (6%)
            return []                            # ran, reached nothing (48%)

        monkeypatch.setattr(oracle, "markers", by_the_numbers)
        report = oracle.run(FAST, REPO_ROOT, 5.0)
        assert report["refusal_ratio"] <= 0.5, report
        assert report["error_ratio"] <= 0.1, report
        assert report["unverified_ratio"] > 0.5, report
        assert report["status"] == "fail", report
