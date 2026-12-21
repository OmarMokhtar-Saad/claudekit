# Plan: queue G1 oracle (idle re-run of every `would_land` batch, CI cross-check, counter)

## Next step
- **Next step:** Step 1. Implement 1 -> 16 in order (the test rig is Step 6, before the state machine in Steps 7-10).
- **Step map (names, not line numbers; `grep -n '^### Step' <plan>`):** 1 types+deps; 2 store; 3 git port; 4 forge CI adapter; 5 dispatcher ports; 6 test rig + trust boundary; 7 enrol + hold stages; 8 start stage; 9 CI stage; 10 cleanup + `Oracle` facade; 11 report; 12 preflight; 13 CLI; 14 dispatch wiring; 15 docs; 16 full verification.
- **Status and progress live in the handoff and the plan registry, not in this file** (Tier 3: the review hash covers this file).
- **Open owner decisions:** only O9 (Pro `suite_timeout_s` value) and O10 (skipped/neutral reading, Decision 6). Everything else is answered, see "Owner decisions".
- **Gate served:** `plan-queue-flow-blueprint.md:328-331` (G1: dry-landing >= 7 days AND >= 10 batches; each `would_land` batch re-run once at idle on the exact staging sha; all verdicts match; no member PR CI failed where the batch said green; any mismatch fails G1 and restarts the count).
- **Tooling caveat:** no shell in the planning runs; `ck decide match` and the Phase 0 searches were not run (see "Agreed rules checked", Risk Assessment). The implementer runs them before Step 1.

Tier: 3
Base: origin/main of claudekit-wt-queue-s12 plus branch `feat/queue-s12-bisect` (PR #209, S12). Every "exists" below was read on that tree (the reviewer re-checked the anchors on 9e2231a); test helpers `FakeProPort`, `FakeRunEnv`, `FakeStagingGit` (`tests/queue_flow/helpers/dispatch_fakes.py`) and `GitFix` (`helpers/gitfix.py`) exist.

Files:
  - `src/claudekit/queue/oracle_types.py` (new)
  - `src/claudekit/queue/oracle_deps.py` (new)
  - `src/claudekit/queue/oracle_store.py` (new)
  - `src/claudekit/queue/oracle_lock.py` (new)
  - `src/claudekit/queue/oracle_git.py` (new)
  - `src/claudekit/queue/forge_ci.py` (new)
  - `src/claudekit/queue/oracle_ci.py` (new)
  - `src/claudekit/queue/oracle_enrol.py` (new)
  - `src/claudekit/queue/oracle_hold.py` (new)
  - `src/claudekit/queue/oracle_start.py` (new)
  - `src/claudekit/queue/oracle_clean.py` (new)
  - `src/claudekit/queue/oracle.py` (new)
  - `src/claudekit/queue/oracle_report.py` (new)
  - `src/claudekit/queue/oracle_preflight.py` (new)
  - `src/claudekit/cli/queue/oracle.py` (new)
  - `src/claudekit/cli/queue/oracle_write.py` (new)
  - `src/claudekit/queue/forge_gh.py` (edit)
  - `src/claudekit/queue/dispatch_ports.py` (edit)
  - `src/claudekit/queue/dispatch_config.py` (edit)
  - `src/claudekit/queue/dispatch.py` (edit)
  - `src/claudekit/queue/dispatch_follow.py` (edit)
  - `src/claudekit/cli/queue/dispatch.py` (edit)
  - `src/claudekit/cli/queue/__init__.py` (edit)
  - `docs/queue-flow/DISPATCH.md` (edit)
  - `docs/queue-flow/INSTALL.md` (edit)
  - `changelog.d/queue-g1-oracle.md` (new)
  - `tests/queue_flow/helpers/oracle_fakes.py` (new)
  - `tests/queue_flow/helpers/oracle_rig.py` (new)
  - `tests/queue_flow/test_oracle_verbs.py` (new)
  - `tests/queue_flow/test_oracle_types.py` (new)
  - `tests/queue_flow/test_oracle_store.py` (new)
  - `tests/queue_flow/test_oracle_lock.py` (new)
  - `tests/queue_flow/test_oracle_git.py` (new)
  - `tests/queue_flow/test_forge_ci.py` (new)
  - `tests/queue_flow/test_oracle_ci_stage.py` (new)
  - `tests/queue_flow/test_oracle_enrol.py` (new)
  - `tests/queue_flow/test_oracle_run.py` (new)
  - `tests/queue_flow/test_oracle_start_errors.py` (new)
  - `tests/queue_flow/test_oracle_confirm.py` (new)
  - `tests/queue_flow/test_oracle_idle.py` (new)
  - `tests/queue_flow/test_oracle_report.py` (new)
  - `tests/queue_flow/test_oracle_preflight.py` (new)
  - `tests/queue_flow/test_oracle_cli.py` (new)
  - `tests/queue_flow/test_oracle_restart.py` (new)
  - `tests/queue_flow/test_dispatch_oracle.py` (new)
  - `tests/queue_flow/test_dispatch_config.py` (edit)

46 paths. No file is deleted. `runner*.py`, `pro_client.py`, `lock.py`, `reaper*.py`, `schema*.py`, `batch.py` are NOT touched.

## Owner decisions (binding; wired into the steps named)
- **OD1 Mismatch = one confirm re-run.** A first failing run is not yet a verdict: the entry is re-run once (new id and nonce). Two failures = `mismatch`; a pass on the re-run = `match` recorded as a flake (`flake = True`, counted and printed, never failing G1). Decision 5; Steps 1, 7, 11.
- **OD2 Yield = cancel, re-run later on a new id.** When real work arrives while an oracle run is `running`, the dispatcher CANCELS the re-check, marks it `yielding`, and the entry is re-run later on a NEW id and nonce, uncharged. Decisions 2-3; Step 7.
- **OD3 `restart`/`retry` = owner only, typed.** They require a TTY on stdin AND stdout plus `--yes`; refused from scripts and agents (no TTY), under `--root`, and on a non-Air role; every attempt (allowed or refused) is appended to an audit log and every success also writes a permanent journal row. Steps 2, 13.
- **OD4 CI cross-check.** The bot PAT will get Checks: Read. A member PR with no CI result is `unknown` and BLOCKS PASS. `cancelled` / `skipped` CI (and `neutral`, `stale`) NEVER counts as green. Decision 6; Steps 4, 9, 11.

## Agreed rules checked
`ck decide match` could not be run (no shell); the rules injected into the run were read instead:
- G-040 (clean-code shape): TOUCHED, complied with. `oracle.py` is a facade over five stage modules (`oracle_enrol/_hold/_start/_ci/_clean`); every new src file <= 300 lines (most <= 150); test files <= 200 lines split by job, shared setup in `helpers/oracle_fakes.py` + `oracle_rig.py`; no module-level mutable state; injected deps in one frozen `OracleDeps` (Step 1); one helper for repeated checks (`oracle_rig.assert_no_force`). `dispatch.py` 263 -> <= 275. The implementer runs ruff/mypy and `wc -l`.
- G-046 (gh pr view before pushing more commits to a PR branch): applies at implementation time.
- G-019 (owner asks need buttons plus an Answer box): not plan content; binds the coordinator when it puts O9 and O10 to the owner.
- G-041, G-034, G-027, G-029: not touched.
- The first draft's "G-035" in Step 12 was the blueprint's one-suite-at-a-time statement (blueprint line 10), not a rule on stacked branches; Step 16 now cites the owner's "one full suite on the stack tip" instruction by wording.
- UNVERIFIED: ids a real `ck decide match` would add. The approval hash covers this file, so the implementer runs `ck decide match "queue oracle dispatcher journal"` before Step 1, records the ids in the HANDOFF (not here), and stops if a hit contradicts a step.

## Phase 0 design precheck
Ownership model: the dispatcher (Air, single writer under `<state_dir>/.dispatch.lock`, `dispatch.py:181`) owns a new journal `<state_dir>/oracle/<repo>.json`, a sidecar like `<state_dir>/bisect/`, plus an append-only `<state_dir>/oracle/audit.log`. It is NOT a new `Batch` state in `queue.json`: `BATCH_STATES` and `bt.ACTIVE = ("building","testing")` would make an oracle run block `_build`, `refresh` and the board. The journal is self-contained (staging sha, members, seed) so the reaper deleting the parent batch cannot orphan it. The Pro runner stays a dumb executor: the oracle re-runs the suite with the EXISTING `start` verb under a fresh oracle batch id (`b-<date>-<6hex>`, the shape `runner_args` accepts) whose `queue/batch-<oracle id>` branch points at the original staging sha. `start` refuses an id whose run already left a result (`runner.py:46`, `already_run`), so every start attempt uses a new id (Decision 2). **No change to the ssh forced-command verb set** (`runner_args._VERBS`: start/status/failing/cancel); Step 6 adds a regression test. The value sits in the stage modules and `oracle.py` (state machine), `oracle_git.py` + `forge_ci.py` (new I/O ports), `dispatch.py` / `dispatch_follow.py` (idle gate, `_build` hold, call site), `oracle_report.py` + the CLI (counter and the only write path), `oracle_preflight.py`. The model covers all of them.

## Overview
Every dispatcher batch that reaches `would_land` is enrolled into the journal. When the Pro is idle the dispatcher pins the staging sha, pushes it as a fresh `queue/batch-<oracle id>` branch, calls `start`, and polls `status` with the existing `judge()` (`dispatch_reconcile.py:36`). Exit 0 = `match`; a real failure triggers ONE confirm re-run (OD1): fail twice = `mismatch`, pass on re-run = `match` + flake; infra outcomes retry up to 3 charged tries, then `unresolved`. After the verdict each member's recorded head sha is checked on GitHub (check-runs + commit statuses; OD4). `ck queue oracle` prints the G1 counter (days, counted, mismatches, flakes, CI failures, blockers) and PASS / COUNTING / FAIL.

## Scope
In: journal, enrol, idle gate, start/poll/yield/confirm/retry, verdict, CI cross-check, oracle-branch cleanup, counter CLI, typed `restart`/`retry`, preflight, docs, tests. Out: auto-landing (S13), G2/G3, board tile (O6), reaper changes, any runner/ssh change, hotfix lane. The oracle never merges or pushes to trunk; it only pushes `queue/batch-<oracle id>` (same bot permission as S11).

## Prerequisites
- PR #209 (S12) merged to main, or work branched from it.
- Dispatcher token = fine-grained PAT with Contents RW, Pull requests R, Commit statuses R, Metadata R, **plus Checks: Read, which the owner will grant (OD4)**. GitHub requires it for `GET /repos/{o}/{r}/commits/{sha}/check-runs`; Actions results are check-runs. Hard external dependency: until it is in place every batch's CI verdict is `unknown` and PASS is unreachable (Decision 6); nothing silently passes. INSTALL.md says so.
- Pro runner `suite_timeout_s` (default 1800, range 60..14400, `runner_config.py:15,126`) must be set from the G0 timings (full suite ~50 min, so >= 3750). Pro deploy config, not this plan; Step 12 adds a read-only preflight and Decision 5 stops burning tries on a too-low timeout (O9).

## Design decisions (each has a test)
1. Idle = no `building`/`testing` batch, no `Bisector.pending`, `bt.select(snap, (), cap)` empty, queue not paused. Evaluated on a FRESH `store.load` inside the oracle step (after bisect and reconcile in `follow_up`), so a probe the bisector started this tick is seen.
2. **Monotonic attempt counter.** Each entry has `attempts` (only ever increases) and `run_ids` (every id consumed). Start id = `oracle_id(parent, attempts)`, nonce = `run_nonce(seed, attempts)`. `attempts` is incremented and saved in the same write that moves the entry to `running` (ok, `already_run` or own-run adoption), and after any other consumed start error (Decision 9). Errors that consume nothing retry the SAME id. A yield, a lost run, a confirm re-run or an infra retry therefore starts the next attempt on a NEW id and NEW nonce and never meets `already_run`. Charged tries are a separate list (`tries`); a yield and a confirm charge nothing. Crash between `start` and save: the entry is still `pending` with the same `attempts`; the regenerated id yields `ok already=True` (same id+nonce lock, `runner.py:69`), `already_run` (finished run), or `busy` whose `holder.batch_id` equals our id; all three are adopted as `running` (Decision 9).
3. **Yield (OD2).** If an oracle run is `running` and real work appears (a ready entry waiting, a `building`/`testing` batch, or the bisector pending), the dispatcher calls the existing `cancel` verb, marks the entry `yielding` (`yields += 1`, `cancel_sent_at = now`) and `_build` stays held until `status` shows the run ended. The cancelled re-check is NOT resumed: the entry returns to `pending` and is re-run later on a new id (Decision 2), no charge. A `yielding` entry still `wait` after `CANCEL_RETRY_S` (120 s) gets `cancel` re-sent; `ProUnreachable` on the cancel leaves it `yielding` and retries next tick.
4. While an entry is `running`/`yielding` the oracle "holds the runner": `Dispatcher._build` returns early (`oracle.holds_runner(repo)`), so no staging branch is pushed and then cancelled with `runner busy`.
5. **Verdicts and charging (OD1).** `classify(result)`: infra = result `cancelled|timed_out|lost` or exit in {124,125,126,143}; `match` = exit 0; otherwise a real failure. Outcome table by the entry's state AT POLL TIME (read before this tick changes it):
   - `running` + exit 0 -> `match` (`flake=True` if `confirming`).
   - `running` + real failure, not `confirming` -> record `first_fail` (run id, exit, failed tests), `confirming=True`, back to `pending`, NO charge; confirm entries start before other pending entries. `running` + real failure while `confirming` -> `mismatch` (both failure sets kept; the confirm run's tests in `failed_tests`).
   - `running` + infra (incl. `cancelled` not sent by us) -> charge a try; three tries -> `unresolved`. `confirming` survives infra retries; an entry that ends `unresolved` while `confirming` stays `unresolved` (infra is not a fail) and keeps `first_fail`.
   - `running` + `lost` -> best-effort `cancel` (cleanup only) and charge a try; the cancel does not change the classification.
   - `yielding` + infra / `cancelled` / `lost` -> FREE, back to `pending`. This covers "our cancel succeeded but `status` reports `lost`": once `yielding`, a lost run is free.
   - `yielding` + a real result (exit 0 or a real failure that finished before the cancel landed) -> the verdict applies as if `running`.
   - Two `timed_out` tries on one entry -> `unresolved` with reason `suite_timeout` at once (the same Pro timeout will hit again; `blocked_by` says "raise Pro suite_timeout_s"), saving a third ~50 min run.
6. **CI verdict per batch (OD4)** from each member's recorded `head_sha`, latest run per check name (`gh api ".../check-runs?filter=latest"`; a failed run re-run green counts green; a re-run in progress counts `pending`), plus commit statuses. Per member:
   - `failed`: any check conclusion `failure|timed_out|action_required|startup_failure`, or status `failure|error`.
   - `pending`: any check `queued|in_progress`, or status `pending`.
   - `ok`: everything resolved, none failed, at least one `success`.
   - `unknown`: no check and no status at all; OR any latest check `cancelled`; OR the only resolved results are `skipped|neutral|stale`. **`cancelled` and `skipped` never count as green.** A `skipped|neutral|stale` check next to at least one `success` contributes nothing and is listed in `ci_not_counted`; a `cancelled` check is never dismissed.
   Aggregate over members: any `failed` -> `failed`; else any `pending` -> `pending`; else any `unknown` -> `unknown`; else `ok`. There is no `none` verdict. Stage rules: `pending`/`unknown` are rechecked every >= 600 s until `CI_WAIT_S` (6 h) after the oracle verdict, kept as `ci_verdict="pending"` meanwhile (a late CI run can still turn it green); after 6 h the entry becomes `unknown` and stays until `retry`. `ci_forbidden` (missing Checks: Read) -> `unknown` at once with note `oracle_ci_forbidden`. Reading flagged as O10.
7. G1 readout. Counted = `match` + `mismatch` entries with `would_land_at >= since`. **PASS iff** days >= 7 AND counted >= 10 AND mismatches == 0 AND ci_failed == 0 AND zero undecided (`pending`/`running`/`yielding`, incl. `confirming`) AND zero `unresolved` AND ci_pending == 0 AND ci_unknown == 0. FAIL iff mismatches > 0 or ci_failed > 0 (prints "fix, then run `ck queue oracle restart --yes` in a terminal"). Else COUNTING with a `blocked_by` list naming each blocker (undecided N, unresolved N, ci_pending N, ci_unknown N, days/batches remaining; `suite_timeout` / `oracle_ci_forbidden` reasons surfaced). `flakes` are counted and printed, never blocking. A batch whose staging sha is gone is enrolled as `unresolved` (`sha_missing`), never skipped. Days = now - `since` (set at the first oracle tick, reset by `restart`); an `unresolved` entry is cleared only by `retry` or `restart`.
8. Mirror: `mirror_pull.py` rsyncs the state dir (except `/inbox/`) to the Pro, so `ck queue oracle` reports on both hosts. Writes (`restart`, `retry`) run on the Air only, owner-typed, under the dispatcher flock.
9. **Start-reply table (what burns tries).** Replies to `pro.start(run_id, sha, nonce)`:
   - NO charge, nothing consumed, same id retried next tick: `ProUnreachable`; push failure (`StagingGitError`); `err busy` whose `holder.batch_id` is NOT our `run_id` (foreign batch; note `oracle_busy`); `lock_guard_timeout`; `lock_unreadable`. 20 consecutive no-charge failures on one entry add note `oracle_start_stuck:<parent>` (visible in the report), still no charge.
   - ADOPT as `running` (consumed: `attempts += 1`, `run_ids.append`, one write): `ok` (incl. `ok already=True`, `runner.py:70`); `err already_run` (crash between start and save); `err busy` whose `holder.batch_id == run_id` (our own run after a crash; defensive, the runner normally answers `ok already=True`). A foreign `busy` is told apart by comparing `holder.batch_id` with the id this attempt would use; a missing holder counts as foreign.
   - Charged infra try (consumed, `tries.append(<error>)`): `worktree_failed`, `spawn_failed`, `fetch_failed`, any other exit-4 `GitError.kind` (`runner.py:54,58`), and any error string not in this table.
   - Deterministic, NO retry, entry -> `unresolved` at once with `tries=["deterministic:<err>"]`, nothing consumed (the run never started): `bad_sha`, `bad_nonce`, `bad_batch_id`, `bad_verb` (the oracle validates its own args, so these mean a bug) and `sha_mismatch` (`runner.py:96`). A deterministic error must not burn three tries to the same end.

## Implementation Steps

### Step 1: oracle types, ids, classification, the deps dataclass
File: `src/claudekit/queue/oracle_types.py` (new, <= 160 lines)
File: `src/claudekit/queue/oracle_deps.py` (new, <= 60 lines)
Action: create.
Details:
- Constants: `STATES = ("pending","running","yielding","match","mismatch","unresolved")`, `MAX_TRIES = 3`, `MAX_TIMEOUTS = 2`, `CI_RECHECK_S = 600`, `CI_WAIT_S = 21600`, `CANCEL_RETRY_S = 120`, `INFRA_EXITS = (124,125,126,143)`, `CI_VERDICTS = ("pending","ok","failed","unknown")`, `DETERMINISTIC_ERRORS = ("bad_sha","bad_nonce","bad_batch_id","bad_verb","sha_mismatch")`, `NO_CHARGE_ERRORS = ("lock_guard_timeout","lock_unreadable")`.
- Dataclasses `MemberCi(pr, head_sha, verdict, failed: List[str])` and `OracleEntry(parent_id, staging_sha, base_sha, members, seed, would_land_at, state="pending", attempts=0, run_ids=[], run_id=None, nonce=None, tries=[], yields=0, confirming=False, first_fail=None, flake=False, started_at, fresh_at, cancel_sent_at, decided_at, duration_s, exit, failed_tests=[], ci_verdict="pending", ci_checked_at, ci_members=[], ci_not_counted=[], cleaned=False, stuck=0, note="")` with `to_dict`/`from_dict` (unknown or mistyped field -> `ValueError`). `would_land_at` is copied at enrol from `Batch.finished_at`, which `batch.py:95` sets in the same statement as `state = "would_land"`; there is no separate Batch field and none is added. The entry's own verdict time is `decided_at`, so the two cannot be confused.
- `oracle_id(parent_id, attempt)`: `b-<parent date>-<sha256(f"{parent_id}:o{attempt}")[:6]>` (mirror `bisect_state.probe_id`; label `o` cannot collide with probe label `p{k}t{n}`). `run_nonce(seed, attempt)` = `bisect_state.derive(seed, f"oracle{attempt}")`. Both satisfy `runner_args.is_batch_id` / `is_nonce`.
- `classify(result: dict) -> "match"|"fail"|"infra"` per Decision 5 (state-dependent handling is the caller's, Step 7).
- `oracle_deps.py`: `@dataclass(frozen=True) class OracleDeps` with `store, journal, pro, git_for, reaper_for, ci, clock, heartbeat_s, cap_for, enabled`. Stage functions take `(deps, ...)`; `Oracle.__init__(self, deps: OracleDeps)`; no function or constructor exceeds 5 parameters.
Test: `tests/queue_flow/test_oracle_types.py` (<= 120 lines): ids pass the runner regexes; stable per (parent, attempt); 50 consecutive attempts give 50 distinct ids and nonces; distinct from `probe_id(parent,1,0)`; `classify` table (exit 0, 1, 2, 124, 125, 126, 143, cancelled, lost, timed_out); `from_dict` rejects an unknown key; `OracleDeps` is frozen; every name in `DETERMINISTIC_ERRORS` appears in the source of `runner_args.py`/`runner.py` (a rename breaks the test).
Done-when: `python3 -m pytest tests/queue_flow/test_oracle_types.py -q` green.

### Step 2: journal store, exclusive lock, audit log
File: `src/claudekit/queue/oracle_store.py` (new, <= 150 lines)
File: `src/claudekit/queue/oracle_lock.py` (new, <= 90 lines)
Action: create `OracleStore(root: Path)`; `exclusive(state_dir, wait_s, sleep, monotonic)` and `audit(root, record)` in the lock module.
Details: `<root>/<repo>.json` (repo name regex `[A-Za-z0-9._-]+`), `Journal(version=1, repo, since, entries, restarts: List[{at, kind: restart|retry, counted, mismatches, ci_failed, by, reason}])`; `load(repo)` returns `None` if missing, raises `OracleStoreError` on corrupt or oversize (> 512 KB), so a damaged journal halts the oracle with a note instead of silently resetting the count; `save` = tmp + `os.replace` (pattern of `bisect_state.StateStore.save`); `ensure(repo, now)` creates with `since=now`; `restart(repo, now, summary, by)` sets `since=now`, appends a row, keeps entries as history; `retry(repo, parent_id, now, by)` sets an `unresolved` entry to `pending` (tries cleared, `attempts` and `confirming` kept) or a decided entry with `ci_verdict == "unknown"` back to CI `pending`, and appends a `retry` row; `prune(journal, now, keep_days=60)`. `exclusive(...)` opens `<state_dir>/.dispatch.lock` (`O_CREAT|O_RDWR`, 0o600, the very file `Dispatcher.tick` locks) and polls `flock(LOCK_EX|LOCK_NB)` until `wait_s` elapses (CLI default `--wait 120`, because a full tick can outlast 30 s), then raises `OracleBusy`; no hidden retry loop, the CLI tells the owner to re-run. `audit(root, record)` appends one JSON line (`at, action, outcome, user, tty, reason`) to `<root>/audit.log` with `O_APPEND`; it never raises (a failed audit write is reported on stderr, and a SUCCESS path is refused if its audit line could not be written). No module-level state; `sleep`, `monotonic` injected.
Test: `tests/queue_flow/test_oracle_store.py` (<= 150 lines): round trip; atomic (no `.tmp`); corrupt file raises, never empties; oversize raises; bad repo name refused; `restart` keeps entries, moves `since`, appends a row; `retry` rules; prune keeps entries inside the epoch. `tests/queue_flow/test_oracle_lock.py` (<= 120 lines): `exclusive` blocks while another fd holds the flock, raises `OracleBusy` after `wait_s` (fake sleep/monotonic), succeeds once released; `audit` appends valid JSON lines and two appends do not truncate each other.
Done-when: both files green.

### Step 3: oracle git port
File: `src/claudekit/queue/oracle_git.py` (new, <= 90 lines)
Action: create `OracleGit(clone, run: RunEnv, env, remote="origin")` mirroring `staging_git.GitStaging` (`_git`, `_AUTH` credential helper, TIMEOUT_S).
Details: `has_commit(sha)` = `git cat-file -e <sha>^{commit}`; `pin(parent_id, sha)` = `git update-ref refs/queue/oracle/<parent_id> <sha>` (keeps the object alive without a branch); `unpin(parent_id)` = `update-ref -d`; `push_sha(sha, run_id)` = `git push --quiet origin <sha>:refs/heads/queue/batch-<run_id>` (never `--force`; both args validated with `runner_args.is_sha` / `is_batch_id`, else `StagingGitError("bad_id")`). Remote cleanup is NOT here: Step 10 reuses the injected `ReaperGit` (`remote_tip` + `delete_remote`, `reaper_git.py:49-58`).
Test: `tests/queue_flow/test_oracle_git.py` (<= 110 lines): (a) argv exactness with `FakeRunEnv`: no `--force`/`-f`/`+`, sha and id validated; (b) behavioural with `GitFix`: after `push_sha` the bare origin lists `refs/heads/queue/batch-<id>` at the sha; `pin` then `unpin` leaves no ref; `has_commit` false for an unknown sha.
Done-when: green.

### Step 4: forge CI adapter
File: `src/claudekit/queue/forge_ci.py` (new, <= 150 lines)
File: `src/claudekit/queue/forge_gh.py` (edit, `_pages` at line 27 -> public `decode_pages`; update its one caller at line 86)
Action: (a) rename `_pages` to `decode_pages` (no test imports it). (b) `forge_ci.py`: `CiFacts(verdict, failed: Tuple[str,...], not_counted: Tuple[str,...])`; pure `summarize(check_runs, statuses) -> CiFacts` per Decision 6; `GhCi(run: RunEnv, env)` with `member_ci(slug, sha) -> CiFacts` calling `gh api --paginate "repos/<slug>/commits/<sha>/check-runs?filter=latest"` and `gh api repos/<slug>/commits/<sha>/status` through `RunEnv` (no shell); `sha` validated with `is_sha`, `slug` with the `_SLUG` pattern from `dispatch_config`; bad JSON or non-zero gh -> `ForgeError`; a gh failure whose output says 403/404 "Resource not accessible" -> `ForgeError("ci_forbidden")`.
Test: `tests/queue_flow/test_forge_ci.py` (<= 190 lines): `summarize` table: all success -> ok; one failure -> failed with the check name; in_progress -> pending; failure beats pending; **a cancelled latest check -> unknown (never ok), even next to successes; only skipped -> unknown; skipped + success -> ok with the skipped in `not_counted`; neutral/stale like skipped; zero check-runs and zero statuses -> unknown**; status `error` -> failed; a re-run pair (old failure + newer success for one name, as `filter=latest` returns) -> ok; a re-run still `in_progress` -> pending. `GhCi` over two pages with a fake `RunEnv`; argv contains `filter=latest`; gh 403 -> `ForgeError` reason `ci_forbidden`; bad sha refused before any process call. `test_forge_gh.py::test_label_actor_latest_across_two_pages` stays green.
Done-when: both files green.

### Step 5: ports for the dispatcher
File: `src/claudekit/queue/dispatch_ports.py` (edit, 111 -> <= 135 lines)
Action: add `class CiPort(Protocol): def member_ci(self, slug, sha) -> CiFacts` and `class OraclePort(Protocol): def holds_runner(self, repo) -> bool` and `def step(self, repo, repo_cfg, report, allow_start: bool = True) -> None`. Import `CiFacts` under `TYPE_CHECKING` to avoid a cycle.
Test: covered by Steps 7-14 through the real classes; `mypy` checks the protocols.
Done-when: `mypy` clean.

### Step 6: shared test rig and trust-boundary regression (before the state machine)
File: `tests/queue_flow/helpers/oracle_fakes.py` (new, <= 150 lines)
File: `tests/queue_flow/helpers/oracle_rig.py` (new, <= 150 lines)
File: `tests/queue_flow/test_oracle_verbs.py` (new, <= 90 lines)
Action: `oracle_fakes.py`: `FakeOracleGit` (records calls; scriptable `has_commit`, push failure), `FakeCi` (scriptable per sha, incl. `ForgeError`), `FakeReaperGit`, `StrictProPort` (wraps `dispatch_fakes.FakeProPort`: REFUSES a reused batch id with `{"kind":"error","error":"already_run"}` the way `runner.py:46` does once a result exists, so a yield test fails if ids are reused; scriptable `busy` with `holder`, scriptable start errors from the Decision 9 table, scriptable results). `oracle_rig.py`: `make_oracle(tmp_path, **kw)` returning oracle, store, clock handle and fake Pro, `would_land_queue(...)` builder, `assert_no_force(argvs)`. `test_oracle_verbs.py`: `runner_args.parse("oracle <id> <sha> <nonce>")` raises `bad_verb`; `parse("start <oracle_id> <sha> <nonce>")` is a valid `start`; `ProClient.start` with an `oracle_id(...)` and an `ssh` fake builds exactly `start <id> <sha> <nonce>` (the oracle widens nothing at the trust boundary); **rig self-tests with behaviour: `StrictProPort` answers `already_run` on a reused id and `ok` on a fresh one; `FakeCi` raises its scripted `ForgeError`; `make_oracle`'s first `step` on an empty queue changes nothing** (proves the rig can fail before state-machine tests trust it).
Done-when: `python3 -m pytest tests/queue_flow/test_oracle_verbs.py -q` green.

### Step 7: enrol and hold stages (poll, yield, confirm, verdict)
File: `src/claudekit/queue/oracle_enrol.py` (new, <= 90 lines)
File: `src/claudekit/queue/oracle_hold.py` (new, <= 170 lines)
Action: stage functions taking `(deps: OracleDeps, ...)`, each <= 50 lines, <= 5 params, no module state.
Details:
- `oracle_enrol.enrol(deps, repo, journal, now)`: runs even when `allow_start` is False. For each queue batch with `state == "would_land"` and `parse(finished_at) >= journal.since` not yet in the journal: if `git.has_commit(staging_sha)` -> `git.pin(...)`, append `OracleEntry(seed=batch.nonce, would_land_at=batch.finished_at, ...)`; else append it as `unresolved` with `tries=["sha_missing"]`, `cleaned=True`, note `oracle_sha_missing:<id>` (blocks PASS). Save. Only entries with `would_land_at >= since` are candidates later (older ones are epoch history).
- `oracle_hold.poll(deps, repo, entry, ...)`: the single holding entry (`running` or `yielding`, at most one): `reply = pro.status(run_id, nonce)` (`ProUnreachable` -> `None`) -> `dispatch_reconcile.judge(synthetic Batch(id=run_id, staging_sha, nonce, started_at, state="testing"), reply, entry.fresh_at, now, heartbeat_s)`, then apply the Decision 5 table keyed on the state read BEFORE the tick changes it.
  - `wait` and `running` and not `idle(...)`: `pro.cancel(run_id)` (best effort; `ProUnreachable` tolerated), state `yielding`, `yields += 1`, `cancel_sent_at = now`, note `oracle_yield:<parent>`. `wait` and `yielding` and `now - cancel_sent_at >= CANCEL_RETRY_S`: resend `cancel`.
  - `green` -> `match` (`flake=True` when `confirming`, note `oracle_flake:<parent>`); `red` -> `classify`: `fail` and not `confirming` -> `first_fail`, `confirming=True`, `pending`, no charge; `fail` and `confirming` -> `mismatch`; `infra` -> `yielding`: free; `running`: charge, two `timed_out` -> `unresolved("suite_timeout")`, three tries -> `unresolved`, else `pending`; `lost` -> `yielding`: free; `running`: best-effort `cancel`, then charge. Update `fresh_at` on `fresh` replies. A re-run never reuses the old id.
  - Set `decided_at`, `duration_s` on a decided state; save after every transition.
- `idle(snap, cap)` (pure, in `oracle_hold.py`): `bt.active_batch(snap) is None and not Bisector.pending(snap) and not snap.paused and not bt.select(snap, (), cap)`.
Test (each file <= 200 lines, setup in the helpers):
- `test_oracle_enrol.py`: enrolled once (second `step` adds nothing); `would_land_at` equals the batch's `finished_at`; a batch finished before `since` not enrolled; MISSING SHA -> `unresolved` with `tries == ["sha_missing"]` and note; red/cancelled batches never enrolled; pin recorded; enrol still happens with `allow_start=False`.
- `test_oracle_run.py`: green -> `match`, one `start` with the oracle id and the ORIGINAL staging sha; exit 124 twice then 0 -> `match`, `tries == ["infra","infra"]`, three distinct ids and nonces; three infra -> `unresolved`; **two `timed_out` -> `unresolved` reason `suite_timeout`, no third `start`**; **lost while `running` -> try charged and `cancel` sent; lost while `yielding` -> NO charge; cancel succeeds then `status` says `lost` -> free**; a run that finishes green while `yielding` -> `match`; decided entry cleaned for EVERY id in `run_ids` (tip equal -> deleted, moved tip -> kept, unpin called; Step 10).
- `test_oracle_confirm.py` (OD1): first real failure -> `pending`, `confirming`, `first_fail` set, `tries == []`; the confirm run uses a NEW id/nonce (StrictProPort) and when it fails -> `mismatch` with both failure sets; when it passes -> `match` with `flake == True`, note `oracle_flake`; infra during the confirm charges a try and keeps `confirming`; confirm entries start before older plain pending entries; `unresolved` while `confirming` keeps `first_fail`, never becomes `mismatch`; a yield during the confirm keeps `confirming` and re-runs on a new id.
- `test_oracle_idle.py`: not started while a batch is `testing`, while bisecting, with a waiting ready entry, when paused; starts when idle; `running` + new ready entry -> `cancel`, `yielding`, `holds_runner` true until `status` says done, then `pending` with `yields == 1`, `tries == []`; `cancel` re-sent after 120 s; **after a yield, a lost run and a confirm the next start uses a NEW id and nonce against `StrictProPort` and is accepted, never `already_run`**; `attempts` only grows; two pending entries run strictly one at a time, oldest first.
Done-when: the four files green.

### Step 8: start stage
File: `src/claudekit/queue/oracle_start.py` (new, <= 140 lines)
Action: `start_one(deps, repo, journal, ctx)` and a table-driven `apply_start_reply(entry, reply, run_id)` implementing Decision 9 (a dict keyed by error name -> handler, so a new error is a table row, not an `if` edit).
Details: when idle (fresh `store.load`) and `allow_start`, pick the oldest `pending` candidate by `(not confirming, would_land_at)`; if `not git.has_commit(staging_sha)` -> `unresolved` (`sha_missing`); else `run_id = oracle_id(parent, entry.attempts)`, `nonce = run_nonce(seed, entry.attempts)`, `git.push_sha(staging_sha, run_id)`, `pro.start(run_id, sha, nonce)`, apply the Decision 9 table: no-charge replies bump `entry.stuck` and note `oracle_busy`/`oracle_start_stuck`; adopt replies set `running`, `attempts += 1`, `run_ids.append(run_id)`, `started_at = fresh_at = now`, `stuck = 0`, saved in ONE write; charged errors consume the id and `tries.append`; deterministic errors set `unresolved` without consuming. Own-run vs foreign `busy`: `reply["holder"]["batch_id"] == run_id` -> adopt; anything else (incl. no holder) -> foreign, no charge.
Test: `tests/queue_flow/test_oracle_start_errors.py` (<= 190 lines), parametrised per Decision 9 row: `ProUnreachable`, push failure, foreign `busy`, `lock_guard_timeout`, `lock_unreadable` -> same id retried next tick, `attempts` unchanged, nothing charged; **20 consecutive no-charge failures add `oracle_start_stuck`, still no charge**; `ok already=True`, `already_run`, own-id `busy` -> adopted as `running`, next `status` read; **crash simulation: run `step`, restore the pre-start journal copy, run `step` again -> exactly one suite on the Pro, entry adopted (three variants)**; `worktree_failed`/`spawn_failed`/`fetch_failed`/an unknown string -> id consumed, try charged; `bad_sha`, `bad_nonce`, `bad_batch_id`, `bad_verb`, `sha_mismatch` -> `unresolved` at once, nothing consumed, NO second `start`.
Done-when: that file green.

### Step 9: CI cross-check stage (own module, own test)
File: `src/claudekit/queue/oracle_ci.py` (new, <= 120 lines)
Action: `ci_stage(deps, repo, journal, now)` and pure `aggregate(members) -> str` (Decision 6).
Details: for each decided entry with `ci_verdict == "pending"` and (`ci_checked_at` is None or `now - ci_checked_at >= CI_RECHECK_S`): `ci.member_ci(slug, member.head_sha)` per member; aggregate; `ok`/`failed` are final; `pending`/`unknown` stay `pending` until `now - decided_at > CI_WAIT_S`, then `unknown`. `ForgeError("ci_forbidden")` -> `unknown` at once, note `oracle_ci_forbidden`; any other `ForgeError` leaves `pending`, note `oracle_ci_error`. `ci_not_counted` and per-member verdicts are stored for the report. No off switch: `unknown` blocks PASS by design (OD4). Its own module so the CI cross-check (blocked on the PAT grant) can be built, tested and reworked without touching the run state machine.
Test: `tests/queue_flow/test_oracle_ci_stage.py` (<= 190 lines): member CI `failed` -> `ci_verdict == "failed"` while the run verdict stays `match`; `pending` rechecked only after 600 s; stays pending 6 h then `unknown`; `ci_forbidden` -> `unknown` immediately with the note; other `ForgeError` stays pending; **cancelled-only, skipped-only and no-CI members block (unknown), never `ok`**; success + skipped -> ok; aggregate precedence (failed > pending > unknown > ok).
Done-when: green.

### Step 10: cleanup stage and the `Oracle` facade
File: `src/claudekit/queue/oracle_clean.py` (new, <= 80 lines)
File: `src/claudekit/queue/oracle.py` (new, <= 120 lines)
Action: `oracle_clean.clean(deps, repo, journal)`; `Oracle(deps).step(repo, repo_cfg, report, allow_start=True)` and `holds_runner(repo)`.
Details:
- `clean`: each decided/unresolved entry with `cleaned == False`: for every id in `run_ids`, `rb = deps.reaper_for(repo)`; if `rb.remote_tip(f"queue/batch-{id}") == staging_sha` -> `rb.delete_remote(...)`; then `git.unpin(parent)`; `cleaned=True`. Idempotent; failures leave `cleaned=False`. Never deletes a branch whose tip differs (same rule as `reaper._reap_target`).
- `Oracle.step` (never raises past `follow_up`'s try; failures become report notes `oracle_failed:<Exc>`): `journal.ensure(repo, now)`; if `not enabled` return; then enrol -> poll the holding entry -> start (only if `allow_start` and no holding entry) -> `ci_stage` -> `clean` -> `journal.prune`. `holds_runner(repo)` = journal has an entry in `running`/`yielding` (`False` on a missing journal or when disabled).
Test: cleaning is covered in `test_oracle_run.py` (Step 7). Add a facade test to `test_oracle_enrol.py`: `enabled=False` -> no journal write, no calls; a call-order recorder in the fakes shows enrol, poll, start, ci, clean. Both files stay <= 200 lines (overflow goes to `test_oracle_idle.py`).
Done-when: the Step 7 and Step 9 files green.

### Step 11: counter report
File: `src/claudekit/queue/oracle_report.py` (new, <= 160 lines)
Action: `summarize(journal, now) -> Report` (frozen dataclass: `since, days, counted, matches, mismatches, flakes, undecided, unresolved, ci_failed, ci_pending, ci_unknown, remaining_days, remaining_batches, blocked_by, restarts, g1`, plus `mismatch_rows`, `flake_rows`, `ci_rows`, `unresolved_rows`) and `render(report) -> str` / `as_dict`. Only entries with `would_land_at >= since` count. Rules exactly as Decision 7; `days` fractional (2 decimals); `remaining_*` never negative; the text always prints the last `restarts` row (restart or retry).
Test: `tests/queue_flow/test_oracle_report.py` (<= 190 lines): 9 matches over 8 days -> COUNTING, remaining_batches 1; 10 matches over 6.9 days -> COUNTING; 10 over 7.0 days -> PASS; one mismatch -> FAIL even with 20 matches; one CI `failed` with `match` -> FAIL; 10 matches + 1 `pending`/`running`/`confirming` entry -> COUNTING with `blocked_by` naming it; 10 matches + 1 `unresolved` (incl. `sha_missing`, `suite_timeout`) -> not PASS; CI `pending` or `unknown` blocks PASS; **a member with no CI result blocks PASS; flakes are printed and counted but do not block PASS**; entries before `since` ignored; JSON round-trips; empty journal -> COUNTING, 0 of 10.
Done-when: green.

### Step 12: preflight (timeout check)
File: `src/claudekit/queue/oracle_preflight.py` (new, <= 100 lines)
Action: `check_timeout(runner_cfg_path, queue, suite_s_floor=3750) -> PreflightResult(ok, required_s, configured_s, reason)`.
Details: reads `runner_config.load(path)` (`runner_config.py:115`; default `DEFAULT_CONFIG`, so it works only where a runner config exists, i.e. the Pro; elsewhere returns `skipped: no runner config on this host`). `required_s = max(suite_s_floor, 1.5 x median duration of the last 10 real batches that reached would_land/green/landed)` (`finished_at - started_at` from the mirrored `queue.json`; fewer than 3 batches -> the floor alone). `ok` iff `suite_timeout_s >= required_s`. Catches a mis-set timeout before the first oracle run; Decision 5 (two `timed_out`) covers a timeout changed later.
Test: `tests/queue_flow/test_oracle_preflight.py` (<= 120 lines): default 1800 vs ~50 min batches -> not ok with a message naming both numbers; 7200 -> ok; no runner config -> skipped, not a failure; fewer than 3 batches -> floor only; malformed config -> reported, never raises.
Done-when: green.

### Step 13: CLI subcommand (read, preflight, typed `restart`/`retry`)
File: `src/claudekit/cli/queue/oracle.py` (new, <= 130 lines)
File: `src/claudekit/cli/queue/oracle_write.py` (new, <= 120 lines)
File: `src/claudekit/cli/queue/__init__.py` (edit, 132 -> <= 142 lines)
Action: `oracle.add_parsers(qsub, common)` registers `oracle` with parents `common` (`--root`, `--config`, `--repo`), `--json`, an optional positional `action` in (`report` default, `preflight`, `restart`, `retry`), `--yes`, `--wait` (seconds, default 120), `--runner-config` (preflight) and, for `retry`, a parent id. `__init__.py`: call `oracle.add_parsers(qsub, common)` next to `command.add_parsers` (line 59) and route `args.queue_cmd == "oracle"` to `oracle.run(args)` lazily (same pattern as `dispatch`, lines 94-97).
Details:
- Config resolution (one helper `_resolve(args)`): `--root <dir>` -> read-only mode, state dir `<dir>`, no config read (so `restart`/`retry` are refused). Otherwise `claudekit.queue.config.load(args.config)` (`config.py:62`; `ConfigError`, incl. a missing default config, -> exit 2 naming the path and "use --root for a read-only report"). `report`/`preflight` read from `cfg.read_dir()` (both hosts: Air `state_dir`, Pro `mirror_dir`); `restart`/`retry` use `cfg.state_dir` and require `cfg.role == "air"` (pattern `grant.py:28`). One repo required when several exist (exit 2, same style as `dispatch --dry-run`).
- `report`: text or `--json`; exit 0 for PASS/COUNTING, 1 for FAIL, 2 for usage/store errors. `preflight`: `oracle_preflight.check_timeout`, exit 1 when not ok.
- `oracle_write.guard(args, cfg, io)` (OD3): every `restart`/`retry` attempt first appends an audit record (`oracle_lock.audit`), then is refused with exit 2 unless ALL hold: not `--root`; `cfg.role == "air"`; `--yes`; `io.isatty_in()` and `io.isatty_out()` both true (`io` is a tiny injected object defaulting to `sys.stdin/stdout.isatty`, so tests cover both branches without a terminal). No TTY -> "needs_tty: restart/retry are owner-typed only" (scripts and agent shells have no TTY). The audit record carries user (`getpass.getuser()`), tty name (`os.ttyname` when available) and outcome (`refused:<why>` / `done`). The write then runs INSIDE `oracle_lock.exclusive(cfg.state_dir, wait_s=args.wait)` so it never interleaves with a tick; `OracleBusy` -> exit 2 "dispatcher is mid-tick, re-run in a minute". `restart` records a row with the prior counted/mismatch/ci_failed figures and `by`.
Test: `tests/queue_flow/test_oracle_cli.py` (<= 170 lines): real CLI subprocess (`ck queue oracle --root <tmp> --repo r --json`) over a journal fixture: PASS exit 0, FAIL exit 1, corrupt journal exit 2; text output has days, counted, mismatches, flakes, blockers; **`--config` with a missing default config -> exit 2 naming the path; role `pro` reads `mirror_dir` and `restart` is refused; role `air` reads `state_dir`**; `preflight` exit codes.
Test: `tests/queue_flow/test_oracle_restart.py` (<= 190 lines), `--config` fixture with role `air` and the in-process `run(args, io=FakeIo(...))` for the TTY branch: with a TTY and `--yes`, `restart` moves `since`, appends a row, then `report` shows 0 counted; **the same command in a real subprocess (no TTY) exits 2 `needs_tty` and the journal is byte-identical**; refused without `--yes`, under `--root`, with role `pro`, with only stdin a TTY; every attempt (refused or done) leaves one audit line; **while a test process holds `<state_dir>/.dispatch.lock` with `flock`, `restart --yes --wait 1` (TTY faked) exits 2 (busy) and the journal is byte-identical; after release it succeeds**; `retry` turns an `unresolved` entry into `pending` and an `unknown`-CI entry back to CI `pending`, writing a `retry` row.
Done-when: both files green.

### Step 14: dispatch wiring
File: `src/claudekit/queue/dispatch_config.py` (edit)
File: `src/claudekit/queue/dispatch.py` (edit)
File: `src/claudekit/queue/dispatch_follow.py` (edit)
File: `src/claudekit/cli/queue/dispatch.py` (edit)
Action:
- `dispatch_config.py`: add `"oracle"` to `_KEYS` (lines 14-17) and a field `oracle: int = 1` parsed with `_int(raw, "oracle", 1, 0, 1)`; unknown-key rejection (line 126) stays.
- `dispatch.py`: add `oracle: Optional[OraclePort] = None` to `Deps` (after `reaper_for`, line 40); in `_build` (line 133) extend the early return with `or (self.d.oracle is not None and self.d.oracle.holds_runner(repo))`. Growth <= 12 lines, stays < 300. The tick lock (lines 181-190) is unchanged.
- `dispatch_follow.py` `follow_up` (line 44). Its return paths (read on the identically-shaped older tree; re-read on S12 and `grep return` before editing): (1) `if repo_cfg is None: return` (line 47): no clone config, the oracle cannot run, stays a return, pinned by a test; (2) the bisect-failure `except` `return` (line 55); (3) `if d.reaper_for is None: return` (line 57); (4) falling off the end after the reaper block. Change: add `_oracle_step(d, repo, repo_cfg, report, allow_start)` (guarded: `if d.oracle is None: return`; `try/except Exception` -> note `oracle_failed:<Exc>`). Call it (a) inside the bisect `except` with `allow_start=False` immediately before its `return` (enrol and poll continue, no new start while the bisector state is unknown), and (b) after the bisect block succeeds, `allow_start=True`, BEFORE the `reaper_for is None` check and the reaper block. Result: the oracle step runs exactly once on every path past `repo_cfg is None`, including `reaper_for is None`, and always before the reaper (a batch it would drop is enrolled first). Any extra `return` found on the real tree is treated as one more path to cover.
- `cli/queue/dispatch.py` `_tick` (lines 97-115): build `Oracle(OracleDeps(...))` with `OracleStore(cfg.state_dir / "oracle")`, `GhCi(run_env, env)`, `OracleGit` per repo, `reaper_for`, `enabled=bool(cfg.oracle)`; pass as `Deps.oracle`; `_dry_run_dispatcher` leaves it `None` (the plan stays read-only).
Test: `tests/queue_flow/test_dispatch_oracle.py` (<= 190 lines) using `dispatch_fakes.Rig`: a tick that reconciles green then (idle) starts the oracle and does NOT build a second batch the same tick; oracle `running` + a new ready entry: `cancel` sent, `_build` makes no staging push (`FakeStagingGit` records no `push_batch`), the next tick after the cancel completes builds; bisect failure -> oracle enrols but starts nothing; **`reaper_for = None` -> the oracle still enrols; `repo_cfg = None` -> no oracle call, no exception; a table test: on every path through `follow_up` (repo_cfg None, bisect failure, reaper None, normal) the oracle's `step` is called 0, 1 (`allow_start=False`), 1, 1 times**; oracle step runs before the reaper; oracle exception -> note `oracle_failed:*`, tick still completes; `oracle = 0` -> no oracle calls. Extend `tests/queue_flow/test_dispatch_config.py`: `oracle` accepts 0/1, rejects 2 and "yes", default 1 (<= 25 added lines, file stays <= 200).
Done-when: those two files green, plus existing `test_dispatch_tick*.py`, `test_dispatch_follow.py`, `test_dispatch_lease.py` unchanged and green.

### Step 15: docs and changelog
File: `docs/queue-flow/DISPATCH.md` (edit)
File: `docs/queue-flow/INSTALL.md` (edit)
File: `changelog.d/queue-g1-oracle.md` (new)
Action:
- DISPATCH.md: new `## G1 oracle` section after `## Dry-landing` (lines 55-58): enrol, idle definition, yield-by-cancel and re-run on a new id, one confirm re-run and flakes, monotonic attempt ids, verdicts, infra vs mismatch, the start-error table summary, CI check (latest per check name; cancelled/skipped never green; no CI result = unknown = blocks PASS), counter and PASS/COUNTING/FAIL with `blocked_by`, owner-typed `restart --yes`/`retry` (TTY required, audited), `preflight`, journal path and `audit.log`, `oracle` key, "uses the existing `start` verb under a new batch id". Troubleshooting: "oracle never starts: not idle, paused, or `oracle: 0`"; "`unresolved` with reason `suite_timeout`: raise Pro `suite_timeout_s` (`ck queue oracle preflight` on the Pro)"; "CI `unknown` with `oracle_ci_forbidden`: PAT lacks Checks: Read".
- INSTALL.md (Air section A1, lines 70-78, and the config JSON near lines 105-108): PAT = Contents RW, Pull requests R, Commit statuses R, Metadata R, **plus Checks R (required: without it G1 cannot PASS)**; optional `"oracle": 1`; Pro section: "set `suite_timeout_s` from the G0 suite timings, then run `ck queue oracle preflight`".
- `changelog.d/queue-g1-oracle.md`: copy the header line of `changelog.d/queue-s12-bisect.md`, add 2 bullets (oracle re-run with confirm + CI cross-check; `ck queue oracle` counter and owner-typed restart).
Test: `tests/queue_flow/test_launchd_templates.py` and the docs-drift gate stay green (`python3 scripts/gen-docs.py --check`); no counts hand-edited.
Done-when: gen-docs check passes.

### Step 16: full verification (once, at the end)
Action: `ruff check src/ tests/ scripts/ .claude/operations/scripts/`, `mypy`, `python3 -m pytest tests/queue_flow -q`, then the CLAUDE.md Definition-of-Done commands. Limits: every new src file <= 300 lines, every new test file <= 200 (`wc -l`), no function > 50 lines or > 5 parameters. One full suite on the stack tip per the owner's instruction (one full suite for a stacked set of branches, not per step).
Done-when: all pass; evidence in the PR description.

## Testing Strategy
Unit tests with injected fakes (clock, `ProPort`, git port, CI port); one real-git test (Step 3), one real-CLI subprocess test plus the flock-contention test (Step 13), one integration test through the real `Dispatcher.tick` (Step 14), one trust-boundary regression and rig self-tests that prove the fakes can fail (Step 6). Every step names its test file. Deterministic: no network, no sleep, fake clock. Regressions for the bugs this design avoids: (a) a yield, confirm or lost run must not reuse a run id (`StrictProPort`, Step 7); (b) the oracle must not make `_build` push a doomed staging branch (Step 14); (c) a dispatcher death between `start` and the journal save must not respawn the suite (three adoption variants, Step 8); (d) `restart` must never interleave with a tick and never run without a TTY (Step 13); (e) a missing sha, an unresolved entry, or any CI that is not a real success can never yield PASS (Steps 7, 9, 11); (f) a deterministic start error must not burn three tries (Step 8).

## Validation commands
```
python3 -m pytest tests/queue_flow -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
ck queue oracle --root <fixture-state> --repo claudekit --json
ck queue oracle preflight --repo claudekit    # on the Pro
```
Live check after deploy (owner): `ck queue oracle --repo claudekit` on the Air prints `COUNTING` with `0 of 10 batches, 0.0 of 7 days` after the first oracle tick, then moves as batches reach `would_land`.

## Rollback Plan
`"oracle": 0` in the Air dispatch config disables every oracle call at once (no code revert, journal kept). Full revert = revert the PR; `<state_dir>/oracle/` and stray remote `queue/batch-b-*` oracle branches are harmless and can be deleted by hand (the reaper ignores them, `reaper.py:45` builds targets only from `batch.id`). Nothing in `queue.json`, the runner, or the ssh key changes.

## Risk Assessment
- Starvation: on a busy queue the Pro is never idle, so the count stalls (days pass, batches do not). Intended ("at idle"); the readout shows undecided entries and `blocked_by`.
- Yield costs (OD2): a real batch arriving mid-oracle waits ~10-70 s (cancel grace + one tick) and the oracle restarts from zero later on a new id; with a ~50 min suite and frequent arrivals it may rarely finish. Accepted; waiting instead rejected because it breaks the 20-minute ETA promise.
- Confirm cost (OD1): a real failure costs a second ~50 min run before it is a verdict. Flakes are visible (`flakes`) though they never fail G1.
- `unresolved` is a dead end for PASS until `retry`/`restart`, deliberate so a silent gap cannot pass; both need a human at a terminal.
- CI dependency (OD4): PASS needs the Checks: Read grant; until then every batch is `unknown` and the readout names `oracle_ci_forbidden`. Strictness cost: batches whose PRs had no CI or whose latest check was `cancelled` block PASS until a re-run/`retry` (O10 on the skipped reading).
- Pro timeout: guarded by the Step 12 preflight (advisory; runs only on the Pro) and by the two-`timed_out` stop.
- Batches reaped before the oracle's next tick are never seen: mitigated by running the oracle step before the reaper on every path past `repo_cfg` (reviewer: acceptable); bounded by the tick interval.
- God-node: `dispatch.py` and `dispatch_follow.py` are central to every tick; edits are guarded (`oracle is None`, `try/except`) and existing tick tests must stay green. `project-graph.py` was not run: UNVERIFIED blast radius beyond the files read.
- UNVERIFIED: Phase 0 prior searches (`review-record.py rejections search "queue oracle would_land rerun"`, `knowledge-ledger.py search "queue oracle G1"`) and `ck decide match` were not run in either planning run (no shell); silence is not evidence. The implementer runs all three before Step 1, names any hit in the HANDOFF, and treats a prior rejection as a reason to re-read, not proof.
- UNVERIFIED: `gh api` returns 403/404 "Resource not accessible" for a PAT without Checks: Read (any non-zero gh exit is a `ForgeError`, only the `ci_forbidden` label depends on it); how `gh api --paginate` frames `/check-runs` pages (`decode_pages`, two-page test in Step 4); that the Pro-side `_prepare` accepts a start id absent from `queue.json` (the reviewer could not confirm; the first live run shows it, and a failure surfaces as a deterministic/charged error, not a silent pass); the full set of exit-4 `GitError.kind` strings (unlisted ones degrade to three charged tries, not a wrong verdict).
- Security: no new ssh verb, no new key, no `--force`, no trunk push; sha/id/slug validated before any process call; journal values never interpolated into a shell; the bot token stays in the subprocess env only (`scrub_env`). The one new write path (`restart`/`retry`) can erase a failing verdict, hence OD3: TTY + `--yes` + Air role + flock + audit log + permanent journal row.

## Open questions (nothing blocks the plan; ask with buttons plus an Answer box, G-019)
- O1-O5, O7, O8: answered (design, OD1-OD4, `unresolved` blocks PASS). O6: optional board tile for the counter: deferred.
- O9: Pro `suite_timeout_s` value: owner sets it from the G0 timings in the Pro runner config; the preflight demands >= 3750 s or 1.5 x the observed median.
- O10: Decision 6 reads OD4 as: a `cancelled` latest check makes the member `unknown`; `skipped|neutral|stale` contribute nothing, and a member with at least one real `success` plus only skipped extras is `ok`. Stricter alternative: any skipped check makes the member `unknown` (blocks batches whose workflows have conditional jobs). Plan default: the reading above.

## Code Quality
New code only; no refactor beyond the `decode_pages` rename. Type hints everywhere (py3.9 target), no module-level mutable state, all effects injected through the frozen `OracleDeps`, one deletion implementation (`ReaperGit`) reused, `judge()` reused so the oracle and the real reconciler cannot drift. Functions <= 50 lines, complexity <= 10, <= 5 params. New cases are table rows (`classify`, the Decision 9 handler dict, the CI conclusion sets), not if/elif edits. Conventional commits, one concern per commit (types/deps/store, git+ci ports, rig, stages, report+preflight+cli, wiring, docs), `Co-Authored-By` line.

## Revision 1 changes (finding -> where resolved)
R = readiness critic (a2d97c5b), D = design critic (aabafe1b), V = reviewer (a07aff6c).
- R1 lost-after-cancel charging -> Decision 5 table keyed on state at poll time; Step 7 + `test_oracle_run.py`.
- R2 deterministic errors -> Decision 9 table; Step 8 + `test_oracle_start_errors.py`.
- R3 `would_land_at` -> Step 1: copied at enrol from `Batch.finished_at` (`batch.py:95`); entry verdict time renamed `decided_at`.
- R4 `follow_up` early returns -> Step 14: four paths enumerated, oracle on every path past `repo_cfg is None`, table test.
- R5 role/state_dir under `--config` -> Step 13 `_resolve` (`config.load`, `read_dir()` vs `state_dir`, missing config exit 2) + tests.
- R6 Status line / drifting line ranges -> "Next step" block uses step names; status lives in the handoff (also V4).
- R7 import-only check -> Step 6 behavioural rig self-tests. R8 flock wait -> `--wait 120`, exit-2 re-run message (Steps 2, 13). R10 G-035 cite -> corrected.
- R9, D1 (blocker), V2 `ck decide match` / Phase 0 searches -> cannot be run without a shell; stated plainly in "Agreed rules checked" and Risk Assessment; implementer runs them first and records ids in the HANDOFF (recording ids in this file would change the approval hash). G-019 noted as binding the coordinator.
- D2 PAT dependency -> Prerequisites (decided grant, hard dependency), INSTALL.md, `blocked_by`.
- D3 cancelled/skipped as green (blocker-class) -> OD4, Decision 6 rewritten, `none` removed; Steps 4, 9, 11 tests; reading flagged as O10.
- D4 flaky mismatch -> OD1 (Decision 5, Step 7, `test_oracle_confirm.py`, `flakes`).
- D5 `restart` authority -> OD3 (Steps 2, 13). V3 default-refuse without TTY -> same.
- D6 timeout preflight -> Step 12 + two-`timed_out` stop. D7 own `busy` run -> Decision 9 (`holder.batch_id == run_id`) + crash-simulation tests.
- D8 split CI cross-check -> own module and step (`oracle_ci.py`, Step 9). REJECTED as a separate plan: OD4 makes CI part of G1, so shipping it later would leave G1 unreachable.
- V1 `OracleDeps` and pre-split -> Step 1 dataclass; Steps 7-10 stage modules; `oracle.py` is a <= 120-line facade.
- V5 batch reaped between ticks -> no change (reviewer: acceptable); Step 14 also covers `reaper_for = None`.
- Owner decisions: OD1 -> Decision 5, Steps 7/11; OD2 -> Decisions 2-3, Step 7; OD3 -> Steps 2/13; OD4 -> Decision 6, Steps 4/9/11.
- Tier 3 unchanged; the path list grew 32 -> 46; steps 12 -> 16.

HANDOFF TO: reviewer
---
Plan File: /Users/omarmokhtar/IdeaProjects/claudekit-wt-queue-flow/.claude/plans/plan-queue-g1-oracle.md
Complexity: Complex
Paths affected: 46
Steps: 16
Risk Level: Medium
