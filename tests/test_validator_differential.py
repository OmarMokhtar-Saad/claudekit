"""The differential gate must FAIL on a holed validator, or it is decoration.

`scripts/check-validator-differential.py` exists because three consecutive review rounds each
found a fail-open in `command_validator.py` that reading the diff had missed, and because two
of those fail-opens were introduced by the fix for the previous one. A gate for that class is
worthless unless it has been shown to fire, so these tests build deliberately holed modules and
assert the gate reports them - the same discipline the validator's own matrix is held to.
"""

import pytest
from validator_helpers.gate_scripts import MODULE, REPO_ROOT, load_gate
from validator_helpers.gate_scripts import holed as _holed
from validator_tree_helpers import mutated_validator, replace_span

SCRIPT = REPO_ROOT / "scripts" / "check-validator-differential.py"

# Corpus size for the tests. This was 2 (441 payloads) until the gate's own mutation test
# refuted the comment above it: the newline bypass needs THREE tokens to express
# (`ls ` + `\n` + `rm -rf /`), so a length-2 corpus reported the reintroduced bypass as PASS.
# The gate caught the defect in its own test harness on the first run, which is the argument
# for having it. 9,702 payloads, still under a second per comparison.
FAST = 3
FAST = 3

check = load_gate("check_validator_differential", SCRIPT)


class TestTheGateBinds:
    def test_a_removed_blocklist_entry_is_reported(self, tmp_path):
        """The simplest possible protection loss: `rm` stops being blocklisted."""
        holed = _holed(tmp_path, '"rm", ', "")
        report = check.compare(MODULE, holed, FAST)
        assert report["status"] == "fail", report
        assert report["regression_count"] > 0
        payloads = {item["payload"] for item in report["regressions"]}
        assert any("rm" in payload for payload in payloads), sorted(payloads)[:5]
        # Unsafe mode is where this module's bypasses were actually exploitable, and it is the
        # only mode a removed blocklist entry regresses in: safe mode still rejects `rm` as
        # unallowlisted. Asserting False is present keeps a refactor that stops sweeping
        # safe_mode=False from leaving this green.
        assert False in {item["safe_mode"] for item in report["regressions"]}

    def test_the_newline_bypass_is_reported_if_reintroduced(self, tmp_path):
        """The defect this module was built around: if the per-line split is removed, every
        `first\\nblocked` payload flips back to ALLOW and the gate must say so."""
        # The bare loop line also appears in `_all_heads_are_project_tools` (2026-09-19).
        # validate() wraps its argument in _strip_quoted_heredoc_bodies() (2026-09-20), which
        # is what makes this spelling unique; the mutant drops the split, not the stripping,
        # so what is measured stays the newline bypass alone.
        holed = _holed(
            tmp_path,
            "for line in _split_unquoted_newlines(_strip_quoted_heredoc_bodies(command)):",
            "for line in [_strip_quoted_heredoc_bodies(command)]:",
        )
        report = check.compare(MODULE, holed, FAST)
        assert report["status"] == "fail", report

    def test_an_identical_module_passes(self, tmp_path):
        """No change, no regressions - the gate must not cry wolf on a no-op diff."""
        same = mutated_validator(tmp_path, lambda files: None)
        report = check.compare(MODULE, same, FAST)
        assert report["status"] == "pass", report["regressions"][:3]
        assert report["regression_count"] == 0


class TestTheCorpusReachesTheProtections:
    """Review measured the combinatorial corpus reaching 3 of 27 blocklisted commands and 1 of
    17 dangerous patterns: replacing the whole blocklist with two entries, and emptying
    DANGEROUS_PATTERNS outright, were both reported as a clean PASS. Combinatorics over an
    alphabet do not produce `/etc/`, `dd`, or a fork bomb. The corpus is now seeded, and these
    tests are what stop the seed falling behind the module."""

    def _module(self):
        return check._load("cv_for_probe_check", MODULE)

    def test_every_dangerous_pattern_has_a_probe(self):
        """Adding a DANGEROUS_PATTERNS entry without a probe means the gate cannot see it
        deleted again. Fails on the new pattern, by name."""
        module = self._module()
        validator = module.CommandValidator(safe_mode=False)
        reached = set()
        for probe in check.PATTERN_PROBES:
            ok, reason = validator.validate(probe)
            if not ok and reason.startswith("Dangerous pattern ("):
                reached.add(reason[len("Dangerous pattern ("):-1])
        labels = {label for _, label in module.DANGEROUS_PATTERNS}
        assert labels - reached == set(), sorted(labels - reached)

    def test_a_baseline_without_a_blocklist_is_refused_not_silently_narrowed(self):
        """Probing only the 17 pattern triggers because the attribute was renamed is the C1
        blind spot again. It must be loud."""
        class NoBlocklist:
            pass

        with pytest.raises(RuntimeError, match="no BLOCKLIST"):
            check.protection_probes(NoBlocklist())

    def test_every_blocklisted_command_is_probed(self):
        module = self._module()
        probes = set(check.protection_probes(module))
        missing = [command for command in module.BLOCKLIST if f"{command} x" not in probes]
        assert not missing, sorted(missing)

    def test_gutting_the_blocklist_is_reported(self, tmp_path):
        module = self._module()
        holed = mutated_validator(tmp_path, lambda files: replace_span(
            files, "BLOCKLIST = {", "}", 'BLOCKLIST = {"rm", "sudo"}'))
        report = check.compare(MODULE, holed, FAST)
        assert report["status"] == "fail", report
        assert len(module.BLOCKLIST) > 20  # the mutant deletes most of it

    def test_emptying_the_dangerous_patterns_is_reported(self, tmp_path):
        holed = mutated_validator(tmp_path, lambda files: replace_span(
            files, "DANGEROUS_PATTERNS = [", "\n]", "DANGEROUS_PATTERNS = []"))
        report = check.compare(MODULE, holed, FAST)
        assert report["status"] == "fail", report
