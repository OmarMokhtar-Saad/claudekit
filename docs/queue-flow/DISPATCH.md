# Queue flow: the Air dispatcher (S11, dry-landing)

`ck queue dispatch --config <file>` runs one tick per configured repo (launchd starts it every 60 s).
S11 never merges: a green batch only becomes "would land". **G0 must run before S13**: the dry-landing
period has to prove the suite times, the red rate and the heartbeat before any real landing exists.

## Tick order

1. Non-blocking `flock` on `<state>/.dispatch.lock`; a second tick exits 0 silently.
2. Ingest the inbox (enqueue/dequeue requests).
3. One `gh pr list --state open --limit 200` per repo. A result of exactly 200 is "truncated": that
   repo does nothing except record `last_tick_at`.
4. Judge each entry (cheap checks always; fetch, diff and secret scan only when promoting queued to
   ready), then apply changes in one short store transaction.
5. Reconcile the active batch with the Pro (`status` over ssh).
6. Follow up: one bisect step on a `bisecting` batch (below), then the branch reaper. Never fatal:
   a failure becomes a tick note. With the [outage breaker](#outage-breaker) on, its canary step
   runs here, also when the bisect step failed. Then one [PR dry run](#pr-dry-run-ck-queue-dry-run)
   step (start, poll or report).
7. Build a new batch when idle, green, red or lost (never while a bisect is pending or a runner
   outage is open). A `status` probe
   runs first: if the Pro is unreachable nothing is built and the tick notes `pro_unreachable`. Then
   fetch trunk, merge the ready PRs in order into a
   temp worktree, push `queue/batch-<id>`, `start` the suite on the Pro. CI look-ahead (below)
   may first narrow the picked PRs.
8. Refresh positions, ETAs and stats; render the board.

A `paused` queue builds nothing but still reconciles an active batch.

## Reason codes

`not_open`, `draft`, `fork`, `base_not_trunk`, `author_not_owner`, `head_changed`, `red_batch`,
`already_would_land`, then the heavy checks `protected_paths`, `diff_too_large` and `secret_scan`
(the reason carries a count, never the matched value). A typed `/queue approve <pr>` passes
`protected_paths` for the approved commit only; see [COMMAND.md](COMMAND.md). Batch failures: `conflict` (rebase needed),
`suite_red`, `runner_lost`. Logins compare case-insensitively.

## Status lines

`ck queue status` prints these above the entries, per repo, also when the queue is empty
(`--json` keeps its list shape):

- `<repo>: paused by owner (typed /queue pause)`
- `<repo>: runner check since <at>: <reason>`
- `<repo>: paused, runner outage since <at>: <reason>`
- `<repo>: CI held, GitHub Actions unhealthy (seen <at>)` (seen in the last 30 minutes)

The `runner check` and `runner outage` lines come from the [outage breaker](#outage-breaker). The
`CI held` line comes from the CI hold in the [G1 oracle](#g1-oracle) CI cross-check.

## Outage breaker

A broken runner should not cost PRs their attempts. The breaker is opt-in per repo: it is on when the
repo has `canary_tests`, a few test ids known to pass on trunk.

```json
"dispatch": {
  "canary_interval_s": 900,
  "repos": {"<name>": {"slug": "...", "clone": "...", "canary_tests": ["<test id>"]}}
}
```

- `dispatch.repos.<name>.canary_tests`: 1-10 test ids, per repo. Absent means the breaker is off, the
  behaviour is as without it, and any stored outage is cleared with nobody charged. An empty list, more
  than 10 ids or a bad id is a config error.
- `dispatch.canary_interval_s`: seconds between canary runs during an outage (default 900, range
  60..86400).

**Trip.** An infra fault (not `suspended`), a suite reported `lost`, a heartbeat or lease loss, the
same faults during a bisect, a refused `failing` request and a `start` reply of kind `error` trip the
breaker. The batch is requeued free and its members are kept as suspects. `suspended`, an unreachable
or busy Pro, a nonce or sha mismatch and a merge conflict never trip it.

**States.**

| State | Status line | Meaning |
|---|---|---|
| closed | none | normal operation |
| `suspect` | `runner check since <at>: <reason>` | tripped; the canary is due at once |
| `outage` | `paused, runner outage since <at>: <reason>` | the canary failed; it runs again every `canary_interval_s` |

In `suspect` and `outage` no new batch and no new oracle run starts. Reconcile, the bisect step, the
oracle poll, the CI check and landing keep running, so a batch whose oracle run already matched and
whose CI is ok still lands. A batch still waiting for its oracle run waits for recovery. A stored
outage that cannot be read counts as `outage` with no suspects.

**Canary.** The dispatcher pushes a temporary branch at trunk, asks the Pro to run `canary_tests`
and deletes the branch when the run ends (a moved remote branch is left alone). A busy or unreachable
Pro is asked again with the same run id; still unanswered after `unreachable_cap_s`, the run is
dropped and a new one is due. A `suspended` run is asked again. A git error drops the run with the
note `canary_failed:<error>`.

**Judge.** The canary is healthy only with exit 0, no infra fault, not `suspended` and no failure
waived by the quarantine list. Anything else, an `error` reply to the request, or no matching result
for `heartbeat_s` is a fault: the state becomes `outage` and nobody is charged.

**Charge.** A healthy canary means the runner works, so the suspects caused the trip. Each is charged
one attempt, with the event "runner check passed; attempt charged", only if it is still `ready`, its
head is unchanged and it is in no batch; the third lost batch still fails a PR with `runner_lost`, and
bisect suspects are charged as a bisect abort charges them. The outage is then cleared. A passing
canary never changes `paused`, and `/queue resume` does not clear an outage.

A fault that appears only in the full suite (for example a full disk) can pass the canary; the members
are then charged as above.

## Dry-run

`ck queue dispatch --dry-run --root <state-dir> [--repo R]` changes nothing (no store write, no push,
no ssh) and prints one JSON object:

```json
{"repo": "r", "trunk": "main", "base_sha": "<sha>", "cap": 4, "cap_reason": "config",
 "batch": {"id": "b-...", "base_sha": "<sha>", "staging_sha": "<sha>",
           "members": [{"pr": 1, "head_sha": "<sha>"}]},
 "excluded": [{"pr": 2, "reason": "draft"}], "conflicts": [{"pr": 3}]}
```

While a runner outage is open the output reports `blocked: "runner_outage"`.
`batch` is `null` when nothing qualifies. If `<state-dir>/.facts.json` exists it replaces the forge.

## Heartbeat

The Pro runner has no heartbeat field, so each `status` reply that parses and carries the batch nonce
sets `pro_reachable_at`.

No reply at all (ssh exit 255) is not a loss. The dispatcher waits up to `unreachable_cap_s` (default
`heartbeat_s` + 3750 = 4350 s, about 73 min) since the later of start and last contact, and collects a
result that finished during the outage. Past the cap, a building or testing batch is requeued with no
attempt charged and no `needs-owner` label.

A testing batch is lost and charged when the suite reports `lost` or an infra fault, the lock lease ran
out by more than 60 s at two polls in a row (one stale sighting right after the Pro wakes is not enough),
or the nonce or sha does not match. A `suspended` result (the Pro slept during the suite) is requeued with
no attempt charged. An `error` reply, or a reply with no suite,
proves the Pro answers, so `heartbeat_s` (600 s) applies, measured from the last fresh reply; a `status`
with no suite yet right after `start` is "starting" until then. Lost and charged: best-effort `cancel`,
members go back to `ready` (front of the line) with label `needs-owner`; the third loss of one PR fails
it with `runner_lost`. With the [outage breaker](#outage-breaker) on, a runner fault instead
requeues the batch free, and members are charged only after a passing canary.

A `building` batch (no `start` reply yet) is polled. If the suite did start it is adopted as `testing`;
if the Pro answers without it `heartbeat_s` after the start, the batch is requeued free.

A `failed` entry whose PR was merged by hand becomes `merged`.

## PR dry run (ck queue dry-run)

`ck queue dry-run <pr> [--sha <40 hex>] [--repo R]` asks the dispatcher to run the full suite on one
PR merged onto trunk, without landing anything. It is not `ck queue dispatch --dry-run` (above),
which only prints the next batch.

- The request names an exact commit: `--sha`, by default the local `HEAD`. If the PR head has
  moved when the run starts, it is refused with `head_changed`.
- The request travels through the inbox (kind `dry-run`). Only the dispatcher writes its state
  (`<state>/dry-run/`). An unknown repo or bad sha exits 2 on the CLI. A request the dispatcher rejects is moved to
  `inbox/rejected/` with a `.why` file.
- The normal checks apply, and only `draft` is waived. A PR that touches protected paths runs only
  when the owner has approved that exact sha (`/queue approve`). That approval also releases the PR
  to land, so keep it a queued draft, or landing off, if it must only be tested.
- Normal batches win: a dry run starts only when no PR is ready, there is no active batch, bisect,
  outage or pause, and the G1 oracle does not hold the runner. A running dry run is never preempted;
  while it holds the runner, the tick notes `dry_run_holds` and builds nothing.
- The result is one PR comment (green, red, refused or error), and the dispatcher log always prints
  `dry-run <repo>#<pr>: <verdict>`. No status, no `Batch`, no store entry: the lander cannot land it
  and the adaptive window does not count it. The run deletes its own `queue/batch-*` branch.
- Retries are bounded: 3 failed starts or 3 lost runs end it.
- Rollback: revert the change; leftover files under `<state>/dry-run/` are ignored and can be deleted.

## Batch size

The next batch takes at most `cap` PRs. The dispatcher folds the last 20 finished batches it built
(`red`, `green`, `would_land`, `landed`), oldest first, starting from `batch_cap`: a red batch halves
the window (never below 1), any other adds one (never above `batch_cap`). Bisect sub-batches and
`cancelled` batches (stale green, aborted bisect, lost) do not count. A red batch that bisect later
calls flaky still counts as red.

`--dry-run` reports why in `cap_reason`: `slow_suite` (median suite over 480 s, cap 1), `window`
(the window is below the configured cap) or `config`. Turn the window off with
`"adaptive_window": 0` in the dispatch config.

## CI look-ahead

Before a batch is merged, the dispatcher reads each picked PR's own GitHub CI. Only the repo's
`required_checks` count (for example `["ci-ok", "security-scan"]`); optional checks and the queue's
own `ck-queue` status never do. `failure`, `timed_out`, `action_required` and `startup_failure` are
red; pending CI is not waited for. CI is read only when `lookahead` is on, the repo lists
`required_checks` (empty = off) and at least 2 PRs are picked, so a PR picked alone is never checked.

1. No picked PR is red: the batch is unchanged.
2. Every picked PR is red, or 2 or more fail the same required check (broken trunk, broken workflow,
   Actions outage): unchanged, tick note `lookahead_repo_red:<names>`.
3. The first picked PR is red: the batch is that PR alone, note `lookahead_isolate:<pr>`, event
   `CI red (<names>): tested alone`.
4. Otherwise the batch is the picked PRs that are not red; each red one gets note
   `lookahead_held:<pr>` and event `CI red (<names>): held back, will be tested alone`.

A held PR keeps its place (hotfix, then `ready_at`), so it reaches the front and is tested alone; it
is never excluded for good. Any error reading CI keeps the pick unchanged with note
`lookahead_failed:<reason or type>`. Because `ci-ok` is one aggregate job, two PRs with unrelated
failures both show `ci-ok` and are batched as before; a cancelled job reads as red through `ci-ok`,
which costs one solo run. `--dry-run` does not show look-ahead. Quarantine is unchanged.

Turn it off with `"lookahead": 0` in the dispatch config or by removing `required_checks`. Add
`required_checks` to the config only after the new code is running: older code refuses unknown keys.

## Dry-landing

A green batch (exit 0, sha and nonce match) becomes `would_land`: members return to `ready`, keep
their `batch_id`, and are not batched again. Nothing is merged.

## G1 oracle

While the runner is idle the dispatcher re-runs the suite on every batch it dry-landed (`would_land`),
to prove the dry-landing verdict before anything is merged for real. It uses the existing `start`
verb under a new batch id; nothing is merged and no staging branch is pushed.

- **Enrol:** each `would_land` batch becomes a journal entry (`<state_dir>/oracle/<repo>.json`).
- **Idle:** no `building`/`testing` batch, no bisect pending, nothing ready to batch, queue not paused, no
  runner outage open.
- **Yield:** if real work appears while an oracle run is going, the dispatcher sends `cancel`, holds
  `_build` until the run ends, then re-runs the check later on a new id (no charge).
- **Monotonic ids:** every attempt uses a new batch id and nonce, so a re-run never meets `already_run`.
- **Verdicts:** exit 0 is `match`. A real failure is re-run once to confirm: a pass on the re-run is a
  flake (`match`), a second failure is `mismatch` (both failure sets kept). Infra results (`cancelled`,
  `timed_out`, `lost`, exit 124/125/126/143) charge a try; three tries end as `unresolved`, which is
  not a mismatch. A start error is charged only when it consumed the id (summary in the code's table).
  A run lost because the Pro slept or stayed unreachable past the cap is re-run free (no try;
  counted in the entry's `free_losses` and reported as `oracle_free_loss:<parent>`), up to 3 times
  per entry; after that such a loss is charged like any other, and an entry that ends `unresolved`
  this way shows the reason `free_loss_cap`.
- **CI cross-check:** per member, the latest result of each check name decides; `cancelled` and
  `skipped` are never green; no CI result at all is `unknown` and blocks PASS.
- **CI hold:** a `pending` CI verdict turns into a final `unknown` after 6 h. Before that happens the
  dispatcher reads `https://www.githubstatus.com/api/v2/components.json` (once per repo per tick). If the
  `Actions` component is not `operational`, or the page cannot be read, the verdict stays `pending`
  and the queue records `actions_down_at`; the 6 h then count from the last sighting. `ok`, `failed`
  and `ci_forbidden` are never held.
- **Counter:** `ck queue oracle` shows PASS (10 consecutive matches, CI ok), COUNTING or FAIL, with
  `blocked_by` naming what stops PASS. `ck queue oracle preflight` checks the Pro suite timeout.
- **Owner-typed:** `ck queue oracle restart --yes` and `retry` need a TTY on both ends and are written
  to `audit.log` next to the journal.
- **Config:** `"oracle": 1` (default) or `0` in the `dispatch` object.

## Passed on retry

A batch whose failed tests all pass on the runner's one retry (see [INSTALL.md](INSTALL.md)) lands
like any green batch. The dispatcher prints one `ALERT <repo>: flaky rescue in batch <id>: <test ids>`
line. A batch that is still red after the retry goes to bisect unchanged. An outage canary needs a
clean run: a rescued run does not count. The oracle counts a rescued run as a match with a flake.
GitHub CI is not retried.

## Red batch: bisect

A red batch of one PR fails that PR directly (`suite_red`). A red multi-PR batch becomes `bisecting`
(members `red_batch`) and blocks new builds. One step per tick: rerun the failed tests on the batch
three times (all green = flaky: members back to `ready`, note `bisect_flaky:<id>`), else probe
growing member prefixes on the batch base until one fails. The first failing prefix names the
culprit (`bisect_culprit`, `attempts` +1, `needs-owner` at 3); the other members return to `ready`
and are rebatched. An unreachable Pro (no reply at all) is waited for up to `unreachable_cap_s`, then
the bisect aborts with no attempt charged; a `suspended` bisect run is rerun. A Pro fault, a merge conflict, no fresh reply for `heartbeat_s` or no failed
tests ends in an abort: the batch is `cancelled` and every member is charged one attempt.
With the [outage breaker](#outage-breaker) on, the runner faults (run lost, no fresh reply,
"failing" refused, infra fault) abort without a charge and trip the breaker instead; a merge
conflict or no failed tests still charges.
`dispatch --dry-run` reports `blocked: bisecting`.

## Landing (S13)

Landing runs only for repos in the landable set with `dispatch.land` = 1. After the oracle and follow-up
steps the lander runs once per tick (at most one landing), then the alerts, in one failure-contained block.

1. Not allowed: nothing. Queue `paused`: nothing, note `land_paused`.
2. Pick the oldest `would_land` batch whose oracle journal entry is `match` with verdict `ok`.
3. Already on trunk (crash recovery): record it as landed, note `land_recovered:<batch_id>`.
4. Recheck (members, heads, labels, trunk, journal sha, branch sha, fast-forward); a failing check
   cancels the batch: `land_stale:<reason>`.
5. Mint the App token and push the exact argv; success marks the batch `landed`, appends to `land.log`,
   note `landed:<batch_id>`.

Notes: `landed:`, `land_stale:`, `land_paused`, `land_push_failed` (batch unchanged, retried next tick),
`land_token:`, `land_failed:` (the lander raised), `alerts_failed:` (the alert pass raised).

Alerts: an open entry over 20 minutes gets one event `over 20 min: <reason>` (re-added only when the
reason changes). Reasons, in order: `paused`, `runner_outage`, `red`, `pro_unreachable` (no Pro reply for `heartbeat_s`),
`waiting_for_suite`. For repos that cannot land, a `would_land` batch's members get one event
"green, ready for your merge" and the `needs-owner` label.

## Reaper

A dispatcher-created batch in `red`, `would_land`, `landed` or `cancelled`, finished more than an
hour ago (and less than 7 days), loses its `queue/batch-<id>` and probe branches (remote only when
the remote tip equals the recorded or local tip; no force) and its own worktree. Anything else
(foreign branches, moved tips, older batches) is left alone.

## Troubleshooting

- Nothing happens: `ck queue dispatch --dry-run --root <state>`; check `last_tick_at` in the board.
- Oracle never starts: the queue is not idle, is paused, has a runner outage open, or `oracle` is `0`.
- Runner outage does not clear: the status line shows the reason. Fix the runner or the canary test
  (run each id on a trunk checkout on the Pro). To force-close it, remove `canary_tests` from the
  dispatcher config; the next tick clears the outage and charges nobody.
- Before installing an older `ck`, remove `canary_tests` and `canary_interval_s` (it rejects them).
- Oracle `unresolved` with reason `suite_timeout`: raise the Pro `suite_timeout_s` (`ck queue oracle preflight` on the Pro).
- CI `unknown` with `oracle_ci_forbidden`: the PAT lacks Checks: Read.
- `forge_error:pr_list_truncated`: more than 200 open PRs; close or label some.
- ssh `Host key verification failed`: seed the Pro host key into `known_hosts` (INSTALL.md A2).
- Mirror pull refuses: the dest is not the dedicated directory, see INSTALL.md A5.
- Mirror shows `denied` in the Air auth log: the rsync client sent an option the wrapper does not
  allow; compare with the allowlist in `queue/mirror_serve.py`.
