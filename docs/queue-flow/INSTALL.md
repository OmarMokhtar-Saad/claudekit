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

Set `suite_timeout_s` from the G0 suite timings, then run `ck queue oracle preflight`.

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

## Air (dispatcher)

The dispatcher runs as its own macOS user, `<queue-user>`, one tick a minute from a LaunchDaemon. All
values below in `__DOUBLE_UNDERSCORE__` form are placeholders you fill in locally; launchd does not
expand `~`, so every path is absolute. Run the owner commands over ssh for the Air with a leading `!`.

### A1. User, token and clones

1. Create `<queue-user>` (a standard, non-admin user) and its home `__QUEUE_HOME__`.
2. Bot token file: mode 0600, owned by `<queue-user>`, and OUTSIDE the state directory
   (`bot_token_path` inside the state dir is refused: the mirror serves that directory).
3. The GitHub PAT for `gh` needs: Contents RW, Pull requests R, Commit statuses R, Metadata R, **and
   Checks R (required: without it the G1 oracle cannot PASS)**.
4. Clone every queued repo under `<queue-user>` and run `gh auth setup-git` as `<queue-user>` so
   `git push` of `queue/batch-*` works with the token.
5. `pipx install claudekit-agents==<pinned-version>` as `<queue-user>`; the `ck` binary is
   `__CK_PATH__` and its directory is `__PIPX_BIN__`.

### A2. Pro access

Create the ssh key `ck_queue_pro` for `<queue-user>` and authorize it on the Pro with the line from the
Pro section above. Seed the Pro host key into `<queue-user>`'s `known_hosts`: the dispatcher uses
`BatchMode` and `StrictHostKeyChecking=yes`, so an unknown host fails closed. Run `ssh-keyscan` over a
trusted path and compare the fingerprint with the Pro's own before adding it.

### A3. Config

`__CONFIG__` is the queue config file. The `dispatch` object takes exactly these keys (unknown keys
and wrong types are refused):

```json
{
  "role": "air",
  "state_dir": "/absolute/path/to/state",
  "dispatch": {
    "owner_login": "<github-login>",
    "bot_login": "<bot-login>",
    "batch_cap": 4,
    "setup_s": 0,
    "seed_suite_s": null,
    "heartbeat_s": 600,
    "max_diff_lines": 2000,
    "max_diff_files": 200,
    "pro_host": "<pro-host>",
    "pro_user": "<pro-user>",
    "pro_key": "/absolute/path/to/ck_queue_pro",
    "bot_token_path": "/absolute/path/outside/state/bot-token",
    "board_out": "/absolute/path/to/board.html",
    "oracle": 1,
    "repos": {"<repo>": {"slug": "<owner>/<repo>", "clone": "/absolute/path/to/clone"}}
  }
}
```

### A4. Start the dispatcher

Copy `templates/launchd/com.claudekit.queue-dispatch.plist` to `/Library/LaunchDaemons/`, replace
`__QUEUE_USER__`, `__CK_PATH__`, `__CONFIG__`, `__PIPX_BIN__`, `__QUEUE_HOME__` and `__LOG_DIR__`, set
owner root:wheel mode 0644, then:

```
! ssh <air-admin>@<air-host> "sudo launchctl bootstrap system /Library/LaunchDaemons/com.claudekit.queue-dispatch.plist"
```

Check with `ck queue dispatch --dry-run --root <state-dir>` before the first real tick. Stop with
`sudo launchctl bootout system/com.claudekit.queue-dispatch`.

### A5. Mirror key (Pro reads the Air state)

macOS ships no restricted-rsync helper, and a key with only `restrict` is a full shell as
`<queue-user>`, who owns the bot token. So the mirror key is forced to `ck queue mirror-serve`, which
allows one read-only rsync of the state directory and nothing else. Never type the key line by hand.

1. On the Pro, generate a dedicated key, for example `ssh-keygen -t ed25519 -f __MIRROR_KEY__`.
2. Copy the `.pub` file to the Air. As `<queue-user>` on the Air run:

```
ck queue mirror-key --pubkey <file>.pub --ck __CK_PATH__ --dir __AIR_STATE_DIR__ --authorized-keys ~/.ssh/authorized_keys
```

   It refuses a key that already carries options. Then verify the installed file:

```
ck queue mirror-key --check ~/.ssh/authorized_keys
```

   Exit 2 lists the offending line numbers: delete those lines.
3. On the Pro create a dedicated, empty directory `__MIRROR_DIR__` (the pull refuses `/`, your home or
   any non-empty directory it did not create). Seed the Air host key into the Pro user's
   `known_hosts` the same way as in A2, with `__AIR_HOST__`.
4. Copy `templates/launchd/com.claudekit.queue-mirror.plist` to `~/Library/LaunchAgents/`, replace
   `__CK_PATH__`, `__AIR_HOST__`, `__MIRROR_KEY__`, `__AIR_STATE_DIR__`, `__MIRROR_DIR__`,
   `__PIPX_BIN__`, `__HOME__` and `__LOG_DIR__`, then
   `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.claudekit.queue-mirror.plist`.

### Air rollback

`launchctl bootout` the dispatcher and the mirror job, delete the mirror key line from the Air
`authorized_keys`, and remove `__MIRROR_DIR__` on the Pro by hand.
