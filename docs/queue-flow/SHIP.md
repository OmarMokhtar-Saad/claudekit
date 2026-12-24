# Receipts and `ck ship`

`ck ship` is how a branch enters the PR merge queue. It refuses unless HEAD has a passing test **receipt**, so
the queue only sees commits whose tests ran on that exact sha.

## Receipts

```bash
ck receipt --scope affected --cmd "python3 -m pytest tests/queue_flow -q"
ck receipt --check          # prints ok or the reason; exit 0/1
```

- `--scope` is `affected`, `full` or `none`. `affected` and `full` need `--cmd`; `none` records that no tests
  were run. `none` passes only when the diff from `origin/<trunk>` is non-empty and touches only `docs/`,
  `changelog.d/`, `README.md` and `CHANGELOG.md` (root only; never `.claude/`, `CLAUDE.md` or `AGENTS.md`).
  Otherwise the receipt is refused and the reason names the first non-docs path; a git error also refuses.
  For code changes use `--scope affected`.
- The tree must be clean (tracked files). The command runs as argv, **not through a shell**: `a && b` and
  pipes are not supported; put them in a script file.
- The receipt is a JSON file named `<sha>.json` under `<git common dir>/claudekit/receipts/` (mode `0600`).
  Fields: `sha`, `scope`, `cmd`, `exit`, `duration_s`, `tests_ran` (pytest/unittest/node counts parsed from
  the output), `rules_sha` (blob id of `CLAUDE.md` at HEAD, recorded only) and `at`.
- A receipt is written even when the command fails, so `--check` can explain. It counts as passing only if
  its sha is HEAD, `exit` is 0 and, for `affected`/`full`, `tests_ran` is above 0.

**How an agent reads a receipt:** run `ck receipt --check`. Do not open, write or `git add` receipt files:
the `block-no-verify.sh` hook blocks any Write/Edit, or any Bash command, that names a receipts or queue-inbox
path, in every hook profile.

## `ck ship`

```bash
ck ship --dry-run           # all checks, nothing pushed or sent
ck ship [--work-id ID]
```

Every check runs before any side effect: repo is in the queue config, transport is configured, branch is not
detached and not the trunk, tree is clean, the receipt passes, and the branch has no merged or closed PR
(a merged branch needs a new branch). Then it pushes (never `--force`), opens a PR with `gh pr create --fill`
if none is open, checks the PR head equals HEAD, and enqueues
`{repo, pr, head_sha, machine, work_id, title, author, base}`.

The work id is `--work-id`, else `CK_WORK_ID`, else a `w-YYYYMMDD-xxxxxx` id in the branch name, else this
session's work id, else a new one.

If the enqueue fails after the push, the message says `pushed, PR #N is open, enqueue failed`. Re-running
`ck ship` is safe: the push is a no-op, the PR is reused and the queue handler is idempotent per PR.

## For agents

Agents decide with `ck ship --dry-run` (exit code, stderr):

| Result | Meaning | Agent does |
|---|---|---|
| `ck` not found, or stderr has `repo not in the queue config`, or a usage error (no `ship:` prefix) | not queued | old path (`gh pr create`) |
| exit 0 | queued, ready | `ck ship` |
| stderr has ``run `ck receipt` first`` | queued, no receipt for HEAD | `ck receipt ...` then `ck ship` |
| any other `ship:` refusal (dirty tree, trunk, detached, transport, closed PR, malformed config) | queued or broken | stop, show the line to the user; never fall back to `gh pr create` |

Never `gh pr merge`, never push the trunk: the queue lands after the owner's grant. The rule also lives in
CLAUDE.md (Merge) and `/ship` Stage 6.

Held and conflicting PRs get `needs-owner` and one PR comment. The `/queue`
approve/drop/pause/resume commands need the opt-in queue-events hook, and `ck doctor` warns in queue
repos without it.

## Where the enqueue goes

- On the dispatcher host (role `air`), the payload is dropped straight into the inbox.
- On the Pro (role `pro`), it runs `ssh <air_host> ck queue enqueue --json -` with the payload on stdin.
  `ck queue enqueue` itself refuses on role `pro` ("run this on the dispatcher host").

## Owner setup

1. The Pro's normal ssh identity must reach the Air (the forced-command key `ck_queue_pro` is the other
   direction). `ck` must be on the Air's non-login ssh `PATH`, or set `CK_QUEUE_REMOTE_CK=/path/to/ck` on
   the Pro.
2. The Pro's `~/.claude/queue/config.json` needs `"role": "pro"` and `"air_host"`; the Air's needs the repo
   in `trunk` (`{"<repo>": "main"}`) and `inbox_dir`.
3. Shared inbox: `inbox_dir` is a directory owned by `<queue-user>`, group `staff`, mode 770, so the
   owner-user `ck ship` and the `<queue-user>` dispatcher use the same inbox (INSTALL A7).
4. `CK_QUEUE_REMOTE_CK` on the Pro must point at the owner-user `ck` on the Air, not the `<queue-user>`
   pipx one. If it is missing you see `ck: command not found` over the non-login ssh.
