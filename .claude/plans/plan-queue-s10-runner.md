# Plan: queue S10 — Pro runner (`ck queue runner`) and global suite lock

Tier: 3
Blueprint: plan/queue-flow branch, .claude/plans/plan-queue-flow-blueprint.md (APPROVED 91, round 2, 2026-12-20):
step S10 (:287-299), Gate G0 (:283-286), "Architecture" (:48-82, Pro runner bullet :71-76), "Tamper model"
(:123-129), "Batch rules" (:105-122), "Common to every step" (:162-172). Carry-over:
.claude/plans/plan-queue-flow-carryover.md (:5-8 spelled-out gen-docs paths, :26-32 public-repo sanitizing).
Branch: feat/queue-s10-runner (worktree ../claudekit-wt-queue-s10-runner), stacked on feat/queue-s1-store (S1).
Status: round 2 (panel round-1 findings fixed, see "Round 2 changes" at the end). Files: 22 (was 20: two test files added
to keep every test file <= 200 lines).

Files:
  `src/claudekit/queue/runner_args.py`, `src/claudekit/queue/runner_config.py`, `src/claudekit/queue/runner_log.py`,
  `src/claudekit/queue/lock.py`, `src/claudekit/queue/runner_git.py`, `src/claudekit/queue/runner_work.py`,
  `src/claudekit/queue/runner_status.py`, `src/claudekit/queue/runner.py`,
  `src/claudekit/cli/queue/runner.py`, `src/claudekit/cli/queue/__init__.py`,
  `docs/queue-flow/INSTALL.md`,
  `tests/queue_flow/helpers/runner_fakes.py`, `tests/queue_flow/test_runner_args.py`, `tests/queue_flow/test_lock.py`,
  `tests/queue_flow/test_lock_race.py`, `tests/queue_flow/test_runner_start.py`, `tests/queue_flow/test_runner_ops.py`,
  `tests/queue_flow/test_runner_cancel.py`, `tests/queue_flow/test_runner_work.py`,
  `tests/queue_flow/test_runner_cli.py`, `tests/queue_flow/test_runner_exec.py`,
  `changelog.d/queue-s10-runner.md`

## Step 0 (hard gate, before step 1 / any edit)
Run both prior searches and stop on a prior rejection of the same design:
`python3 .claude/operations/scripts/review-record.py rejections search "forced command lease lock runner"` and
`python3 .claude/operations/scripts/knowledge-ledger.py search "forced command lease lock runner"` (exit 0 = hits:
re-read the named files, record the validated match and what this plan does differently under Risks, and proceed only if
no hit rejects this design; exit 3 = none, continue; a miss is unknown, not evidence). The implementer pastes the two
exit codes into the PR description. No source file is written before this step is done.

## Overview
The Pro side of the gate. The Air dispatcher (S11) reaches the Pro over ssh with a key that `authorized_keys` pins to
one forced command, `ck queue runner`. The runner takes `start <batch_id> <sha> <nonce>`, fetches `queue/batch-<id>`,
checks the fetched sha, builds a fresh worktree and runs the full suite in a detached worker, one suite at a time
machine-wide (G-035) through a lease lock. Results come back over the same channel with the dispatcher's nonce
(`status`); GitHub commit statuses are never evidence. Nothing here talks to GitHub except `git fetch`; nothing is
installed by the implementer: `authorized_keys` and launchd are owner steps documented in INSTALL.md (Pro section).

Phase 0 precheck (design). Ownership model: the Pro owner user owns the runner root (`~/.claude/queue-runner/`), the
lock, run dirs and worktrees; the only writer to them is the runner (forced command or its detached worker); the
dispatcher is a remote client that reads results. Files that carry the value: `runner_args.py` (the one trust
boundary), `lock.py` (G-035), `runner_work.py` (result truth). Model covers all three. Prior searches
(`review-record.py rejections search`, `knowledge-ledger.py search`): the planner session had no Bash, so they are a
hard gate, "Step 0" above, run by the implementer before step 1; a hit is a prior, not a proof.

## Goals / non-goals
Goals: hostile-input-proof forced-command parser; lease lock that never allows two suites and recovers from a crashed
worker; detached suite with lease renewal, timeout, cancel and keep-awake; machine-readable one-line replies; owner
install documentation. Non-goals: the dispatcher and S11 transport (it calls this; here only the server side), G0
timing numbers (S is only a config knob here), multi-repo (protocol is the blueprint's, no repo argument), the
authorized_keys line itself (documented, owner-run), statuses/security-scan/landing (S13), reaping Air-side state.

## Agreed rules checked
Run by the main session (round 1): `ck decide match --global-store <owner-global-decisions-dir>
--text "Pro test runner ssh forced command lock worktree suite"` matched only G-034 (games-only; not relevant, S10 does
not touch games). Rules named by the blueprint and brief are applied: G-035 (one full suite at a time, on the Pro; the
lock enforces it, tests never run a real suite), G-040 (no module-level mutable state, source <= 300 lines, tests <= 200,
one helper for repeated checks), D-001/D-002 (S10 never lands or alerts on time; it only runs suites), G-034 (games only,
not touched). The
owner decision "grants are a speed bump, no HMAC" is respected: the runner has no HMAC; its defence is the forced
command, the `from=` restriction, the allowlist and the nonce. Iron Law: this plan, reviewed and recorded, is the
plan-gate allowlist.

## Alternatives considered
- **Lock = `fcntl.flock` held for the whole run (chosen: lease file guarded by a short flock).** A pure flock held by
  the worker dies with the worker (good) but cannot be queried or taken over by other processes, cannot name the
  holder for `status`/`busy`, and does not survive the `start` process handing over to the detached worker. The
  chosen shape is a JSON lease file `suite.lock` {batch_id, pid, host, lease_until, nonce, kind} whose every
  read-modify-write happens under a short `flock` on `suite.lock.guard` (the flock vanishes with its holder, so the
  guard cannot go stale). Stale rule per blueprint: `lease_until + 60 s` passed AND pid dead AND same host.
- **Detach: `subprocess.Popen(start_new_session=True)` of a worker (chosen) vs ck-bg.** The blueprint says "via
  ck-bg"; ck-bg is the owner's personal tool, not in this repo, so a public package cannot depend on it. The worker is
  `python3 -m claudekit.cli.main queue runner-work`, own session and process group, so cancel and timeout kill the
  whole suite tree. Owner may point the spawner at ck-bg later; the spawner is injected.
- **Forced-command entry reads `SSH_ORIGINAL_COMMAND` only (chosen).** No argv flags reach the process through ssh
  (`command=` fixes argv), so ssh-supplied text exists in exactly one place and exactly one function parses it.
- **Test-id class.** Blueprint regex `[\w\[\]-]` for `::` segments refuses parametrized ids such as `test_a[1.5]`
  or `test_b[x=1,y=2]`, which would make `failing` un-rerunnable. Chosen: segment class `[A-Za-z0-9_\[\].,=+-]`
  (a strict superset, still no space, quote, `;`, `$`, backtick, `|`, `&`, `<>`, `*`, `?`, `(`, `)`, `\`, `/`, `:`).
  The path part stays `tests/` + `[A-Za-z0-9_/.-]+\.py` and additionally refuses `.`/`..` segments and `//`.
  **`::` segments** may not be `.` or `..` (nor empty, nor start with a digit, `.`, `-`, `[`, `=` ...): each segment
  must match `[A-Za-z_][A-Za-z0-9_\[\].,=+-]*` (a Python identifier start, as every class/function/param id has), which
  excludes `.`, `..`, `...`, `-x` and empty segments (`a.py::`, `a.py::::x`) by construction; table cases in test_runner_args.
  Ids still outside the class are exit 2; S11 must send only ids this class accepts (the runner's own
  `failed_tests` output is already filtered by the same regex, so the round trip holds).
- **Results by status polling (chosen) vs holding the ssh session open for the whole suite.** A held session breaks
  on a dropped link and pins the dispatcher; polling with a nonce is replay-safe and restartable.
- **No `--repo` argument.** The wire protocol is the blueprint's; the runner serves the single repo named in its
  local config (`repo_name` validated by a local `re.fullmatch`, not S1's `$`-anchored `checks.valid_repo`). A second
  repo is a protocol v2 (owner question 1).

## Design

### Wire protocol (forced command)
`authorized_keys` runs `<ck-path> queue runner`; the original client command arrives in `SSH_ORIGINAL_COMMAND`.
Grammar (ASCII, single spaces, no quoting, no shell, no substitution):
```
start   <batch_id> <sha40> <nonce>
status  <batch_id>
failing <batch_id> <sha40> <nonce> <test-id>...        1..50 ids
cancel  <batch_id>
```
Field regexes (`re.fullmatch`, `re.ASCII`; `$` is never used): batch_id `b-[0-9]{8}-[0-9a-f]{6}`; sha: a local
`re.fullmatch(r"[0-9a-f]{40}", s)` in `runner_args` (public `is_sha(s)`, reused by `runner_git` and `runner_work`), NOT
S1's `checks.is_sha40` (its `$` anchor accepts a trailing newline); nonce `[0-9a-f]{32}`; test id as above (path part +
`::` segments each `[A-Za-z_][A-Za-z0-9_\[\].,=+-]*`), <= 200 chars each, de-duplicated in order.

### Argument validation (`runner_args.py`, ~110 lines)
`parse(raw: Optional[str]) -> Command` (frozen dataclass: verb, batch_id, sha, nonce, tests) or `ArgError(reason)`
where `reason` is a fixed code from a closed set (`empty`, `too_long`, `bad_chars`, `bad_spacing`, `bad_verb`,
`bad_arity`, `bad_batch_id`, `bad_sha`, `bad_nonce`, `bad_test_id`, `too_many_tests`). Order, each step fails closed:
1. `None` or empty -> `empty` (interactive ssh with no command lands here).
2. `len(raw) > 4096` characters -> `too_long`. Characters, not bytes, and no `.encode()` here: `os.environ` decodes
   undecodable bytes as lone surrogates (`surrogateescape`) and `"\udcff".encode()` raises `UnicodeEncodeError`.
3. Every character must be printable ASCII `0x20-0x7e` (`all(0x20 <= ord(c) <= 0x7e for c in raw)`) -> `bad_chars`.
   This runs before any `.encode()` anywhere in the module; it rejects newlines, tabs, NUL, ESC, non-ASCII and lone
   surrogates. Once it passes, characters == bytes. `is_sha` here is a local `fullmatch`, so S1's `$`-anchor hole
   (`is_sha40("a"*40 + "\n")` is True) is not inherited at all; a test pins both layers (owner question 4 stays: S1's own
   helpers are not edited here).
4. `raw.split(" ")`; any empty token (double, leading or trailing space) -> `bad_spacing`.
5. Token 0 must be a key of the verb table `{start:3, status:1, failing:>=3(+ids), cancel:1}` -> `bad_verb`; arity
   exactly as listed -> `bad_arity`.
6. Each field regex -> its reason. Test ids additionally: no path segment equal to `.` or `..`, no `//`, every `::`
   segment matches the identifier-start class (so `.`/`..`/empty segments are refused), count <= 50.
The reply never echoes hostile text. The reject log line carries `reason` plus `clean_text(repr(raw[:200]), 220)`.

### Config (`runner_config.py`, ~90 lines)
`load(path: Optional[Path]) -> RunnerConfig`, default `~/.claude/queue-runner/config.json`, JSON object, unknown keys
refused (typos must not silently pick defaults), no host defaults (public repo):
`repo_dir` (required absolute path of the Pro's claudekit checkout), `repo_name` (default basename of repo_dir, must
`re.fullmatch(r"[A-Za-z0-9._-]{1,100}")` and not be `.`/`..`; a local pattern, not S1's `$`-anchored `valid_repo`),
`remote` ("origin"; `re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,49}")`: no leading `-`, so it can never parse as a git
option; the fetch argv also puts `--` before the remote and ref), `worktree_parent` (`~/IdeaProjects`), `root`
(`~/.claude/queue-runner`), `python` ("python3"), `suite_paths` (["tests/"]), `suite_timeout_s` (1800, 60..14400),
`fetch_timeout_s` (180), `worktree_timeout_s` (120), `lease_s` (120), `renew_s` (30), `stale_grace_s` (60),
`reap_after_s` (86400). Integers are range-checked. G0 sets `suite_timeout_s` (suggest 3 x median S) when measured.
Paths derive: lock `root/suite.lock`, guard `root/suite.lock.guard`, runs `root/runs/<batch_id>/`, log
`root/runner.log`, worktree `worktree_parent/<repo_name>-wt-batch-<batch_id>`. `ConfigError` -> exit 4.

### Lock and stale-lock rule (`lock.py`, ~200 lines)
`SuiteLock(path, clock, host, pid_alive, proc_start)` (guard path = `path` + `.guard`). Lease file: `{version:1,
batch_id, pid, host, lease_until (iso utc), nonce, kind: "start"|"failing", started_at, pgid, proc_start}`, written
`tmp` + `os.replace`, mode 0600. `pgid` and `proc_start` are `null` while the `start` foreground process holds the
lease and are set by `handover` to the detached worker's process-group id and its start time (the worker is spawned
with `start_new_session=True`, so `pgid == worker pid`; `proc_start` is the opaque string from the injected
`proc_start(pid) -> Optional[str]`, real = `ps -o lstart= -p <pid>` through `real_exec`, argv list, no shell). A
non-null `pgid` therefore means "handed over to a worker". `holder_alive(lease)` = `pid_alive(pid)` AND (`proc_start` is
null OR `proc_start(pid)` is None OR equals the recorded value): a recycled pid has a different start time, so it is
"dead" (identity mismatch); an unreadable start time while the pid is alive stays "alive" (conservative).
Every method takes the guard flock (blocking, 5 s cap, else `LockGuardTimeout` -> exit 4):
- `acquire(batch_id, nonce, kind, pid, lease_s) -> Acquired(status, holder, alert)`:
  - no file -> write, `status="acquired"`.
  - file unreadable / not the schema / pid <= 1 / unparsable `lease_until` -> `"unreadable"` (never taken: unknown is
    treated as busy; owner deletes it, documented). Exit 4.
  - holder same batch_id, nonce and host (same request retried after a dropped ssh session):
    - `holder_alive` -> `"same"` (the run really is in flight);
    - not alive and `pgid` is null -> the `start` process itself died before handover (no worker ever existed): it is
      re-acquired at once (`"acquired"`, no grace wait, an `info` log line), never reported as running;
    - not alive and `pgid` is set -> the worker died after handover with no result (it would otherwise have written
      `result.json`, and `start` refuses an existing result first): `"lost"`, lease left untouched (it ages out via
      the stale rule below). **Decision: no respawn.** `start`/`failing` reply code 0 `state:"lost","already":true`; the
      dispatcher reads `status` (`lost`) and issues a new batch id. Rationale: re-running under a nonce the dispatcher
      may already have given up on would produce a result for a run it has declared lost.
  - otherwise stale only if ALL hold: `now > lease_until + stale_grace_s (60)`, `holder.host == this host`, and
    `holder_alive(holder)` is False. Then overwrite, `status="taken_over"`, `alert` = fixed-format text naming the
    previous batch, pid and lease; the caller writes it to the run log at level `alert`.
  - else `"busy"` (live pid with an expired lease is NOT taken: a hung-but-alive suite must be cancelled, not
    stolen; a dead pid inside the grace window is NOT taken: the worker may be mid-handover).
- `renew(batch_id, nonce, lease_s) -> bool`: extends `lease_until` only if the file still names this batch+nonce.
  `False` means the lease was taken over or deleted; the worker must stop (see Worker).
- `handover(batch_id, nonce, pid, pgid, proc_start) -> bool` (5 args, so a frozen `Identity(pid, pgid, proc_start)`
  dataclass is passed as one parameter): rewrites the three fields (start -> detached worker) under the same check.
- `release(batch_id, nonce) -> bool`: deletes the file only if it still names this batch+nonce (a taken-over
  worker's late release cannot free the new holder's lock).
- `read() -> Optional[Lease]` for `status`/`cancel`.
`pid_alive(pid)`: injected; real = `os.kill(pid, 0)`: `ProcessLookupError` -> False, `PermissionError` -> True. (A
zombie still answers `kill(pid, 0)`; production workers are reaped by init after the `start` process exits, and tests
use `waitpid`/`poll()`, not `kill(pid, 0)`, to prove a child is gone.)
Lease defaults: `lease_s` 120, renewed every `renew_s` 30 by the worker, so a healthy run never nears expiry; a
crashed worker is takeable 180 s after its last renewal.

### Verbs (`runner.py` ~250 lines, `runner_status.py` ~170 lines)
`Runner(deps)` with `Deps` = {cfg, lock, git, spawn, clock, log, config_path, kill_group, proc_start}.
`handle(cmd) -> Reply(code, body)`. `start` and `failing` share one `launch(cmd, kind)` flow (below) and differ only in
the worktree preparation and the worker argv.
- **start**: (1) `lock.acquire(kind="start", pid=os.getpid())`: `busy` -> reply code 3; `same` -> code 0
  `state:"running","already":true`; `lost` -> if `runs/<id>/result.json` exists, `release` the dead lease and code 2
  `already_run`, else code 0 `state:"lost","already":true` (no respawn, no lock change; see Lock); `unreadable` -> 4.
  (2) refuse (code 2 `already_run`, release) if `runs/<id>/result.json` exists:
  a batch id is run once; a retry gets a new batch id. (3) reap old worktrees. (4) `git.fetch_batch(id)` ->
  fetched sha; `!= cmd.sha` -> release, code 2 `sha_mismatch`, no worktree, no suite. Fetch/worktree errors -> release,
  code 4 (`fetch_failed`, `worktree_failed`). (5) remove any stale worktree path, `git worktree add --detach`, write
  `runs/<id>/meta.json` and `job.json`. (6) `spawn(worker argv)` (`start_new_session=True`) -> pid; `pgid = pid`;
  `proc_start(pid)`; `lock.handover(Identity(pid, pgid, proc_start))`; spawn failure -> release, code 4
  `spawn_failed`; a `handover` returning False (lease already lost) -> best-effort `kill_group(pgid, SIGTERM)` and code
  4 `spawn_failed`. (7) reply `{"ok":true,"verb":"start","state":"started","batch_id","nonce","sha"}`.
  Steps 1-6 run in the foreground inside the ssh session (bounded by the fetch + worktree timeouts), then ssh returns.
  **Retry matrix** (same batch_id + nonce arriving again): holder alive -> `running`/`already`; start process died
  pre-handover -> re-acquired and run again; worker died post-handover, no result -> `lost`/`already`, no respawn;
  result exists -> 2 `already_run`. A different nonce for the same batch id while a lease names it -> `busy` (3).
- **failing**: same lock (`kind="failing"`). Both the flaky rerun (staging sha) and the bisect prefix runs (blueprint
  :112-116: main+PR1, main+PR1+PR2, ...) use it, so it must work for a sha the runner has not seen. One shared
  `prepare(batch_id, sha)` step does for both verbs: if the worktree exists and `git rev-parse HEAD` == sha, reuse it;
  otherwise fetch `refs/heads/queue/batch-<id>`, require fetched sha == sha (else code 2 `sha_mismatch`), remove any
  stale path and `git worktree add --detach`. **A reused worktree is scrubbed first**: `git -C <worktree> reset --hard
  --quiet` then `git -C <worktree> clean -fdx` (that worktree only; `Git.scrub_worktree` refuses any path not directly
  under `worktree_parent` with the `<repo_name>-wt-batch-` prefix), so files a previous run left behind (build output,
  `.pytest_cache`, stray untracked files) cannot change the rerun. There is no "worktree missing" error:
  a missing worktree is just built, so `no_worktree` is not an error code. S11 contract: each prefix sha is pushed by the bot as its own ref
  `queue/batch-<prefix-batch-id>` and sent with that batch id (batch ids are cheap, one per bisect probe); `start` is
  the only verb that refuses a reused batch id (`already_run`), `failing` results overwrite. The worker runs the base
  pytest argv + the ids; result goes to `runs/<id>/failing.result.json` (the previous failing result is deleted
  first). A batch id that only ever ran `failing` shows `suite:null` in `status`.
  **`failing` replies** (same shape as `start`, `verb:"failing"`): success `{"ok":true,"verb":"failing","state":"started",
  "batch_id","nonce","sha","tests":N}` code 0; retry with the same batch+nonce: alive -> `state:"running","already":
  true`, worker dead post-handover with no `failing.result.json` -> `state:"lost","already":true` (no respawn, as for
  `start`); if `failing.result.json` exists the dead lease is released and the run proceeds as a fresh one (failing
  results overwrite; only `start` refuses a reused batch id); lock held by another run -> code 3 `busy` (+`holder`); `sha_mismatch` ->
  2; `fetch_failed`/`worktree_failed`/`spawn_failed`/`lock_unreadable`/`lock_guard_timeout` -> 4. Arity and test-id errors
  are already `bad_args` from the parser.
- **status** (read-only, no lock held): body `{"ok":true,"verb":"status","batch_id","suite":S,"failing":F,
  "lock":null|{"batch_id","lease_until"}}`; `S`/`F` = `null` (never started) or `{"state":"running"|"done"|"lost",
  "nonce","sha","result":null|{...}}`: `done` when the result file exists and is not marked `lost`; `lost` when the
  result file has `"lost":true` (worker lost its lease and wrote the marker, see Worker) OR meta exists, no result and
  the lock is not this run's live holder (crashed worker); `running` when the lock names this batch and kind and
  `holder_alive` (so a recycled pid reads `lost`, not `running`). On `lost` the dispatcher reruns with a new batch id.
  The dispatcher must compare `nonce`.
- **cancel** (identity-checked; the lease, not a bare pid, authorises a signal). Reply body is always
  `{"ok":true,"verb":"cancel","batch_id":B,"state":S}` (+`"reason"` when `S=="not_signalled"`), code 0 except a
  `unreadable` lock (4 `lock_unreadable`):
  | situation | `state` | signal |
  |---|---|---|
  | no lease file | `idle` | none |
  | lease names another batch or another host | `not_running` | none |
  | lease names this batch, host matches, `now <= lease_until`, `pgid` set, `pgid == pid`, `pid_alive`, recorded `proc_start` non-null and `proc_start(pid)` EQUAL to it (unreadable now = `no_identity`) | `cancel_requested` | `kill_group(pgid, SIGTERM)` once |
  | lease names this batch but `now > lease_until` | `not_signalled`, reason `lease_expired` | none |
  | `pid_alive` False, or `proc_start(pid)` differs from the lease (pid reused) | `not_signalled`, reason `identity_mismatch` | none; an `alert` log line |
  | `pgid` null (still in `start`) or `proc_start` null | `not_signalled`, reason `no_identity` | none |
  The signal goes to the **worker's process group** (`pgid`, from `start_new_session`), never to a bare pid; the worker
  turns SIGTERM into its cancel flag and kills the suite's own group (TERM, 10 s grace, KILL). A late or hostile
  `cancel` can therefore never signal an unrelated process whose pid was recycled.

### Git wrapper (`runner_git.py`, ~170 lines)
`Exec = Callable[[Sequence[str], Optional[Path], float], ExecResult]` (argv list, cwd, timeout -> returncode, stdout,
stderr; stdout/stderr capped at 64 KB). `real_exec` = `subprocess.Popen(argv, cwd, env=scrubbed, stdout/stderr=PIPE,
start_new_session=True, shell=False)` + `communicate(timeout)`; on timeout it `os.killpg`s the child's group, **reaps
the child with `wait()`** (no zombie) and returns code 124. `Git(exec, cfg)`;
every argv starts with `["git", "-C", str(repo_dir), ...]` and uses only validated values (batch id regex, sha40,
`remote` regex, absolute paths built by the runner):
| method | argv after `git -C <repo_dir>` | timeout |
|---|---|---|
| `fetch_batch(id)` | `fetch --no-tags --quiet -- <remote> refs/heads/queue/batch-<id>` (`--` ends option parsing before the remote and the ref), then `rev-parse --verify FETCH_HEAD^{commit}`; the second call's stdout (stripped, `runner_args.is_sha`, a `fullmatch`) is the fetched sha | `fetch_timeout_s`, 30 s |
| `scrub_worktree(path)` | `-C <worktree> reset --hard --quiet`, then `-C <worktree> clean -fdx` (path ownership checked as for `remove_worktree`) | `worktree_timeout_s` |
| `head_sha(path)` | `-C <worktree> rev-parse --verify HEAD^{commit}` | 30 s |
| `add_worktree(path, sha)` | `worktree add --detach <path> <sha>` | `worktree_timeout_s` |
| `remove_worktree(path)` | `worktree remove --force <path>`; if that fails, `shutil.rmtree(path)` (path checked to sit directly under `worktree_parent` with the `<repo_name>-wt-batch-` prefix) | `worktree_timeout_s` |
| `prune()` | `worktree prune` | 30 s |
| `reap(keep_id, older_than)` | lists `worktree_parent` for names matching `<repo_name>-wt-batch-b-[0-9]{8}-[0-9a-f]{6}` with mtime older than `reap_after_s`, skips `keep_id`, calls `remove_worktree`, then `prune()` | as above |
Non-zero return -> `GitError(kind)` with kind in `fetch_failed|worktree_failed`; the message is stderr cleaned and
capped at 300 chars, written to the log only (never into the reply). Env for git: `PATH`, `HOME`, `LANG`,
`GIT_TERMINAL_PROMPT=0`; no tokens (the Pro fetches over its own credentials, read-only).

### Worker (`runner_work.py`, ~220 lines; entry `ck queue runner-work --job FILE`, not reachable via ssh)
Reads `runs/<id>/job.json`; every field is re-validated with `runner_args` regexes (defence in depth; the job path
must sit under the runs dir). Then: `caffeinate -i -w <own pid>` (skipped when absent; injected spawner), runs the
suite in the worktree: `[python, "-m", "pytest", *suite_paths, "-q", "-rfE", "-p", "no:cacheprovider"]` (for
`failing`: the ids instead of suite_paths), `shell=False`, own process group, stdout+stderr to `suite.log` (or
`failing.log`), scrubbed env (PATH, HOME, LANG, `GIT_TERMINAL_PROMPT=0`; never `SSH_*` or tokens). Loop each second:
renew lease every `renew_s`; at `suite_timeout_s` or on SIGTERM (cancel flag object set by the handler) kill the
group (TERM, 10 s grace, KILL). **`renew` returning False** (lease taken over or deleted: another suite may now be
legitimate, so this one must not keep running) -> the worker kills its suite group at once (TERM, 10 s, KILL), writes a
`lost` result and exits without releasing (the release is name-checked and would be a no-op anyway). Result written
atomically:
`{"version":1,"batch_id","nonce","sha","kind","exit","failed_tests":[...],"duration_s","timed_out","cancelled","lost"}`;
`exit` = pytest's code (0 green, 1 red, 5 nothing collected, ...), 124 on timeout, 143 on cancel, 125 on a worker
exception, 126 with `"lost":true` (and `failed_tests []`) when the lease was lost. `status` shows `lost` for it. `failed_tests` = `FAILED|ERROR <id>` lines from the last 2 MB of the log that pass the test-id regex,
<= 200. A red run with `failed_tests == []` (crash, collection error) is reported as is: S11 treats it as an
infrastructure failure, not a bisectable culprit. The lock is released in `finally` (name-checked), after the result
file exists, so "lock free" always implies "result readable".

### Output format and exit codes
stdout: exactly one JSON line (`sort_keys`, ASCII, `\n`), always `{"ok":bool,"verb"|"error":...}`; stderr: only a one-line
`ck queue runner: rejected (<reason>)` on exit 2. Nothing hostile is echoed.
| exit | meaning | `error` codes |
|---|---|---|
| 0 | ok (including idempotent retries and idle cancel) | |
| 2 | rejected input or precondition; dispatcher bug, never retried | `bad_args` (+`reason`), `sha_mismatch`, `already_run` |
| 3 | busy: another suite holds the lock | `busy` (+`holder` batch_id, lease_until) |
| 4 | runner fault: retry later, mark Pro degraded | `config`, `lock_unreadable`, `lock_guard_timeout`, `fetch_failed`, `worktree_failed`, `spawn_failed`, `fault` (catch-all, CLI only) |
`no_worktree` does not exist (a missing worktree is built). `lost` is a `state`, not an error: code 0.

### Logging (`runner_log.py`, ~45 lines)
`runner.log`, JSON lines {at, level: info|alert|reject, event, batch_id?, detail}; every string through
`clean_text`; rotated to `runner.log.1` at 1 MB (one file kept). Lock takeover is an `alert` line.

### Reaping
Inside the lock, before a fetch: worktrees named `<repo_name>-wt-batch-b-...` under `worktree_parent` older than
`reap_after_s` and not this batch are removed (`git worktree remove --force`, then `git worktree prune`). Run dirs
(small) are kept; `batches` terminal cleanup on the Air side is S11's.

### CLI (`cli/queue/runner.py`, ~90 lines; `__init__.py` +10 lines)
`ck queue runner [--config FILE]` (forced-command entry; reads `os.environ["SSH_ORIGINAL_COMMAND"]` via an injected
mapping). **Order: parse first, config second.** `parse` needs no config, so a malformed or hostile command exits 2
even when the config is missing or broken; only after a valid parse is the config loaded (exit 4 on `ConfigError`).
The reject log write is best-effort (an unwritable root is ignored, never changes the exit code; the log root is
`<config.root>` when a config loads, else `~/.claude/queue-runner`). **Catch-all:** the whole `entry()` body runs in
`try/except Exception`; anything not already mapped (a bug, a `UnicodeError`, `OSError`) prints exactly one stderr line
`ck queue runner: fault (<ExceptionClassName>)` (class name only, never the message or a traceback, never input) and
exits 4, with a best-effort `alert` log line; `SystemExit`/`KeyboardInterrupt` pass through. ssh never sees a traceback. `ck queue runner-work --job FILE [--config FILE]` (`help=SUPPRESS`). `__init__.py` adds the two parsers
and an early dispatch in `run()` before config loading (runner commands do not use `--root`). Heavy imports stay
inside `run`. The real wiring (`real_exec`, `real_spawn`, `os.kill`/`os.killpg`, `real_proc_start`, `socket.gethostname`, `datetime.now`) lives only
in this module; everything under `claudekit/queue/` takes injected deps.

### Owner steps (docs/queue-flow/INSTALL.md, Pro section; all `!`, nothing applied by the implementer)
1. Create `~/.claude/queue-runner/config.json` (`repo_dir` etc.; example with placeholders).
2. Install the key: one `authorized_keys` line
   `restrict,from="<dispatcher-ip>",command="<ck-path> queue runner" ssh-ed25519 <public-key> ck-queue-dispatcher`
   (`<ck-path>` absolute, because the forced command's PATH is minimal). `restrict` drops pty, forwarding, agent and
   X11. The public key comes from the dispatcher user's `ck_queue_pro` key (S11/INSTALL Air section).
3. Self-test from the dispatcher host: `ssh -i <key> <pro-user>@<pro-host> status b-20261220-abcdef` prints
   `{"batch_id":...,"ok":true,"suite":null,...}`; `ssh ... "ls"` exits 2 and logs a reject.
4. Stuck lock: check `pid` in `suite.lock` is dead, then delete `suite.lock`. Rollback: delete the authorized_keys line.
No launchd job is needed for S10 (the worker is spawned per run). Hosts, users and IPs are placeholders only.

## Code quality
Functions <= 50 lines and <= 5 parameters (deps travel in `Deps`/frozen dataclasses). No module-level mutable state:
verb table, regexes and defaults are tuples/compiled patterns/`MappingProxyType`. Clock, host, pid-alive, exec,
spawn, kill and the cancel flag are injected; no `shell=True`, no `os.system`, no `eval`. Stdlib only, py3.9
(`Optional[...]`, `from __future__ import annotations`; no match statements). Absolute imports only; never run
anything from inside `src/claudekit/queue/` (stdlib `queue` shadowing, carry-over S1). One helper for repeated
checks: `runner_args` for wire fields, `lock` for lease logic. Sizes gated in Verify (`wc -l`, source <= 300, test <= 200).

## Tests (tests/queue_flow/, imports `from queue_flow.helpers...`; fake runners and transports only)
Import mechanics (verified): S1 already provides empty `tests/queue_flow/__init__.py` and
`tests/queue_flow/helpers/__init__.py`, and there is no `tests/__init__.py`, so pytest's default prepend mode puts
`tests/` on `sys.path` and `from queue_flow.helpers.runner_fakes import ...` resolves (S1 tests already use
`queue_flow.helpers.fakes`). This plan adds no `__init__.py`; the new test basenames collide with no existing test file.
No test runs a real suite or ssh. `helpers/runner_fakes.py` (<= 150 lines): `FakeExec` (argv-prefix -> scripted
result, records calls), `FakeSpawn` (records argv, hands out pids and `start_new_session` flag), `PidTable` (set of
live pids + a `start_times` dict backing the injected `proc_start`), `FakeKill` (records `(pgid, sig)`),
`FakeProcess` (scripted poll/returncode/output for the worker), `make_runner(tmp_path, **over)`, `valid_cmds()`.
- test_runner_args.py: each valid verb parses to the expected `Command`; table of hostile inputs, each -> the named
  `reason`: `None`, empty, 4097 bytes, `start b-20261220-abcdef <sha> <nonce>\n`, tab, NUL, ESC, `é`, double/leading/
  trailing space, `ls`, `START ...`, uppercase sha, sha 39/41/`"a"*40+"\n"`, nonce 31/33, batch `b-2026122-abcdef`,
  `b-20261220-ABCDEF`, `start b-... $(id) ...`, `;`, backtick, `|`, `&&`, `>`; **lone surrogates** `"\udcff"`, a
  full command with one `"\udc80"` inside the nonce, and `"\ud800"` at the end -> `bad_chars` (no `UnicodeEncodeError`;
  the test also calls `parse` on a str built by `os.fsdecode(b"\xff")`); test ids `/etc/passwd`,
  `tests/../x.py`, `tests/a//b.py`, `tests/a.txt`, `tests/a.py::t;rm`, `tests/a.py::t x`, 51 ids, 0 ids on `failing`;
  **`::` segment table (all `bad_test_id`)**: `tests/a.py::.`, `tests/a.py::..`, `tests/a.py::T::..`,
  `tests/a.py::...`, `tests/a.py::`, `tests/a.py::::x`, `tests/a.py::-x`, `tests/a.py::1x`, `tests/a.py::T::`;
  parametrized `tests/a.py::T::test_x[a-b.5,y=1]` accepted. sha cases pin the local fullmatch: `"a"*40 + "\n"` ->
  `bad_chars` (pre-filter) and `runner_args.is_sha("a"*40 + "\n")` is False when called directly. Property: for 300
  generated strings (fixed seed, mixed alphabet incl. surrogates) either `ArgError` or every field matches its regex and
  contains only `[0-9a-zA-Z_./:\[\],=+-]`.
- test_lock.py (job: lease rules, single-threaded, <= 200 lines): free -> acquired; live holder -> busy; **lease
  expired but pid alive -> busy**; **pid dead but inside the 60 s grace -> busy**; lease+60 s passed AND pid dead ->
  `taken_over` with alert text; different host -> busy; corrupt JSON / pid 0 / bad date -> `unreadable`; same
  batch+nonce, holder alive -> `same`; **same batch+nonce, holder dead, `pgid` null -> `acquired`**; **same
  batch+nonce, holder dead, `pgid` set -> `lost` and the lease file unchanged**; **identity: holder pid alive but
  `proc_start` differs from the lease and lease+60 s passed -> `taken_over` (pid reuse); proc_start differs inside the
  grace -> busy; `proc_start` unreadable (None) with pid alive -> busy**; `renew` extends, wrong nonce False, **`renew`
  after a takeover and after the lease file was deleted -> False**; `release` by a taken-over old holder returns
  False and the new lease survives; `handover(Identity)` rewrites pid/pgid/proc_start.
- test_lock_race.py (job: concurrency and the guard, <= 200 lines): 8 threads racing `acquire` on one path ->
  exactly one `acquired`, the other seven `busy`. **Each thread builds its own `SuiteLock` and so opens its own guard
  fd** (`flock` is per open file description: threads sharing one fd would not exclude each other and the test would
  prove nothing); a `threading.Barrier(8)` releases them together. Control (once, by the implementer, not committed): with the
  `flock` call temporarily removed the test must fail; the result goes in the PR description (a test that cannot fail
  proves nothing). Guard timeout: one thread holds the guard
  (own fd) and a second `SuiteLock` with a 0.2 s cap -> `LockGuardTimeout`.
- test_runner_start.py: start happy path (calls in order: fetch, rev-parse, worktree add; spawn once with the worker
  argv and job file; lock pid == spawned pid; reply fields; run dir has meta.json/job.json); **sha mismatch -> code 2,
  no worktree add, no spawn, lock released**; second start different batch while locked -> code 3 `busy` with holder;
  same batch+nonce retry -> code 0 `already`; **same batch+nonce with the holder pid dead -> lock taken back, spawn
  once** (pre-handover death); **same batch+nonce, worker died after handover, no result -> code 0
  `state:"lost","already":true`, spawn NOT called again, lease untouched**; same with a result file present -> 2
  `already_run` and the dead lease released; the spawn is called with `start_new_session=True` and the lease records
  `pgid == pid` and the scripted `proc_start`; handover returning False -> `kill_group` called, code 4; fetch failure /
  spawn failure -> code 4 and lock released; existing result.json -> 2 `already_run`;
  reaping removes an old foreign worktree only; the fetch argv contains `--` immediately before the remote.
- test_runner_ops.py (`failing` and `status`): `failing` with **no worktree -> fetch the ref, add the worktree, spawn
  with ids in job** (reply `state:"started"`, `tests:N`); `failing` with an existing worktree at the right head -> **no
  `worktree add`, but `reset --hard` then `clean -fdx` called with `-C <that worktree>` before spawn**; `failing`
  with an existing worktree at another head -> fetch, remove, add; `failing` wrong fetched sha -> 2 `sha_mismatch`;
  `failing` while another batch holds the lock -> 3 `busy`; `failing` retry alive -> `already`/`running`, dead
  post-handover -> `lost`; `scrub_worktree` on a path outside `worktree_parent` -> refused; no verb can produce
  `no_worktree` (asserted by checking the error code set); `status` for never-started / running / done (result echoed
  with nonce) / lost (crashed worker) / lost (result with `"lost":true`) / **running pid recycled (start time
  differs) -> `lost`**.
- test_runner_cancel.py (`cancel`, identity): lease matches, unexpired, identity equal -> `kill_group(pgid, SIGTERM)`
  called exactly once, reply `cancel_requested`; no lease -> `idle`, no kill; other batch / other host ->
  `not_running`, no kill; expired lease -> `not_signalled` reason `lease_expired`, no kill; **pid reused (the
  `proc_start` differs, pid alive) -> `identity_mismatch`, no kill, `alert` logged**; pid dead -> `identity_mismatch`, no
  kill; `pgid` null or `proc_start` null or now-unreadable -> `no_identity`, no kill; unreadable lease -> 4. Every row
  asserts the recorded `FakeKill` calls (never a bare-pid `os.kill`: the fake `os.kill` raises if called).
- test_runner_work.py: green run -> result exit 0, `failed_tests []`, lock released; red run with `FAILED tests/a.py::t`
  and `ERROR tests/b.py` lines -> exit 1 and both ids; a FAILED line with a hostile id is dropped; renew called at 30 s
  fake-clock steps; **`renew` returning False (lease taken over by another batch, and separately lease file
  deleted) -> the suite's process group is killed (FakeKill sees TERM, then KILL after the 10 s grace on the fake
  clock), `result.json` written with `"lost":true`, `exit` 126, `failed_tests []`, the new holder's lease NOT touched
  (still present, same batch), and `status` then reports `lost`**; timeout -> group killed, exit 124, `timed_out`; cancel flag -> exit 143, `cancelled`; suite
  spawn raising -> exit 125 and lock still released; `caffeinate -i -w <pid>` spawned when available, silently skipped
  when not; child env contains no `SSH_*`/`GH_TOKEN`; job file with a bad sha or a path outside runs dir -> refused.
- test_runner_cli.py: in-process `entry()` with env dict: valid status -> one stdout line of valid JSON, exit 0;
  hostile env -> exit 2, stderr one line without the payload, `runner.log` has a `reject` line with control characters
  stripped; env value with a lone surrogate (`os.fsdecode(b"start \xff")`) -> exit 2 `bad_chars`, no traceback; **a
  `Runner.handle` that raises `RuntimeError("secret-xyz")` -> exit 4, stderr is exactly one line `ck queue runner: fault
  (RuntimeError)` and does not contain `secret-xyz` or `Traceback`; same for an `OSError` from the config reader**; missing config -> 4; hostile env with missing config -> 2 (parse runs before config load); one subprocess test (`python3 -m claudekit.cli.main queue runner`, `HOME` = tmp,
  config pointing at a tmp dir, env `SSH_ORIGINAL_COMMAND='start b-20261220-abcdef <sha> <nonce>; touch PWNED'`)
  -> exit 2 and `PWNED` not created; same with `status b-...` -> exit 0 `"suite":null`.
- test_runner_exec.py: `real_exec` with `sys.executable -c "print(1)"` returns code 0 and stdout; with a sleeping
  child and 0.5 s timeout returns 124 and **the child is gone and reaped, asserted with `waitpid`, not
  `os.kill(pid, 0)`** (a killed-but-unreaped child is a zombie and still answers signal 0). `real_exec` runs
  `Popen(start_new_session=True)`, `communicate(timeout)`, on timeout `os.killpg(...)` and then `wait()` (it must
  reap). The child is a Python one-liner that writes its own pid to a tmp file and starts a grandchild (pid also
  written) in the same group; after the 124 return the test asserts `os.waitpid(child_pid, os.WNOHANG)` raises
  `ChildProcessError` (already reaped: not alive, not a zombie; a live child would return `(0, 0)`, a zombie
  `(pid, status)`), and polls up to 2 s for the grandchild (reparented to init, which reaps it) until `os.kill(gpid, 0)`
  raises `ProcessLookupError`; the argv is never passed through a shell (an argument `"; touch X"` arrives verbatim).

## Verify
```bash
python3 -m pytest tests/queue_flow -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check && python3 scripts/gen-registry.py --check
wc -l src/claudekit/queue/*.py src/claudekit/cli/queue/*.py | awk '$2!="total" && $1>300{print; f=1} END{exit f}'
wc -l tests/queue_flow/*.py tests/queue_flow/helpers/*.py | awk '$2!="total" && $1>200{print; f=1} END{exit f}'
if grep -rnE 'shell=True|os\.system' src/claudekit/queue src/claudekit/cli/queue tests/queue_flow; then exit 1; fi
```
Run each of the following as its own command (a Bash call is capped at 1500 characters). Their only job is to fail
loudly; each ends in `exit 1` on failure.
```bash
# 1. IP-like literals. Matches only a real dotted quad: each octet 0-255, not glued to another digit or dot (so
#    1.2.3.4.5 never matches), not preceded by a word character (so `v1.2.3.4` and `py3.9.0.1` version strings never
#    match), only over source, docs and tests (the only `.py`/`.md`/`.json` files here are ours). A sentence-final
#    dot after a real IP still matches. Residual: a bare four-part number with no letter in front (`3.9.0.1`) would
#    false-fail: reword it (there is no reason for one in these files). Any hit is printed and fails the check.
python3 -c "
import re,sys,pathlib
q=re.compile(r'(?<![\w.])((?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3})(?!\d|\.\d)')
bad=[(str(p),i,m.group(1)) for d in ('src/claudekit/queue','src/claudekit/cli/queue','docs/queue-flow','tests/queue_flow')
 for p in pathlib.Path(d).rglob('*') if p.is_file() and p.suffix in ('.py','.md','.json')
 for i,l in enumerate(p.read_text().splitlines(),1) for m in q.finditer(l)]
print(bad); sys.exit(1 if bad else 0)"
# real host and user names stay out of this public plan; the owner greps for them locally before the PR
```
```bash
# 2. Forced-command smoke test, worktree code (PYTHONPATH=src, NOT the PATH `ck`): exit 2 AND the exact stderr line.
err="$(HOME="$(mktemp -d)" PYTHONPATH=src SSH_ORIGINAL_COMMAND='ls' python3 -m claudekit.cli.main queue runner 2>&1 >/dev/null)"; rc=$?
test "$rc" -eq 2 && test "$err" = "ck queue runner: rejected (bad_verb)" || { echo "rc=$rc err=$err"; exit 1; }
```
```bash
# 3. Files: the parsed set must equal the exact expected 22 paths (set equality, not a print).
python3 -c "
import importlib.util,pathlib,sys
s=importlib.util.spec_from_file_location('rr','.claude/operations/scripts/review-record.py')
m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
got=m.parse_plan_files(pathlib.Path('.claude/plans/plan-queue-s10-runner.md').read_text())
Q='src/claudekit/queue/'; T='tests/queue_flow/'
exp={Q+n+'.py' for n in 'runner_args runner_config runner_log lock runner_git runner_work runner_status runner'.split()}
exp|={'src/claudekit/cli/queue/runner.py','src/claudekit/cli/queue/__init__.py','docs/queue-flow/INSTALL.md','changelog.d/queue-s10-runner.md',T+'helpers/runner_fakes.py'}
exp|={T+'test_'+n+'.py' for n in 'runner_args lock lock_race runner_start runner_ops runner_cancel runner_work runner_cli runner_exec'.split()}
print(len(got),sorted(set(got)^exp)); sys.exit(0 if len(got)==22 and set(got)==exp else 1)"
```
Full suite: not here (one suite at the top of the stack, on the Pro, G-035). If `gen-docs.py --check` drifts (not
expected: no hook, slash command or skill is added), stop and amend Files with the seven generated paths README.md,
AGENTS.md, docs/AGENTS.md, docs/ARCHITECTURE.md, docs/SKILLS.md, docs/HOOKS.md, src/claudekit/cli/main.py.

## Done when
Step 0 done first (both prior-search exit codes in the PR description); all Verify commands pass, including the
The Files-list set-equality check (22 exact paths) and the smoke test (exit 2 plus the exact stderr line); no test spawns a real suite or ssh; INSTALL.md Pro
section has the authorized_keys line, config example, self-test and unlock steps, placeholders only; changelog entry
present (`### Added`).

## Risks
- **Hostile SSH_ORIGINAL_COMMAND** is the main risk: mitigated by a closed grammar, ASCII-only pre-filter, fullmatch
  regexes, no shell, no echo of input, and subprocess/shell-injection tests. The key is also pinned by `restrict` and
  `from=`. Honest framing: a speed bump plus allowlist, not a sandbox; the suite itself executes the owner's own PR
  code as the owner user (inherent to the design, blueprint tamper model).
- **pid reuse**: the lease records the worker's process-group id and start time (`ps -o lstart=`). A recycled pid has a
  different start time, so `holder_alive` is False (the lease becomes takeable after the grace) and `cancel` never
  signals it (`identity_mismatch`, no kill, tested). Residual: if the start time cannot be read while the pid is alive,
  the lease stays "busy" (G-035 beats availability) and `cancel` answers `no_identity`; the owner unlocks by hand.
- **S1 `is_sha40`/`valid_repo` anchor with `$`** (trailing newline accepted). Not used here: `runner_args` and
  `runner_config` use local `re.fullmatch` patterns, and the ASCII pre-filter is a second layer. Recommend S1 switch to
  `fullmatch` (owner question 4); not edited here (S1 files, out of scope).
- **Same-request retry after a worker crash returns `lost`, not a respawn** (decided, tested): the dispatcher must
  read `lost` and issue a new batch id; the lease of a dead worker blocks other batches until the stale rule frees it
  (lease + 60 s, at most about 180 s after the last renewal).
- **`cli/queue/__init__.py` is also edited by S2, S5, S6**: sibling branches will conflict on the parser block; the
  edit is two `add_parser` lines and one early `if` in `run`, trivial to resolve at merge.
- **G0 unknown**: `suite_timeout_s` 1800 is a placeholder; if S > 8 min the batch cap goes to 1 (S11), unaffected here.
- **Detached worker tied to `python3 -m claudekit.cli.main`**: pipx upgrades mid-run are fine (process already
  loaded); a venv deleted mid-run kills the worker, which leaves `lost` and a takeable lock after 180 s.
- **Prior searches**: `rejections search` and `knowledge-ledger.py search` are the hard Step 0 gate, run by the
  implementer (the planner had no Bash); results unknown at plan time (`UNVERIFIED`), a miss is not evidence. `ck decide
  match` was run by the main session in round 1: only G-034 matched, not relevant (see Agreed rules checked).
- **Test-size pressure**: `test_runner_work.py` and `test_runner_args.py` are the tightest against 200 lines; move
  shared setup and the hostile-input table data into `helpers/runner_fakes.py` (<= 150), never trim cases.

## Rollback
Owner deletes the Pro's `authorized_keys` line (the only reachable entry) and optionally `~/.claude/queue-runner/`
and the batch worktrees; revert the PR. Nothing else calls the runner until S11.

## Owner questions
1. One repo per Pro runner (protocol has no repo argument): acceptable until a second repo joins the queue?
2. ck-bg is not in this repo: OK to detach with `start_new_session` (injected, swappable) instead?
3. `suite_timeout_s` default 1800 until G0 measures S: OK?
4. S1's `checks.is_sha40`/`valid_repo` regexes use `$` (newline accepted): fix in S1 with `fullmatch`?
5. Same-request retry after a post-handover worker crash returns `lost` (no respawn): acceptable for S11?

## Round 2 changes (panel round-1 findings -> where fixed)
- Agreed rules / hard gate: "Agreed rules checked" (G-034 only match, not relevant) and Risks; "Step 0" (hard gate
  before step 1) and Phase 0 paragraph; Done when.
- Verify: step 2 (worktree code via `python3 -m claudekit.cli.main`, `PYTHONPATH=src`, exit 2 AND exact stderr
  `ck queue runner: rejected (bad_verb)`); step 3 (set equality with the exact 22 paths, non-zero otherwise); step 1
  (IP scan: real dotted quads only, not word-prefixed version strings; residual stated).
- `cancel` pid reuse: Lock (lease `pgid` + `proc_start`, `holder_alive`), Verbs `cancel` table, tests in
  test_runner_cancel.py (identity mismatch, no kill) and test_lock.py.
- `renew` False: Lock + Worker (kill group, `lost` result, exit 126); test in test_runner_work.py.
- Retry after worker death: Lock (`lost`, no respawn), Verbs retry matrix, tests in test_runner_start.py; owner Q5.
- `failing`/`cancel` replies and `no_worktree`: Verbs, Output format table (`no_worktree` removed).
- Test-id `::` segments: Alternatives, Wire protocol, Argument validation step 6, table cases in test_runner_args.
- Lock race and zombies: test_lock_race.py (own fd per thread, Barrier), test_runner_exec.py (waitpid).
- Surrogates and catch-all: Argument validation steps 2-3 (no `.encode()` before the ASCII check), CLI catch-all
  (`fault`, exit 4), tests in test_runner_args.py and test_runner_cli.py.
- Local `fullmatch`: Wire protocol (`is_sha`), Config (`repo_name`), Git table.
- Config `remote`: leading `-` refused; `--` in the fetch argv (Config, Git table).
- `failing` reuse of a worktree: `scrub_worktree` (`reset --hard` + `clean -fdx`), Verbs and Git table.
- Test imports: Tests intro (S1 `__init__.py` files exist, verified; no `tests/__init__.py`, prepend mode).
