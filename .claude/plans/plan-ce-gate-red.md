# Plan: gate proven red helper and meta-test

Tier: 2 (tests only)
Files: tests/gate_red_proof.py, tests/gate_red_cases.py, tests/test_gate_proven_red.py, CHANGELOG.md, .claude/plans/plan-ce-gate-red.md, .claude/plans/INDEX.md

## Status / next step

- Status: implemented. Next step: PR.
- Open owner decisions: none.

## Overview

Ported from ChaosEngine L74. Every registered blocking hook must exit 2 with a reason on a known-bad fixture, or be allow-listed (shrink-only) with a reason. Existing `test_hook_behavioral_coverage.py` only checks a test names the hook, not that it blocks.
