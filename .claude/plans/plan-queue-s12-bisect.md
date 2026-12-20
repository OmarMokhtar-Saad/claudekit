# Plan: queue-flow S12 - red batch bisect + reaper (dry-landing only)

Status: round-1 findings applied (2026-12-20). Step 0 run by the main session 2026-12-20: decide match -> D-001, D-002, G-001, G-003, G-004 (none blocks: no main push, reaper deletes only dispatcher-created refs after terminal state); rejections search -> 1 unrelated prior (licence README); knowledge-ledger -> no match.
Tier: 3
Branch: feat/queue-s12-bisect (from origin/main with S1-S11). Validation python: any py3.9+ venv made with `pip install -e . && pip install --require-hashes -r tests/requirements.txt`, then `PYTHONPATH=.:src $VENV/bin/python -m pytest ...` (this session's venv: /private/tmp/claude-501/s/799871350426/scratchpad/venv-s5).

## Agreed rules checked
Step 0 match ids (the one list): D-001, D-002, G-001, G-003, G-004. G-035/G-040/G-046 below are standing global rules applied here, not match hits. D-001 (auto-land) / D-002 (20 min): not touched (S13). G-034 allow-list {claudekit}: untouched. G-001/G-004: no push of main here (dry-landing only). G-003: reaper deletes only dispatcher-created things after a terminal state. G-040: no module-level mutable state, src <=300 lines, tests <=200 lines, one helper for repeated checks (queue/checks.py). G-046: reaper/bisect never push PR branches. G-035: suite runs on the Pro only (failing verb).

Files:
  `src/claudekit/queue/bisect.py`
  `src/claudekit/queue/bisect_state.py`
  `src/claudekit/queue/bisect_apply.py`
  `tests/queue_flow/test_bisect.py`
  `tests/queue_flow/test_bisect_abort.py`
  `tests/queue_flow/test_bisect_state.py`
  `tests/queue_flow/test_bisect_apply.py`
  `tests/queue_flow/test_bisect_git.py`
  `tests/queue_flow/helpers/bisect_rig.py`
  `src/claudekit/queue/reaper.py`
  `src/claudekit/queue/reaper_git.py`
  `tests/queue_flow/test_reaper.py`
  `tests/queue_flow/test_reaper_git.py`
  `tests/queue_flow/helpers/reaper_fakes.py`
  `src/claudekit/queue/dispatch.py`
  `src/claudekit/queue/dispatch_follow.py`
  `src/claudekit/queue/dispatch_ports.py`
  `src/claudekit/queue/pro_client.py`
  `src/claudekit/queue/batch.py`
  `src/claudekit/cli/queue/dispatch.py`
  `tests/queue_flow/helpers/dispatch_fakes.py`
  `tests/queue_flow/test_dispatch_lease.py`
  `tests/queue_flow/test_pro_client.py`
  `tests/queue_flow/test_dispatch_follow.py`
  `docs/queue-flow/DISPATCH.md`
  `changelog.d/queue-s12-bisect.md`

## File sets per part
Part A (bisect):
- `src/claudekit/queue/bisect.py`
- `src/claudekit/queue/bisect_state.py`
- `src/claudekit/queue/bisect_apply.py`
- `tests/queue_flow/test_bisect.py`
- `tests/queue_flow/test_bisect_abort.py`
- `tests/queue_flow/test_bisect_state.py`
- `tests/queue_flow/test_bisect_apply.py`
- `tests/queue_flow/test_bisect_git.py`
- `tests/queue_flow/helpers/bisect_rig.py`
Part B (reaper):
- `src/claudekit/queue/reaper.py`
- `src/claudekit/queue/reaper_git.py`
- `tests/queue_flow/test_reaper.py`
- `tests/queue_flow/test_reaper_git.py`
- `tests/queue_flow/helpers/reaper_fakes.py`
Part C (wiring, after A and B):
- `src/claudekit/queue/dispatch.py` (edit, 257 -> ~266 lines)
- `src/claudekit/queue/dispatch_follow.py` (new, ~60 lines)
- `src/claudekit/queue/dispatch_ports.py` (edit: ProPort.failing)
- `src/claudekit/queue/pro_client.py` (edit: ProClient.failing)
- `src/claudekit/queue/batch.py` (edit: apply_red multi-member branch)
- `src/claudekit/cli/queue/dispatch.py` (edit: pass reaper factory into Deps)
- `tests/queue_flow/helpers/dispatch_fakes.py` (edit: FakeProPort.failing)
- `tests/queue_flow/test_dispatch_lease.py` (edit: test_red_with_cap_4_holds_batch, lines 91-100)
- `tests/queue_flow/test_pro_client.py` (edit: failing cases)
- `tests/queue_flow/test_dispatch_follow.py` (new)
- `docs/queue-flow/DISPATCH.md` (edit: tick order + red batch section)
- `changelog.d/queue-s12-bisect.md`
A and B file sets are disjoint; C touches neither. C is the only part that edits existing files.

## Phase 0 design precheck
Ownership model: the dispatcher is the single writer of state/. A red multi-member batch becomes `Batch.state="bisecting"` (non-ACTIVE, so the Reconciler never polls it as a suite; `_build` is blocked while one exists). Bisect progress lives in an A-owned sidecar `state/bisect/<batch_id>.json` (cache only: all run identities are derived deterministically from the batch, so a lost sidecar restarts at rerun 1 and re-sent runner calls are idempotent). Queue-file changes happen only through short store transactions using `append_event`. Value sits in: batch.py apply_red (entry point), dispatch_ports/pro_client (`failing` verb is missing on the dispatcher side), dispatch.py tick order. Files not covered by A/B alone => hence Part C. No schema change (schema.py/schema_types.py untouched).

## Existing APIs used (file:line)
- `Store.load(repo)`, `Store.transaction(repo)` (store.py; used dispatch_reconcile.py:81,97)
- `batch.py`: `ACTIVE` :14, `find_batch` :30, `members_of` :34, `select` :40, `make_ids` :47, `apply_red` :100-112 (C edits), `NEEDS_OWNER` :13, `LOST_CAP` :12; `checks.append_event` checks.py:32 (only event writer), `iso_utc` :28
- `StagingGit` protocol dispatch_ports.py:84-101 (method lines drift; re-grep in Step 0): `open_tree(batch_id, base)` (creates branch queue/batch-<id> with `worktree add -b`, so an existing branch makes it fail; worktree `<clone.parent>/<clone.name>-wt-batch-<id>`, staging_git.py:79-85), `merge(tree, sha)`, `tree_head`, `push_batch(tree, batch_id)`, `close_tree(tree)`. `staging.build` (staging.py:9) always uses CURRENT trunk, so bisect does NOT use it: probes are built on `batch.base_sha`.
- `ProPort` dispatch_ports.py:104-109 (start/status/cancel; `failing` missing -> C adds). `ProClient._call` pro_client.py:38; status reply includes `failing: {state, nonce, sha, result}` (runner_status.py:81-88), result = {nonce, sha, exit, failed_tests, duration_s}; `ProClient.status(batch_id, nonce=None)` :58.
- Runner `failing <batch> <sha40> <nonce> <tests...>` (runner_args.py:21-24, runner.py:37-115): fetches `queue/batch-<batch>` and requires head == sha; result files `failing.result.json` (runner_status.py:19-20); limits `MAX_RAW=4096`, `MAX_TESTS=50`, `is_test_id` runner_args.py:11-12,58.
- `dispatch.py`: `Deps` :26-37, `_build` guard :129, `_tick` reconcile :208, `_build` call :213-214.
- Test helpers: `Rig`, `FakeProPort`, `FakeStagingGit` (dispatch_fakes.py:72-170), `FixedClock`, `make_entry`, `seed_queue` (fakes.py:20-90), `GitFix` (gitfix.py:15-64).

## Design
**Entry into bisect (C1):** `batch.apply_red`, multi-member branch (lines 108-112): `batch.state="bisecting"`, `finished_at` stays None, each member `failure_reason="red_batch"`, `failed_tests=clean`, `append_event(..., "bisecting", "batch red; searching for the culprit")`, NO needs-owner flag (that was the S11 stop-gap). Single member keeps `suite_red` (B=1: a red PR fails directly, no bisect).
**Driver (A), one step per tick, poll outside a transaction, apply in a short one (same discipline as Reconciler):**
0. Inputs. Tests sent with every rerun and probe = `fit_tests(T)`, T = the `failed_tests` C1 stores on the members (from the red suite result). T empty -> `apply_abort(why="no failed tests to rerun")` (no full-suite fallback). `heartbeat_s` = `DispatchConfig.heartbeat_s` (default 600, dispatch_config.py:41), passed in by C3. A fresh reply = a status reply whose `failing.nonce` equals the current run's nonce and whose `failing.sha` equals the sha sent; each fresh reply (running or done) sets `fresh_at`. Every terminal apply (flaky, culprit, abort) sets the parent `state` AND `finished_at = iso_utc(now)`, so the reaper's grace clock starts.
1. rerun phase: `failing <parent.id> <parent.staging_sha> <nonce_i> <tests>` with `nonce_i = derive(parent.nonce, "rerun{i}")`. First rerun with exit!=0 -> prefix phase (short-circuit; not-all-pass is already proven). 3 reruns all exit 0 -> flaky: apply_flaky (parent -> "red"/terminal, members back to ready, event note "flaky: quarantined", alert = TickReport note `bisect_flaky:<id>`; the next normal build runs the full suite once).
2. prefix phase, k=1..N-1: (a) increment sidecar `build_try` and SAVE the sidecar first; (b) `probe_id = b-<date of parent>-<sha256(parent.id:p{k}t{build_try})[:6]>`; (c) `open_tree(probe_id, parent.base_sha)`, `merge` each `members[:k]` head sha in order (any `merge()` False = probe build error), `probe_sha = tree_head`, `push_batch`, `close_tree` (worktree always closed in a `finally`; the branch stays for the runner fetch and is deleted later by the reaper via `probe_branches`, which lists every `build_try` id up to the current one); (d) save `probe_sha`, then run `failing <probe_id> <probe_sha> <derive(parent.nonce,"p{k}t{build_try}")> <tests>`. A crash anywhere in (c) therefore resumes with a new `build_try` and a new branch name, so `open_tree -b` never collides with a leftover branch. First failing prefix k -> culprit = members[k-1], note lists PR 1..k. All N-1 pass -> culprit = member N by elimination (no probe needed). Linear scan = <=N-1 probes; PR3-of-4 = probes 1,2,3.
3. apply_culprit: culprit -> `failed`, failure_reason `bisect_culprit`, failed_tests; others -> `ready`, batch_id None, failure_reason None, failed_tests []; parent -> `red`; ONLY the culprit gets `attempts += 1` (innocent members and flaky outcomes never pay); culprit with attempts >= RED_CAP (3) after the increment gets `needs-owner`. Sidecar deleted.
4. Failure modes: Pro unreachable / failing refused / run `lost` / probe build error (incl. merge conflict) / T empty / no fresh reply for `heartbeat_s` -> apply_abort (parent `cancelled`, members ready, every member attempts+1, needs-owner only for a member that reaches RED_CAP, event says why). Abort charges every member on purpose: it is the only bound on an infra fault that would otherwise loop red -> bisect -> abort forever; busy -> wait; reply nonce/sha mismatch -> ignored (wait).
5. Test ids: `fit_tests` trims to MAX_TESTS and so `len("failing <id> <sha> <nonce> " + ids) <= 4096`.
**Reaper (B):** pure policy `reap(queue, git, ...)` over a `ReaperGit` port. Eligible batch: `created_by == "dispatcher"` and `state in ("red","would_land","landed","cancelled")` (never building/testing/bisecting/green) and `finished_at` older than `grace_s` (default 3600) and younger than `max_age_s` (7 days). Batches older than `max_age_s` are not touched and are reported as `skipped: too_old` (intended: an old leftover is the owner's call, not a silent delete). Targets = `queue/batch-<id>` (+ extra via injected `branches_of`). `batch.worktree == ""` (what `_build` writes today, dispatch.py:149-150) means "no worktree": the worktree step is skipped silently and the branches are still reaped. A non-empty worktree is removed only if `batch.worktree` equals exactly `<clone.parent>/<clone.name>-wt-batch-<id>` and `git worktree list` shows it on that branch. Order per target: remove worktree, remote branch (only if the target has a known sha AND `ls-remote` tip == that sha; a target with no known sha gets NO remote delete, skipped reason "no_sha"; plain `push --delete`, no force flags). `probe_branches` therefore returns `Target(branch, sha)` with the probe sha from the sidecar when known; probe ids with no recorded sha are deleted locally only and remote copies wait for owner cleanup (noted in Risk), then local branch (`branch -D` only if tip matches). Local branch is the "still to do" marker (no network call when none exists). Anything unlisted (foreign worktree/branch, other creator, non-terminal state, moved tip) survives. Never raises: returns `ReapReport(removed, skipped{target: reason})`.

## Step 0 preflight (builder, before any edit)
1. `ck decide match --text "merge queue claudekit dispatcher bisect reaper worktree branch delete"` : expect D-001, D-002, G-003, G-040, G-046; record ids.
2. `python3 .claude/operations/scripts/review-record.py rejections search "queue bisect reaper batch"` (exit 3 = none).
3. `python3 .claude/operations/scripts/knowledge-ledger.py search "queue bisect reaper batch"` (exit 3 = none).
4. `git -C <worktree> status -sb` clean on feat/queue-s12-bisect; `wc -l src/claudekit/queue/dispatch.py` (<=300 after C).
Done-when: ids recorded in the PR body; any hit re-read and named in Risk.

## PART A (builder A, worktree A; touches only Part A files)
### Step A1 `src/claudekit/queue/bisect_state.py` (+ `tests/queue_flow/test_bisect_state.py`)
`derive(secret, label)->32 hex`, `probe_id(parent_id, k, build_try)` (valid per `runner_args.is_batch_id`), `fit_tests(tests, head_len)`, dataclass `BisectState{batch_id, tests, phase="rerun", step=1, reruns:[int], started:bool, build_try:int=0, probe_sha:Optional[str], fresh_at:Optional[str]}`, `StateStore(root)` with `load/save/delete`, atomic tmp+`os.replace`, name validated by `is_batch_id`, corrupt/oversized file -> `load` returns None.
Done-when: tests prove determinism, ids always valid, fit_tests keeps total <=4096 and <=50, round-trip, corrupt file -> None, path traversal id refused. <=120 lines.
### Step A2 `src/claudekit/queue/bisect_apply.py` (+ `test_bisect_apply.py`)
Pure over Queue: `apply_flaky(queue, parent, now)`, `apply_culprit(queue, parent, index, failed_tests, now)`, `apply_abort(queue, parent, now, why)`; `RED_CAP=3`; only `append_event`; NEEDS_OWNER via `batch.NEEDS_OWNER`; each sets parent state + `finished_at`.
Done-when: culprit failed + failure_reason + failed_tests; others ready/batch_id None/failure_reason None and attempts UNCHANGED; note lists every PR of the prefix; culprit attempts+1; culprit with attempts 2 -> label needs-owner, with attempts 0 -> no label; innocent member with attempts 2 -> no label; flaky leaves nobody failed and no attempts change; abort cancels parent and charges every member; parent `finished_at` set by all three. <=130 lines.
### Step A3 `src/claudekit/queue/bisect.py` (+ `helpers/bisect_rig.py`, `test_bisect.py`, `test_bisect_abort.py`)
`FailingPort` Protocol (`failing`, `status`), `Bisector(store, pro, git, state, clock, heartbeat_s)` with `step(repo)->StepResult(kind: idle|wait|flaky|culprit|aborted, batch_id, runs)`, `pending(queue)->bool`, `probe_branches(batch)->List[Tuple[str, Optional[str]]]` (branch, sha) for every probe id up to the current `build_try`, sha from the sidecar when recorded (C3 maps these to reaper `Target`s; A does not import the reaper). The probe build (Design step 2a-d) is a private `_build_probe` in bisect.py. bisect.py <=280 lines (hard cap 300, G-040). Rig: `FakeFailingPro` (scripted exits per (batch_id, nonce); records the sha of every call), recording git, seeded 4-PR bisecting batch.
Done-when, test_bisect.py: (1) 4 PRs, PR3 bad, rerun 1 red -> culprit PR3, probe runs == 3, total failing runs == 4, PR1/2/4 ready and `batch.select(queue, (), 4)` returns [1,2,4] in order; (2) all 3 reruns pass -> flaky: exactly 3 failing calls, no `open_tree`, members ready, note contains "flaky", entries not failed; (3) probes built with `open_tree(probe_id, parent.base_sha)`, merges of members[:k] heads in order, `push_batch` then `close_tree` each, and the sha sent to `failing` == that probe's `tree_head`; (4) single member -> culprit with zero runs; (5) culprit 3rd failure -> needs-owner. <=200 lines.
test_bisect_abort.py: (6) busy reply -> wait, no state advance; stale-nonce reply ignored; (7) fresh Bisector over the same sidecar continues and re-sends identical args; (8) sidecar deleted mid-run -> restarts at rerun 1 with identical nonces; (9) crash after `open_tree` before the sidecar `probe_sha` save -> resume uses a new `build_try` probe id, no `open_tree` collision; (10) silence > heartbeat_s -> aborted; (11) merge conflict in a probe -> aborted, worktree closed; (12) empty failed_tests -> aborted. <=200 lines.
### Step A4 `tests/queue_flow/test_bisect_git.py` (real git)
Use `GitFix`: 4 PRs, PR3 adds `src/bad.py`; a fake Pro answers `failing` red iff `git cat-file -e <sha>:src/bad.py`, and asserts the sha equals the tip of `queue/batch-<batch>` on origin. Done-when: Bisector with a real `GitStaging` returns culprit PR3; origin has probe branches; trunk sha unchanged; no leftover worktrees.
### Part A verify
`PYTHONPATH=.:src $VENV/bin/python -m pytest tests/queue_flow/test_bisect.py tests/queue_flow/test_bisect_abort.py tests/queue_flow/test_bisect_state.py tests/queue_flow/test_bisect_apply.py tests/queue_flow/test_bisect_git.py -q`; `ruff check src/claudekit/queue tests/queue_flow`; `mypy`; `wc -l` caps.

## PART B (builder B, worktree B; touches only Part B files; no import of any bisect module)
### Step B1 `src/claudekit/queue/reaper.py` (+ `helpers/reaper_fakes.py`, `test_reaper.py`)
`Target(branch, sha: Optional[str])`, `ReaperGit` Protocol (`local_branches()->Dict[str,str]`, `worktrees()->Dict[Path,str]`, `remove_worktree(path)`, `remote_tip(branch)->Optional[str]`, `delete_remote(branch)`, `delete_local(branch)`), `reap(queue, git, clone, now, grace_s=3600, max_age_s=604800, branches_of=default_targets)->ReapReport`, `tree_path(clone, batch_id)`.
Done-when (fake port records every mutating call; assert exact call set): terminal+dispatcher batch -> worktree, remote and local branch removed in that order; building/testing/bisecting/green batches untouched; `created_by="other"` untouched; foreign worktree and foreign branch `queue/batch-b-20260101-aaaaaa` (not in batches[]) and `feature/x` survive; `grace_s` not elapsed -> untouched; branch repointed (tip != staging_sha) -> skipped with reason; batch.worktree outside expected path -> skipped; `worktree=""` (real `_build` batches) -> no worktree call, branches still reaped; target with sha None -> local delete only, remote skipped reason `no_sha`; batch past `max_age_s` -> skipped `too_old`, no call; second run makes no mutating call; one failing target does not stop others; extra `branches_of` targets deleted only when parent eligible.
### Step B2 `src/claudekit/queue/reaper_git.py` (+ `test_reaper_git.py`)
`GitReaper(clone, run: RunEnv, env, remote="origin")` over argv lists, no shell: `for-each-ref refs/heads/queue/`, `worktree list --porcelain`, `worktree remove --force` + `worktree prune`, `ls-remote --heads`, `push --delete`, `branch -D`; own copy of the credential `-c` args (staging_git._AUTH is private; one-line duplicate, noted).
Done-when (real git via `GitFix`): create a real staging batch (`staging.build(..., push=True)` or `open_tree`), a foreign branch `queue/batch-b-20260101-abcdef`, and a foreign worktree; reap the terminal batch: its local+origin branch and worktree are gone; foreign branch/worktree and `main` (`fix.trunk_sha()`) unchanged.
### Part B verify
`... -m pytest tests/queue_flow/test_reaper.py tests/queue_flow/test_reaper_git.py -q`; ruff; mypy; `wc -l`.

## PART C (after A and B merged into the branch)
### Step C1 `batch.py` apply_red (see Design). Update `test_dispatch_lease.py:91-100` to expect parent "bisecting", entries ("bisecting","red_batch"), no needs-owner.
### Step C2 `ProClient.failing(batch_id, sha, nonce, tests)` + `ProPort.failing` + `FakeProPort.failing`; validates tokens with runner_args, raises ValueError if the command exceeds `MAX_RAW`; tests in test_pro_client.py (argv string exact, bad token refused, too long refused).
### Step C3 `dispatch_follow.py`: `follow_up(d, repo, repo_cfg, report)`: run `Bisector.step`, append report notes (`bisect_flaky:<id>`, `bisect_culprit:<pr>`, `bisect_aborted`), then `reap(...)` with `branches_of` = default + `bisect.probe_branches`; never raises (a failure becomes a note). `Deps` gets `reaper_for: Optional[Callable[[str], ReaperGit]] = None` (None = skip reaping, keeps old tests valid); `cli/queue/dispatch.py` `_deps` passes `lambda repo: GitReaper(cfg.repos[repo].clone, run_env, env)`.
### Step C4 `dispatch.py`: import follow_up; in `_tick` after the Reconciler line call `follow_up` (order: reconcile -> bisect step -> `_build` -> refresh); `_build` guard :129 becomes `snap.paused or bt.active_batch(snap) is not None or bisect.pending(snap)`. `Dispatcher.plan()` (dispatch.py:222) adds `"blocked": "bisecting"` to its dict and returns an empty pick when `bisect.pending(snap)` (dry-run must not claim a build).
Done-when: dispatch.py <=300 lines (expected ~270); a test in test_dispatch_follow.py asserts plan() reports blocked while bisecting.
### Step C5 `test_dispatch_follow.py` (Rig): red 4-PR batch -> ticks drive reruns, probes, culprit; PR3 failed, others rebatched next tick with a new batch containing [1,2,4]; no new batch while bisecting; reaped only after grace; a foreign branch survives. B=1: single-member red fails directly with no `failing` call.
### Step C6 docs + changelog: DISPATCH.md tick order (new step between 5 and 6, red-batch section, reaper rules), `changelog.d/queue-s12-bisect.md` (### Queue bullets).
### Part C verify (S12 gate)
`... -m pytest tests/queue_flow -q` (queue suite only; full suite only at S13/top of stack), `ruff check src/ tests/ scripts/`, `mypy`, `python3 scripts/gen-docs.py --check`, `wc -l` (src <=300, tests <=200), stdlib-shadow guard = a test in test_bisect_state.py: after `import claudekit.queue.bisect`, `importlib.import_module("bisect").bisect_left` exists (stdlib `bisect` not shadowed).

## Testing strategy
Blueprint S12 Verify, exact: 4-PR batch PR3 bad -> culprit PR3 after <=4 failing runs, PR1/2/4 next batch (A3-1, C5); all 3 reruns pass -> flaky (A3-2); foreign worktree + branch survive (B1, B2). Plus B=1 direct fail (C5 + existing test_red_alone_fails_with_tests), 3 failures -> needs-owner (A2, A3-5); flaky outcomes charge no attempts, so a repeatedly flaky batch is uncapped (accepted, revisit in S13), reaper only `created_by=="dispatcher"` after terminal state (B1).

## Rollback
Revert C first (restores S11 behaviour), then A/B. Sidecar dir `state/bisect/` is inert and may be deleted; worktrees are plain git worktrees.

## Risk assessment
- Naming `bisect.py` shadows stdlib `bisect` only if `src/claudekit/queue` is on sys.path; never run files from there (same lesson as `tests/queue_flow`).
- `dispatch_stats._DONE` has "red" so the final parent state "red" counts in red_rate (flaky included; accepted).
- Crash during a probe build: handled by `build_try` (saved before `open_tree`), so the resume uses a new branch name; the stale branch is listed by `probe_branches` and reaped. A stale probe with no recorded sha is deleted locally only; its origin copy needs owner cleanup (`no_sha` in the ReapReport).
- `attempts` is shared with the S11 lost counter and `handlers._requeue` (handlers.py:43). Bisect charges only the culprit (and everyone on abort, as the loop bound); a separate counter would be a schema change.
- Reaper deletes would_land branches after grace; S13 landing pushes by sha, objects stay in the clone until git gc.

## Alternatives considered
- Binary search over prefixes: log2(N) probes vs linear N-1, but with B<=4 the saving is <=1 probe and each binary step needs a fresh merge build from base anyway; linear keeps the culprit note ("PR 1..k") exact and the code shorter. Revisit if batch_cap grows past 8.
- Bisect on the Pro runner (it already has the clone): fewer round trips, but the runner would then build branches and decide verdicts, breaking the Air=single-writer model (state/ and refs owned by the dispatcher). Rejected.
- Rerun the full suite on each probe instead of failed_tests: exact but S x N minutes (S from G0 TIMINGS.md); failed_tests reruns are seconds. Rejected; an empty failed_tests list aborts instead.
- Batch.bisect schema field vs sidecar: see Open question 2.

## Open questions
1. No dispatcher alert channel exists beyond `TickReport.notes`, the entry event note and the `needs-owner` label: flaky "alert" = note + event only. Least invasive; schema untouched.
2. Sidecar vs a `Batch.bisect` schema field: chose the sidecar to keep A/B/C free of schema.py/schema_types.py edits; revisit if state must be mirrored atomically.
3. Pro-side worktree `<root>/runs/..` reaping is NOT in S12: the runner reaps its own (`git.reap`, runner.py:92); the S12 reaper handles Air-side staging/probe worktrees and branches only.
4. Short-circuit on the first failing rerun (instead of always 3 reruns) is a deliberate reading of "all 3 pass = flaky".
