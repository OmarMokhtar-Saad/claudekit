# Automatic PR flow: affected tests per PR, one full suite per batch (draft v3, 2026-12-20, after review)

Status: owner decisions taken 12-20 (see Decisions); next: claudekit plan, then /review (G-028).
v2 change (owner 12-20): /verify runs only the tests for the changed area. The full suite runs once per batch of
PRs in a new worktree; if it fails, the batch is split to find the PR that broke it.

## Audit: what claudekit has today
| Piece | State | Ref |
|---|---|---|
| Review records | Exist, keyed to the plan hash, **not to a commit sha** | claudekit .claude/operations/scripts/review-record.py:43, :1211 |
| /verify, verifier | Text output only, **no receipt**, no affected-test mode | .claude/commands/verify.md, .claude/agents/verifier.md:148 |
| Commit status per sha | Only pocket-sessions, one context `local-ci` | pocket-sessions/scripts/local-ci.sh:22-26 |
| Detached worker start | ck-bg can start any command detached (headless `claude -p`) | agent-config/bin/ck-bg:208-223 |
| PR queue / batch / dispatcher / merge agent | **Missing** | none |
| Receipt-forgery guard | Only blocks `--owner-approved` | .claude/hooks/block-no-verify.sh:16-25 |
| Always-on host | The Air: up 26 days, sleep off, AC power, gh and claude installed | ssh check 12-20 |

## The flow
```
Work session (Pro)                 Dispatcher (Air, plain code)                   Pro test runner (one suite at a time, G-035)
build -> review subagent           every 30 s, per repo:
-> /verify AFFECTED tests only      PR missing review/affected tests -> worker, next PR
-> ck receipt (scope recorded)      READY PRs -> fast check -> batch (cap 4-6)
-> PR + label auto-merge            build staging = main + PR1 + PR2 + ...
                                      PR won't merge cleanly -> conflict worker, drop it from batch
                                    staging ready ------------------------------>  ONE full suite in a new worktree
                                    green <-------------------------------------  batch receipt (all member shas)
                                    land: main fast-forwards to the tested commit
                                    red  -> split (below), land the good part, culprit -> fix worker
```

### 1. Work session: review once, test the changed area only
- `/verify` runs lint and type check on the whole repo (cheap) and **only the tests for the changed files**.
- The changed area comes from a per-repo map in the repo: `paths -> test command`.
- **Falls back to the full suite** when a shared file changes (lockfile, build/test config, test helpers, fixtures) or
  a changed path has no mapping. Unknown means full, never "no tests".
- Which tool picks the tests (Nx affected, jest/vitest related-tests, pytest-testmon, plain path map) is a
  **plan-time check per repo**; claudekit has not been checked yet.
- `ck receipt` (a script, not the agent) posts `ck/review` + `ck/verify` on the head sha. The receipt JSON records:
  head sha, tree hash, diff base sha, **scope (`affected` or `full`) and the test list that ran**, reviewer verdict
  (never the author), rules-file hash.

### 2. Dispatcher: never runs anything heavy
- Reads statuses, decides, starts workers with ck-bg, moves on. A PR with no review or no affected-test receipt gets
  a worker; the dispatcher does not wait for it.
- Fast check per PR (seconds, no AI): receipt sha = PR head; rules hash = rules on main; no protected paths (hooks,
  settings, decisions/) unless allowed; secret scan; size limit; not a draft; G-046 `gh pr view` is open.

### 3. Batch: one full suite for many PRs
1. Take up to 4-6 READY PRs, oldest first (`hotfix` label goes first).
2. Build a staging branch in a new worktree: current main, then merge each PR in order.
3. **Merge conflict while building** (no test needed): that PR leaves the batch, goes to the conflict worker, the rest
   keep going.
4. The Pro runs **one full suite** on the staging tip (G-035: Pro, one at a time; G-034 for games).
5. Green: post the batch receipt (staging sha + every member head sha), then land (section 5).
6. Red suite: see section 4 (flaky check, then culprit search).

### 4. Red batch: find the PR that broke it (v3, after review 12-20)
1. **Flaky check:** rerun only the failing tests, 3 times. Passes every time = flaky: quarantine the test, alert,
   rerun the full suite.
2. **Pick the culprit with the failing tests only** (cheap, seconds to minutes): run them on each prefix
   main+PR1, main+PR1+PR2, … (bors prefix rule). The first prefix that fails names the culprit. If it only fails with
   3 PRs together, the last PR of that prefix is blamed and the note lists every PR in the prefix.
3. **Nothing lands without a full suite on its exact commit.** The culprit leaves (needs-fix + fix worker). PRs that
   build on the culprit's files leave with it. The rest become **the next batch** and get their own full suite.
   (v2's "fast red path" is removed: that was the one place main could break.)
4. After 3 failures a PR gets `needs-owner`.

### 5. Landing: what lands is exactly what was tested
- Staging is built from **real merge commits of the exact PR head shas** (no squash, no rebase), so GitHub marks
  every member PR merged when trunk fast-forwards. Main after landing = **the tested staging sha** (same sha only).
- **Recheck right before the push:** each member PR is still open, head sha unchanged, label still set, branch
  still there, trunk unchanged. Any change → rebuild the batch.
- **Per-repo trunk** in the repo's merge config (default `main`). Only PRs based on the trunk join a batch; a
  stacked PR is retargeted to the trunk first.
- **One writer:** a per-repo lock on the Air; the fast lane, hotfixes and batches all take it. Owner pushes to trunk
  rebuild the running batch.
- **Plan-time test on a throwaway branch:** claudekit has the ruleset `require ci-ok`. Check that a direct fast-forward
  push passes with a bot-posted `ci-ok`, or needs a bypass actor (UNCONFIRMED in GitHub docs). A private repo on
  the free plan has no rulesets: **no server-side block on direct pushes**, so only the lock and receipts protect it.
- Log every landing to an append-only `~/.claudekit/merge-bot/log.jsonl`. `/queue` (a claudekit command in any Claude
  session) shows the queue, the running batch, needs-owner items and the log.

### 6. Hardening (from the 12-20 review and web research)
- **Receipts can't be forged.** The batch result comes from the runner the dispatcher started (a signed result from
  the Pro runner), never from a commit status. Statuses are posted by a separate bot identity, not the agents' gh
  token. The review receipt also needs that separate identity.
- **Author-controlled files force full scope:** the affected-test map, test config, rules file, hooks, lockfiles.
  The `hotfix` and `auto-merge` labels count only when the owner (or the bot) set them.
- **Affected tests:** prefer a dependency-graph selector over a plain path map; log every failure the batch suite
  catches that the affected run missed ("escaped failure"), and widen the map.
- **Docs-only PRs:** receipt scope `none` is valid (the "0 tests ran = fail" check applies to `affected` and `full`).
- **Conflict-worker commits** change the head sha, so the PR goes back through review (fix only) and its
  affected tests.
- **Rescan the staging diff** for secrets and protected paths before the suite.
- **Pro asleep/offline:** heartbeat + job lease; a lost lease requeues the batch; keep-awake while a batch runs;
  alert (see Notify) after 2 missed heartbeats.
- **Air reboot:** state machine persisted on disk, per-repo lock, and reconcile with GitHub on start.
- **Public repo (claudekit):** queue only same-repo branches by the owner, never forks.
- **Batching pays only when most batches are green** (under about 40% red, arxiv 2308.13129). If a repo's red rate
  goes above that, batch size drops to 1-2.

### 20-minute target (owner 12-20): a target with alerts, not a guarantee
Measured CI times today (GitHub runners, not the Pro): claudekit CI 616-927 s (10-15 min) on the last runs.
**That does not meet the 8-min suite the target needs.** The Pro's own times are
still to be measured.

With a suite of S minutes and setup of about 1 min (warm worktree, cached install):
| Case | Time from READY to merged |
|---|---|
| Green batch, Pro free | S + 2 (for S = 8: ~10 min) |
| Green batch, arrived while a batch was running | 2S + 3 (for S = 8: ~19 min) |
| Red batch (culprit search ~3 min, then the rest re-run) | about 3S + 5 (for S = 8: ~29 min) |
| Pro asleep / another repo's batch on the Pro | + the time to wake it / + that batch |

So 20 min holds **for green batches only, and only if S ≤ 8 min**. Ways to get there:
1. Make the suites fast: warm worktrees, cached installs, timing-weighted shards across the Pro's cores, slow e2e
   moved to nightly or run only when e2e paths change.
2. **Speculative suites** (start the next batch on top of the running one) cut the wait 32-45% at Uber scale
   (arxiv 2501.03440v2), but G-035 allows one suite at a time on the Pro. **Owner 12-20: no, G-035 stays.**
3. Clock per PR: at 15 min the PR goes to the front of the next batch; at 20 min you get an alert with the reason.
4. Fast lane: a PR with a full-scope receipt on the exact current trunk, nothing else READY, takes the lock and
   lands at once.

## Lifecycle: start, finish, notify, worktrees, two Macs (owner question 12-20)

### Start
- The dispatcher is a launchd job on the Air under its own user. It is always running; `/queue pause` / `/queue resume` stop and start it.
- A PR joins the queue in one of two ways:
  1. The work session ends with one command (`ck ship`): receipt → push branch → open PR → label `auto-merge`.
  2. You type `/queue send <pr>` in a Claude session (the bot sets the label).
- No label = the dispatcher ignores the PR (drafts and experiments stay out).

### Worktrees: who makes them, who deletes them
| Worktree | Made by | Deleted when |
|---|---|---|
| Work worktree (one per task, Pro or Air) | the work session | its PR is merged |
| Worker worktree (review/test/conflict/fix worker) | the worker | the worker finishes (it pushes first) |
| Batch worktree (staging) | the Pro test runner, from a `staging/<n>` ref the Air pushed | the suite ends, green or red |

- **Many PRs land in one merge** (one fast-forward of trunk). Each machine runs a **reaper** every few minutes. For each
  local worktree it asks GitHub: is the PR merged, and is the worktree's head sha inside trunk?
- It deletes the worktree and the local branch **only if all are true** (G-003: never delete unmerged work):
  - the PR is merged and the head sha is an ancestor of `origin/<trunk>`
  - no uncommitted or unpushed changes
  - no session or process is using the folder (session pid files, `lsof`)
  - otherwise it keeps the worktree and lists it in `/queue` as "kept: <reason>".
- Remote branches: GitHub "auto-delete head branches" (or the bot) deletes them at merge. `staging/<n>` refs are
  deleted by the dispatcher after landing.
- Closed-not-merged PRs: the worktree is **kept** and listed in `/queue` for you to decide.

### Finish
1. The batch is green → the dispatcher rechecks, fast-forwards trunk, and deletes `staging/<n>`.
2. GitHub marks every PR in the batch merged.
3. The merge log gets one line per PR.
4. The batch result is added to the queue state that `/queue` and the session hooks read.
5. The reapers on both Macs clean up the worktrees.
6. A work session still open on a merged PR is told "merged in batch <n>" and stops.

### Notify: inside Claude sessions, plus the PR page in the GitHub app (no chat bot, no new app; owner 12-20)
**Phone (D-003):** the GitHub app is the queue screen. Each queued PR shows a `ck-queue` status, a `needs-owner`
label while it waits for you, and one bot comment edited per batch; you can comment `/queue retry|drop|pause` from
an allow-listed login. Phone alerts are your own GitHub Mobile setting; claudekit never pushes to the phone.

On the Macs, two channels, so a session only hears what is its own:

| Channel | Who sees it | What goes there |
|---|---|---|
| **Statusline** | only you (it never enters the model's context, costs no tokens, the agent can't see it) | owner-level items only: `queue: 1 needs you`, `Pro offline`. Nothing when all is fine |
| **Hook line in the prompt** | only the session that **owns** the PR | "your PR #12 merged in batch 7", "your PR #12 failed: test X, fix worker started" |

**Which session owns a PR:** `ck ship` writes the work id (below) into the receipt. Queue events carry that id;
the hook shows an event only to the session holding that work id. Other sessions in the same repo hear nothing.

**Ownership survives restart and handoff (owner 12-20).** A PR is owned by a **work id**, not a session id:
- The work id is made once, when the work starts (the goal / pinned task already has one), and kept in the session map
  (`~/.claude…/sessions/<pid>.json` → work id).
- `ck ship` writes the work id (plus session id and machine, for the log) into the receipt.
- The handoff writer adds an **Open PRs** block to every handoff: work id, repo, PR number, head sha, last state seen.
- The new session's SessionStart hook reads the handoff, **adopts the work id**, and shows one catch-up line built
  from the event log since the last state seen: "PR #12 merged in batch 7 while you were away", or
  "PR #14 failed: fix worker on it". After that it gets live events like the first session did.
- `claude --resume` keeps the same session, so nothing changes there.
- Any time: `/queue mine` lists this work's PRs and their state. `/queue adopt <pr>` takes over a PR by hand (for
  example after a crash with no handoff); the old owner is recorded in the log.
- One owner at a time: if two sessions adopt the same work id (a handoff opened twice), the newest wins and the
  older one gets "PR #12 now followed by another session".

**Session started in a parent folder (e.g. ~/IdeaProjects) working on a sub-project:** the folder is not used.
A PostToolUse hook records, per session, the repo of every file it edits and every worktree it creates
(`git rev-parse --show-toplevel`). Ownership comes from `ck ship` anyway, so a session started anywhere gets the
events for the PRs it shipped, whatever repo they are in.

**Session already ended:** its events go nowhere in context. Merged = nothing to do (the reaper cleans up). Failed =
the fix worker takes it; after 3 failures it becomes an owner item (statusline + `/queue`).

**Your answers:** `/queue approve <pr>`, `/queue drop <pr>`, `/queue pause` typed by you in any session. The
UserPromptSubmit hook records a grant only from a message you typed; an agent running the script gets no grant.
`/queue` output is shown on request only; it never enters other sessions.

Everything lives in claudekit (the `.claude` folder: hooks, statusline, `/queue` command, scripts) plus the
dispatcher and reaper scripts on each Mac. GitHub is only where PRs and branches live.


### Sessions on the Air and the Pro on the same repo
- Each Mac has its own clone (no sync); GitHub is the only shared place. Both push branches there, and the dispatcher
  sees all PRs the same way, whichever Mac made them.
- **Claim before work:** a session registers the paths it will touch (the dispatcher keeps the claims on the Air, or
  an early draft PR). If another open claim overlaps, the session is warned before it starts, not at merge.
- At batch time, PRs with overlapping paths go in different batches; a real conflict goes to the conflict worker.
- Each machine reaps only its own worktrees, using GitHub as the source of truth.
- Tests: full suites run only on the Pro (G-035). An Air session's `/verify` affected tests run on the Air only if
  that repo allows it; otherwise its test worker runs on the Pro.

## Ideas from the research
| Idea | Source | Status |
|---|---|---|
| Staging branch, main moves only after tests pass, failed batch bisected | bors-ng github.com/bors-ng/bors-ng (archived 2024, copy the mechanic only) | **In v2** |
| Batch tests, sorted required contexts | Tide docs.prow.k8s.io/docs/components/core/tide/config | **In v2** |
| Batch 2-5 PRs, test once, split on failure | Mergify batches, GitHub merge queue | **In v2** |
| Affected tasks + cache reuse on re-push | Nx nx.dev/docs/kb/skipping-cache.md | **In v2** (affected tests) |
| Review rules read from main only (REVIEW.md / AGENTS.md on the base branch) | Claude Code Review, code.claude.com/docs/en/code-review | In v2 (fast check) |
| Review levels Quick / Standard / Deep, earlier result kept after a small push | same | Later |
| Priority label `hotfix` jumps the queue | Mergify docs.mergify.com/merge-queue/priority | In v2 |
| Stack-aware: test the top of the stack once, land the whole stack | Graphite graphite.com/docs/merge-queue-optimizations | Fits the batch: a stack is one batch |
| Conflict prediction: don't batch PRs that touch the same files | Uber SubmitQueue arxiv.org/html/2501.03440v2 | Later: lowers split cost |
| Per-area caps (scopes) | Mergify parallel-checks | Later |
| Signed test-result attestation keyed to the commit | in-toto test-result v0.1, github.com/in-toto/attestation | Later (spec v0.1) |

## Ideas from AutomatestHQ/chaos-engine (12-20, details in chaos-engine-flow.md)
| Idea | Their ref | Where it fits |
|---|---|---|
| CI waiting with no AI: wake-file, adaptive polling, status lease | workflows/09-ci-status-economy.md:25-30 | Dispatcher |
| Review tied to head sha: rebase needs new sign-off, CI-only fix keeps it | parallel-streams.md:80-85, delivery-cycle.md | Receipt: what voids ck/review |
| Path-overlap check against open PRs before dispatch | parallel-streams.md:17-45 | Batch: separate paths, fewer splits |
| Free-disk and worktree caps before starting a worker | parallel-streams.md:155-175 | Dispatcher |
| Hook records test output to JSONL (counts, first failure) | hooks/test_run_recorder.py | Receipt evidence by script |
| 0 tests ran = fail; ignore-failure flags = fail | 09-ci-status-economy.md | Fast check |
| On red, rerun only the failing test | delivery-cycle.md | Fix worker |
| Weighted shards, timings, quarantine, no-stranded-tests | scripts/ci/run_test_shard.py | Batch suite on the Pro |
| Cheap gates first, stop on first failure with fix hint | references/stage-gates.md | /verify order |
| Second review for high-risk changes | delivery-cycle.md | Review tier |

## Your tracking view (owner request 12-20, all inside Claude; checked on code.claude.com/docs/en 12-20)
Facts (doc page in brackets):
- Statusline gets JSON with `session_id`, `session_name`, `workspace.*`, `pr.{number,url,review_state}`, `worktree.*`;
  refreshes on events plus `refreshInterval` (min 1 s); multi-line, colours, clickable links; no tokens. [statusline]
- A SessionStart/UserPromptSubmit hook can set the session title (`hookSpecificOutput.sessionTitle`, same as
  `/rename`); it shows in the desktop sidebar and the `claude --resume` picker. [hooks, sessions]
- `claude agents` (research preview) lists all background sessions by state; `--json --all` gives `state`,
  `status`, `waitingFor`. [agent-view]
- Notification hook fires on `permission_prompt`, `idle_prompt`, `agent_needs_input`, `agent_completed`. [hooks]
- The desktop Browser pane previews a local HTML file when you click its link. [desktop]
- `/loop` spends tokens every run (min 1 min); Monitor streams a script's lines into one session. [scheduled-tasks]
- Not built in: a task store across sessions (`/tasks` is per session). claudekit's queue file fills that gap.

The 3 views:
1. **Statusline: always-on tracker, free.** A second line appears only when something is yours:
   `PR #12 batch 7 testing · 1 needs you · Pro offline`. It reads the queue state file and `pr.*`; `refreshInterval: 30`.
2. **Session titles carry the work id.** The SessionStart hook sets `sessionTitle` to `<repo>:<work-id>`; after
   `ck ship`, the next UserPromptSubmit hook adds `#<pr>` (only hooks or `/rename` can set a title). The desktop sidebar and resume picker then read as a work list, and a handoff keeps the title
   because the new session adopts the work id (see Notify).
3. **One board page, no control session.** The dispatcher (a script, no model) rewrites `~/.claude/queue/board.html`
   on every queue event: open PRs per repo, batch state, needs-you items, sessions per work id (from
   claudekit's session map on each Mac; `claude agents --json --all` adds background sessions only, research preview). `/queue` prints its link; open it in the desktop Browser pane.
   A `/loop` control session is optional, off by default (each run spends tokens).
4. **Local queue MCP server: ask the queue from any session (web research 12-20).** A small stdio MCP server in
   claudekit, registered user-wide so every Claude Code session and the desktop app's Code tab get it. Read-only
   tools over the same queue file: `queue_status`, `queue_mine` (by work id), `queue_needs_owner`, `queue_pr <n>`.
   No write tools: approve/drop/pause stay typed `/queue` commands (owner grant via UserPromptSubmit, see Notify).
   Each Mac runs its own copy reading its own state; the Air reads the Pro's state over ssh (no open port, no
   network listener). claude.ai/code cloud sessions likely can't reach it (UNCONFIRMED). Prior art (search
   snippets, unopened): rezzedai/dispatch, jaximus808/tandem; board idea from NikiforovAll/claude-code-kanban.
One queue file feeds all four: statusline to glance, titles to find, board to see all, MCP to ask.
The board page is UI: it needs an approved HTML mock first (G-042).

### What pro merge queues show, and what we copy (web research 12-20)
| Tool | Shows | Copy |
|---|---|---|
| Mergify ([monitoring](https://docs.mergify.com/merge-queue/monitoring/)) | batch running/bisecting; per PR position, priority, time queued, ETA | `ck queue status --json` and `ck queue show <pr>` |
| Trunk ([status](https://docs.trunk.io/merge-queue/using-the-queue/monitor-queue-status)) | Queued, Testing, Merged, Cancelled, Failed; bisect in activity feed | one named check on the commit; final state stays on it |
| GitHub ([merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)) | removal reason in the PR timeline | every state change is an event with a reason |
| Graphite (snippet only) | position, ETA | ETA next to position |
| Bors-NG (archived, snippet only) | result as a PR comment | optional: one PR comment on merge/fail |
No tool documents its ETA formula; ours is position x measured suite time (S) + the running batch's remaining time.

Queue file (one per repo, `~/.claude/queue/<repo>.json`; fields from the research plus ours, marked +):
```
queue:   repo, base, updated_at, paused {reason, until} | null
entries: pr, sha, position, priority, state (queued|testing|bisecting|merged|failed|cancelled|removed),
         batch_id, batch_members[], eta, failure_reason, checks_url, enqueued_at,
         +work_id, +machine, +needs_owner, events[{at, state, note}]
stats:   last_merged_at, avg_wait_s, +over_20min (D-002 alerts)
```
No OS pop-up for queue items: the Notification hook fires only on Claude's own events (permission, idle, agent
needs input / done), not from a script, and a script-driven desktop-app notification is UNCONFIRMED in the docs.

## Decisions (owner 12-20)
1. Agents merging main: **auto for claudekit only**, a claudekit project rule changing G-001/G-004 there.
   Every other repo keeps your tap.
2. ~~Main moved with no file overlap~~: moot in v2.
3. Trial repo: claudekit (public). Runhand is out.
4. Air worker sessions use the **Sehhaty** account.
5. ~~Lone PR wait~~: moot.
6. Speculative suites: **no**. G-035 stays (one suite at a time on the Pro); revisit if 20 min is often missed.
7. 20 min: **a rule, as a target with alerts** (never blocks work).
8. Dispatcher host: **the Air**; suites on the Pro (blueprint v2).
9. Statuses + landing pushes: **a separate GitHub bot**, token only in a dedicated Air user `<queue-user>`.
10. Owner grants: **speed bump** (typed-prompt hook + agent-write block), no HMAC.
