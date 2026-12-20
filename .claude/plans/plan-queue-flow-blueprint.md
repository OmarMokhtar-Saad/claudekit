# Blueprint v2: claudekit PR queue + owner tracking view

Tier: EPIC (13 steps, 4 phases; each step gets its own Tier 3 step plan with this step's `Files:` list)
Version: v2 (2026-12-20). v1 was REJECTED 74 in review round 1; every round-1 finding is addressed (see "v1 → v2").
Design: docs/queue-flow/AUTO-MERGE-DESIGN.md (copied 2026-12-20; `design :N` = a line in that file).
Branch: plan/queue-flow (worktree ../claudekit-wt-queue-flow, from origin/main ffa4a067).

## Overview
The owner retires their chat-bot merge flow. Work is shipped from any Claude session (CLI or desktop) on
either Mac into a queue. A dispatcher on the Air batches ready PRs; the Pro runs one full suite per batch (G-035);
a green batch lands on claudekit main automatically (D-001); everything else becomes an owner item. The owner
tracks it all inside Claude: a statusline line, session titles carrying the work id, a static board page and a
read-only MCP server. Phase 1 is read-only and useful alone; landing (Phase 4) comes only after gates.

## Owner decisions (2026-12-20)
1. Auto-merge for claudekit only (D-001). Other repos: queue + owner item, never auto-land.
2. No speculative suites; one full suite at a time on the Pro (G-035 stays).
3. 20 min READY→merged is a target with alerts, never a block (D-002).
4. Dispatcher host: **the Air** (always on). Suites run on the Pro.
5. Statuses and landing pushes use a **separate GitHub bot identity**; its token lives only on the Air, readable
   only by a dedicated macOS user `<queue-user>`.
6. Owner grants (approve/drop/pause) are a **speed bump**, not a security boundary (CLAUDE.md hard rule 6): recorded
   only from the owner's typed prompt by a hook, plus a PreToolUse block on agent writes. No HMAC.
7. **GitHub app is the queue screen on the phone (D-003, owner 12-20).** Each queued PR gets a `ck-queue` commit
   status, a `needs-owner` label while it waits for the owner, and one bot comment edited in place per batch. The
   owner may steer from the GitHub app with `/queue retry|drop|pause` PR comments; the dispatcher accepts them only
   from GitHub logins in the local allow-list (speed bump, like decision 6). The Claude app stays for session work;
   phone alerts are the owner's own GitHub Mobile setting, nothing in claudekit pushes to the phone. Built in S11b.

## Agreed rules checked
`ck decide match --text "merge queue auto-land claudekit batch dispatcher on the Air full suite on the Pro
statusline hook settings"` (run 2026-12-20) returned D-001, D-002, G-034, G-001, G-004. Also applied: G-035, G-040,
G-042 (approved mock before UI), G-046 (`gh pr view` before pushing more commits), G-003 (never delete files not in
main → the reaper deletes only worktrees it created).
- D-001, D-002: built as S12/S13.
- G-034: games are out of scope; the allow-list is {claudekit}.
- **G-001/G-004 conflict:** their rule text says "never merge/push main". **Gate G3 (owner step) before S13:** the
  owner rewords both via `/decide supersede` to "… except claudekit, through the queue bot (D-001)". S13 is not
  built until `ck decide list` shows the new text. Until then the queue never pushes main (dry-landing only).
- G-040: new package `src/claudekit/queue/`, one job per file, files ≤ ~300 lines, tests ≤ 200; no module-level
  mutable state (roots, runners, clocks, transports injected); one helper `queue/checks.py` for repeated checks.

## Alternatives considered
| Option | Verdict | Why |
|---|---|---|
| GitHub native merge queue | rejected | needs an org-owned repo; runs CI on GitHub runners (10-15 min measured, Actions billing limits), not on the Pro as G-035 requires |
| Mergify / Trunk / Aviator | rejected | hosted service, CI still on GitHub runners; sends repo data out; costs. Ideas adopted: batching, prefix bisect, priority label |
| bors-ng / homu style (staging branch, fast-forward) | **adopted** | exact-sha landing, prefix culprit search (design :58-83) |
| SQLite store | deferred | one writer (the dispatcher) + inbox files makes JSON safe; JSON is readable by shell statuslines; revisit above 50 entries |
| Dispatcher on the Pro | rejected by owner 12-20 | simpler locking, but the Pro sleeps and the bot token would sit in the agents' user |
| HMAC grants | rejected by owner 12-20 | speed bump is enough while claudekit auto-lands and other repos still need the owner's merge path |

## Architecture
```
Pro (owner user)                               Air
 ck ship ──ssh <dispatcher-host> ck queue enqueue──▶ /Users/Shared/<queue-user>/inbox/   (group staff, 0770)
 views read ~/.claude/queue-mirror/ ◀─rsync─ /Users/Shared/<queue-user>/state/  (0755, files 0644)
                                               ▲ only writer
 ck queue runner (forced ssh command) ◀──ssh── ck queue dispatch  (launchd, user <queue-user>, every 60 s)
   one global suite lock, fresh worktree        builds staging, pushes queue/batch-<id> + statuses +
   ~/IdeaProjects/claudekit-wt-batch-<id>       main (S13) with the bot token
```
- **Single writer:** only the dispatcher writes `state/`. Every other writer (enqueue, grants, adopt) drops one
  atomic file into `inbox/` (`tmp` + `os.replace`, name `<utc>-<uuid4>.json`); the dispatcher ingests and deletes
  them each tick. Air sessions read `state/` directly; Pro sessions read the mirror.
- **Config (injected, no globals):** `~/.config/ck-queue/config.json` = {role: "air"|"pro", state_dir, inbox_dir,
  mirror_dir, air_host: "<dispatcher-host>", trunk: {"claudekit": "main"}}. Every `ck queue` command takes `--root DIR`
  (state dir override) and `--config FILE`; tests always pass a tmp dir.
- **Mirror:** Pro launchd job `com.claudekit.queue-mirror` runs every 30 s:
  `rsync -a --delete <dispatcher-host>:/Users/Shared/<queue-user>/state/ ~/.claude/queue-mirror/`. Every Pro view shows
  "(Air copy Nm old)" when `stats.mirror_at` is older than 3 min, and nothing when the mirror dir is absent.
- **Staging is built on the Air** (cheap git merges, no tests): `git fetch origin pull/<n>/head` for each member,
  then on a fresh branch from trunk `git merge --no-ff --no-edit <exact head sha>` per PR in queue order (real merge
  commits; no squash, no rebase, no octopus). The bot pushes `refs/heads/queue/batch-<id>`. The Pro fetches that
  ref, checks the fetched sha == `staging_sha` from the dispatcher, and only then runs the suite.
- **Pro runner** = `ck queue runner`, reachable only via an Air key forced in the Pro's authorized_keys:
  `restrict,from="<dispatcher-host IP>",command="ck queue runner" ssh-ed25519 …`. It reads `SSH_ORIGINAL_COMMAND` and
  accepts only `start <batch_id> <sha40> <nonce>`, `status <batch_id>`, `failing <batch_id> <sha40> <nonce>
  <test-id>...`, `cancel <batch_id>`, each arg matched by a strict regex (`^b-\d{8}-[0-9a-f]{6}$`, `^[0-9a-f]{40}$`,
  `^[0-9a-f]{32}$`, pytest node ids `^tests/[\w/.-]+\.py(::[\w\[\]-]+)*$`); anything else → exit 2, logged.
  Results return over this channel with the dispatcher's nonce; commit statuses are never read as evidence.
- **Credentials (all owner `!` steps, documented in docs/queue-flow/INSTALL.md):** macOS user `<queue-user>` on the Air;
  bot token `/Users/<queue-user>/.config/ck-queue/bot.token` (0600, <queue-user>), passed only as `GH_TOKEN` to the
  dispatcher's gh/git subprocesses; ssh key `/Users/<queue-user>/.ssh/ck_queue_pro` (forced on the Pro as above);
  `ck` installed for <queue-user> with `pipx install claudekit-agents==<pinned>`. The bot account has write access to
  claudekit and is added to the ruleset bypass list only if G2 shows it is needed.

## Data schema (`state/<repo>.json`, version 1; unknown version → refuse, never overwrite)
```
Queue  {version:1, repo, trunk, paused:bool, next_event_id:int, entries:[Entry], batches:[Batch], stats:Stats}
Entry  {pr:int, title:str (untrusted), author:str, head_sha:sha40, base:str, work_id:str, machine:"pro"|"air",
        state, labels:[str], ready_at:iso|null, enqueued_at:iso, merged_at:iso|null, batch_id:str|null,
        position:int|null, eta_s:int|null, attempts:int, failure_reason:str|null, failed_tests:[str],
        over_20min:bool, events:[Event]}
Event  {id:int (repo-wide, monotonic), at:iso, state, note:str}
Batch  {id, base_sha, staging_sha, members:[{pr, head_sha}], state:"building"|"testing"|"bisecting"|"green"|
        "red"|"landed"|"would_land"|"cancelled", nonce, started_at, finished_at, worktree, created_by:"dispatcher"}
Stats  {median_suite_s:int|null, setup_s:int, red_rate_last20:float, batches_total:int, over_20min_total:int,
        last_tick_at, pro_reachable_at, mirror_at}
```
States: queued → ready → testing → (bisecting) → merged | failed | cancelled | removed. `ready_at` = time the PR
passed every fast check (D-002 clock starts here). `checks.append_event()` is the only writer of `events`.
**ETA:** with batch cap B, suite median S, setup U, the current batch's elapsed time E:
`eta_s = (S + U − E) + ceil(position / B) × (S + U)`; position = 1-based index among ready entries ordered by
(hotfix first, then ready_at); null while S is unknown.
**Limits:** batch cap B = 4 (1 when G0's S > 8 min); queue cap 50 open entries per repo (enqueue beyond → refused,
owner item); 200 events per entry (oldest trimmed into the log); terminal entries kept 14 days, then moved to
`state/log.jsonl` (append-only, rotated at 5 MB, 5 files kept); batch worktrees reaped after a terminal state.

## Batch rules
- **Joins a batch:** state ready, base == trunk, same-repo branch, author == owner login, not draft, `gh pr view`
  open (G-046), head sha unchanged since ready, receipt sha == head, no protected paths (`.claude/hooks/`,
  `.claude/settings.json`, `.ai/decisions/`, `decisions/`) unless the owner granted, secret scan clean, diff
  ≤ 2000 lines. `hotfix` counts only if set by the owner or the bot (checked via the label event actor).
- **Conflict while building staging:** that PR leaves the batch (state failed, reason `conflict`, owner item "rebase
  needed"); the rest keep going. No conflict worker in this blueprint.
- **Red batch** (design :58-67): rerun the failing tests 3× on the staging sha; all pass = flaky → quarantine note +
  alert + rerun the full suite once. Otherwise prefix search with the failing tests only on main+PR1, main+PR1+PR2, …;
  the first failing prefix's last PR is the culprit (note lists every PR in that prefix). Culprit → failed (+
  failure_reason, failed_tests); the rest form the next batch and get their own full suite. 3 failures → `needs-owner`.
  With B = 1, a red PR fails directly (no bisect).
- **Landing (pre-decided):** for the tested `staging_sha`, the bot posts every ruleset-required status (`ci-ok` from
  the Pro suite result; `security-scan` from the same scan the workflow runs, executed by the runner) on that sha,
  rechecks (each member open, head unchanged, label unchanged, trunk == base_sha, not paused), then
  `git push origin <staging_sha>:refs/heads/main` (fast-forward only, never `--force`). GitHub marks every member PR
  merged because its head is an ancestor of main. Trunk moved → rebuild the batch. G2 only confirms this works.

## Tamper model (honest)
- The gate is the batch full suite on the Pro, triggered and read by the dispatcher over the forced-command channel.
  A forged receipt only skips the local pre-check; the batch suite still runs.
- Bot token is behind a macOS user boundary (agents run as the owner user and cannot read it).
- Grants and labels are a speed bump: the owner user can always write files; a PreToolUse block catches agent
  writes into `inbox/` and receipts, and the dispatcher accepts `hotfix`/`auto-merge` labels only by owner/bot actor.

## Hooks: order, storage, adopt
- Local per-machine session state: `~/.claude/queue-local/sessions/<session_id>.json` = {work_id, repo, machine,
  started, last_event_id, title}. Never in the Air store.
- `queue-session.py` (SessionStart, appended last): resolves the work id (env `CK_WORK_ID` → adopt file → new
  `w-<yyyymmdd>-<6 hex>`), writes the session file, returns `sessionTitle` `<repo>:<work_id>[ #<pr>]` only when it
  changed. **Adopt:** reads `~/.claude/queue-local/adopt/<sha1(cwd)[:12]>.json` {work_id, written_at}; adopts if
  < 24 h old, then deletes it; newest adopter wins; the previous session's file gets `followed_by` and its next
  prompt shows one line "now followed by another session".
- `queue-events.py` (UserPromptSubmit, appended last): (a) owner typed `/queue approve|drop|pause|resume …` →
  writes a grant file into inbox {kind:"grant", verb, repo, pr, prompt_sha256, session_id}; (b) injects events of
  PRs with this session's work_id with id > last_event_id (max 5 lines, then "+N more"), quoted as data, then
  updates last_event_id. Both hooks: any error → exit 0, no output, one line to `.claude/hooks/hooks.log`.
- Both are declared in `src/claudekit/profiles.py` (off in `minimal`). Registration is an owner `!` command,
  shipped as `scripts/queue-register-hooks.py` (adds the two entries last in their arrays, idempotent; `--check`).

## Dependency graph
```
Phase 1 read-only:  S1 store ─┬─ S2 statusline        S4 mock (owner gate, no deps)
                              ├─ S3 work id + title + adopt reader
                              ├─ S5 board (needs S4 approved)
                              └─ S6 read-only MCP
Phase 2 shipping:   S7 receipts + ship + enqueue (S1,S3) ─┬─ S8 /queue + grants + events
                                                          └─ S9 handoff writer (agent-config)
Gate G0 (suite time S)
Phase 3 batching:   S10 Pro runner + lock (S1) ── S11 Air dispatcher + staging + mirror (S7,S10) ─┬─ S12 red batch + reaper
                                                                                                    └─ S11b GitHub surface (S8, S11)
Gates G1, G2, G3
Phase 4 landing:    S13 auto-land claudekit + D-002 alerts
```
Parallel: {S1, S4} → {S2, S3, S6, S10} (+S5 after S4) → S7 → {S8, S9, S11} → {S11b, S12} → S13.
Each step = one PR to claudekit main (S9: one PR to agent-config master), landing through the owner's normal path
until S13. Every step's Files list below implicitly includes **only** what is written; nothing else is edited.

## Common to every step
- Each step adds `changelog.d/queue-s<N>-<slug>.md` (listed in its Files).
- Steps that add a command or hook change component counts: run `python3 scripts/gen-docs.py` and include its
  outputs (the DRIFT_FILES at scripts/gen-docs.py:30-39: README.md, AGENTS.md, docs/AGENTS.md, docs/ARCHITECTURE.md,
  docs/SKILLS.md, docs/HOOKS.md, plus the counts block in src/claudekit/cli/main.py); then `gen-registry.py --check`
  and include `.claude/skills/skills-registry.json` only if it drifts.
- Verify always ends with: `ruff check src/ tests/ scripts/`, `mypy`, the step's tests, `gen-docs.py --check`.
  Full suite only at S13 and at the top of the stack (one suite, on the Pro).
- Tests live in `tests/queue_flow/` (not `tests/queue/`: a package named `queue` would shadow the stdlib module),
  with `tests/queue_flow/__init__.py` and shared fakes in `tests/queue_flow/helpers/{__init__,fakes}.py`
  (fake clock, fake git/gh runner, fake ssh transport, tmp roots). Hook tests force `ECC_HOOK_PROFILE`.

---

## Phase 1: queue file and read-only views (nothing writes to GitHub)

### S1 Store, inbox, `ck queue status|show`
Task: dataclasses per the schema; `store.load/save` (atomic, fcntl lock, version check); `inbox.drop(kind, payload)`
and `inbox.ingest(store)` (only the dispatcher calls ingest; unknown kind → moved to `inbox/rejected/`);
`checks.append_event`; `config.load(path)`. CLI package `src/claudekit/cli/queue/` with `__init__.py` (parser
builder) and `status.py`; main.py gains one `add_parser("queue")` + dispatch entry. Flags `--root`, `--config`,
`--repo`, `--json`.
Files: src/claudekit/queue/{__init__,schema,store,inbox,checks,config}.py, src/claudekit/cli/queue/{__init__,status}.py,
src/claudekit/cli/main.py, tests/queue_flow/{__init__,test_schema,test_store,test_inbox,test_cli_status}.py,
tests/queue_flow/helpers/{__init__,fakes}.py, changelog.d/queue-s1-store.md, gen-docs outputs.
Verify: pytest tests/queue_flow -q; `ck queue status --json --root "$(mktemp -d)"` prints exactly `[]`, exit 0.
Exit: 2 processes × 100 inbox drops → ingest yields 200 events, none lost; corrupt state file → exit 2 with the path,
file bytes unchanged; version 2 file → refused.
Rollback: revert; nothing else reads the store.

### S2 Statusline queue line
Task: `ck queue line [--root]` prints one line of owner-relevant items (`claudekit #12 testing b-…·ETA 9m · 1 needs
you · Pro unreachable · (Air copy 5m old)`), empty when nothing applies. Reads local files only, no network.
"Pro unreachable" only when `stats.pro_reachable_at` exists and is > 3 min old; no state/mirror → empty output.
Ships `templates/statusline/queue-line.sh` (calls `ck queue line`, `|| true`) and docs/queue-flow/STATUSLINE.md
(2-line snippet + `"refreshInterval": 30`). The owner's ~/.claude/statusline-command.sh is not edited.
Files: src/claudekit/queue/line.py, src/claudekit/cli/queue/line.py, src/claudekit/cli/queue/__init__.py,
templates/statusline/queue-line.sh, docs/queue-flow/STATUSLINE.md, tests/queue_flow/test_line.py,
changelog.d/queue-s2-line.md.
Verify: pytest test_line.py (cases: clean → "", missing dirs → "", stale mirror, unreachable, 200 entries → one
line ≤ 120 chars); shellcheck the template. No timing test.
Rollback: revert; owner removes the snippet.

### S3 Work id, session title, adopt reader
Task: spike first on the installed CLI: a SessionStart hook returning `hookSpecificOutput.sessionTitle` renames the
session in CLI and desktop. Record the result in the PR. If it fails: drop the title output only, keep the rest.
Then `queue-session.py` exactly as in "Hooks"; `src/claudekit/queue/{workid,sessions}.py`; register script.
Files: src/claudekit/queue/{workid,sessions}.py, .claude/hooks/queue-session.py, src/claudekit/profiles.py,
scripts/queue-register-hooks.py, tests/queue_flow/{test_workid,test_session_hook,test_register_hooks}.py,
changelog.d/queue-s3-session.md, gen-docs outputs.
Owner step: `! python3 scripts/queue-register-hooks.py --hook session` (edits .claude/settings.json).
Verify: pytest (pipe sample SessionStart JSON into the hook: title present on first run, absent on unchanged second
run; adopt file < 24 h adopted and deleted, ≥ 24 h ignored; malformed stdin → exit 0, empty stdout; register
script on a settings copy appends last and is idempotent).
Rollback: `! python3 scripts/queue-register-hooks.py --remove session`; revert.

### S4 Board mock (owner gate, G-042)
Task: HTML mock of the board with fixture data: per repo open PRs (state, position, ETA, batch, failure reason),
needs-you list, sessions per work id, last 20 events, Air-copy age. Light/dark.
Files: docs/claudekit/mocks/queue-board.html; on approval docs/claudekit/mocks/approved/queue-board.html.
Verify: `python3 -c` parse check (html.parser, no errors); file contains both `prefers-color-scheme` branches; owner
opens it in the desktop Browser pane. Exit: owner wrote "approved" (quoted in the S5 plan).

### S5 Board render (after S4 approved)
Task: `ck queue board [--root] [--out]` renders the approved mock from all state files + local sessions, every
string via `html.escape`; no JS needed to read it. The dispatcher calls it after each changed tick (S11).
Files: src/claudekit/queue/board.py, src/claudekit/queue/templates/board.html, src/claudekit/cli/queue/{__init__,board}.py,
tests/queue_flow/test_board.py, changelog.d/queue-s5-board.md.
Verify: pytest: title `<script>alert(1)</script>` appears only escaped; sections present for a fixture with 1
ready, 1 failed, 1 needs-owner. Rollback: revert.

### S6 Read-only queue MCP server
Task: stdio JSON-RPC MCP server `ck queue mcp [--root]`, 4 tools: `queue_status(repo?)`, `queue_mine(work_id)`,
`queue_needs_owner()`, `queue_pr(repo, pr)`; read-only, ≤ 2 KB text per call, titles marked as untrusted data.
Docs show `claude mcp add --scope user ck-queue -- ck queue mcp` (owner runs it).
Files: src/claudekit/queue/mcp_server.py, src/claudekit/cli/queue/{__init__,mcp}.py, docs/queue-flow/MCP.md,
tests/queue_flow/test_mcp_server.py, changelog.d/queue-s6-mcp.md.
Verify: pytest drives initialize → tools/list (exactly 4 names, no write verbs) → tools/call each; output ≤ 2048 bytes
on a 50-entry fixture. Rollback: `claude mcp remove ck-queue`; revert.

## Phase 2: shipping work into the queue

### S7 Receipts, `ck ship`, enqueue
Task: `ck receipt --scope affected|full|none --cmd "<cmd>"` runs the command and writes
`<git-common-dir>/claudekit/receipts/<sha>.json` {sha, scope, cmd, exit, duration_s, tests_ran, rules_sha, at};
counts only if sha == HEAD, exit 0, and tests_ran > 0 for affected/full. `ck ship`: G-046 check, receipt for HEAD,
push branch, `gh pr create` if none, then enqueue: on the Air `inbox.drop`, on the Pro
`ssh <dispatcher-host> ck queue enqueue --json -` (transport injected). `ck queue enqueue` validates the payload (pr int,
sha40, repo in config). block-no-verify.sh gains: a Write/Edit/Bash target matching `*/claudekit/receipts/*` or
`*/<queue-user>/inbox/*` → exit 2 with "use ck receipt / ck ship".
Files: src/claudekit/queue/{receipt,ship,transport}.py, src/claudekit/cli/queue/{__init__,ship}.py,
src/claudekit/cli/main.py (top-level `receipt`, `ship`), .claude/hooks/block-no-verify.sh,
tests/queue_flow/{test_receipt,test_ship,test_block_receipt_write}.py, changelog.d/queue-s7-ship.md.
Verify: pytest (ship refuses: no receipt, stale receipt, merged PR; enqueue over a fake ssh transport; hook test
pipes PreToolUse JSON for Write to a receipts path and to an inbox path → exit 2, stderr message; normal path →
exit 0); shellcheck the hook.
Rollback: revert.

### S8 `/queue` command, grants, event inbox
Task: `.claude/commands/queue.md` (`/queue`, `/queue mine`, `/queue adopt <pr>`, `/queue approve|drop <pr>`,
`/queue pause|resume`); `queue-events.py` exactly as in "Hooks"; `grants.py` (dispatcher side: accept grant files
only with kind grant and a prompt_sha256; log every grant). `ck queue approve` run by an agent prints "type /queue
approve in your prompt" and writes nothing.
Files: .claude/commands/queue.md, .claude/hooks/queue-events.py, src/claudekit/queue/{grants,events_inject}.py,
src/claudekit/profiles.py, scripts/queue-register-hooks.py, tests/queue_flow/{test_grants,test_events_hook}.py,
changelog.d/queue-s8-command.md, gen-docs outputs.
Owner step: `! python3 scripts/queue-register-hooks.py --hook events`.
Verify: pytest (typed prompt → grant file; `ck queue approve` via Bash → no file; a session with another work_id
sees nothing; 7 new events → 5 lines + "+2 more"; last_event_id advances once).
Rollback: `--remove events`; revert.

### S9 Handoff writer (agent-config repo)
Task: agent-config accounts/{personal,sehhaty}/hooks/auto-handoff.py gains an "Open PRs" block (work id, repo, PR,
head sha, last event id) from `ck queue status --json --mine <work_id>`, and writes the adopt file S3 reads.
Lands as a GitHub PR on agent-config master (its normal path; no merge by the agent).
Files: agent-config accounts/personal/hooks/auto-handoff.py, accounts/sehhaty/hooks/auto-handoff.py, their tests.
Verify: agent-config tests: block present with fixture JSON; absent and no error when `ck` is missing.
Rollback: revert the PR.

## Phase 3: batching

### Gate G0: suite time S
Run claudekit's full suite 3× on the Pro, one at a time, in a fresh worktree; record median S and setup U in
docs/queue-flow/TIMINGS.md. S > 8 min → B = 1, no bisect, and report to the owner that D-002 will alert often.

### S10 Pro runner + global suite lock
Task: `ck queue runner` (forced-command entry, arg regexes above). `start` takes the global lock
`~/.claude/queue-runner/suite.lock` {batch_id, pid, host, lease_until}, renews it every 30 s, fetches
`queue/batch-<id>`, checks sha, creates the worktree, runs the suite detached via ck-bg, writes
`runs/<batch_id>/result.json` {nonce, sha, exit, failed_tests, duration_s}. A lock whose lease_until + 60 s passed
and whose pid is dead is taken over and an `alert` line is written to the run log. `failing` runs only the listed
tests (same lock). Keep-awake (`caffeinate -i -w <pid>`) while a run is active.
Files: src/claudekit/queue/{runner,lock}.py, src/claudekit/cli/queue/{__init__,runner}.py,
docs/queue-flow/INSTALL.md (Pro section: authorized_keys line), tests/queue_flow/{test_runner_args,test_lock}.py,
changelog.d/queue-s10-runner.md.
Verify: pytest (every malformed arg → exit 2; second start while locked → "busy"; stale lock with dead pid → taken
over + alert; live pid → not taken; sha mismatch → exit 2, no suite).
Rollback: owner removes the authorized_keys line; revert.

### S11 Air dispatcher, staging, mirror
Task: `ck queue dispatch [--dry-run]` (launchd as <queue-user> every 60 s; no model): ingest inbox, fast checks, build
staging per "Batch rules", push `queue/batch-<id>` with the bot token, call the runner over ssh, poll `status`,
record results, update positions/ETAs/stats, render the board (S5). A missing runner heartbeat for 10 min → batch
requeued at the front + owner item. Dry-landing mode only (green → `would_land`). Pro launchd mirror job plist.
Files: src/claudekit/queue/{dispatch,batch,staging,eta}.py, src/claudekit/cli/queue/{__init__,dispatch}.py,
templates/launchd/com.claudekit.queue-dispatch.plist, templates/launchd/com.claudekit.queue-mirror.plist,
docs/queue-flow/INSTALL.md (Air section: <queue-user> user, token, key, pipx), docs/queue-flow/DISPATCH.md,
tests/queue_flow/{test_dispatch,test_staging,test_eta}.py, changelog.d/queue-s11-dispatch.md.
Owner steps: create <queue-user> user/token/key; `! launchctl load …queue-dispatch.plist` (Air, via ssh) and
`! launchctl load …queue-mirror.plist` (Pro).
Verify: pytest with fakes (conflicting PR leaves, others stay; ETA formula cases; lease expiry requeues);
`ck queue dispatch --dry-run --root <fixture>` prints JSON whose `batch.members` equals the 3 expected PRs in order
and whose `excluded` lists the draft and the fork PR with reasons.
Rollback: `launchctl unload` both plists; revert.

### S11b GitHub surface: status, label, batch comment, comment commands (D-003)
Task: `github_surface.py`, called by the dispatcher after each state change (bot token, `gh api` subprocess only).
(1) Commit status `ck-queue` on the PR head sha: `pending` "waiting · position N" / "testing in batch B", `success`
"green in batch B" (landing still per S13), `failure` "failed: <test id>"; target URL = the batch report (S7/S11
board page). (2) Label `needs-owner` added when an owner item opens for the PR, removed when it closes; the label is
created once if missing. (3) One comment per PR, found by the hidden marker `<!-- ck-queue -->` and edited in place
(never a second comment): batch id, members, result, failing test, minutes from READY. (4) Comment commands: each
dispatch polls new PR comments since `last_comment_id`; a comment whose body starts with `/queue retry|drop|pause`
from a login in `config.github_owner_logins` becomes the same grant record as a typed `/queue` (S8), logged with the
comment URL; any other login or verb → ignored and logged, never acted on. Rate: at most one status + one comment
edit per PR per dispatch; GitHub API errors are logged and retried next dispatch, never block a batch.
Files: src/claudekit/queue/github_surface.py, src/claudekit/queue/comment_commands.py,
src/claudekit/queue/config.py (`github_owner_logins`, default empty = comment commands off),
tests/queue_flow/{test_github_surface,test_comment_commands}.py, docs/queue-flow/GITHUB-APP.md (what you see in
the GitHub app, how to filter by `needs-owner`, turning GitHub Mobile alerts on or off),
changelog.d/queue-s11b-github.md.
Verify: pytest with a fake `gh` runner (status text per state; label added then removed; second batch edits the
same comment id; allow-listed `/queue drop` → grant record; other login → no grant and one log line; empty
allow-list → comments never read; API 502 → logged, batch unaffected); dry-run prints the planned API calls
without sending them.
Rollback: revert; delete the `ck-queue` comments and label by hand if wanted (they carry no state).

### S12 Red batch + reaper
Task: red-batch logic per "Batch rules" via runner `failing`; reaper removes only worktrees and `queue/batch-*`
branches listed in `batches[].worktree` with `created_by == "dispatcher"`, after a terminal state.
Files: src/claudekit/queue/{bisect,reaper}.py, tests/queue_flow/{test_bisect,test_reaper}.py,
changelog.d/queue-s12-bisect.md.
Verify: pytest (4-PR batch, PR3 bad → culprit PR3 after ≤ 4 failing-test runs, PR1/2/4 become the next batch; all 3
reruns pass → flaky path; a foreign worktree and branch survive the reaper).
Rollback: revert; worktrees are plain git worktrees.

## Phase 4: landing

### Gates before S13
- **G1 oracle:** dry-landing ran ≥ 7 days AND ≥ 10 batches. For each `would_land` batch the runner re-ran the full
  suite on the exact staging sha once at idle; every verdict matched; no member PR's own GitHub CI failed where the
  batch said green. Any mismatch → G1 fails, fix and restart the count.
- **G2 landing check** on a throwaway repo copy/branch rule: the bot posts the required statuses on a sha and
  fast-forward pushes it to a protected branch. Record outcome in docs/queue-flow/LANDING.md. Needs bypass → owner
  adds the bot as bypass actor. Any required check without a local equivalent → stop and ask.
- **G3:** G-001/G-004 reworded by the owner (see "Agreed rules checked").

### S13 Auto-land (claudekit only, D-001) + D-002 alerts
Task: `land.py` per "Landing (pre-decided)"; allow-list {claudekit} is a constant in code; other repos → owner
item "green, ready for your merge". `paused` (`/queue pause`) stops landing at once. `alerts.py`: when now −
ready_at > 20 min and not merged, set over_20min, add an owner item with the reason (waiting for suite / red /
Pro unreachable / paused); never blocks or cancels.
Files: src/claudekit/queue/{land,alerts}.py, tests/queue_flow/{test_land,test_alerts}.py, changelog.d/queue-s13-land.md.
Verify: pytest (moved trunk → rebuild, no push; repo not allow-listed → no push; fetched sha ≠ tested → no push;
paused → no push; push command is exactly `git push origin <sha>:refs/heads/main`, never `--force`); then the full
suite once on the Pro (G-035) on the stack tip.
Exit: first real landing watched by the owner. Rollback: `/queue pause`; revert.

## Testing strategy
- Unit tests per module with injected fakes (clock, runner, transport, gh); no network, no real ssh.
- Behaviour tests run the real hooks/CLI as subprocesses with piped JSON and forced `ECC_HOOK_PROFILE`.
- Concurrency: 2-process inbox test (S1); lock/lease tests (S10).
- Security: arg-regex fuzz cases (S10), HTML escaping (S5), agent-write blocks and grant forgery (S7, S8).
- End-to-end: G1 dry-landing on real PRs; full suite only at S13 / stack tip.

## Risks
- `sessionTitle` on the desktop app is docs-only until the S3 spike.
- The Air is 8 GB: the dispatcher only runs git merges and gh calls; suites never run there.
- Private network link down → Pro unreachable → nothing tests, owner sees it in the statusline; nothing lands.
- Untrusted PR titles: escaped in HTML, quoted as data in hook context and MCP output.
- GitHub ancestor-merge detection: if a PR is not marked merged after a fast-forward, G2 catches it.

## v1 → v2 (round-1 findings)
Files completeness (main.py, CLI package, changelog, gen-docs, __init__ files) → each step + "Common". Agreed
rules, Overview, Alternatives, Testing → added. G-040 CLI package → `src/claudekit/cli/queue/`. Hook behaviour +
grant-forgery tests → S7/S8. Tamper model → "Tamper model". Missing heartbeat → S2. plist/settings → owner `!`
steps + register script. G1 oracle, G3 reword gate, stale lease (S10), Air-copy age (S2), G0 threshold, limits,
landing pre-decided, batch composition + conflicts, schema + ready_at + ETA, credentials, hook order + storage +
adopt (adopt reader moved into S3 so S9 edits only agent-config), `--root` (S1), assertions for S4/S11, timing test
removed, tests dir renamed to avoid the stdlib `queue` clash, receipt block pattern specified (S7).
