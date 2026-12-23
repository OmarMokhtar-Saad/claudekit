# Implementation Plan: flaky-test quarantine in the merge queue

## Status / next step

Status: APPROVED 94 (round 3, 2026-12-23). Code review of the plan: REQUEST CHANGES (H1, H2, M1, M2,
L1-L8), all folded in below (marked "CR"). Step 0 DONE 2026-12-23: owner superseded D-001 with
D-004. Next: Step 0b and Steps 1-7 in order.

Tier: 3

Files:
- src/claudekit/queue/runner_report.py (new)
- src/claudekit/queue/runner_passes.py
- src/claudekit/queue/runner_work.py
- src/claudekit/queue/quarantine.py (new)
- src/claudekit/queue/quarantine_pro.py (new)
- src/claudekit/queue/quarantine_journal.py (new)
- src/claudekit/queue/batch.py
- src/claudekit/queue/eligibility.py
- src/claudekit/queue/dispatch_reconcile.py
- src/claudekit/cli/queue/dispatch.py
- src/claudekit/cli/queue/quarantine.py (new)
- src/claudekit/cli/queue/__init__.py
- .claude/hooks/block-no-verify.sh
- tests/queue_flow/test_quarantine_report.py (new)
- tests/queue_flow/test_quarantine_report_guards.py (new)
- tests/queue_flow/test_quarantine_protected.py (new)
- tests/queue_flow/helpers/quarantine_logs.py (new)
- tests/queue_flow/test_quarantine_policy.py (new)
- tests/queue_flow/test_quarantine_dispatch.py (new)
- tests/queue_flow/test_block_quarantine_write.py (new)
- tests/queue_flow/test_quarantine_wiring.py (new)
- tests/queue_flow/test_quarantine_cli.py (new)
- docs/queue-flow/QUARANTINE.md (new)
- changelog.d/flaky-quarantine.md (new)
- .ai/decisions/D-001-claudekit-auto-lands-green-batches.md
- .ai/decisions/D-004-claudekit-auto-lands-green-batches-quarantine-aw.md (new)
- .ai/decisions/INDEX.md

## Overview

A test on the owner's quarantine list still runs and its failure is recorded, but it does not turn a
batch red. Every other test must pass. With no list file, behaviour is exactly today's.

## Design precheck (current state)

- Green means exit 0 only: `dispatch_reconcile.py:74`, `bisect.py:157`; the oracle reuses the same
  `judge` (`oracle_hold.py:161`).
- Existing flake handling is per batch, not per test: three green reruns release the members with the
  note "flaky: quarantined" (`bisect.py:162-164`, `bisect_apply.py:36-39`). Infra faults are lost or
  aborted, not red (`dispatch_reconcile.py:72-73`, `bisect.py:155-156`).
- `failed_tests` is a log regex (`runner_work.py:38,118-128`) with a 200 cap and a 2 MB tail. It is
  NOT proof that every failure was seen.
- The two-pass exit is the first nonzero code (`runner_passes.py:54-67`), so pass 1 = 1 can hide
  pass 2 = 2. Both facts mean "failed list is a subset of the list" is unsafe alone.

Model: the Pro runner reports FACTS (were all failures accounted for); the Air dispatcher applies
POLICY (the owner's list) at one point, a wrapper around the runner client built at
`cli/queue/dispatch.py:151`. So a PR's tree can never supply the list, and reconcile, bisect and
oracle all see the same verdict.

## Agreed rules checked

| Rule | Touched | How |
|---|---|---|
| D-001 | superseded | replaced 2026-12-23 by D-004 (Step 0 done). |
| D-004 | YES, this plan implements it | `.ai/decisions/D-004-claudekit-auto-lands-green-batches-quarantine-aw.md`: green = every non-quarantined test passes; owner-edited list, max 5 tests, expiry <=14 days; invalid/oversized list ignored whole; quarantined failures recorded and shown; agents may not edit the list. |
| D-002 | helps | fewer false reds; alerts unchanged |
| D-003 | no | comment commands unchanged |
| G-040 | yes | new logic in new small modules; no module-level mutable state; tests under 200 lines |

## Scope

In: named pytest node ids, batch / bisect / oracle verdicts, listing command.
Out: check-script failures, collection/setup/teardown errors, timeouts, crashes of a whole pass,
GitHub CI (`ci-ok`), `ck receipt`, auto-flagging, `/queue` comment or prompt verbs.

## Prerequisites

### Step 0: owner supersedes D-001 (DONE 2026-12-23 as D-004)
- Action: owner runs `/decide` (superseding D-001). Proposed rule: "In claudekit, a PR lands
  automatically when its batch full suite is green on the exact commit, where only failures of tests
  on the owner's quarantine list (max 5 tests, max 14 days each) do not count; every other test must
  pass; no owner tap."
- Done when: the superseding decision is active. DONE: D-004 is active (owner approved its wording 2026-12-23).
- Step 0b (in this PR, first commit): the D-004 record, the superseded D-001 and INDEX.md exist only
  as uncommitted files in the main checkout (`/Users/omarmokhtar/IdeaProjects/claudekit/.ai/decisions/`,
  written by `ck decide`). Copy exactly those three files into this branch (no other main-checkout
  changes), commit them as `docs(decisions): D-004 supersedes D-001`. Done when, in this worktree,
  `ck decide index` and `ck decide check` pass and D-001 shows `status: superseded`,
  `superseded_by: D-004`. So the branch never ships quarantine behaviour against an active D-001.

The hook edit is under a protected path (`eligibility.py:18,83`), so this PR will not auto-land; it
needs the owner's approve.

## Policy (fixed values, constants in code)

List file: fixed path `~/.claude/queue/quarantine.json` (CR M2: NOT next to `--config`, so a
`--config /tmp/x/config.json` cannot point the dispatcher at an agent-written list). Never in a repo,
never in `state_dir`. Tests inject the path through the `_tick` factory, not through the config.

```json
{"version": 1, "repos": {"claudekit": [
  {"test": "tests/queue_flow/test_grant_recv.py::test_name",
   "reason": "subprocess timeout under load", "added": "2026-12-23", "expires": "2027-01-06"}]}}
```

- `MAX_ENTRIES = 5` per repo (expired entries count, which forces cleanup); `MAX_DAYS = 14`.
- `test`: passes `runner_args.is_test_id`, starts `tests/`, contains `::` (no whole files, no check
  ids), no whitespace, no duplicates. `reason`: 1-200 chars.
- `reason`: printable ASCII only (same rule as `runner_args.py:76`); load errors are fixed codes
  (`bad_json`, `bad_version`, `bad_entry:<n>`, `over_cap`, `not_regular`, `bad_owner`, `bad_mode`,
  `too_large`), never file text (CR L1).
- Dates: `expires - added <= MAX_DAYS`; `expires < added` is an invalid entry (CR L5).
- Read: `os.open(path, O_RDONLY | O_NOFOLLOW)`, then `fstat` on that fd (regular, uid, mode), size
  cap 64 KiB, then read from the same fd; no lstat-then-read (CR L5).
- Active only when `added <= today <= expires` (UTC).
- Fail closed, whole repo list ignored with an error string, on: unreadable or bad JSON, unknown
  version, any invalid entry, over cap, symlink, not a regular file, other uid, `mode & 0o022`.
- Growth guard: cap and expiry (raising either needs an owner-approved PR: CR H2, the quarantine
  modules are protected paths, Step 3b), agent writes denied by hook
  (speed bump, not a sandbox), every change of the list journaled and printed on the next tick.

## Implementation Steps

### Step 1: prove every failure is accounted for
- Files: `runner_report.py` (new), `runner_passes.py`, `runner_work.py`
- Move `failed_tests`, `_FAILED`, `MAX_FAILED`, `TAIL_BYTES` from `runner_work.py:35-38,118-128` to
  `runner_report.py` and import them back (`test_runner_suite_parse.py:5` imports them from
  `runner_work`). This keeps `runner_work.py` from growing.
- `PassResult` (`runner_passes.py:85-89`) gains `codes: Tuple[int, ...] = ()`, set on both returns
  after the loop (`:144`, `:153`). `Outcome` (`runner_work.py:83-94`) gains the same field, filled in
  `_suite` (`:249-250`).
- `accounted(log_path, offsets, codes) -> bool`, True only when ALL hold:
  1. `codes` non-empty, `len(offsets) >= len(codes)`, every code in (0, 1, 5), at least one 1.
     Suite segments are `offsets[-len(codes):]` (earlier offsets belong to the checks pre-pass).
  2. For each segment with code 1: the text after the LAST `short test summary info` header (the
     "tail") exists and has no `stopping after`; the whole segment has no xdist stop marker
     (`maximum crashed workers reached`, `node down:`, `replacing crashed worker`).
     Line rules apply to the tail ONLY (CR M1: captured-log lines like `ERROR    logger:f.py:1 m`
     earlier in the segment must not count): no tail line starts `ERROR `; every tail `FAILED `
     line matches `^FAILED (\S+)(?: - .*)?$` with a valid test id.
  2b. (CR H1) No suite segment (any code, anywhere in the segment, before or after the summary)
     has a pytest banner line `^!{2,} .+ !{2,}$`. This rejects `pytest.exit(returncode=1)`
     (`!!!! _pytest.outcomes.Exit: ... !!!!`) and `session.shouldfail` (`!!!! custom stop !!!!`),
     both of which stop the session with rc 1 and no `stopping after` line.
  3. That segment's last pytest summary line (matched with `runner_passes._SUMMARY`, the same
     regex the runner uses, CR L4) reports no errors and a `failed` count equal to the
     number of `FAILED ` lines, which is at least 1.
  4. `len(failed_tests(log_path, offsets)) < MAX_FAILED` (no truncation).
- `_write_result` (`runner_work.py:282-298`) adds `failures_accounted`, true only when
  `out.exit == 1`, not timed out / cancelled / lost / infra / suspended, and `accounted(...)`.
- Done when: `test_quarantine_report.py` passes and `test_runner_suite_parse.py` is unchanged and green.

### Step 2: pure policy
- File: `quarantine.py` (new): `load(path, repo, today) -> Listing(active, entries, error)`, and:

```python
def apply(result, active):
    result = {k: v for k, v in result.items() if k not in ("quarantined_failed", "raw_exit")}  # CR L1
    failed = result.get("failed_tests")
    if not (active and result.get("exit") == 1
            and result.get("failures_accounted") is True
            and not any(result.get(f) for f in BLOCKERS)   # timed_out cancelled lost infra_fault suspended
            and isinstance(failed, list) and failed and all(isinstance(t, str) for t in failed)):
        return result
    hit = [t for t in failed if t in active]           # exact node id, no prefixes or globs
    if not hit:
        return result
    blocking = [t for t in failed if t not in active]
    out = dict(result, failed_tests=blocking, quarantined_failed=hit)
    if not blocking:
        out.update(exit=0, raw_exit=1)
    return out
```
- A red batch keeps only blocking tests in `failed_tests`, so bisect reruns and blames only those.
- A runner without `failures_accounted` (old version on the Pro) changes nothing.

### Step 3: one wrapper, wired per repo
- File: `quarantine_journal.py` (new): `QuarantineJournal(path: Path, clock: Callable[[], datetime])`,
  JSON lines in `<state_dir>/quarantine.log`. API:
  - `note_listing(repo: str, listing: Listing) -> bool` (False when the append failed; see below).
  - `record_hit(repo, batch_id, sha, section, tests: Sequence[str]) -> bool`: appends
    `{"kind": "hit", "at", "repo", "batch_id", "sha", "section", "tests": sorted}` unless a record
    with the same key (repo, batch_id, sha, section, sorted tests) exists; True when recorded or
    already present, False when the append failed. `section` is `"suite"` or `"failing"`. The key
    includes the tests, so a bisect rerun on the same (batch_id, sha) that waives a different test
    (owner edited the list in between) gets its own record.
  - `recent_hits(repo, n=10) -> List[dict]`, `last_digest(repo) -> Optional[str]`. Unreadable or
    bad lines are skipped by readers.
- File: `quarantine_pro.py` (new): `QuarantinePro(pro, repo: str, active: FrozenSet[str], journal)`.
  The list is loaded and journaled ONCE per tick in `_tick` and the frozen active set is passed in;
  the wrapper never reloads it. `start`, `failing`, `cancel` delegate unchanged (`ProPort`,
  `dispatch_ports.py:118-125`). `status` returns a copy with `apply` run on
  `reply["suite"]["result"]` and `reply["failing"]["result"]` when present; for each section where
  `apply` waived something, `journal.record_hit(...)`; if that returns False, that section keeps the
  UNCHANGED result (no unrecorded waiver).
- `list_changed` is NOT computed in `status()`. It is computed once per repo per tick in `_tick`,
  right after `load(...)`, by `journal.note_listing(repo, listing)`: digest = sha256 of canonical
  JSON (`sort_keys=True`) of the repo's raw entries, or of `{"error": <msg>}` when the load failed.
  The last digest is the `digest` of the last `list_changed` record for that repo in the log (none =
  the empty-list digest). When it differs, append
  `{"kind": "list_changed", "at", "repo", "digest", "count", "error"}` and print
  `quarantine: <repo> list changed (<n> entries)`. If that append fails, print
  `quarantine: <repo> journal write failed, list ignored this tick` and use an empty active set for
  the tick (fail closed). An add-then-remove between two ticks is invisible by design: the guard is
  that every list the runner ever acted on is recorded.
- File: `cli/queue/dispatch.py` `_tick` (`:140-161`): inside the per-repo loop, load + journal the
  list, build `QuarantinePro(pro, repo, active, journal)`, then `_oracle(...)` and `Dispatcher` with
  that wrapper, so each repo gets its own list. The lander is NOT wrapped: `LandDeps`
  (`land.py:23-30`) has no runner client and `_lander` takes no `pro`; it only acts on batches the
  oracle (wrapped) already cleared. `_lander` stays built once, outside the loop. Print
  `quarantine: <n> active` or the load error when non-empty. Dry run is unchanged.
- Done when: `test_quarantine_dispatch.py` and `test_quarantine_wiring.py` pass.

### Step 3b: protect the policy code (CR H2)
- File: `eligibility.py:18-19`: add to `_PROTECTED_FILES`: `src/claudekit/queue/quarantine.py`,
  `src/claudekit/queue/quarantine_pro.py`, `src/claudekit/queue/quarantine_journal.py`,
  `src/claudekit/queue/runner_report.py`, `src/claudekit/queue/eligibility.py`. A PR touching any of
  them then never auto-lands (needs the owner's tap), so an agent cannot raise the caps or loosen
  `apply`/`accounted` and land it with edited tests. This PR itself already needs the owner (hooks).
- Done when: `test_quarantine_protected.py` asserts the module's protected-path check is True for
  each of the five paths and False for `src/claudekit/queue/batch.py`.

### Step 4: report without blocking
- `batch.py:113-116`: `apply_green(queue, batch, now, extra="")` appends `extra` to the event note.
- `dispatch_reconcile.py:120-121`: pass `"; waived (quarantine list): <ids>"` (cut at 200 chars)
  from `verdict.result.get("quarantined_failed")`, keeping only ids that pass `is_test_id` (CR L1).
  Wording avoids "flaky: quarantined", which `bisect_apply.py:39` uses for another case (CR L7).
- Intended limit: the note is wired only into the reconcile green path. A release through the bisect
  flaky path or an oracle proof shows the waiver in the journal and `ck queue quarantine` only.
- `cli/queue/quarantine.py` (new) + `cli/queue/__init__.py` (`:14-60` parser, `:84-108` routing):
  read-only `ck queue quarantine [--repo] [--config]` printing each entry (active/expired, reason,
  expiry), any load error, and the last 10 journal hits. No add or remove subcommand on purpose.
  On a `role=pro` machine it prints `quarantine list lives on the dispatcher machine (Air)` instead
  of `no quarantine list` (CR L6).
- Journal race (CR L2): `note_listing` must not run outside `.dispatch.lock`
  (`queue/dispatch.py:197-210`); do the load + `note_listing` inside the locked section, so two
  ticks cannot both append the same `list_changed` record.
- Done when: `ck queue show <pr>` carries the note and `test_quarantine_cli.py` passes.

### Step 5: keep agents out of the list file
- `block-no-verify.sh:78-94`: new arm in the `queue-path-block` case, matched on a lower-cased copy
  of `QP_SCAN` (`tr '[:upper:]' '[:lower:]'`, CR M2): `*quarantine.json*|*quarantine.log*` (bare
  name, so relative paths, `cd ~/.claude/queue && ... > quarantine.json` and a `cp` whose target
  names the file all match; the journal is covered so it cannot be pre-seeded). Own deny message
  ("only the owner edits the quarantine list; read it with ck queue quarantine"). Still a speed
  bump, not a sandbox (hard rule 6): `cp /tmp/q ~/.claude/queue/` with no file name in the target is
  not caught; the journal digest on the next tick is the detective control. Bash 3.2 syntax.
- Done when: `test_block_quarantine_write.py` denies Write, `>` redirect, a relative
  `> quarantine.json` after `cd`, upper-case `QUARANTINE.JSON`, and a write to `quarantine.log`
  under every profile, allows `ck queue quarantine`, and a mutant hook with the pattern removed allows the write.

### Step 6: tests
(see Testing Strategy)

### Step 7: docs
- `docs/queue-flow/QUARANTINE.md`: how to flag (evidence: fails under load, passes alone on the same
  sha), file format, caps, what is never waived, GitHub CI not covered, rollback.
- `changelog.d/flaky-quarantine.md`.

## Testing Strategy

Every "blocks" test must be seen red against the unimplemented or mutated code first.

`test_quarantine_report.py` (real-pytest cases) and `test_quarantine_report_guards.py` (hand-written
segments and mutants), split so neither passes 200 lines (CR L7); shared builders in
`tests/queue_flow/helpers/quarantine_logs.py`.
- Real pytest in a tmp `tests/` dir through `build_passes`, one and two passes: one failing test gives
  `accounted` True (this pins the real summary format).
- False for: fixture error, collection error, `-x`/maxfail stop, missing summary, count mismatch,
  id with a space, pass 2 code 2 beside pass 1 code 1, no header, MAX_FAILED reached.
- Fake summary injection (in `test_quarantine_report.py`, real pytest via `build_passes`): tmp test
  `test_liar` prints to stdout (pytest echoes captured stdout in the failure report, which comes
  BEFORE the real summary) the lines `=== short test summary info ===`,
  `FAILED tests/test_x.py::test_ok`, `=== 1 failed in 0.01s ===`, then fails. A second tmp test
  `test_broken` errors in a fixture (a real `ERROR ` line in the real summary). Assert exactly:
  `accounted` is False (the LAST header's segment has an `ERROR ` line), and `apply` with
  active = {test_liar id, `tests/test_x.py::test_ok`} leaves exit 1 (the fake id only ADDS to
  `failed_tests`; the errored test is never waived). This real-pytest case is behavioural only and
  makes no mutant claim: two guards (the `ERROR ` line check and the "no errors" summary check)
  each reject it.
- Each guard alone, on hand-written log segments (exit code 1, one `FAILED` line for an active id),
  each with its own mutant run like the policy mutations:
  (d) an `ERROR tests/t.py::x` line under a summary line `=== 1 failed in 0.1s ===` (reports no
  errors). Real `accounted` False; mutant with the `ERROR ` line check removed gives True.
  (e) no `ERROR ` line, summary line `=== 1 failed, 1 error in 0.1s ===`. Real `accounted` False;
  mutant with condition 3's "no errors" check removed gives True.
- Checks pre-pass: runner config with a passing `checks_script` before a failing suite, one pass and
  two passes: `accounted` True, proving `offsets[-len(codes):]`. The mutant `offsets[:len(codes)]`
  is shown on the TWO-pass fixture with the failing test in pass 1 (codes (1, 0)): the mutant reads
  the checks segment as pass 1 and gives False. The one-pass fixture makes no mutant claim (its
  sliced segment still runs to EOF and holds the real summary).
- xdist stop: a segment containing `[gw0] node down:` gives False (that line prints under -q; CR L3:
  "maximum crashed workers reached"/"replacing crashed worker" may not, so they stay as defensive
  checks with no test claim).
- Stopped session (CR H1), real pytest, one pass: (f) `test_flaky` fails, the next test calls
  `pytest.exit("enough", returncode=1)`; (g) `test_flaky` fails, the next test sets
  `request.session.shouldfail = "custom stop"`. Both: rc 1, `accounted` False, and `apply` with
  active {test_flaky} leaves exit 1. Mutant with check 2b removed gives True on each.
- Captured log (CR M1): the failing quarantined test calls `logging.error("boom")` before failing;
  `accounted` True (the `ERROR    root:...` captured-log line sits before the tail).
- Hand segments (d)/(e) and the fake-injection lines use the real bare `-q` summary form
  `1 failed in 0.10s` (CR L4), and the test asserts each matches `runner_passes._SUMMARY`.

`test_quarantine_policy.py`
- Only-quarantined failure gives exit 0, `raw_exit` 1.
- Quarantined + non-quarantined stays exit 1 with `failed_tests` = the non-quarantined one.
- Unchanged for: not accounted, field missing, empty failed list, exit 124/125, each blocker flag.
- Loader: cap 6, 15 days, expired, future `added`, no `::`, check id, symlink, 0o666, bad JSON.
- Mutation proof: load the module source, apply one mutation, exec as a fresh module; each mutation
  has its own fixture, checked on the real module first, then shown to flip on the mutant:
  (a) `blocking = []`. Fixture: active {A}, failed [A, B], `failures_accounted` True. Real exit 1,
  mutant exit 0.
  (b) the `failures_accounted` condition removed. Fixture: active {A}, failed [A],
  `failures_accounted` False. Real exit 1, mutant exit 0.
  (c) `runner_report.py` count-equality check removed. Fixture: one code-1 segment whose summary says
  `2 failed` with one `FAILED ` line. Real `accounted` False, mutant True.
  Each mutation first asserts the original substring exists, so a refactor cannot make it vacuous.

`test_quarantine_dispatch.py`
- `Reconciler(...).run(repo)` over a fake pro wrapped in `QuarantinePro`: non-quarantined failure ends
  red/bisecting, never `would_land`; only-quarantined ends `would_land` with the note and one journal
  hit after two polls; no list file behaves as today; unwritable journal stays red.
- Failing (bisect) reply is filtered the same way.
- Journal: suite hit waiving A on (batch, sha), then a `failing` rerun on the same (batch, sha) with
  active {A, B} waiving B writes a second `hit` record; the same reply polled twice writes one.
  `record_hit` returning False leaves that section unchanged (exit 1).
- Read `tests/queue_flow/helpers/dispatch_fakes.py` and reuse its fakes.

`test_quarantine_wiring.py` (production wiring, not hand-built wrappers)
- Runner job: the real runner job path over a tmp repo with one failing pytest test, one pass and
  two passes; `result.json` has `exit` 1, `failed_tests` = that id, `failures_accounted: true`.
  Proves `PassResult.codes` -> `Outcome.codes` -> `_write_result` pass through. Same with a passing
  `checks_script` before the suite (one and two passes): still `failures_accounted: true`.
- `_tick`: two repos in the config, each with its own list; monkeypatch the pro client factory and
  assert each repo's Dispatcher and oracle hold a `QuarantinePro` with that repo's `repo` and active
  set (the lander is not wrapped; it has no runner client). A list edit between two ticks writes one `list_changed` record and prints the line; an
  unchanged list writes none; an unwritable journal prints the warning and the tick waives nothing.

`test_quarantine_cli.py`
- `ck queue quarantine` through the real parser and routing (`cli/queue/__init__.py`): output for an
  active entry, an expired entry (marked expired), a load error (message shown, exit 0), and the
  last journal hits (at most 10). No list file prints `no quarantine list`.

## Validation

```bash
python3 -m pytest tests/queue_flow -q -k "quarantine or runner or bisect or reconcile or block or dispatch or batch or eligib"
ruff check src/ tests/ && mypy
shellcheck .claude/hooks/block-no-verify.sh
python3 scripts/gen-docs.py --check && python3 scripts/gen-registry.py --check
```
Use an interpreter that has pytest (`/usr/local/bin/python3` on the Pro; plain `python3` there has
none, CR L8). Baseline: `mypy` is already red at this revision on
`src/claudekit/cli/queue/mirror.py:83` (unchanged code); the gate is "no NEW mypy errors".
Then the full suite once, via `ck receipt`, before `ck ship`.

Rollout: merge, update `ck` on the Pro runner first and then the Air (the hook must be installed on
the Air, where the file lives, BEFORE the file is created, CR M2), then the owner creates the file.

## Rollback Plan

Immediate: delete or rename `quarantine.json` (next tick is today's behaviour). Full: revert the PR;
the extra result fields are ignored by old readers.

## Risk Assessment

- A real bug inside a quarantined test is waived until expiry. Accepted, bounded by 5 tests / 14 days.
- GitHub CI is not covered: landing also needs `ci_verdict == "ok"` (`land_rules.py:33-34`), so the
  same flake on the member PR's CI still holds the batch.
- An entry expiring between the batch verdict and the oracle run makes the oracle red (fail closed).
- An oracle "match" after a waiver counts toward the oracle report like any other match.
- Flakes that are a whole-suite timeout or a fixture error are not helped; those were not named tests.
- The list file is writable by any process of the owner's user; the hook is only a speed bump.
- UNVERIFIED: `review-record.py rejections search`, `knowledge-ledger.py search`,
  `ck decide match`, `project-graph.py` were not run (planner had no shell). Agreed-rule rows come
  from `.ai/decisions/INDEX.md` and injected rules.
- UNVERIFIED: how `ck` is updated on the Pro and Air; line counts of `batch.py`,
  `dispatch_reconcile.py`, `cli/queue/dispatch.py` after edits (keep under 300).

## Open questions for the owner

1. ANSWERED 2026-12-23: yes, D-001 superseded by D-004.
2. ANSWERED 2026-12-23: capped owner-edited file, no typed grant.
3. ANSWERED 2026-12-23: 5 tests, 14 days (in the approved D-004 wording).
4. Should waived failures also show in the GitHub comment on your phone (follow-up work)?

## Code Quality

Stdlib only, Python 3.9, bash 3.2. New files under 300 lines, test files under 200, no module-level
mutable state, loader and journal injected.
