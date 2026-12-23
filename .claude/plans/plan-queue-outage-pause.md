# Implementation Plan: queue pause on outage + waived tests in the PR comment

## Status / next step

Status: round 2 (2026-12-23). Base: main 29e5ddcd, branch plan/queue-outage-pause.
Round 1 REVISE 80; every finding is addressed below (see "Round 1 changes"). Step 0 has RUN (results
cited in Step 0). Next: Steps 1-7 in order.
Ship as three PRs: A = Steps 1-3, B = Steps 4-5, C = Step 6; Step 7 docs go with each.

Tier: 3

Files:
- `src/claudekit/queue/dispatch_plan.py` (new)
- `src/claudekit/queue/gh_comment.py` (new)
- `src/claudekit/queue/outage.py` (new)
- `src/claudekit/queue/outage_canary.py` (new)
- `src/claudekit/queue/actions_health.py` (new)
- `src/claudekit/queue/dispatch.py`
- `src/claudekit/queue/dispatch_follow.py`
- `src/claudekit/queue/dispatch_reconcile.py`
- `src/claudekit/queue/dispatch_config.py`
- `src/claudekit/queue/bisect.py`
- `src/claudekit/queue/bisect_apply.py`
- `src/claudekit/queue/batch.py`
- `src/claudekit/queue/schema_types.py`
- `src/claudekit/queue/schema.py`
- `src/claudekit/queue/alerts.py`
- `src/claudekit/queue/github_surface.py`
- `src/claudekit/queue/oracle_ci.py`
- `src/claudekit/queue/oracle_deps.py`
- `src/claudekit/cli/queue/dispatch.py`
- `src/claudekit/cli/queue/status.py`
- `tests/queue_flow/helpers/canary_rig.py` (new)
- `tests/queue_flow/test_waived_comment.py` (new)
- `tests/queue_flow/test_outage_status.py` (new)
- `tests/queue_flow/test_outage_policy.py` (new)
- `tests/queue_flow/test_outage_dispatch.py` (new)
- `tests/queue_flow/test_outage_canary.py` (new)
- `tests/queue_flow/test_outage_bisect.py` (new)
- `tests/queue_flow/test_ci_hold.py` (new)
- `tests/queue_flow/test_outage_charge.py` (new)
- `tests/queue_flow/fixtures/githubstatus_components.json` (new)
- `docs/queue-flow/DISPATCH.md`
- `docs/queue-flow/GITHUB-APP.md`
- `changelog.d/queue-outage-pause.md` (new)
- `.ai/SESSION_STATE.md`
- `.ai/CHANGELOG_AI.md`

(Both docs paths exist: checked in Step 0.)

## Overview

1. A reachable but broken Pro runner stops charging PRs. A runner fault requeues the batch free and
   runs a small "canary" test set on trunk. Canary passes: the fault was the batch's, charge it.
   Canary does not pass: the queue pauses builds and retries every 15 minutes until it passes.
2. While GitHub Actions is unhealthy a pending CI cross-check does not expire into a final `unknown`.
3. `ck queue status` shows the pause and its reason.
4. A batch that passed through a quarantine waiver lists the waived tests in the PR comment.

## Design precheck (current state, verified)

- Unreachable Pro is already free: `dispatch.py:157-159`, `dispatch_reconcile.py:52-54`, `bisect.py:133-141`.
- The gap: `dispatch_reconcile.py:66-67` (suite lost) and `:73-74` (infra_fault) charge; heartbeat/lease
  loss (`:55-57`, `:76`) charges; `bisect.py:155-156` and other `_Abort`s charge (`:47-50`, `:203-207`).
  A refused start requeues free but rebuilds and pushes every tick (`dispatch.py:190-195`).
- A PR can itself cause infra_fault (checks script missing, `runner_work.py:218-219`), so "infra is
  always free" would loop. Attribution by canary is needed.
- The runner only runs pushed branches: `runner._prepare` (`runner.py:105-115`) requires
  `refs/heads/queue/batch-<id>` (`runner_git.py:50-53`) to equal the requested sha. So the canary
  pushes a branch at the trunk sha and deletes it afterwards. The `failing` verb is reused
  (`pro_client.py:73-80`): no Pro protocol change.
- Actions never decides a batch; it gates landing only. `_expired` (`oracle_ci.py:32-49`) turns a 6 h
  pending into a final `unknown`; `_due` (`:25-29`) re-checks only `pending`.
- `OracleEntry.from_dict` rejects unknown fields (`oracle_types.py:73-76`): new state must NOT go there.
  Queue JSON ignores unknown keys (`schema.py:75-85`), so new Queue/Batch fields are rollback safe.
- The dispatch config is strict (`dispatch_config.py:163-165`, `:112-113`): new keys break an old `ck`.
- Waived ids pass `runner_args.is_test_id` (`runner_args.py:18-20,63-73`): no backtick, `@`, `<`, `|`
  or space can occur, so a markdown code span needs no extra sanitising.

Model: queue state owns the pause (`Queue.paused` = owner, typed only; new `Queue.outage` = automatic).
They never write each other. The dispatcher on the Air owns all policy; the Pro reports facts.

## Agreed rules checked

| Rule | Touched | How |
|---|---|---|
| D-001 | superseded | by D-004. |
| D-002 | yes, consistent | 20-min target + alerts, never block: a runner or CI outage raises an alert with reason `runner_outage` (Step 3, `alerts.reason_for`) and pauses only new testing; nothing is cancelled or skipped. |
| D-003 | yes | still one batch comment, edited in place; one new list inside it. |
| D-004 | yes, consistent | green definition unchanged; quarantined failures are now also shown on the PR. |
| G-040 | yes | new logic in new modules; no module-level mutable state; sources <=300, tests <=200 lines. |

No contradiction with an owner decision was found (Step 0 `ck decide match` output cited there).

## Scope

In: breaker + canary, pause visibility, CI hold, waived list in comment, the two size splits.
Out: free-text pause reason, `ck queue pause|resume` (stay refusing, `cli/queue/command.py:29-35`),
`/queue` grammar, Pro runner code, pausing builds for Actions, changes to `quarantine*.py`.

## Policy (fixed)

- Config: `dispatch.repos.<name>.canary_tests` (optional, 1-10 ids passing `is_test_id`; per repo
  because test paths differ) and `dispatch.canary_interval_s` (default 900, range 60..86400).
  No `canary_tests` = breaker off = exactly today's behaviour, and any stored outage is cleared.
- Trip (only with the breaker on): infra_fault (not suspended), suite `lost`, heartbeat or lease loss,
  the same faults in bisect, "failing refused", and a start reply of kind `error`. A refused start
  carries the built batch's members as suspects (`via=batch`), so a refusal the canary does not
  reproduce charges them and ends at LOST_CAP instead of rebuilding forever.
  Never: suspended, unreachable, busy, nonce/sha mismatch, merge conflict.
- `Queue.outage` = null or `{state: "suspect"|"outage", since, reason, probe_at, probes,
  suspects: [{pr, head_sha, via: "batch"|"bisect"}], run: null|{id, sha, nonce, created_at, asked, asked_at}}`.
  `probes` counts canary runs created (it names the run id; it never changes while a run lives).
  Garbled content is read as `outage` with no suspects (builds nothing, charges nobody).
- Canary run states (only `outage_canary.step` writes `run`; all writes in a store transaction):

  | Now | Event | Next |
  |---|---|---|
  | no run, not due | - | return (due: suspect = now; outage = `probe_at + interval`) |
  | no run, due | create | `probes += 1`; save run `{id, sha, nonce, created_at: now, asked: false}`; push branch |
  | `asked: false` | `failing` reply `ok` | `asked: true`, `asked_at = now` (heartbeat clock starts here) |
  | `asked: false` | reply busy / unreachable | stay; re-push (idempotent) and re-ask with the SAME id and nonce next tick; past `unreachable_cap_s` since `created_at`: drop run, `probe_at = now` |
  | `asked: false` | reply `error` | Fault |
  | `asked: true` | status: matching nonce+sha result | apply verdict below; delete branch; `run = null` |
  | `asked: true` | no matching result, `now - asked_at > heartbeat_s` | Fault |
  | `asked: true` | suspended | `asked: false` (re-ask, same id) |
  | any | git error | drop run, `probe_at = now`, note `canary_failed:<Exc>` |

  A live run is polled every tick whether or not the interval is due.
- Canary verdict. Healthy ONLY when the result is a dict with `exit == 0`, not infra_fault, not
  suspended, and an empty `quarantined_failed`. The canary reads `d.pro`, which is the
  `QuarantinePro` wrapper (`cli/queue/dispatch.py:188`); the wrapper zeroes `exit` for waived
  failures but lists them in `quarantined_failed`, so the empty-list check is what keeps a waiver
  from turning a failing canary green. Fault: any other result. Fault
  sets state `outage`, `probe_at = now`, charges nobody.
- Healthy: for each suspect, charge one attempt only if the entry's state is `ready`, its head sha
  is unchanged and `batch_id` is None. Never revive `queued`, `removed`, `cancelled`, `failed` or
  `merged` entries. The eligibility guard and the `via` dispatch live in
  `outage.canary_passed` (outage.py imports `batch` and `bisect_apply`; neither imports outage,
  so no cycle; `bisect_apply.py:7` already imports `batch`, so `batch` must NOT import
  `bisect_apply`). `via=batch` calls `batch.charge_lost(queue, entry, now)`, the unguarded
  per-entry body factored out of `apply_lost` (attempts+1, `_flag`, `failed` `runner_lost` at
  LOST_CAP, else `ready` event); `apply_lost` loops over its cancelled members (state `testing`)
  and calls the same body, so its behaviour is unchanged. `via=bisect` calls
  `bisect_apply.charge(entry)` (today's `_charge`, made public; `_charge` stays as an alias). Event note
  "runner check passed; attempt charged". Then `outage = null`.
- While `outage` is set (suspect or outage): no new batch, no new oracle run. Reconcile, bisect step,
  oracle poll, CI stage and lander keep running.
- "Already-green still lands" means batches whose oracle run already matched and CI is ok. A batch
  still waiting for its oracle run waits for recovery (starting it on a broken runner would burn its
  three tries).
- CI hold (owner: "no 6 h `unknown` verdict while Actions is down"): asked only when a `pending`
  CI verdict is about to expire into a final `unknown`. `failed` is NOT held: a run that failed at
  startup stays failed in GitHub after recovery, so holding it would only delay the same verdict
  (the author re-runs it, as today). If the GitHub status component `Actions` is not `operational`,
  or the page is unreadable: stay `pending` and set `Queue.actions_down_at = now`. Expiry counts
  from `max(decided_at or would_land_at, actions_down_at)`, so recovery gets a fresh 6 h.
  While `actions_down_at` is set, `_due` rechecks every `CI_RECHECK_S` (600 s) as today, and each
  recheck of a pending verdict whose base expiry has passed asks the probe again: still down =
  refresh `actions_down_at`; healthy = leave the stamp (expiry runs 6 h from the last sighting).
  Accepted gap: an outage that starts and ends inside the 6 h window is never sighted; nothing
  expires during it, so nothing is lost. `ci_forbidden` stays final (permissions, not an outage).

## Prerequisites

### Step 0: searches and checks (RAN 2026-12-23, results)
- Rejections search "queue pause outage canary": 1 hit, `fleet-a2b-d1-d3` (licence files), matched
  only on the word "queue"; not relevant.
- Knowledge ledger search: no match.
- `ck decide match --path <dispatch.py|oracle_ci.py|github_surface.py|cli/queue/status.py>`: G-009
  (hn-remote board canaries; matched on the word "canary", Hermes boards, not this queue) and G-040
  (honoured: new modules, size limits, one charge helper). No contradiction.
- Plan lint: no lint script in `.claude/operations/scripts/`. Docs paths: both exist.
- `https://www.githubstatus.com/api/v2/components.json` fetched: top keys `page`, `components`;
  component `name == "Actions"` exists, `status == "operational"`, `group: false`. Statuspage values:
  `operational`, `degraded_performance`, `partial_outage`, `major_outage`, `under_maintenance`.
  A trimmed copy of the real payload becomes `tests/queue_flow/fixtures/githubstatus_components.json`.

## Alternatives considered

| Option | Why rejected |
|---|---|
| Runner infra faults always free | A PR can cause the fault itself (missing checks script, `runner_work.py:218-219`): it would loop forever, uncharged. |
| Bounded free retries (e.g. 2) without a canary | Still charges PRs during a long outage, only later; cannot tell the PR's fault from the runner's. |
| Manual pause only | Owner chose automatic + typed pause; a night outage would charge every batch before anyone types. |
| Pro-side health verb instead of a canary branch | Changes the Pro protocol and both installs; a health ping does not prove the suite runs. The canary reuses `failing` unchanged. |
| CI: re-run failed Actions runs after an outage | Needs `actions:write` on the App and guesses which failures were the outage's; owner asked only for no final `unknown`. |
| CI: longer fixed expiry (e.g. 24 h) | Delays every real `unknown`, and a long outage still expires. |
| Pause builds while Actions is down | Owner decision: hold the CI check, do not pause builds. |

## Steps

### Step 1: pure splits (no behaviour change)
- Files: `dispatch_plan.py` (new), `dispatch.py`, `gh_comment.py` (new), `github_surface.py`.
- Move the body of `Dispatcher.plan` (`dispatch.py:260-299`) to `dispatch_plan.py` as a function
  taking the dispatcher; keep `plan` as a one-line delegate. Move `MARKER`, `_minutes`,
  `comment_body` (`github_surface.py:24,76-95`) to `gh_comment.py`; import them back under the same names.
- Done when: existing `tests/queue_flow` pass unchanged; both source files are under 300 lines.

### Step 2: waived tests in the PR comment
- Files: `schema_types.py`, `schema.py`, `batch.py`, `dispatch_reconcile.py`, `gh_comment.py`,
  `github_surface.py`, `test_waived_comment.py` (new).
- `Batch.waived: List[str]` default empty, not in `BATCH_REQUIRED`; add `("waived", (list,))` to `_BATCH`.
- `apply_green` (`batch.py:113`) gains `waived: Sequence[str] = ()` and stores it. In
  `dispatch_reconcile.py:119-129` factor the id filter out of `_waived_note` and pass the ids; keep the
  event note as is.
- `comment_body`: when `batch.state` is `would_land`, `green` or `landed`, append one line
  `- Waived (quarantine list):` with each id (re-filtered by `is_test_id`) in a code span. Append
  BEFORE the digest so the list triggers an edit.
- Two definite edits (verified: `_each_pr` at `github_surface.py:136-137` skips `_GONE` entries with
  no stored label before `_comment` runs, and `_comment` at `:240` skips `_GONE` again). Add one
  helper `_waived_merged(queue, entry)` = state `merged` and the entry's batch (found by
  `_batch_of`, falling back to the last batch listing the PR, since `batch_id` is cleared on merge)
  has `waived`. Both skips let such entries through; the digest check stops repeats.
  `cancelled`/`removed` stay skipped.
- Done when: test shows the lines for a waived green batch, none for a cancelled or red one, the list
  still appears when the gh call failed on the green tick and the PR landed before the retry, and
  queue JSON without `waived` loads.

### Step 3: show the pause
- Files: `schema_types.py`, `schema.py`, `alerts.py`, `status.py`, `test_outage_status.py` (new).
- `Queue.outage: Optional[dict] = None`, `Queue.actions_down_at: Optional[str] = None`; add both to
  `_QUEUE` as optional.
- `status.py:23-44` text output, per repo, also when the queue is empty:
  `<repo>: paused by owner (typed /queue pause)`; `<repo>: runner check since <at>: <reason>` (suspect);
  `<repo>: paused, runner outage since <at>: <reason>` (outage); `<repo>: CI held, GitHub Actions
  unhealthy (seen <at>)` when `actions_down_at` is under 1800 s old (3 recheck intervals; Step 6
  refreshes it on every recheck while Actions stays down). All text through `clean_text`.
  `--json` keeps its list shape.
- `alerts.reason_for` (`:23-31`): after `paused`, return `runner_outage` when the outage state is `outage`.
- Done when: test covers all four lines, owner pause and outage together, and hostile reason text.

### Step 4: breaker state machine and config
- Files: `outage.py` (new), `dispatch_config.py`, `test_outage_policy.py` (new).
- Files also: `batch.py`, `bisect_apply.py`, `test_outage_charge.py` (new).
- `outage.py`, pure over `Queue` (no git, no Pro): `load(queue)` (garbled = `outage`, no suspects),
  `is_open(queue)` = `load(queue) is not None`, `trip(queue, now, why, suspects, via)` (dedupe by
  pr+head; keep first `since`; state `suspect` unless already `outage`), `canary_passed(queue, now)`
  (guards each suspect, dispatches on `via`, then clears), `canary_failed(queue, now, why)`,
  `due(queue, now, interval_s)`, and the run-state transitions of the Policy table as small functions
  (`new_run`, `asked`, `drop_run`). Reason capped at 200.
- `batch.charge_lost` and `bisect_apply.charge` as in Policy; `apply_lost` behaviour unchanged.
- `dispatch_config.py`: `RepoCfg.canary_tests: Tuple[str, ...] = ()`; `_repos` accepts exactly
  `slug`, `clone` and optional `canary_tests` (empty list, over 10 or a bad id = error); add
  `canary_interval_s` to `_KEYS`, `DispatchConfig` and `parse`.
- Done when: every row of the run-state table and every verdict row has a test; `canary_passed`
  charges a `ready` suspect and skips `queued`, `removed`, `failed`, a moved head and one with a
  `batch_id`; `apply_lost` tests pass unchanged; bad config raises `DispatchConfigError`.

### Step 5: wire reconcile, bisect, build gate and canary
- Files: `dispatch_reconcile.py`, `bisect.py`, `dispatch.py`, `dispatch_follow.py`,
  `outage_canary.py` (new), `dispatch_plan.py`, `canary_rig.py` (new), `test_outage_dispatch.py`,
  `test_outage_canary.py`, `test_outage_bisect.py` (all new).
- `Verdict.fault: str = ""`, set in `judge` for the trip cases only (`judge_building` never).
  `Reconciler(..., breaker=False)`; in `_apply_lost`, breaker on and `verdict.fault`:
  `apply_busy` (free requeue) plus `outage.trip` with the batch members as suspects when
  `verdict.charge`. `oracle_hold` also uses `judge` and ignores `fault`.
- `bisect.py`: `Bisector(..., breaker=False)`; `_Abort` gains `fault`; set it for "run lost",
  "no fresh reply from the runner", "failing refused", "runner infrastructure fault". In `_abort`,
  breaker on and fault: `charge=False` and trip inside the same `_finish` transaction, `via="bisect"`.
- `dispatch.py`: pass `breaker=bool(repo_cfg.canary_tests)` to the Reconciler; `_build` (`:146`)
  returns when `outage.is_open(snap)`; `_start` (`:190-195`), breaker on and reply kind `error`:
  `apply_busy` plus `outage.trip` with the batch members as suspects (`via=batch`).
  `dispatch_plan` reports `blocked: "runner_outage"`.
- `outage_canary.step(d, repo, repo_cfg, report)` (takes a small context object; <=5 params):
  no `canary_tests` and an outage stored = clear it (no charge). Otherwise follow the Policy run-state
  table exactly. New run: `base = git.fetch_trunk(trunk)`; id `b-<yyyymmdd>-<sha256(repo, since,
  probes)[:6]>`, nonce `d.uuid()`; SAVE the run record first, then `open_tree`, `push_batch`,
  `close_tree` (finally), then `pro.failing(id, base, nonce, canary_tests)`. Results come from
  `d.pro.status(id)` (the `QuarantinePro` wrapper; verdict per Policy, `quarantined_failed` must be empty). When the run ends, delete the branch through
  `d.reaper_for(repo)`: remote only if `remote_tip == sha`, then local.
- `dispatch_follow.follow_up`: pass `breaker` to the Bisector; run the canary step in its own try on
  BOTH paths (after a normal bisect step and in the bisect-exception branch before its `return`,
  `dispatch_follow.py:95-98`); call `_oracle_step(..., allow_start=False)` while an outage is open.
- Done when: the Step 5 tests listed under Testing Strategy pass, and `test_infra_fault_verdicts.py`
  and the existing bisect tests pass unchanged (no canary configured).

### Step 6: hold the CI check during an Actions outage
- Files: `actions_health.py` (new), `oracle_deps.py`, `oracle_ci.py`, `cli/queue/dispatch.py`,
  `test_ci_hold.py` (new), `fixtures/githubstatus_components.json` (new, trimmed real payload).
- `actions_health.probe(fetch=...)` returns a memoised callable `-> bool` (True = hold). Stdlib urllib,
  fixed https URL (`# nosec B310`), 10 s timeout, 1 MB read cap. Any error or odd shape = True, with one
  printed note. Down = the component with `name == "Actions"` has `status != "operational"`; no such
  component = odd shape = hold.
- `OracleDeps.actions_down: Optional[Callable[[], bool]] = None` (None = today). `ci_stage` passes
  `repo` to `_one`/`_check`; `_check` applies the CI hold rule of Policy and writes `actions_down_at`
  in a store transaction. `_expired` takes the `max` start time.
- `_oracle` (`cli/queue/dispatch.py:120-125`) passes `actions_health.probe()`.
- Done when: tests show (a) an expired `pending` held while down; (b) `failed` final while down;
  (c) `ok` final while down; (d) no probe call for `ok`, `failed` or unexpired `pending`; (e) the real
  fixture payload (operational) gives `False` and the expired `pending` becomes final `unknown`;
  (f) the fixture with `Actions` set to `major_outage` gives `True`; (g) a payload without `Actions`
  and an unreadable page hold; (h) `actions_down_at` is refreshed on each down recheck and expiry
  runs 6 h after the last sighting; (i) wiring: `_oracle` builds `OracleDeps` whose `actions_down`
  is not None (monkeypatch `actions_health.probe` and assert it is the one passed).

### Step 7: docs and changelog
- Files: `DISPATCH.md` (breaker, config keys, status lines, how to force-close: remove
  `canary_tests`), `GITHUB-APP.md` (waived list, CI hold), changelog, `.ai/SESSION_STATE.md`,
  `.ai/CHANGELOG_AI.md`.
- Done when: `python3 scripts/gen-docs.py --check` passes AND content checks pass:
  `grep -q canary_tests docs/queue-flow/DISPATCH.md`, `grep -q canary_interval_s
  docs/queue-flow/DISPATCH.md`, `grep -q "runner outage" docs/queue-flow/DISPATCH.md`,
  `grep -qi "waived" docs/queue-flow/GITHUB-APP.md`, `grep -qi "CI hold" docs/queue-flow/GITHUB-APP.md`
  (all five strings absent today: checked), and `test -s changelog.d/queue-outage-pause.md`.

## Testing Strategy

Depth: Tier 3 (+1, novel): behavioural, fail-closed and mutant checks. Fake Pro and fake git;
reuse `helpers/dispatch_fakes.Rig`, `lease_rig` (`reply`, `started`), `bisect_rig`, `follow_rig`,
`outage_rig` (unreachable), `oracle_rig`. Shared canary setup in `helpers/canary_rig.py`.
Each test file under 200 lines. Inject the clock, git, Pro and the status fetch; no network.

Behaviour:
- fault + canary exit 0: each member charged exactly once; third time `failed` `runner_lost`.
- fault + canary infra/exit 1: nobody charged, no build for many ticks, no second canary before 900 s,
  later exit 0 resumes and the next tick builds.
- while in outage a `would_land` batch with oracle match still lands; no oracle run starts.
- head moved or PR closed while suspect: not charged; a suspect demoted to `queued` or removed by
  the owner during the outage is not revived to `ready` by a passing canary.
- canary branch pushed, then deleted on pass, fail and drop; a moved remote tip is not deleted.
- bisect (`test_outage_bisect.py`): each fault `_Abort` ("run lost", "no fresh reply", "failing
  refused", infra fault) with the breaker on trips `via=bisect` with `charge=False`; canary exit 0
  then charges each via `bisect_apply.charge`; breaker off = today's charged abort.
- start refusal (`test_outage_dispatch.py`): reply `error` trips with the members as suspects;
  refusal + healthy canary repeated reaches LOST_CAP `failed` and stops rebuilding.
- canary waits (`test_outage_canary.py`): `failing` busy then free = same id and nonce re-asked, no
  Fault, heartbeat counted from the `ok` reply; unreachable past cap = run dropped, no Fault;
  suspended = re-ask; a live run is polled on a tick that is not due.
- config removal: `canary_tests` removed while an outage is stored = outage cleared, nobody charged,
  next tick builds.
- quarantine: a canary result with exit 0 but non-empty `quarantined_failed` (or a failing id
  that the quarantine list waives) is a Fault.

Fail-closed: garbled canary result, wrong nonce or sha = not healthy, no charge; garbled stored outage
builds nothing; passing canary never changes `paused`; typed `/queue resume` does not clear `outage`;
suspended never trips; breaker off = today's charging.

Mutants that must turn a test red:
1. canary healthy on any non-infra exit (not only 0).
2. remove the `_build` outage gate.
3. canary pass skips the suspect charge.
4. canary fault clears the outage.
5. trip path keeps `charge=True` (double charge).
6. outage recovery sets `paused = False`.
7. waived lines rendered for a cancelled batch.
8. waived lines appended after the digest.
9. CI expiry ignores `actions_down_at`.
10. unreadable status page treated as healthy.
11. probe returns True for the operational fixture (CI never expires).
12. `_oracle` does not pass the probe (wiring).
13. bisect fault `_Abort` keeps `charge=True` with the breaker on.
14. `canary_passed` ignores entry state (revives a `queued` suspect).
15. canary verdict ignores `quarantined_failed` (waived failure counted healthy).
16. `busy` reply to `failing` counted as asked (heartbeat Fault on a busy healthy runner).
17. canary step skipped on the bisect-exception path.

## Validation

```
python3 -m pytest tests/queue_flow -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
```
Also run the self-scan test and bandit (new urlopen).

## Rollout

1. Air (dispatcher) first: upgrade `ck`; status page check from Step 0 done.
2. Before enabling, run each chosen canary id on a trunk checkout on the Pro and see it pass. A
   `checks:` id needs `checks_script` set on the Pro, else it is an infra fault every time.
3. Add `dispatch.repos.claudekit.canary_tests` to the Air queue config (suggested: one small fast file
   under `tests/`, plus one check id). Watch one tick, then `ck queue status`.
4. Pro: upgrade `ck` so its mirror shows the new lines. Runner protocol unchanged; no dispatch keys there.

## Rollback Plan

Remove `canary_tests` and `canary_interval_s` from the Air config FIRST (an old `ck` rejects them),
then install the previous `ck` (or `/rollback` to the `ck-checkpoint` tag before merge). The new
Queue and Batch fields are ignored by old readers and dropped by old writers.

## Risk Assessment

- High: the trip/charge paths change who gets blamed. Mitigation: breaker opt-in per repo; mutants 1-6.
- Medium: a fault that appears only in the full suite (disk full, worker crash) passes the small canary
  and charges members as today. Not solved here.
- Medium: a canary test that is broken on trunk keeps the queue paused after one fault. Visible in
  status with the exit code; fix the test or remove `canary_tests`.
- Medium: `githubstatus.com` is a new outbound source (format verified 2026-12-23 in Step 0). A later
  format change means CI stays `pending` (never lands wrongly, never expires); mutant 11 and the
  fixture test catch a probe that holds on a healthy page.
- Low: `oracle_hold` ignores `fault`, so a broken runner can still use an in-flight oracle run's
  three tries without tripping the breaker. Accepted: no new oracle run starts while an outage is
  open, and the oracle's own retry cap already applies.
- Low: a crash between canary save and push leaves no branch; between push and cleanup the saved
  record still names it. These files are not on the protected list, so the PRs can auto-land; keep
  each under `max_diff_lines` (2000).

## Decided (no open questions block the build)

1. "Already-green still lands" = batches whose oracle run already matched (owner: green batches
   still land while the runner is paused; a batch still waiting for its oracle run waits).
2. `failed` CI verdicts are NOT held (round 1 finding: holding cannot change them).
3. Unreadable status page = hold (owner: HOLD the CI check while Actions is down).
4. Canary ids: chosen at rollout (owner: a short trunk smoke subset, every 900 s).

## Round 1 changes (REVISE 80 + panel)

Alternatives section added; canary run-state table (busy/unreachable re-ask with the same id and
nonce, heartbeat from the `ok` reply, live run polled every tick, id from `probes`); one
guarded charge in `outage.canary_passed` (only `ready` suspects; `via` dispatch); start refusals carry suspects; canary
treats a non-empty `quarantined_failed` as Fault (waivers never make it green); CI hold covers only expiring `pending`, stamp
refreshed on each recheck; Step 2 edits made definite; canary step on both `follow_up` paths;
Step 6 fixture + wiring tests; Step 7 content checks; mutants 11-17; Step 0 run and cited.

## Code Quality

- `outage.py` - single responsibility: pure breaker transitions over `Queue`.
- `outage_canary.py` - runs one canary step (git + Pro) and applies the transition.
- `actions_health.py` - answers "should CI be held".
- `gh_comment.py` / `dispatch_plan.py` - moved code, no behaviour change.
- Limits: functions <=50 lines, complexity <=10, <=5 params (pass a context object for the canary),
  nesting <=4; canary verdict as a small table of guard functions, not one long if chain.
