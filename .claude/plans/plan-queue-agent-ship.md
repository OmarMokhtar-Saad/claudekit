# Implementation Plan: Queue amendment - agents ship through `ck ship`

Tier: 2
Base: origin/main a54a878 (branch feat/queue-agent-ship-wiring, worktree claudekit-wt-shipwire)
Amends: .claude/plans/plan-queue-flow-blueprint.md (gap between S5 `ck ship` and S13 landing)

Files:
- `CLAUDE.md`
- `.claude/commands/ship.md`
- `docs/queue-flow/SHIP.md`
- `tests/test_queue_agent_ship_docs.py`
- `changelog.d/queue-agent-ship.md`

## Status / next step
- **Status:** ROUND 2 12-21 (round 1 REJECTED 78: rules section, CLAUDE.md char budget, detection rule); needs /review
- **Next step:** review, then Step 1

## Problem
The blueprint built `ck receipt`, `ck ship` (S5), the dispatcher (S11), the Pro runner (S10) and landing (S13),
but no step tells an agent to use them. Nothing in CLAUDE.md, any skill or any command names `ck ship`, and
`/ship` ends in a plain `gh pr create`. The G1 oracle shows 1 batch ever, because agents never enqueue, so
G1 (7 days, 10 real batches) cannot count.

## Facts the design rests on (checked 12-21 on a54a878)
- `ck ship` exit codes: 0 on success; 2 on any refusal, message `ship: <reason>` on **stderr**
  (src/claudekit/cli/queue/ship.py:66-81). Old `ck` without `ship`: argparse usage error, exit 2, no `ship:` prefix.
- `--dry-run` runs every check and returns before any push, PR or enqueue (src/claudekit/queue/ship.py:170-173).
- Check order (ship.py:106-121): repo in config -> transport -> not detached -> not trunk -> clean tree -> receipt.
  So every refusal after the first proves the repo **is** queued.
- No config file: `_read` returns None (src/claudekit/queue/config.py:48-49) -> empty trunk -> refusal
  `repo not in the queue config`. Malformed/unreadable config: `ConfigError` text `<path>: malformed JSON` /
  `unreadable` (config.py:50-57), also exit 2.
- `ck receipt --cmd` **runs** the command itself as argv and records exit code and parsed test counts
  (docs/queue-flow/SHIP.md:9-21); the agent cannot assert a result. `--scope none` is self-attested and
  recorded in the receipt the owner sees.
- `ck queue status` exists (src/claudekit/cli/queue/__init__.py:20).
- Context floor: CLAUDE.md counts chars x4 against 31000 (src/claudekit/context_floor.py:43,48,103).
  CLAUDE.md is 7150 chars -> headroom 600 chars. This plan adds at most 450.

## Design
Detection reads exit code and stderr of `ck ship --dry-run` (classes are exhaustive):
| Result | Meaning | Agent does |
|---|---|---|
| `ck` not found, or stderr has `repo not in the queue config`, or a usage error (no `ship:` prefix) | not queued | old path (`gh pr create`) |
| exit 0 | queued, ready | `ck ship` |
| stderr has `run \`ck receipt\` first` | queued, no receipt for HEAD | `ck receipt ...` then `ck ship` |
| any other `ship:` refusal (dirty tree, trunk, detached, transport, closed PR, malformed config) | queued or broken | stop, show the line to the user; never fall back to `gh pr create` |

Never `gh pr merge`, never push the trunk: landing is the queue's job (S13) after the owner's grant (S8/S11b).

### Alternatives rejected
- New `ck ship --is-queued` exit-code flag: cleaner, but a code + test change in src/ for a prompt-only gap;
  the table above is exact today because refusal order is fixed. Revisit if the order changes (the test below
  pins the strings to ship.py so a change fails CI).
- PreToolUse hook blocking `gh pr create` in queued repos: hook registration is owner-only (CLAUDE.md
  "Settings and hook-registration edits are owner-only") and blocks humans too; out of scope.
- `/ship` calls `ck ship` unconditionally: breaks every claudekit user without a queue.

## Steps
### Step 1 - CLAUDE.md (exact text, 430 chars)
Insert after the `- **Commit:**` bullet in "## How to work":
```
- **Merge:** never `gh pr merge` or push `main`. Commit, then `ck ship --dry-run`: exit 0 -> `ck ship`; "run `ck receipt` first" -> `ck receipt --scope affected --cmd "<test cmd>"`, then `ck ship`; "repo not in the queue config" or no `ck` -> `gh pr create`; any other refusal -> stop and report. Track with `ck queue status`. Details: docs/queue-flow/SHIP.md "For agents".
```

### Step 2 - `.claude/commands/ship.md`
Stage 6, insert before action 1:
```
0. **Merge queue check.** Run `ck ship --dry-run` and read its exit code and stderr:
   - exit 0 -> run `ck ship`, then `ck queue status`; report the PR number and queue line; skip actions 1-5.
   - stderr contains "run `ck receipt` first" -> run `ck receipt --scope affected --cmd "<the Stage 3 test command>"`
     (`--scope none` only when the diff is docs-only), then `ck ship` and `ck queue status`; skip actions 1-5.
   - `ck` not found, a usage error, or stderr contains "repo not in the queue config" -> not queued; continue with action 1.
   - any other `ship:` refusal -> FAIL this stage and show the line; never fall back to `gh pr create`.
   Never run `gh pr merge` or push the trunk: the queue lands after the owner's grant.
```
`## Dry Run Mode`: add one line: "Stages 1-4 run as today; Stage 6 runs only `ck ship --dry-run` and reports
its result in place of the `would create PR` line." Under `--skip-tests` in args, nothing changes (receipt
runs the tests itself in the queued path; note this in one line under Stage 3).

### Step 3 - docs/queue-flow/SHIP.md "## For agents"
New section after "## `ck ship`": the decision table from Design verbatim, plus "The rule also lives in
CLAUDE.md (Merge) and `/ship` Stage 6."

### Step 4 - tests/test_queue_agent_ship_docs.py (behavioral binding, ~40 lines)
- `ship.md` contains `ck ship --dry-run`, `ck receipt --scope affected`, `ck queue status`, and the three refusal
  strings `repo not in the queue config`, ``run `ck receipt` first``, and `never fall back to \`gh pr create\``.
- CLAUDE.md contains `ck ship --dry-run` and `repo not in the queue config`.
- Each refusal string quoted in ship.md (`repo not in the queue config`, `run \`ck receipt\` first`) is
  present in src/claudekit/queue/ship.py, so renaming a refusal in code fails this test.
- Plain file reads, stdlib only; no hook profile involved.

### Step 5 - changelog.d/queue-agent-ship.md
```
### Changed
- `/ship` and CLAUDE.md route repos in the merge queue through `ck ship`; other repos keep `gh pr create`.
```
(name checked: no existing `changelog.d/*agent-ship*`).

## Agreed rules checked
`ck decide match "agents ship through the merge queue, never merge main"` returned D-001, D-002, G-001, G-004.
- G-001 Never merge or push main yourself: kept; agents only enqueue, rule text says never `gh pr merge` / push main.
- G-004 All merges go through the gatekeeper: kept; the queue is the gatekeeper path for claudekit.
- D-001 claudekit auto-lands green batches: enabled by this plan (agents finally feed batches); `land: 1` is S13
  and stays owner-set. G3 (owner reword of G-001/G-004 before `land: 1`) does **not** block this plan: with
  `land: 0` nothing lands.
- D-002 20-minute target: unaffected.
- G-016/G-017 (approved plan is built, by an implementer): this Tier 2 doc edit is done by the main session per
  the repo's Tier 2 rule.

## Verify
- `python3 -m pytest tests/test_queue_agent_ship_docs.py tests/test_command_bash_parse.py tests/test_new_commands.py -q`
  (new test fails before Steps 1-2, passes after; bash fences in the new Stage 6 text parse).
- `python3 scripts/check-context-floor.py --check`, `python3 scripts/gen-docs.py --check`,
  `python3 scripts/gen-registry.py --check`, `python3 scripts/gen-plan-index.py --check`,
  `ruff check tests/test_queue_agent_ship_docs.py`.
- Manual on the Pro: in this branch with no receipt, `ck ship --dry-run` exits 2 with "run `ck receipt` first";
  in a scratch `git init` repo with an origin not in the config, it exits 2 with "repo not in the queue config".

## Risks
- `--scope none` is self-attested; the receipt records it and the owner sees it per batch.
- A future reorder of ship.py checks could change which refusal appears first; the table only needs the two
  pinned strings, and the test fails if either is renamed.

## Rollback
Revert the PR.
