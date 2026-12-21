# Area D audit: install, doctor, CLI, eval, release plumbing (commit 510331b2)

Stopped at the coordinator's turn limit. Scratch root: /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
Code copy: <root>/src (git archive 510331b2 + own .git). HOME=<root>/home. Wrapper: <root>/ck.sh.

## Isolation statement (claudekit.__file__)
- A global claudekit install points at the real checkout: `python3 -c "import claudekit"` from `/` prints /Users/omarmokhtar/IdeaProjects/claudekit/src/claudekit/__init__.py. /usr/bin/python3 (3.9, the only python with pytest) does the same.
- ck.sh sets PYTHONPATH=<root>/src/src: `claudekit.__file__` = <root>/src/src/claudekit/__init__.py. PROVEN. All doctor / eval / prereg `ck` runs below are under <root>.
- pytest: tests/conftest.py:34-35 inserts the repo's src dir into sys.path[0], so in-process imports are under <root>. Subprocesses spawned by tests without PYTHONPATH may import the REAL checkout: for those, isolation is UNPROVEN.
- Canary mutant is in install.sh (bash, run from <root>/src by the test): isolation fine for the mutation itself.
- Direct scripts (run-evals.py, install.sh) import only sibling files: under <root>.
- No `--version` or doctor check printed a path from the real checkout. Not independently verified for every spawned python3 inside install.sh.
- Deviation: one stray write to /tmp/null (my typo for /dev/null, install banner text). Removed.

## Coverage table
| PR | Status |
|---|---|
| #110 ck doctor --json, doctor ids, safe staging | tested: step 1 (4 profile installs + doctor), step 2 (15-case doctor matrix, JSON validity, ids unique/stable across profiles), step 5 (docs/cli.md fields). Tests run, see below. |
| #119 install lock takeover, atomic writes, fleet-sync CRLF, doctor ids | install lock/takeover/sweep tested (steps 1-2). atomic_io, fleet-sync CRLF: not tested: turn limit |
| #131 lock winner stays alive when sweep fails | tested via lock matrix (cases A-J) + signals; the sweep-failure branch itself (rm fails) not forced: not tested: turn limit |
| #105 eval prereg lock + goalpost flags | tested: step 2 (lock matrix: NaN, Infinity, huge int, unicode, surrogate, empty, array, dir, duplicate). `--prereg` live run and `--prereg-verify` tamper cases: not tested: turn limit |
| #125 run-evals split | tested by running eval test files (in progress at stop, 72% green, see Remaining); re-export surface read, no behavioural probe |
| #132 evalprereg split | read only (evalprereg.py / evalprereg_eval.py); covered by eval test files in progress |
| #135 cassettes re-recorded | not tested: turn limit (`--replay` not run) |
| #145 `ck eval --k` forwarding | tested: step 2/5. `--k 2`, `--k 0` (rc 2), `--k abc` (argparse rc 2), `--trials 2 --k 3` accepted. Forwarding verified at main.py:2340-2346 and via exit codes from run-evals' own validation. |
| #127 adapt package split | not tested: turn limit (tests/test_adapt.py passed in the 302-test run) |
| #144 changelog fragments | not tested: turn limit (tests/test_changelog_*.py passed in the 302-test run) |
| #143 plan index | not tested: turn limit (tests/test_plan_index.py passed in the 302-test run) |
| #156 src-without-test pre-push | not tested: turn limit (test_src_no_test*.py and test_hook_latency.py not run) |
| #101 test-depth tiers | not tested: turn limit (tests/test_test_depth_by_tier.py passed in the 302-test run) |

Test runs (unmutated tree, /usr/bin/python3 3.9, rootdir <root>/src):
- doctor_*, io_doctor_residuals, changelog_*, plan_index, test_depth_by_tier, adapt: `302 passed in 284.76s`. This was run with `-q`, so the rootdir line was not printed for that run (invalid by the brief's rule; the canary run below does show it).
- eval files (10 files): started, was at 72%, all dots, no failure at stop. Final line not captured.
- test_install_lock.py: `3 passed in 36.25s`, rootdir <root>/src (after restore).
- Not run: test_install_signals.py (reserved for the main session), test_install.py, test_install_lock_stale/sweep, test_src_no_test*, test_hook_latency.

## Mutation target table
| Guard file:line | Mutation | Test files (grep) | Result |
|---|---|---|---|
| install.sh `_pid_alive` kill -0 line (~line 180) | `sed -i 's|^    kill -0 "\$1" 2>/dev/null \&\& return 0|    return 1|' install.sh` | tests/test_install_lock.py | CANARY RED: `rootdir: <root>/src`, `1 failed` (test_second_concurrent_install_is_refused). Restored with git checkout; rerun `3 passed in 36.25s`. |
| install.sh sweep loop (~line 259) | drop `.claude.install.lock.takeover*` from the glob | test_install_lock_sweep.py | not run: turn limit |
| install.sh `_old` age floor (~line 183) | `-mmin +1` to `-mmin +0` | test_install_lock_stale.py | not run: turn limit |
| main.py:2340-2346 `--k` row | remove `("--k","k")` | test_eval_cli_forwarding.py | not run: turn limit |
| doctor_report.py check_id `_disambiguate` | skip suffixing | test_doctor_json_ids.py | not run: turn limit |

The canary is red, so the harness works. Only the canary was proven; every other row is NOT proven, and no valid green mutant (gap) was found.

## Findings
Repro status for all: observed on the unmodified first archive copy of 510331b2 (canary restored before the later runs). Re-run from a second fresh archive copy: NOT done (turn limit). Treat as unconfirmed until replayed.
Common setup for repros: `R=<root>; mkdir -p $R/src && git -C /Users/omarmokhtar/IdeaProjects/claudekit-audit-ce archive 510331b2 | tar -x -C $R/src`, then install into a temp project: `HOME=$R/home bash $R/src/install.sh $R/proj --yes`, and use `$R/ck.sh` (sets PYTHONPATH=$R/src/src).

### D1 [bug, medium] doctor --json drops the three `config.json: ... not configured` warnings from `checks[]` but counts them in `summary`
- File: src/claudekit/cli/main.py:889-892 (`warn(...)` + `checks_warned += 1`, no `check()` record).
- Repro: `$R/ck.sh doctor $R/proj --json | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['summary'],len(d['checks']),[c['id'] for c in d['checks'] if c['status']=='warn'])"` on a standard install.
- Observed: `summary` warned=4, applicable=31, but `checks` has 28 entries and exactly 1 warn (`hooks-config-json-matches-config-schema-json`). The other 3 warnings exist only in `log[]`. A `--strict --json` exit 1 can therefore be caused by warnings that have no `checks[]` row and no `fix_next`, contradicting docs/cli.md ("one fix-next per failing check"; counts match).
- Fix: route them through `check(name, "warn", hint, fix_cmd=...)`.

### D2 [bug, medium] `ck doctor` crashes with a traceback (no verdict line) on a wrong-typed or non-UTF-8 config
- File: src/claudekit/cli/main.py:886-889 (config.json: `data.get` on a list / `project.get` on a list), main.py:804 (`settings.read_text()` non-UTF-8), main.py:886 (config.json non-UTF-8). Only `json.JSONDecodeError` is caught.
- Repro: copy an installed project; `echo '[]' > .claude/hooks/config.json`; `$R/ck.sh doctor .` -> `AttributeError: 'list' object has no attribute 'get'`, rc=1, stdout ends at "Hooks can import claudekit", no verdict line. Same for `{"project":[]}`. `printf '\xff\xfe\x00bad' > .claude/settings.json` -> `UnicodeDecodeError`.
- `--json` mode returns `checks: []` and verdict "doctor failed: ..." (valid JSON, rc=1), so JSON is degraded, human mode is the crash.
- Doctor exists to diagnose broken installs, so this is the worst place to crash. Fix: catch (OSError, UnicodeDecodeError, AttributeError, TypeError) next to the JSONDecodeError handler, and add an isinstance(dict) guard; report a failing check.

### D3 [bug, low-medium] `fix_next` / `next` = `ck update` does not fix the failures it is attached to
- File: src/claudekit/cli/doctor_report.py:47-48 (fallback table), docs/cli.md:58.
- Repro: in a copy of a standard install, break one file each: invalid JSON in .claude/settings.json; invalid JSON in .claude/hooks/config.json; empty .claude/profiles/strict/profile.json. `doctor --json` gives `fix_next: "ck update"` for each. Then `$R/ck.sh update --yes` (CLAUDEKIT_HOME=$R/src).
- Observed: settings.json: `update` rc=1 ("install_overrides: project settings.json is not a JSON object ... Fix or remove it, then re-run"); config.json and profile.json: `update` rc=0 but the same check still fails (locally modified files are kept by default). The advertised next step loops.
- Fix: map these to explicit hints or `ck update --force`, or give the invalid-JSON checks a `fix_cmd`.
- Also: human verdict says "next: fix the first [✗] line above" while `next` in JSON says `ck update` for the same state. Not a bug, but inconsistent.

### D4 [gap, low-medium] prereg spec accepts NaN / Infinity thresholds; locked record is not strict JSON
- File: scripts/evalprereg.py (`_is_number` accepts floats, including nan/inf; validate_spec threshold check).
- Repro: spec JSON with `"threshold":NaN` -> `CK_EVAL_PREREG=$R/p python3 $R/src/scripts/run-evals.py --prereg-lock nan.json` -> rc=0, `locked ... sha256:...`; the record contains `"threshold": NaN`.
- Consequence: every comparison with NaN is False, so the hypothesis can never be CONFIRMED; Infinity likewise for gte; and `--json` output / the record contain bare NaN, which strict JSON parsers reject.
- Fix: reject non-finite thresholds (`math.isfinite`).

### D5 [gap, low] `sample_size` has no upper bound
- Repro: `"sample_size":1000000000000000000000000000000` -> locked, rc=0. `1e5` (float) is rejected.
- Fix: cap, or at least warn when sample_size is far above the cost cap.

### D6 [bug, low] `--k` greater than `--trials` is inconsistent between pass@k and pass^k
- File: scripts/evalgrade.py:18-32 (`pass_at_k` clamps `k=min(k,n)`; `pass_pow_k` uses raw `k`), scripts/run-evals.py:158-161 (k only checked >= 1).
- Repro: `ck eval --dry-run --trials 2 --k 3` is accepted (rc=0). In a live run `eval_stats(...,k=3)` with n=2 reports `k: 3`, `pass_at_k` computed with k=2, and `pass_pow_k=(c/n)**3`. Only the code was read; no live or unit run executed.
- Fix: reject or clamp `k > trials` once, up front, in main().

### D7 [bug, low] `run-evals.py --only` / `--idle-timeout` etc. as the last argv element
- Repro: `python3 scripts/run-evals.py --only` -> `argv[argv.index("--only")+1]` IndexError (run-evals.py:~138). Not run (read from code); `ck eval` always passes a value so it is only reachable by calling the script directly. Counts as suspected until run.

### D8 [enhancement, low] SIGQUIT (and SIGKILL) leave `.claude.install.lock` and `.claude.staging.<pid>`
- File: install.sh:154-157 traps ERR, INT, TERM only; EXIT trap does not run on SIGQUIT.
- Repro (python launcher with SIG_DFL, because a bash `&` job inherits SIGINT/SIGQUIT ignored, which gave false INT results): SIGQUIT mid-install -> rc -3, leftovers `.claude.install.lock` and `.claude.staging.32077`; USER_FILE intact. The next install sweeps both (verified for SIGKILL: rc=0, no leftovers). INT -> rc 130 clean; TERM -> rc 143 clean; HUP -> rc 129 clean.
- Fix: add QUIT (and HUP) to the trap list; low value, because the sweep recovers.

### D9 [enhancement, low] Refuse message names the wrong pid when the takeover mutex is held
- File: install.sh:~214-217. Lock holder dead (999999), takeover mutex held by a live pid: message says "(pid 999999)", the dead one; the blocker is the takeover pid. Repro: lock matrix case G.
- Fix: pass `$tpid` to `_refuse_lock` there.

### D10 [enhancement, low] Stale lock with a reused pid is a permanent refuse
- `_pid_alive` (install.sh:~180-182) only checks liveness, not identity or start time. A lock left by a killed install whose pid is later reused by any process stays "alive" until manually removed. Not run (cannot force pid reuse deterministically). Docs/cli.md:30-33 documents the manual `rm -rf`.

## Known-open (still observed)
- Takeover-mutex leftover `.claude.install.lock.takeover`: in case G (live takeover holder) it remains by design; with a dead taker (case F) and with a stale one (case E) it was swept. So the known "leftover" item was NOT reproduced in these cases. A leftover after a crash between mkdir and cleanup was not forced.
- Eval prereg "not tamper-proof": record hash is self-computed (documented in evals/prereg/README.md); not re-probed.

## Suspected (no settled repro)
- test_install_signals.py 30 s timeout: not run (main session times it).
- Load average was ~350 during the run; a 302-test file set took 285 s. Any slow or timing-sensitive test would be affected, so no timeouts are recorded as findings.
- `ck doctor --strict` fails on every fresh standard install (3 unconfigured *_cmd warnings + missing optional jsonschema), while CLAUDE.md lists it as the installed-tree gate. Possibly by design; documented only as a warning exit.
- evalprereg `_verdict_mismatches` with a NaN value: `abs(NaN - v) > 1e-9` is False, so a NaN primary metric is never flagged. Read only.
- `ck update` over a corrupted profile.json / config.json keeps the broken file (see D3).

## Remaining (not done)
1. Replay each finding from a second fresh archive copy.
2. Mutation rows 2-5 (sweep glob, `_old`, `--k` forwarding, `_disambiguate`).
3. Eval test run result (was 72% green, 10 files) and test_install_*, test_src_no_test*, test_hook_latency, install_signals.
4. #156 src-no-test pre-push behaviour matrix, #143 plan index, #144 changelog `--check` / `--release`, #127 adapt, #101 tiers, #135 cassette replay, #119 atomic_io / fleet-sync CRLF.
5. Cross-feature latency / advisory timeout (method step 4) and `--prereg` live + `--prereg-verify` tamper matrix.

---
# ROUND 2 (second agent, fresh copy <root>/fresh = git archive 510331b2 + own .git; wrapper <root>/ckf.sh)
Isolation: PYTHONPATH=<root>/fresh/src; `python3 -c "import claudekit;print(claudekit.__file__)"` -> <root>/fresh/src/claudekit/__init__.py (python3 here is 3.14.7; /usr/bin/python3 3.9 used for pytest). Fresh install: HOME=<root>/home, project <root>/pf (rc=0).
## D1-D10 replay from <root>/fresh
- D1 CONFIRMED: `doctor --json` summary {'applicable': 31, 'warned': 4, 'passed': 27} but len(checks)=28 and only 1 warn in checks[] (3 config.json "not configured" warns have no record).
- D2 CONFIRMED: config.json=`[]` -> rc=1 `AttributeError: 'list' object has no attribute 'get'`; `{"project":[]}` same; non-UTF-8 settings.json -> rc=1 `UnicodeDecodeError`. No verdict line.
- D3 CONFIRMED: broken hooks/config.json + empty strict/profile.json -> doctor fix_next "ck update"; `CLAUDEKIT_HOME=<root>/fresh ckf.sh update --yes <proj>` rc=0 "2 locally-modified managed files will be kept", doctor still failed=2. Invalid settings.json: update rc=1 "Installation failed".
- D4 CONFIRMED: `--prereg-lock` threshold NaN -> `locked ...sha256`, record has `"threshold": NaN`.
- D5 CONFIRMED: sample_size 10**30 -> locked rc=0.
- D6 CONFIRMED at function level (+ `--dry-run --trials 2 --k 3` rc=0): eval_stats(n=2,c=1,k=3) -> k:3, pass_at_k=1.0 (clamped to 2), pass_pow_k=0.125 (cubed; k=2 gives 0.25).
- D7 CONFIRMED: `run-evals.py --only` -> IndexError traceback rc=1 (direct script only).

## Mutation table, rows 2-5 (<root>/fresh, tool: <root>/mut.sh, tests via <root>/pt.sh; every run shows rootdir <root>/fresh and a non-zero count; each restored with `git checkout -- <file>` and __pycache__ removed)
Test runs need `PYTHONUSERBASE=/Users/omarmokhtar/Library/Python/3.9` (read only) because HOME=<root>/home hides the user-site pytest; claudekit.__file__ under pytest = <root>/fresh/src/claudekit/__init__.py (proven).
Baseline (unmutated): tests/test_install_lock_sweep.py + test_install_lock_stale.py = `10 passed in 43.90s`.
| Row | Mutation | Test files | Result |
|---|---|---|---|
| 2 sweep glob install.sh:260 | `.claude.install.lock.takeover*` -> `.claude.install.lock.NOPE*` | test_install_lock_sweep.py | RED: `1 failed` test_winner_installs_when_a_loser_refills_the_mutex_during_the_sweep (only 1 test guards it) |
| 3a `_old` install.sh:184 | `-mmin +1` -> `-mmin +0` | test_install_lock_stale.py | GREEN `9 passed`. EQUIVALENT MUTANT on macOS: BSD `find -mmin +0` on a 2 s old dir returns 0 matches (truncating minutes). Not a gap here; on GNU find `+0` matches any age > 0 and the suite might not catch it: suspected, not run. |
| 3b `_old` body install.sh:184 | whole test replaced by `true` | test_install_lock_stale.py | RED `2 failed`: test_fresh_empty_pid_lock_is_still_refused, test_pidless_lock_that_turns_fresh_under_the_mutex_is_not_stolen. Age floor IS guarded. |
| 4 `--k` row main.py:2340 | drop `("--k", "k")` | test_eval_cli_forwarding.py | RED `1 failed, 7 passed` test_forwards_k |
| 5 `_disambiguate` doctor_report.py:82 | `c["id"] = ...` -> `pass` | test_doctor_json_ids.py, test_doctor_json.py | GREEN `15 passed in 103.15s`: GAP (D11). |

### D11 [gap, medium] The id-collision suffix in `_disambiguate` is untested; the mutant that disables it survives
- File: src/claudekit/cli/doctor_report.py:74-82. Mutation (replay on fresh copy): replace line 82 `c["id"] = c["id"] + "-" + _short_hash(c["name"])` with `pass`, run `pytest tests/test_doctor_json_ids.py tests/test_doctor_json.py` -> `15 passed`.
- Why: no install in any of the 4 profiles produces a colliding id (doc-*.json: 23/28/28/28 checks, all ids unique, none suffixed), and test_doctor_json_ids.py:49 only asserts uniqueness on a collision-free fresh minimal install. The documented "ids are unique and stable" promise for colliding names has no test.
- Fix: unit test calling `_disambiguate` with two checks of the same slug and different names (asserts distinct, stable ids and that a name differing only in a count token keeps the same suffix).

## New findings, round 2
### D12 [bug, medium] #156 src-no-test misses source files whose name git quotes (non-ASCII, quote, backslash)
- File: .claude/operations/scripts/review-risk.py:60-63 (`git diff --name-status`, line.split("\t"), no `-z`, no `core.quotepath=false`); consumer src-no-test.py:63-67 / :46-47 (`name.endswith(CODE_SUFFIXES)`).
- Repro (fresh copy; script <root>/t156b.sh): repo with `src/café.py` committed on a branch off main; `python3 .claude/operations/scripts/src-no-test.py --range main..u` -> silent, rc=0. `git diff --name-only` prints `"src/caf\303\251.py"` (quoted, ends in `.py"`). With `git config core.quotepath false` the same command prints `ADVISORY src-without-test: 1 source file(s) ...`. Spaces are fine (`src/my mod.py` advised).
- Impact: advisory-only, so a false negative (and, for `tests/test_é.py`, a false positive). Same read_range feeds every review-risk consumer.
- Fix: use `git diff --name-status -z` and parse NUL-separated records (also fixes renames with tabs in names), or pass `-c core.quotepath=false` and unquote.

### D13 [bug, low] `.claude/plans/INDEX.md` is tracked at 510331b2 although .gitignore:25 ignores it and its header says "gitignored, never commit it"
- Evidence: `git ls-tree 510331b2 .claude/plans/INDEX.md` -> blob 0d6966ff (added in #138 ab46db26); `.gitignore:25: /.claude/plans/INDEX.md`. Repro: `git clone --no-checkout <repo> c && cd c && git checkout --detach 510331b2 && python3 scripts/gen-plan-index.py` -> `Updated .claude/plans/INDEX.md (239 plans)`; `git diff --stat` -> 1 file changed (committed index says 236 plans / open 193, the tree has 239 / open 196). `--check` rc=0 does not compare it.
- Impact: anyone running the generator dirties a tracked file; the committed index is stale and, by its own rules, must never outrank current files. Fix: `git rm --cached .claude/plans/INDEX.md` (keep the ignore line), or drop the ignore and make `--check` compare.
- Also observed: every merged ChaosEngine plan (ce-*) is `open` (193 open vs 38 executed) because merges carry no `Plan-Id:` trailer: the index cannot answer "what shipped". Enhancement, low.

### #144 changelog fragments: behaviour matrix (build-changelog.py --root <root>/cl, script <root>/t144.sh), all as designed
- --check: CRLF fragments normalised (ok); blank line in body, extra heading, unbalanced fence, non-UTF-8, hidden file `.hidden.md`, symlink fragment -> rc=1 with ERROR lines. --release into [Unreleased], `Nothing to release` on re-run (rc=0), `--released` rc=0 when empty. Two fragments with identical bullets: `SKIP b.md: already in [Unreleased]` and b.md is still deleted, count says "Released 2". CRLF CHANGELOG.md and missing `## [Unreleased]` -> rc=1, fragment kept, nothing written.
- (Test artefact dropped: `A.md` passed --check because macOS is case-insensitive and my write replaced `a.md`.)
- D14 [enhancement, low] `--release` on a read-only (chmod 444) CHANGELOG.md succeeds: write_atomic (build-changelog.py:~196) replaces the file via os.replace, so the mode (and a symlink or hardlink) is silently replaced by a default-mode regular file. Repro: `chmod 444 CHANGELOG.md; build-changelog.py --root R --release` -> rc=0. Not important.
- Blank line inside an indented code fence is rejected ("blank line inside the body"); a fragment cannot contain a code block with a blank line (enhancement, low).

### #143 plan index: `gen-plan-index.py --check` rc=0 "239 plans derive cleanly" on fresh copy; see D13 for the drift.
### #156 src-no-test behaviour matrix (<root>/t156.sh; own git repo <root>/s156; all rc=0 as documented, fails open)
- src only -> ADVISORY; src+test, test only, docs only, `.ts`+`.spec.ts`, `.go`+`_test.go`, non-code suffix (.swift/.php/.c) -> silent; helper-only tests (tests/helpers/util.py, conftest.py, __init__.py) + src -> ADVISORY (correct per classifier); vendor/tests test file does not count -> ADVISORY; deleted source -> silent; renamed source -> advised; 5 files -> "+2 more"; no main/no upstream -> silent rc=0; not a repo -> silent rc=0; bad range -> `src-no-test: skipped (git diff failed: ...)` rc=0.
- By design/enhancement (low): `.swift/.php/.c/.cpp/.m/.kt(Test.kt only for tests)` change types are not in CODE_SUFFIXES, so Swift/PHP/C changes are never advised. A production file under a directory literally named `Tests`/`test` (e.g. src/Tests/real_prod.py) is classified as a test and is silent.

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

## run-batch1.log final lines (captured 13:24, file mtime Dec 15 13:19:44 2026)
```
tests/test_src_no_test_range.py ..........                               [ 98%]
tests/test_src_no_test_mutants.py ...                                    [100%]

======================= 192 passed in 163.07s (0:02:43) ========================
```
