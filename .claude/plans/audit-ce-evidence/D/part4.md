
---
# ROUND 2 FINAL SUMMARY (stopped at coordinator's turn limit)
Replay base: <root>/fresh (git archive 510331b2, claudekit.__file__ under <root>/fresh/src). "Replayed" below = reproduced there.

## Per-PR coverage (round 2)
| PR | Status |
|---|---|
| #110 doctor --json/ids | D1, D2, D3 replayed; mutation row 5 -> gap D11 |
| #119 install lock, atomic_io, fleet-sync CRLF | lock mutation rows 2-3 done; atomic_io / fleet-sync tests started (batch2: rootdir <root>/fresh, no failure at stop, final line NOT captured); fleet-sync CRLF behaviour NOT probed |
| #131 sweep-failure branch | not forced (rm failure) |
| #105 prereg | D4, D5 replayed; `--prereg` live run and `--prereg-verify` tamper cases NOT run (`--prereg` needs a live claude run: run-evals.py:122 refuses --replay) |
| #125 / #132 splits | read only; eval test files not re-run |
| #135 cassettes replay | NOT run |
| #145 `--k` | mutation row 4 RED; D6 replayed (function level) |
| #127 adapt | test_adapt.py started in batch1, final line not captured; no behaviour probe |
| #144 changelog | behaviour matrix run (see part3): no bug, D14 low |
| #143 plan index | `--check` rc=0; D13 replayed from a clone |
| #156 src-no-test | behaviour matrix run; D12 replayed; its 4 test files started in batch1, not captured |
| #101 tiers | prompt/doc-only; test file started (23 dots, no failure at stop); no behaviour probe |

## Mutation table (all on <root>/fresh, rootdir proven, restored)
| Row | Result |
|---|---|
| 1 canary `_pid_alive` | red (round 1) |
| 2 sweep glob | red (1 failed) |
| 3 `_old` `+1`->`+0` | green but equivalent on macOS BSD find; `_old`=true -> red (2 failed) |
| 4 `--k` row | red (1 failed test_forwards_k) |
| 5 `_disambiguate` | GREEN, 15 passed: gap D11 |

## Confirmed findings (all replayed from <root>/fresh unless noted)
D1 medium doctor summary vs checks[] mismatch (main.py:889-892); D2 medium doctor traceback on wrong-typed/non-UTF-8 config (main.py:804,886-889); D3 low-medium fix_next "ck update" loops; D4 low-medium NaN threshold locked; D5 low unbounded sample_size; D6 low k>trials inconsistent pass@k/pass^k (evalgrade.py:18-32; function level + dry-run accepted, no live run); D7 low `--only` IndexError (run-evals.py ~138); D11 gap medium `_disambiguate` untested (doctor_report.py:82); D12 medium src-no-test misses quoted (non-ASCII) names (review-risk.py:60-63); D13 low INDEX.md tracked though gitignored/stale (replayed from a clone of 510331b2, <root>/clone); D14 low changelog release drops file mode (replayed in <root>/cl).
## Not replayed (carry as unconfirmed): D8 SIGQUIT leaves lock+staging, D9 wrong pid in refuse message, D10 pid reuse (round 1 only).
## Dropped
- `A.md` passes changelog --check (macOS case-insensitive overwrite, test artefact).
- Mutation `-mmin +0` "gap" (equivalent mutant on macOS).
- Round-1 "known-open takeover leftover" not reproduced.
## Known: takeover-mutex leftover (not reproduced), eval prereg not tamper-proof (documented).
## Suspected: test_install_signals.py timeout (not run); GNU find `-mmin +0` may survive tests; `ck doctor --strict` fails on fresh standard install; NaN primary metric never flagged in `_verdict_mismatches`; `ck update` keeps corrupted config; all timeouts under load ~300.
## Remaining
1. `--prereg` live + `--prereg-verify` tamper matrix; 2. #135 `--replay` and `--trials 2 --k 3` live; 3. #119 fleet-sync CRLF + atomic_io behaviour; 4. #127 adapt behaviour; 5. capture final lines of <root>/run-batch1.log and run-batch2.log (still running at stop); 6. replay D8-D10; 7. #131 sweep-failure branch; 8. cross-feature latency.
Tooling: <root>/pt.sh (pytest, needs PYTHONUSERBASE read-only), <root>/mut.sh (mutation), <root>/t156.sh, t156b.sh, t144.sh.
