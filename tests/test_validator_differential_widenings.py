"""Disclosed widenings and the fail-closed verdict of the differential gate."""

from validator_helpers.gate_scripts import MODULE, REPO_ROOT, load_gate
from validator_helpers.gate_scripts import holed as _holed

SCRIPT = REPO_ROOT / "scripts" / "check-validator-differential.py"
FAST = 3

check = load_gate("check_validator_differential_widenings", SCRIPT)


class TestDisclosedWidenings:
    def test_an_entry_only_absorbs_its_own_baseline_reason(self):
        """`baseline_reason` is what stops a broad payload pattern from swallowing unrelated
        regressions: every entry must carry one."""
        for entry in check.DISCLOSED_WIDENINGS:
            assert entry.get("baseline_reason"), entry
            assert entry.get("why"), entry

    def test_no_entry_keys_on_the_shared_dangerous_pattern_prefix(self):
        """Review round 1 of this gate: keying the eval/exec entry on `Dangerous pattern (`
        absorbed EVERY dangerous-pattern category - IFS evasion, interpreter smuggling, fork
        bombs - for any payload containing the word `eval`, and the corpus contains `eval `.
        An entry must name the exact pattern label."""
        for entry in check.DISCLOSED_WIDENINGS:
            reason = entry["baseline_reason"]
            assert reason != "Dangerous pattern (", entry
            if reason.startswith("Dangerous pattern ("):
                assert reason.endswith(")"), entry

    def test_no_entry_absorbs_a_large_share_of_the_corpus(self):
        """A suppression wide enough to cover a tenth of the corpus is a hole waiting for a
        reason-string rename. Measured at the time of writing: the widest is ~13%."""
        import re as _re

        corpus = check.payloads(FAST)
        for entry in check.DISCLOSED_WIDENINGS:
            matcher = _re.compile(entry["payload"])
            share = sum(1 for payload in corpus if matcher.search(payload)) / len(corpus)
            assert share < 0.15, (entry["payload"], round(share, 3))

    def test_a_disclosed_widening_does_not_hide_a_different_defect(self, tmp_path):
        """The `#` entry is disclosed only for baseline `Empty command after parsing`. A hole
        in comment handling that produces a DIFFERENT baseline verdict must still be reported:
        here `rm` is un-blocklisted, so `#\\nrm -rf /` regresses with a baseline reason the
        entry does not cover."""
        holed = _holed(tmp_path, '"rm", ', "")
        report = check.compare(MODULE, holed, FAST)
        blocked = [item for item in report["regressions"]
                   if item["baseline_reason"].startswith("Blocked command")]
        assert blocked, report["regressions"][:5]


class TestVerdictIsFailClosed:
    def test_an_exploding_validator_counts_as_reject(self):
        """An exception is not an ALLOW. It will fail the suite on its own; it must not be
        laundered into a widening here."""
        class Boom:
            def validate(self, command):
                raise RuntimeError("boom")

        assert check.verdict(Boom(), "ls") is False
