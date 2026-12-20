# Queue flow: install

Owner steps only. Nothing here is applied automatically. Hosts, users and addresses are
placeholders: replace them locally.

## Pro (test runner)

The Pro runs the full test suite, one suite at a time on the machine. The dispatcher reaches it over
ssh with a key that is pinned to one forced command, `ck queue runner`.

### 1. Runner config

Create `~/.claude/queue-runner/config.json` (unknown keys are refused):

```json
{
  "repo_dir": "/absolute/path/to/claudekit-checkout",
  "remote": "origin",
  "worktree_parent": "/absolute/path/to/worktrees",
  "suite_paths": ["tests/"],
  "suite_timeout_s": 1800
}
```

Only `repo_dir` is required. One runner serves one repo. Defaults: `remote` `origin`,
`worktree_parent` `~/IdeaProjects`, `root` `~/.claude/queue-runner`, `python` `python3`,
`suite_timeout_s` 1800, `lease_s` 120, `renew_s` 30, `reap_after_s` 86400.

### 2. Authorize the dispatcher key

Add one line to `~/.ssh/authorized_keys` of the Pro user. Use the absolute path of `ck`, because the
forced command runs with a minimal PATH:

```
restrict,from="<dispatcher-address>",command="<ck-path> queue runner" ssh-ed25519 <public-key> ck-queue-dispatcher
```

`restrict` drops pty, forwarding, agent and X11. This is a speed bump plus an allowlist, not a
sandbox: the suite runs the PR code as the Pro user.

### 3. Self-test

From the dispatcher host:

```bash
ssh -i <key> <pro-user>@<pro-host> status b-20261220-abcdef
```

Expected: one JSON line with `"ok": true` and `"suite": null`. Then
`ssh -i <key> <pro-user>@<pro-host> ls` must exit 2 with `ck queue runner: rejected (bad_verb)` and
add a `reject` line to `~/.claude/queue-runner/runner.log`.

### 4. Unlock a stuck suite

If `status` keeps reporting a holder: read the `pid` in `~/.claude/queue-runner/suite.lock`, check it
is dead (`ps -p <pid>`), then delete `suite.lock`. A crashed worker frees itself about 180 s after its
last lease renewal. An unreadable lease file is never taken over automatically: delete it by hand.

### Rollback

Delete the `authorized_keys` line. Optionally remove `~/.claude/queue-runner/` and the
`<repo>-wt-batch-*` worktrees. No launchd job is needed: the worker is started per run.
