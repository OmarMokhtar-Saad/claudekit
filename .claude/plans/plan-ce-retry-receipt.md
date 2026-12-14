# Plan: retry-receipt gate (ChaosEngine VERIFY-DROPPED port)

**Status:** IMPLEMENTED 2026-12-14 (not reviewed; owner registers the hook).
**Tier:** 2 (one new hook, one test, docs; no registry or settings edit)
**Branch:** ce/retry-receipt

Files: .claude/hooks/retry-receipt-gate.py, tests/test_retry_receipt_gate.py, tests/test_structure.py, docs/HOOKS.md, .ai/HOOKS.md, README.md, AGENTS.md, CHANGELOG.md, .claude/plans/plan-ce-retry-receipt.md

## Goal
A redo/retry brief must show a fresh live-state check. Not covered by loop-detect.py (advisory, identical calls only) or reflection-gate.py (reflection receipts).

## Steps
1. Hook on Agent/Task prompts: redo verb without a receipt -> exit 2 + stderr; malformed -> exit 2.
2. Behavioral tests run the hook as a subprocess.
3. Declare it UNWIRED in test_structure until the owner registers it; docs and CHANGELOG.
