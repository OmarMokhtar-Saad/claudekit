

# ROUND 3 (third agent; stopped at coordinator's turn limit)
Isolation: PYTHONPATH=<root>/fresh/src; claudekit.__file__ = <root>/fresh/src/claudekit/__init__.py (printed). Scripts/outputs in <root>/r3. Eval runs used a stub CK_CLAUDE_BIN (<root>/r3/lab/stub.py, zero calls to a real model, marker counts shown). Deviation: one stray write to /tmp/null (typo for /dev/null), removed.

## Coverage (round 3)
| Item | Status |
|---|---|
| 1 `--prereg` live | TESTED (stub model): lock rc=0, run rc=0, block CONFIRMED, "no integrity flags" (r3/re.sh, r3/tamper.sh) |
| 1 `--prereg-verify` tamper | TESTED: baseline rc=0; record threshold edited -> RECORD_TAMPERED+SPEC_CHANGED rc=3; report spec edited -> SPEC_CHANGED rc=3; verdict flipped -> VERDICT_MISMATCH rc=3; missing record -> rc=2 (generic message, no path); record_path `../x` and `/etc/hosts` -> "outside PREREG_DIR" rc=2; garbage/no-prereg/no-value -> rc=2. NaN: see D15, D16. Eval definition edited after run: 0 flags, rc=0 (documented: verify never emits DEFINITIONS_CHANGED, evalprereg.py:162) |
| 2 #135 `--replay` | TESTED: D17 (all 6 cassettes stale at HEAD), D18 (replay ignores trials/k, empty JSON). On a copy with operations/scripts reverted to the #149 tree: 6/6 pass, 0 stub calls; prompt edit -> STALE(agent_prompt); tampered response -> checks fail; `--inject refusal` all rejected |
| 3 #119 atomic_io | TESTED (r3/atomic_t.py): CRLF kept, symlink written through, dangling link created, missing dir -> clear OSError, read-only dir -> PermissionError, content kept, no .tmp leftovers; modes 0644/0600/existing kept (setuid kept); 8 procs x 25 locked_update = 200 exactly; busy lock -> TimeoutError; fn raising leaves file intact. Lock squat (symlink / unreadable ck-lock-*) -> OSError (D20) |
| 3 #119 fleet-sync CRLF | TESTED at function level (r3/fleet_t.py): CRLF settings and CRLF code-reviewer.md stay CRLF, idempotent second pass. Whole `fleet-sync.py` NOT run (hard-coded fleet paths). D19 |
| 4 #127 adapt | PARTIAL: public names of old adapt.py vs new package compared (only private helpers/imports lost, no in-repo consumer); `ck adapt` live on a copy of an installed project rc=0, 2nd run rc=0, tree hash identical (r3/adapt_run.sh). NOT tested: CRLF CLAUDE.project.md, non-UTF-8 config, symlinks (turn limit). Observation: 2nd run prints "claude.project.md done - replaced" although bytes are unchanged |
| 5 #131 sweep-failure branch | NOT TESTED (turn limit) |
| 6 D8-D10 replay | NOT TESTED (turn limit); stay unconfirmed |
| 7 run-batch1.log | final lines appended below; the run was still going at 13:18 (install.sh pytest children from E/ and D/fresh alive, load avg ~500), not killed |

## New findings
### D15 [bug, low] `--prereg-verify` accepts a NaN claimed value
- File: evalprereg_eval.py:125-127 (`abs(entry.get("value", 0.0) - value) > 1e-9` is False for NaN).
- Repro: set prereg.models.opus.pass_pow_k.value = NaN in a report, `re.sh --prereg-verify repA.json` -> `0 integrity flag(s)` rc=0 (Infinity and -Infinity are flagged, rc=3).
- Fix: `not math.isfinite(v)` or `not abs(...) <= 1e-9` (NaN-safe comparison).

### D16 [bug, medium] D4 extended: a NaN-threshold record makes every honest run NOT_CONFIRMED and fails its own verification
- Repro: lock spec with `"threshold":NaN` (accepted, rc=0), run `--prereg` (stub, all pass): verdict NOT_CONFIRMED with value 1.000; `--prereg-verify` on the unmodified report -> `FLAG SPEC_CHANGED threshold`, rc=3 (diff_spec, evalprereg_eval.py:103-104, NaN != NaN).
- Fix: reject non-finite thresholds in validate_spec (evalprereg.py:45 `_is_number` + `math.isfinite`) and use `json.load(parse_constant=...)` that raises.

### D17 [bug, medium] All 6 committed cassettes are STALE at 510331b2; `--replay` exits 1 (0/6); CI step is advisory so nothing notices
- Repro: `run-evals.py --replay` -> every eval "cassette is STALE ... (operations_scripts)", rc=1, 0 stub calls. Same on a real clone of 510331b2.
- Cause (proved by digesting `.claude/operations/scripts` at each commit, r3/bisect.sh): stored digest matches 031c72b9 (#149) and no later tree; c512f79e (#156 src-no-test.py) and 35619534 (#164) changed it. The #135 re-record was already undone by #149/#156.
- Why unseen: ci.yml:335-338 `continue-on-error: true`; no test asserts the committed cassettes match `fingerprint()`.
- Fix: re-record; add a pytest that compares stored fingerprint to `fingerprint(defn)` (no API needed); consider fingerprinting only the scripts an eval's allowed_tools can run.

### D18 [bug, low] `--replay` silently ignores `--trials`/`--k`, and `--replay --json` emits `{"evals": [], "models": {}}`
- File: run-evals.py:~200-215 (stats appended only on the live branch). `--replay --trials 2 --k 3` -> same cost $1.36 and 6/6 as plain; `--replay --json` rc=0 with empty evals. `--prereg` refuses `--replay`; nothing else does.
- Fix: reject trials/k with replay (rc 2) and build stats or drop the JSON keys.

### D19 [bug, medium-low] fleet-sync carry helpers raise on a non-UTF-8 file
- File: fleet_sync_carry.py:49-82 (carry_routing_lines) and :83-150 (carry_autocompact_window, dry path catches only FileNotFoundError; live path only TimeoutError/OSError). UnicodeDecodeError is a ValueError, so uncaught.
- Repro (r3/fleet_t.py): settings.json `{"a":"\xff"}` -> RAISED UnicodeDecodeError, dry and live; code-reviewer.md with a stray 0xff -> same. fleet-sync.py:92 and :186 call them with no try, so one bad repo aborts the whole sync mid-way, no report.
- Fix: catch ValueError and return ("skipped", ...). Minor: mixed-ending files get one LF insert (`{\n` first line) and a lone-CR file gets an LF.

### D20 [enhancement, low] atomic_io lock file is a predictable, shared name in the temp dir
- File: atomic_io.py:76-81. `ck-lock-<sha256(realpath)[:16]>` with no uid (deliberate, comment says so). A symlink or another user's 0600 file at that name makes `locked_update` raise OSError (tested with a symlink and mode-000 stand-in); fleet-sync reports it as "not updated". Multi-user hosts only.

## Updated untested list
#131 sweep-failure branch; D8-D10 replay; adapt CRLF/non-UTF-8/symlink; whole `fleet-sync.py` run; install.sh signal pytest result (still running); cross-feature latency.
