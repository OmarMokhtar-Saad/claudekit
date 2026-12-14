# Plan: Q3 Repeat-failure PDCA root-cause note (audit B2) - NO CHANGE NEEDED

Status: ready for review (verdict: no change needed; nothing to implement)
Tier: none (no edits)
Files: none

## Verdict (one paragraph)

The root-cause note that audit row B2 (`audit-chaosengine-2026-12-14.md:54`) calls missing is already enforced mechanically by the existing reflection receipt, and it is stricter than ChaosEngine's `rules/pdca_cap.py`. After two active failures, `pending_checkpoint` (`.claude/hooks/reflection.py:961-990`) raises a checkpoint: `repeated-fingerprint` (deep) when every fingerprint is identical, otherwise `second-failure` (task). While it is pending, `reflection-gate.py` `handle_pre_tool_use` (`:382-399`) denies every mutation and every unchanged test rerun with exit 2 (`deny`, `:96-100`). Only reads, the receipt CLI and the receipt inbox write stay open. The block is on the PreToolUse blocking tier (`dispatch-registry.json:49,56-`) and is off only under `ECC_HOOK_PROFILE=minimal` (`reflection-gate.py:103-104`). The block clears only when `record_receipt` (`reflection.py:1021-1090`) accepts a file artifact (`inbox-<session-key>.json`). That artifact has a closed field set (`RECEIPT_FIELDS`, `:102-106`) and is checked as follows:
- Session token (HMAC).
- `trigger` must equal the pending checkpoint's trigger.
- `failureFingerprints` must equal the checkpoint's list exactly.
- `approachesCompared` needs at least 2 entries.
- `_safe_text` checks on every text field: one line, at most 240 characters, no secret or credential shapes.
- `proofOutcome` is rejected if it is a placeholder such as "pending" or "tbd".

`receipt_clears` (`:926-937`) binds the receipt to the exact active failure set by digest, so a stale or forged receipt does not clear. It is not "only a receipt": it is a validated structured note.

## Field mapping to the ChaosEngine note (`NOTE_REQUIRED_KEYS = stage, failures, hypothesis, evidence, plan`)

| CE key | claudekit receipt field | Checked how |
|---|---|---|
| stage | `failureFingerprints` (fingerprint hashes phase, target, class, platform, invariant, head: `reflection.py:640-663`) | exact match to the active set |
| failures | `failureFingerprints` + `trigger` | exact match; trigger must equal the pending checkpoint's |
| hypothesis | `failedAssumption` | required, `_safe_text` |
| evidence | `proofCommandOrCheck` + `proofOutcome` | required; placeholder outcomes refused |
| plan | `chosenExperiment` + `approachesCompared` (>=2) | required, `_safe_text` |

Existing behavioural coverage runs the real hook: `tests/test_reflection_gate.py:107` (`test_mutation_is_blocked_while_a_checkpoint_is_pending`), `:304` (fail-closed on an unparsable payload), and `tests/test_reflection_ledger.py:207,215` (second-failure and repeated-fingerprint derivation) plus the receipt-refusal cases around `:244-372`.

## Residual differences (deliberately NOT planned; owner may overrule)

1. Scope is session plus fingerprint, not a named "stage". The fingerprint is finer-grained than a stage label, and the trigger fires at any two active failures, so it is wider than CE (CE fires on two failures of the same stage). Adding a stage key would only duplicate the fingerprint.
2. The note lives in the per-user reflection ledger, not a committed repo file such as `.chaos-engine-state/repeat-failure-pdca/<stage>.json`. This is intentional: the receipt is HMAC-bound to a session and a failure set, and a repo-visible note could not be.
3. CE's "chained-fix-after-fail" and "budget-overrun" triggers are not mirrored. The first is covered by the mutation block itself. Budget overrun belongs to a different row (budget and context), not B2.
4. CE blocks only the push; claudekit blocks all mutation, which is stricter.

## Agreed rules checked

Rule ids from `ck decide match` were not queried because no change is proposed. No active rule is touched: the plan edits no file and supersedes nothing.

## Validation of this verdict (already done in Phase 0, read-only)

Cited line ranges were read in the worktree on 2026-12-14. No test run was needed because no code changes.

## Rollback

None. No files change, so there is no `changelog.d` fragment, no `tests/gate_red_cases.py` PROOFS edit and no `gen-docs.py` run.

## Owner decision (optional)

If the owner still wants a repo-committed per-stage note as a second artifact, that is a new feature, not a gap fix. It would need its own Tier 3 plan covering `reflection.py` (about 1,300 lines, over the 300-line source limit, so a split first), the `PROOFS` entry and `changelog.d`. Recommended: close B2 as already covered, and update the audit row from PARTIAL to DONE with the citations above.
