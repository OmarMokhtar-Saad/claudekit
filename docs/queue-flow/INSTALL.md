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
`suite_timeout_s` 1800, `suite_workers` 0, `lease_s` 120, `renew_s` 30, `reap_after_s` 86400.

Set `suite_timeout_s` from the G0 suite timings, then run `ck queue oracle preflight`.

**Parallel suite (`suite_workers`, 0..32, default 0).** With 0 the runner runs one plain
`pytest` pass, as before. With W > 0 it runs CI's two-pass recipe: pass 1 is
`-m "not serial" -n W --dist loadfile`, pass 2 is `-m serial` alone. Both passes share one
`suite_timeout_s` budget; pass 1 may use at most 80% of it. A `failing` job (bisect re-run of
named tests) always runs one plain pass.

- Prerequisite: `pytest-xdist` installed in the runner's `python` (the `dev` extra has it).
- Switch it on only after the stability gate: five consecutive green two-pass runs on the Pro,
  one at a time, with matching collect counts, then one queue batch with `land: 0`.
- Then set `suite_timeout_s = max(ceil(1.5 × slowest total wall / 60) × 60,
  ceil(7.5 × slowest pass-2 wall / 60) × 60, 1800)`. The second term keeps pass 2 alive after a
  capped pass 1.
- Rollback: set `suite_workers` to 0 and `suite_timeout_s` back to its old value (5200 on the
  Pro).

**Retry of failed tests (`retry_failed_once`, default `true`).** When a `start` job's suite is red,
the runner reruns only the failed pytest ids once, serially. If all of them pass, the batch is green
and the ids are reported as flaky. It retries only when all of these hold:

- the suite exit is exactly 1, every failure is accounted for by a named test, and the Mac did not
  sleep during the run;
- there are 1 to 20 failed ids and none is a CI check id;
- every failed test's file exists in the worktree and the batch did not change it. An unknown diff
  means no retry.

The retry writes its own `retry.log` in the run directory and shares the `suite_timeout_s` budget.
A retry that fails, times out, cannot start or passes the wrong number of tests leaves the first red
result; a cancel or a lost lease ends the job that way. If the Mac sleeps during the retry, a failing
retry becomes a suspended run (requeued, not blamed) and a passing one stays green.

The retry needs `docs_only_trunk` to name the real trunk, even with docs readers mode off. Without
it the runner never retries and logs `retry_skipped`. Set `retry_failed_once` in the config only
after the Pro runs this version: older runners reject unknown keys.

**Docs readers mode (`docs_only_readers`, default `false`; `docs_only_trunk`, default `main`).**
Off, the runner behaves exactly as above. On, a `start` job first fetches
`refs/heads/<docs_only_trunk>` and diffs the merge-base with the batch sha. When every changed
file (added, modified or deleted) matches the vetted doc globs in
`src/claudekit/queue/runner_docs_readers.py` (`.claude/plans/**`, `docs/**`), the runner runs
only the test files listed there as readers of those docs, with the same pass recipe, instead of
`suite_paths`. Anything else, any git error, a non-doc rename or delete, more than 200 files, or a
reader file missing from the worktree runs the full suite. `result.json` then also carries
`docs_readers_run: true`, `changed_count`, `changed_files` (first 50) and `reader_files`; the
oracle and dispatcher ignore these keys. A guard test fails when a test that reads those paths
is not listed, so keep the list in step with `tests/`. Rollback: remove the key.

**CI checks pre-pass (`checks_script`, default empty).** Empty, the runner behaves exactly as
above. Set it to `scripts/ci-checks.py` and a `start` job first runs that script in the batch
worktree: the same static checks as the GitHub CI `checks` job (lint, types, shell and the repo
guards). A red check fails the batch and the test suite is skipped; its failed ids are reported as
`checks:<id>`. Docs-readers batches still run the pre-pass. Bisect reruns only the red checks,
as `checks:<id>` ids passed to the script with `--only`. An infra fault (exit 2 unknown id, exit
3 tool fault, or the script missing from the worktree) is not red: the job is requeued through
the lost path, `result.json` carries `infra_fault: true`, and the dispatcher does not bisect it.
A bisect job naming `checks:` ids on a runner without `checks_script` is an infra fault, not green.
Tool versions come from `scripts/ci-tool-pins.txt`; install them into the runner venv, and
install `shellcheck` on the Pro. Check the tools with
`<runner venv>/bin/python scripts/ci-checks.py --preflight` from a checkout. Deploy the Air
dispatcher first, then the Pro runner, then add the key. Rollback: remove the key.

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

### 5. Upgrade the runner code

Run on the Pro. `<SHA>` is the commit to install, `<checkout>` a clone that has it,
`<runner-home>` and `<runner venv>` the runner's directory and virtualenv, and `<runner config>`
the file from step 1.

```bash
mkdir <runner-home>/src-<SHA>
git -C <checkout> archive <SHA> | tar -x -C <runner-home>/src-<SHA>
<runner venv>/bin/python -m pip install --upgrade <runner-home>/src-<SHA>
<runner venv>/bin/python -m pip install -r <runner-home>/src-<SHA>/scripts/ci-tool-pins.txt
<runner venv>/bin/python <runner-home>/src-<SHA>/scripts/ci-checks.py --preflight
<runner venv>/bin/ck queue oracle preflight --repo <repo> --runner-config <runner config>
```

Keep the old `src-<SHA>` directory for rollback.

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
3. The GitHub PAT for `gh` is for fetch and `queue/batch-*` pushes only; ruleset 29496345 refuses it for
   `main` (landing uses the App identity, A6). It needs: Contents RW, Pull requests R, Commit statuses R, Metadata R, **and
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
    "adaptive_window": 1,
    "batch_linger_s": 0,
    "setup_s": 0,
    "seed_suite_s": null,
    "heartbeat_s": 600,
    "unreachable_cap_s": 4350,
    "max_diff_lines": 2000,
    "max_diff_files": 200,
    "pro_host": "<pro-host>",
    "pro_user": "<pro-user>",
    "pro_key": "/absolute/path/to/ck_queue_pro",
    "bot_token_path": "/absolute/path/outside/state/bot-token",
    "board_out": "/absolute/path/to/board.html",
    "oracle": 1,
    "land": 0,
    "app_credentials_path": "/absolute/path/outside/state/app.json",
    "repos": {"<repo>": {"slug": "<owner>/<repo>", "clone": "/absolute/path/to/clone"}}
  }
}
```

`unreachable_cap_s` (how long a silent Pro is waited for) should be at least the Pro
`suite_timeout_s` + `heartbeat_s`. It must not be below `heartbeat_s`, and an older `ck` rejects the key.

`adaptive_window` (default 1) shrinks the next batch after a red one and grows it back by one per
green one; 0 keeps every batch at `batch_cap`. Add this key only after the version that knows it is
installed; remove it before downgrading (unknown keys stop the dispatcher).

Set `land` to 1 only after G1 PASS and the A6 smoke test. `0` (the default) never pushes to `main`.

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

   sshd must let `<queue-user>` log in, or the pull fails with "Connection closed" right after
   "Server accepts key". On macOS add it to the Remote Login group and give it a real shell (sshd
   runs even a forced command through the login shell, so `/usr/bin/false` kills it):

```
sudo dseditgroup -o edit -a <queue-user> -t user com.apple.access_ssh
sudo dscl . -create /Users/<queue-user> UserShell /bin/zsh
```

   The key stays forced to `mirror-serve`; any other command is refused with `denied (shape)`.
3. On the Pro create a dedicated, empty directory `__MIRROR_DIR__` (the pull refuses `/`, your home or
   any non-empty directory it did not create). Seed the Air host key into the Pro user's
   `known_hosts` the same way as in A2, with `__AIR_HOST__`.
4. Copy `templates/launchd/com.claudekit.queue-mirror.plist` to `~/Library/LaunchAgents/`, replace
   `__CK_PATH__`, `__AIR_HOST__`, `__MIRROR_KEY__`, `__AIR_STATE_DIR__`, `__MIRROR_DIR__`,
   `__PIPX_BIN__`, `__HOME__` and `__LOG_DIR__`. If `__AIR_HOST__` is a Pro ssh alias that logs in
   as another user, add `--user <queue-user>` after the host (and use the host's address, which is
   what `known_hosts` holds). Then
   `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.claudekit.queue-mirror.plist`.
5. Check: `ck queue status` on the Pro ends with `mirror: <timestamp>`, not `mirror: unknown`.

### A6. Landing identity (GitHub App)

Landing pushes with a short-lived GitHub App token, never the PAT. Owner-run commands:

1. On the Pro, build a stripped credentials file (only `id` and `pem`) and install it for `<queue-user>`
   as `__APP_JSON__`: mode 0600, owner `<queue-user>`, outside the state directory. The secret is read
   from a file and never appears on a command line:

```
! python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); json.dump({"id":d["id"],"pem":d["pem"]},sys.stdout)' ~/.config/ck-queue/app.json | ssh <air-admin>@<air-host> "sudo install -m 600 -o <queue-user> /dev/stdin __APP_JSON__"
```

2. Key-names-only check (prints key names, never values), then the tool versions:

```
! ssh <air-admin>@<air-host> "sudo -u <queue-user> python3 -c 'import json,sys; print(sorted(json.load(open(sys.argv[1]))))' __APP_JSON__"
! ssh <air-admin>@<air-host> "sudo -u <queue-user> openssl version"
! ssh <air-admin>@<air-host> "sudo -u <queue-user> gh --version"
```

3. **Smoke test (prerequisite for `land` = 1).** As `<queue-user>`, mint one App token, then run
   `git push --dry-run origin <trunk-sha>:refs/heads/main` in the dispatcher clone, first with the helper
   env (`credential.helper` cleared, then `!gh auth git-credential`), then with the extraheader env
   (`http.https://github.com/.extraheader`). Record which one works and set the module constant
   `PUSH_AUTH` in `land_git.py` to match (`"helper"` default, or `"extraheader"`) before `land` is 1.
   Two false failures to avoid: `sudo -u <queue-user>` drops `PATH`, so the helper mode fails with
   `gh: command not found` (run it under `env PATH=<the dispatcher plist PATH>`); and a stale clone is
   rejected with `(fetch first)`, so `git fetch origin main` before reading `<trunk-sha>`. A passing
   dry run of the current trunk prints `Everything up-to-date`: it proves the login, not write access,
   which the first real landing shows.
4. Force-push ruleset (required before `land` is 1; see LANDING.md): create it with

```
! gh api -X POST repos/<owner>/<repo>/rulesets --input - <<'JSON'
{"name":"main: no force push","target":"branch","enforcement":"active","bypass_actors":[],
 "conditions":{"ref_name":{"include":["refs/heads/main"],"exclude":[]}},
 "rules":[{"type":"non_fast_forward"}]}
JSON
```

Rollback: set `land` to 0 (or `/queue pause`) and delete `__APP_JSON__`.

### A7. Shared inbox and the owner-user `ck`

Set up by hand on 12-21. A shared directory (for example `/Users/Shared/ck-queue/inbox`) owned by
`<queue-user>`, group `staff`, mode 770, is set as `inbox_dir` in the Air `config.json`, together with
the `trunk` map `{"<repo>": "main"}`. The owner-user `ck ship` / `ck queue enqueue` and the
`<queue-user>` dispatcher then read and write the same inbox. The Pro's `CK_QUEUE_REMOTE_CK` points at the
owner user's `ck` binary.

Values set on 12-21: inbox dir owner `ckqueue`, group `staff`, parent mode 750, inbox mode 770;
owner-user ck at `~/.local/ck-queue/venv/bin/ck`, pinned ea6395d.

### A8. Upgrade the dispatcher

Upgrade the Air first, then the Pro (step 6). Placeholders are replaced locally, as above.

1. Stop the dispatcher (A4): `sudo launchctl bootout system/com.claudekit.queue-dispatch`.
2. Reinstall `ck` as `<queue-user>` at the new version (A1 step 5):
   `pipx install --force claudekit-agents==<version>`. For an unreleased merge SHA, instead of
   `claudekit-agents==<version>` pass a `git archive` tree of that SHA unpacked into a directory
   named `src-<40-hex SHA>`, or `git+file://<repo>@<SHA>`. A plain checkout path is not allowed:
   pipx then records no sha.
3. For an unreleased SHA, `ck --version` must show that sha (its first 7 characters), as `<queue-user>` and
   also for the owner-user `ck` (A7).
4. Check with `ck queue dispatch --dry-run --root <state-dir>`.
5. Bootstrap the dispatcher again (A4).
6. Owner step, needs a terminal:
   `sudo -u <queue-user> __CK_PATH__ queue oracle restart --yes --repo <repo> --config __CONFIG__`

### Air rollback

`launchctl bootout` the dispatcher and the mirror job, delete the mirror key line from the Air
`authorized_keys`, and remove `__MIRROR_DIR__` on the Pro by hand.
