# `/queue` command and the queue-events hook

`/queue` shows the PR merge queue and records the owner's approvals. Owner steps only; hosts and users are
placeholders.

## What the owner types

| Typed | What happens |
|-------|--------------|
| `/queue` | `ck queue status` |
| `/queue mine` | open PRs of this session's work id |
| `ck queue mine --json` | one JSON line, a list of `{work_id, repo, pr, head_sha, state, last_event_id}` (`null` without events); the agent-config handoff writer (S9) reads it |
| `/queue adopt <pr>` | the next session in this folder (within 24 h) adopts the PR's work id; then `/clear` or start a new session |
| `/queue approve <pr>`, `/queue drop <pr>`, `/queue pause`, `/queue resume` | recorded as a grant file by the `queue-events.py` UserPromptSubmit hook |

A grant is recorded only from the owner's typed prompt, which the hook reads before the command expands.
The agent cannot grant: `ck queue approve|drop|pause|resume` refuse with exit 2, and the `block-no-verify.sh`
hook denies a Bash command that calls the grant receiver. That hook is a denylist speed bump, not a sandbox.

The next dispatcher tick applies the grant and adds one line to `grants.log` in the state folder:

- `approve` releases a PR held for `protected_paths`, for the commit that is queued at that moment. The PR's
  events name the commit. The size limit and the secret scan still apply.
- A new commit cancels the approval, and so does `/queue drop`. The new commit goes through all the checks again.
- A `/queue retry` comment on GitHub does not release protected files, and neither does the `owner-approved`
  label. Only the typed `/queue approve` does.

The same hook injects this session's new queue events once per prompt (5 lines and "+N more"). It is off in the
`minimal` profile.

## Owner setup

1. Wire the hook (settings edits are owner-only): `! python3 scripts/queue-register-hooks.py --hook events`.
   The script is idempotent; `--check` prints wired or not wired. Commit the changed `.claude/settings.json`
   and `tests/fixtures/owner_settings_pending.json`.
2. Smoke test, once: in a session with a queue config type `/queue pause`. The reply context must say
   "recorded" (a grant file in the Air's inbox).

## Pro-to-Air grants

On the Air the hook writes the grant straight into the inbox. On the Pro it sends the grant over ssh to the Air
(`air_host` in the queue config), through the same transport as `ck ship`:

- The Pro's ssh identity must reach the Air non-interactively (key, no prompt, no password).
- `ck` must be on the Air's non-login ssh PATH, or `remote_ck` must name its full path.
- The Air validates the payload (verb, PR, repo in the trunk list, at most 16384 bytes) and rejects anything
  else with exit 2.

If the send fails the hook says so in the context it returns; the prompt itself is never blocked.
