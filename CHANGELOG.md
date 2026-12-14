# Changelog

All notable changes to ClaudeKit will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> **Versioning correction (2026-07):** the entry previously published as `1.3.0`
> (2026-04-11) actually shipped *after* `2.0.0` (2026-03-17). It has been renumbered to
> `2.1.0` to restore monotonic order. Two agents listed under it — `dead-code-hunter` and
> `open-source-forker` — never shipped and have been removed.

## [Unreleased]

### Resumable tasks
- Added `.claude/operations/scripts/task-checkpoint.py` (`start/step/stop/done/resume/verify/list`): a per-task step ledger in git-ignored `.claude/state/tasks/`, bound to git HEAD. `verify` exits 7 when HEAD has no checkpoint (advisory). Session start lists up to 3 unfinished tasks with `Resume at:` (stale after 7 days); `resume` prints a boot-cause line and flags started-but-unfinished steps as unknown outcome. `autonomous-loop`, `verifier`, `context-keeper` and `/resume-session` use it.

### Git guards
- The Bash command guard refuses git remote, push, pull, fetch, clone, ls-remote, config and submodule commands whose URL embeds credentials (`https://user:token@host`, or a `ghp_`/`github_pat_`/`glpat-` token as the user); the refusal never repeats the secret. Speed bump, not a sandbox: a secret in a variable is not seen.

### Handoff receipt
- Added `claudekit.handoff_receipt`: `/save-session` now also writes `.claude/session-receipt.json` (goal, plan path and step, branches, PRs, pending changes, verify commands) and `/resume-session` validates and shows it. `python3 -m claudekit.handoff_receipt {write|validate|show}`; an invalid or newer-schema receipt is refused, and verify commands are stored, never run. Auto-load at session start is a follow-up.

### Instruction-conflict scan
- Added: `ck doctor` warns when CLAUDE.md, AGENTS.md, a skill or an agent contains a line that contradicts a gate (`--no-verify`, force push, commit to main, skip review/plan/tests, "just commit"). Lines that forbid the action and fenced code are ignored. Rules live in `src/claudekit/instruction_conflicts.json`; list every hit with `python3 -m claudekit.instruction_conflicts`. Ported from ChaosEngine.

### Tests
- Added: gate-proven-red check (`tests/test_gate_proven_red.py`, helper `tests/gate_red_proof.py`). Every registered blocking hook must exit 2 with a reason on a known-bad fixture; hooks that cannot be proven yet sit in a shrink-only allow-list with the reason, and the meta-test names any blocking hook with neither.

### Command validator speed
- Fixed: 15 dangerous-command patterns took quadratic or cubic time on repeated keywords (a 20 KB `python -c` command could hold the guard for two minutes). They are now linear, with unchanged verdicts; a new test times every pattern and compares the rewritten ones with the old ones.

### Fixed
- Session start prints the repo-hygiene line whether or not a project graph exists (it ran only when none did); `ck decide match "<text>"` takes the positional text and exits 1 with a message when given no text or path; tests import the checkout's own `src/` (conftest puts it first on `sys.path` and `PYTHONPATH`) instead of the main checkout's editable install.
- `install.sh`: two installs racing to take over a dead lock could both exit with nothing installed, because the winner stopped when it could not delete the loser's leftover lock directory. That cleanup is now best effort.
- Test-outcome parsers: ANSI colour codes are stripped, pytest 9 `N subtests passed|failed` lines parse, TAP is no longer read as Go, unittest `unexpected successes` count as failures, and Maven `Tests run:` is no longer read as jest. OSC sequences (terminal hyperlinks) are stripped too; a pytest summary line needs a real outcome word, so a later `12 packages cached in 0.4s` line no longer hides it.
- `flake_triage quarantine add`: an all-pass isolated run needs `--failure-log` (a failing run naming the test; sha256 stored, evidence not proof); `--today` is rejected on `add`.
- `failure-classify.py`: ValueError/KeyError/IndexError, Java, Go and Rust logic failures now count as product; `flaky` only matches as a bare marker, not inside test names or paths; ANSI is stripped; a `@flaky` / `@flaky(max_runs=3)` decorator in the log is not a flake verdict.
- Eval pre-registration: ids reject a trailing newline, `MODEL_MISSING` flags registered models that did not run, a tampered report yields `RECORD_TAMPERED` instead of a crash, and `record_path` is stored relative to the prereg directory. A spec with `models` but no `eval_ids` means all evals (no false `MODEL_MISSING`).
- `project-map.py` reports files it cannot read as text (UTF-16, NUL heads) in its summary.

### CI gates
- The protected-file differential test mutates a copy of `shared.py`, not the live file; the live rewrite made `test_eval_replay.py` fail at random when both ran in parallel.
- CI starts 8 jobs per pull request instead of 18: eight short check jobs are one `checks` job (every check still runs, also after a red one), the Linux 3.12 suite runs once, in `coverage`, and the macOS suite is split into two parts. The other Linux test legs are gone; `coverage` stands in for Linux and WSL. Nightly and manual runs test all four Python versions on macOS (8 jobs).
- New `ci-ok` job: one check that is red unless every other `ci.yml` job succeeded, for a branch rule to require. Every workflow job has a time limit, no checkout keeps its token, superseded security scans of a pull request are cancelled, and a release runs the suite in the same two passes as CI.
- The security workflow now fails the job: bandit (MEDIUM+, with the reviewed `.bandit-baseline.json`) and pip-audit on `tests/requirements.txt`, both version-pinned; reports upload even on failure.
- CI concurrency group cancels superseded pull-request runs only; pushes to main are never cancelled.
- `tests/test_concurrency_guard.py` runs plain commands in-process instead of starting one Python per case; cases with their own payload, environment, profile or cwd still run the real hook process.
- `scripts/check-ceiling-raise.py` fails a PR that raises a lint-baseline, context-floor or `NEW_COMMAND_BUDGET` ceiling, grows the bandit baseline, or lowers the `--cov-fail-under` floor, unless a commit carries a `Ceiling-Raise: <file> <reason>` trailer. Sibling packages that land after this (e.g. p11-test-depth) and raise a registered budget need that trailer; merge order matters.
### Hook wiring inventory (P5)
- Added: hook inventory gate (agent-frontmatter and pending-fixture hook paths must exist; every file in `.claude/hooks/` classified; inert hooks carry reasons) and a declared fail-closed event set proven against the real dispatch registry.
- Fixed: stale loop-detect/wiring notes in SESSION_STATE; `docs/HOOKS.md` exit-2 claim.
### Atomic fleet writes
- `fleet-sync.py` writes settings.json, `code-reviewer.md`, `skills-registry.json` and its report atomically (same-dir temp, fsync, `os.replace`, directory fsync); the settings.json and registry read-modify-write holds a `flock`, so concurrent fleet-sync runs no longer lose keys and an interrupted run no longer truncates a project's live config. `adapt.write_atomic` now fsyncs the file and its directory. New stdlib-only `operations/scripts/atomic_io.py`.
- Atomic writes (`atomic_io.py`, `adapt.write_atomic`): a new file follows the umask instead of 0600; `adapt.write_atomic` resolves symlinks; `locked_update` and fleet-sync keep CRLF files CRLF; the lock file name carries the uid; "lock busy" is reported only for real contention (other OS errors say what failed), and a settings.json that vanishes mid-run is skipped, not an assertion. The temp file is created with the target's own mode, so a 0600 file's new content is never briefly readable at the umask mode; fleet-sync's code-reviewer.md routing edit keeps a CRLF file CRLF.
- Atomic writes, review follow-ups: a new file is capped at 0644 (0600 with `secret=True`) even at umask 0; a symlink is written through to its target (created when dangling) and a link into a missing directory raises a clear `OSError`; the lock file is named `ck-lock-<digest>` again (no uid) so old and new code exclude each other; `ck doctor --json` ids fall back to a hash for names with no ASCII letters and shared ids get a hash suffix; the `install.sh` takeover mutex verifies it still owns its pid file (before and after the write) and refuses with the lock message instead of dying under `set -e`.
- `install.sh`: refuses an unwritable target with a clear message; takes over an old pid-less lock and a dead taker's `.takeover` mutex (swept on the next run), re-checking the lock's age and pid under the mutex.
- `ck doctor`: the missing-jsonschema warning's `fix_next` is the pip extra; `--json` checks carry a stable `id`, and the error report has the same top-level keys as a normal one.
- Bandit B613 in `project_map_extract.py` cleared by spelling the character class with `\N{...}` names (no baseline raise).
### Memory budget hook

Fixed: an unwritable state dir no longer swallows the SessionStart warning, and Stop nudges once per growth instead of every Stop. No shrink-only ratchet shipped and `scripts/check-context-floor.py` is untouched (P6b deferred).

Added: advisory hook `memory-budget.py` (SessionStart/Stop) warns before Claude Code's 200-line / ~25 KB MEMORY.md cut, which silently drops the rest of an oversized index; `--probe` confirms which memory dir it resolved; retirement guidance in `docs/LEARNING_LOOP.md`. Wiring in `settings.json` is an owner step.

Changed: hook count 52 -> 53.
### Eval pre-registration
- `ck eval --prereg-lock SPEC` writes a hashed, timestamped, never-overwritten record; `--prereg RECORD` checks it before any spend and appends per-model verdicts (primary, secondary, exploratory); `--prereg-verify REPORT.json` flags fields or metrics changed after the run.
- Exit codes: 0 ok, 1 an eval failed, 2 refusal or usage error, 3 integrity flag (`RECORD_TAMPERED`, `SAMPLE_SIZE_DEVIATION`, `METRIC_ADDED`, ...). `NOT_CONFIRMED` and the `DEFINITIONS_CHANGED` warning stay 0.
- Tamper-evident, not tamper-proof: commit the record before the run.
### Project map (project-map.py)
- New ops script `project-map.py` (+ `project_map_extract.py`): `build` / `show [--path P]` / `check` write a derived, deterministic one-line-per-file map (`.claude/project-map.md`) for cheap orientation. Default cap 12000 bytes (`--max-bytes`, env `CLAUDEKIT_MAP_MAX_BYTES`, floor 1000); big directories collapse to counts, drill down with `show --path <dir>`.
- Incremental: refresh by stat, then sha256, so a touch or checkout with identical bytes re-parses nothing. Outputs are gitignored derived files. Purposes are quoted file text (data, not instructions), sanitized and length-capped; hostile file names are skipped. Not wired into session start.
- Honest limit: purposes are only as good as the header comments; files with none show the path only.
### Failure classifier (P8)
- New `failure-classify.py` ops script classifies failing build/test output as product, non-product (missing binary, network, permission, port in use, timeout, resource, toolchain, flake) or unknown. `build-error-resolver`, `/build-fix`, `autonomous-loop`, `loop-operator`, `/loop-start` and `systematic-debugging` now consult it before editing code and stop with an environment report on a non-product verdict. The script and its tests are enforced by the suite; the agent/command consultation is prompt-enforced (nothing blocks an edit after a non-product verdict). Unknown import errors are diagnosed, never auto-installed.
### Added
- Test result integrity (CE-P7a): `tri_state_outcome.py` classifies a test run as pass / fail / unmeasured (skips, no-run, timeouts and a non-zero exit with no failed test never count as pass); `flake_triage.py` reruns one test in isolation to separate flakes from defects and keeps an owner/ticket/date quarantine register. Skill prose in verification-before-completion, defect-pinning, ci-cd-pipeline.
### Git state guards

Fixed: the state rules read the hook payload `cwd` (not only `CLAUDE_PROJECT_DIR`); `stash branch`, `branch -M/-C/-m -f` overwrites, `update-ref -d`, `push .` and `fetch .` forced or delete refspecs are guarded (`--dry-run` exempt); remote-less repos no longer deny every linked-worktree rebase; the branch-destroy deny text names the squash-merge case. Review follow-up: `update-ref -d HEAD` and bundled `-dm <msg>` are caught; options with a separate value (`fetch --depth 1 .`, `-j 4`, `push -o x .`) no longer hide the repository operand; a forced `fetch <any-remote> +a:b` into a local branch is checked, glob destinations are matched against local branches; `rebase --empty drop <base>` parses its target.
- `concurrency-guard.py` gains three state-aware denials: `stash pop|apply|drop` of another branch's stash entry across worktrees, `rebase` of commits another worktree depends on, and destroying a branch that holds unpushed commits (`branch -D/-f`, `checkout -B`, `switch -C`). A `cd` before such a command is denied (use `git -C`). State is read by the new helper `.claude/hooks/git_state.py`; escape `CK_ALLOW_BROAD_GIT=1`.
- Git-guard review residuals: `branch` value options (`--contains`, `--merged`, `--points-at`, `--sort`, `-u`, ...) are no longer read as branch names; a rebase in a repo with no remote-tracking refs is judged against the local `main`/`master`; `update-ref --stdin` (commands unseen by the hook) is denied while any local branch holds unpushed-only commits. `push origin +main:feat` / `push origin :feat` stay allowed by design (they write the remote).
### doctor --json + install lock
- `ck doctor --json` prints one JSON object (schema_version 1: `checks[]` with `status` and a `fix_next` command on every warn/fail, `summary`, `score`, `verdict`, `next`, `log`); exit codes unchanged.
- `install.sh` refuses a second concurrent install on the same project (`.claude.install.lock`, mkdir-based, serialized stale-PID takeover; a lock-less older install.sh running at the same time is not protected), removes its staging dir on every exit path via an EXIT trap, and sweeps `.claude.staging.*` left by a killed install.
### Test depth by risk
- Test depth now follows the plan's existing Tier (plus one for public-API or novel changes): Tier 1 targeted unit, Tier 2 plus integration/behavioral, Tier 3 plus negative/abuse cases, invariants and a regression pin. One table in `test-driven-development`; tester, writing-plans, the planner template and the reviewer depth check point to it. Integration tests are no longer 'always required' for one-file changes.

### Reviewer on the most-capable tier + review measurement
- The plan `reviewer` now runs on the most-capable tier (Opus): a weaker reviewer is the risky case. `.claude/model-policy.json`, the `/review` and `ck flow` literals and the coordinator prose follow; plan critics stay Sonnet.
- Every plan verdict now records `reviewer_model` (read from the subagent transcript when there is one; `--reviewer-model` otherwise). New `review-record.py rates [--since D] [--last N]` prints kickback and missed-bug rates by model bucket; it is indicative, not comparable (user-triggered reviews, selection bias).
- `review-record.py record-code-review` is implemented; `/code-review` Step 5c called it but it did not exist, so nothing was ever logged. It appends every verdict to a non-authorising sidecar `<slug>.post.jsonl`. `--only-non-approving` now means "this command never authorises a plan".

### /code-review gate
- `/code-review` runs the project's build/lint/tests (`post-implement.sh`) first and stops on red without spawning the reviewer; `--skip-gate` bypasses it (announced). `post-implement.sh` now also runs `lint_cmd`. The gate runs the full `test_cmd`.

### Security guard hardening
- `CommandValidator` now blocks: the `>|` clobber redirect into system dirs and devices; `find` exec-style and file-writing options (`-execdir`, `-fprint`); `git checkout/switch -f`; `git rebase -x`; `git submodule foreach`; `git diff --ext-diff`; code-running keys via `git -c` / `git config` (`core.pager`, `core.hooksPath`, `core.sshCommand` and similar); and `docker run` mounts of system dirs or `--pid=host`. All new gaps are bounded to 500 characters, so a command with a longer gap between keyword and flag is not caught. The key rows can false-positive on commands that merely mention such a key.
- `PathGuard` protects more: `.env.*` (templates such as `.env.example` stay writable), `.envrc`, `.npmrc`, `.pypirc`, `.netrc`, SSH private-key names, `.kube/`, `.aws/config`, `.git/hooks/`, `.github/workflows/` and the Claude settings files. Matching is now case-insensitive for every pattern, including `extra_protected`.
- Still allowed on purpose: force pushes to non-main branches and `--force-with-lease`, `npx`, `npm run`, and env-var routes (`GIT_SSH_COMMAND`, `GIT_EXTERNAL_DIFF`). `PathGuard` is a library and `check-path` CLI only; no hook calls it. Both guards remain a denylist speed bump, not a sandbox.

### install.sh cleanup on interrupt
- `install.sh` now removes its staging dir and `ck-skip.*`/`ck-keep.*` temp files on Ctrl-C, `kill` and late failures; an interrupt after the swap keeps the new `.claude` and its backup. New `tests/test_install_signals.py`.

### Git floor for worktree tests
- Worktree squash-detection tests need git >= 2.38 (`merge-tree --write-tree`) and now skip on older git; `CONTRIBUTING.md` states the minimum. A guard test fails if the probe wrongly skips on a modern git.

### Glob allowed again (C1, BUG-1)
- `settings.json` no longer bare-denies `Glob`, which kit agents list in their frontmatter. New `tests/test_tool_deny_parity.py` fails when a tool listed by an agent, command or skill is denied. Projects that already installed the kit keep their own `permissions.deny`.

### Eval fixes
- The `Files:` check accepts unindented bullets (the planner's own format). `oracle-solution-check` runs `plan-implementer`, which may edit source. Recorded cassettes no longer keep session ids, credential expiry or permission denials. Cassette fingerprints no longer hash `__pycache__`. Cassettes keep the files that workspace checks read, so those evals replay.

### Harness ops (ops-docs, ops-context, ops-evals, ops-agents)
- **ops-docs.** Stale path and comment claims fixed (`output_filter.py` docstring and `output-filters.json` `_README`, the `context_floor.py` multiplier comment) and pinned by `tests/test_stale_docs.py`. `session-start.sh` prints the date without the clock time, so the start line no longer changes the cache prefix every minute. Opt-in startup smoke: with `CK_SMOKE_CMD` set in the environment, `session-start.sh` runs it (limited to 10 s where `timeout(1)` exists) and prints one `[ck smoke] FAILED` line on failure; silent otherwise.
- **ops-context.** `output_filter.py` spills a truncated Bash output middle to a file and leaves a locator in the marker. New `post-edit-diagnostics.py` (PostToolUse, advisory): bounded `ruff` findings for an edited `.py` file. `compaction-cadence.py` restates the live task (`.claude/runtime/todo.md`, else the newest plan's Status / Next step lines) after a compaction. The delegation report shows a cache hit rate. `memory.add()` enforces a 262144-byte whole-store cap by moving the oldest non-FRESH entries to `entries.archive.jsonl` (nothing is deleted; it raises when only FRESH entries remain).
- **ops-evals.** `scripts/run-evals.py` gains `--trials`, `--k`, `--model`, `--idle-timeout`, `--json`, `--validate-oracle` with pass@k, pass^k and flakiness, trajectory metrics, two new definitions plus an oracle check, and an advisory CI `evals` job; `ck eval` forwards every flag. `ck replay` projects a session event log read-only; `ck trace` exports one as OTLP-JSON. The `eval-harness` skill documents the formulas and the structural-lint pattern.
- **ops-agents.** New `brief-contract-gate.py`: PreToolUse on Agent/Task, blocking only under `ECC_HOOK_PROFILE=strict`, needs `## Objective`, `## Done when`, `## Scope`, `## Report` and a word cap or scratchpad line; dispatched through `dispatch-registry.json`. New `loop-detect.py` (PostToolUse, advisory, never blocks). `/spawn` uses the real concurrency cap (5) and real agents. `transcript-miner.py --classify` separates infra from logic failures. `verifier` records one end-to-end `Artifact:` line and reads logs with `tail`. `ck lint` warns when an eval definition's `allowed_tools` lacks a tool its agent now declares.
- **Owner settings rows applied.** `settings.json` now wires `post-edit-diagnostics.py` and `loop-detect.py` (PostToolUse), `reflection-gate.py` (Stop, SubagentStop) and `untrusted-ingest-gate.py` (PreToolUse). The Grep extension of the `output_filter.py` matcher (E2) is on hold by owner decision and is not applied.

### Security
- **Force pushes to a protected target are blocked.** `block-no-verify.sh` walks each `git push` segment: a forced push (`--force`, a short cluster containing `f`, or a `+refspec`) aimed at `main`, `master`, `HEAD`, `--all`/`--mirror` or no explicit refspec is denied; `--force-with-lease` and other forced pushes only warn. The command validator carries a backstop row for `main`/`master`, so the block holds under `ECC_HOOK_PROFILE=minimal`.
- **Eight more dangerous-command rules in the validator** (ten patterns): force push to main/master, writes into `~/.ssh`, `~/.aws` or `authorized_keys`, privileged or host-mounted `docker run`, `kubectl delete namespace`, `npm publish` (not `--dry-run`), destructive `python -c` / `node -e` bodies, `find -ok`, and deleting the `main`/`master` branch. Still a denylist speed bump, not a sandbox.
- **Hook files are protected in non-kit projects.** `plan-gate` denies edits to `.claude/hooks/*` and `.git/hooks/*` outright where no globs file makes them Tier 3 (an approved plan does not override it). The kit repo itself is unchanged.
- **Credential reads are denied in `settings.json`**: `permissions.deny` gains `Read(~/.ssh/**)`, `Read(~/.aws/**)` and `Read(**/.env)`. They do not cover reads through Bash.
- **Added: untrusted-ingest advisory.** `web-park.py` flags a session that fetched web content (also with `CK_RAW_WEB=1`); the new advisory `untrusted-ingest-gate.py` then adds a note to network or destructive Bash commands and to Write/Edit/MultiEdit in that session. It never blocks. It reaches the model only through the direct `settings.json` entry (the dispatched row is a no-op), which the owner applies.
- **Added: `test-protect-gate.py`.** A `tester` agent may not edit `tests/**`, `*_test.*`, `test_*.py` or `evals/definitions/**` unless an approved plan lists the path; a malformed payload blocks (exit 2).
- **Docs:** `docs/HOOKS.md` states "speed bump, not a sandbox": hooks run with the full session environment, there is no enforced secret sentinel, and `permissions.deny` `Read(...)` entries do not cover Bash reads.

### Changed
- The plan index (`.claude/plans/INDEX.md`) is no longer committed; `python3 scripts/gen-plan-index.py` writes it locally, and `--check` now fails on a shallow clone or a plan slug in both `plans/` and `plans/archive/`.
- **Stop and SubagentStop re-wiring (owner decision 2026-11-28).** `reflection-gate` is registered again on Stop and SubagentStop (exit 2 is honoured on both); it stays off PreCompact and PostToolUse (`docs_only` rows in the dispatch registry). The `settings.json` entries are staged in `tests/fixtures/owner_settings_pending.json` and take effect once the owner applies them; `tests/test_settings_registry_parity.py` fails on any registry row that is neither wired nor `docs_only`.
- **Plan-adherence advisory.** On Stop, `reflection-gate` warns once per session when the newest valid approved plan record (APPROVED, score >= 90, sha matches, <= 7 days) lists files never touched, or its plan file has unchecked `- [ ]` items. The Stop block downgrades to an advisory when the context is at or above `CK_CONTEXT_WARN`.
- **Review-record advisory in `pre-commit.sh`:** staging a non-doc file with no APPROVED >= 90 plan review record logs a WARN. The exit code never changes.
- Fail-open hooks are documented in `.claude/hooks/README.md` (Failure policy), pinned by a shrink-only baseline in `tests/test_failure_policy.py`.
- **Faster CI.** Pull requests and pushes to `main` run Python 3.12 on macOS in two parts that share the test files; all four versions run in a nightly scheduled run, and the workflow can be started by hand (`workflow_dispatch`), which is worth doing before a release. The suite runs as a parallel `pytest-xdist` pass plus a `serial` pass for timing-bound tests (`test_install_signals.py`, `test_no_super_linear_backtracking`); `tests/test_ci_parallel_suite.py` pins both passes.

### Fixed
- `session-start.sh`: `CK_SMOKE_CMD` is now limited to 10 s on systems without `timeout(1)` (stock macOS); it ran unbounded there.
- `plan-implementer` agent: the on-demand `golden-rule` entry now states its trigger as `— load only if ...`, so `test_on_demand_entries_declare_triggers` passes again (regression from #78, found by the full suite on `f022759`).
- `/implement` Phase 2c: the file-set check runs `git status --porcelain --ignored --untracked-files=all`, so a stray file inside a new directory is listed by path instead of hidden in one `?? dir/` entry.

- **Changed: `/implement` delegates the edits** of a plan of >= 3 files or steps to the new
  `plan-implementer` agent in the plan's worktree (`--inline` keeps the old behaviour). The main
  session checks the file set, git state and diff and runs the targeted tests. **Added:**
  `plan-implementer` agent (no `memory:`, no git); `shell-write-gate` refuses git and baseline
  flags for that role (tokenised check, speed bump). Owner rule G-017. Until the live role-signal
  probe is recorded as branch (a), auto delegation is treated as inline and `--delegate` is opt-in.

- **Security: `/review` arguments can no longer run shell commands.** `$ARGUMENTS` went straight
  onto the `review-panel.py prompts` command line, so `$(…)`, backticks or `;` in the arguments
  ran. Both the interactive and the scripted block now pass the raw text through a quoted
  heredoc to the new `prompts --args-stdin`, which splits it with `shlex` and never evaluates
  it; an unbalanced quote is a usage error (exit 2).
- **Added: `ck decide backfill --scan` (Decision Ledger Phase 2).** Read-only: ranks rule-like sentences from owner messages in task-brief logs (deduped against existing rules, with a scope guess) for the owner to approve through `/decide`. Never writes rules.
- **Fixed: `/review` critics can read a plan in the account plans dir.** `critic-read-scope.py`
  now allows a regular `*.md` file directly in `$CLAUDE_CONFIG_DIR/plans` (default
  `~/.claude/plans`), where Claude Code's plan mode writes free-named plans. Before, such a plan
  was "outside the project" and the panel ended incomplete. Review/panel siblings, `brief*.md`,
  `session-context.md`, subdirs, symlinked leaves and the config dir's other files stay denied.
- **Added: domain skills for `/plan`, `/review` and `/implement`.** An optional user-owned map,
  `.claude/domain-skills.md` (project) or `~/.claude/domain-skills.md` (user), maps trigger
  words to SKILL.md files (for example disabled video plugins). `/plan` reads at most 3
  matching files and records a `Domain skills:` line; `/review` flags plan steps that
  contradict them; `/implement` reads them before editing. Only SKILL.md files under
  `~/.claude/plugins/`, `~/.claude/skills/` or `.claude/skills/` are read. The kit ships no map.

- **Changed: review-panel CONTINUE wording.** A round whose only findings repeat reviewer ISSUES
  now says `CONTINUE: only covered findings — fix the reviewer's ISSUES, then re-run /review`.
  `REVIEW_PANEL.md` documents that the no-new-Blocker STOP fires with a repeated Blocker still
  open, and `critic-read-scope` documents the symlinked-plans-dir bound.

- **Fixed: review-panel stop rule and critic read scope.** The stop rule counts covered critic
  findings too (dedup is display-only) and the PANEL line shows `, <n> covered`; a covered
  Blocker can no longer produce `STOP: 2 consecutive clean rounds`. `critic-read-scope`: a plan
  behind a `.claude/plans` dir symlinked outside the project is readable; leaf symlinks, nested
  paths and in-project targets keep the existing deny.

- **Fixed: `/review` plan panel (EGM critics).** `review-panel.py prompts|merge` builds the
  critic prompts from the plan's realpath, validates replies (PANEL line, 3,000-char cap, API
  errors), dedups against the reviewer's ISSUES and applies the stop rules (2 clean rounds,
  no new blocker, cap 5). `review.md` spawns reviewer + both critics in ONE message and records
  only the reviewer via `plan-write`. New hooks: `panel-guard` (dispatch), and per-critic
  frontmatter hooks `panel-format-check` (Stop) and `critic-read-scope` (Read/Grep/Glob).
  Critics run at `effort: low`, `maxTurns: 8`, with a 1.5M context budget; `ck flow` runs the
  panel after record (advisory). The critic hook commands resolve the project copy, then
  `~/.claude-kit`, and fail open (exit 0) when neither exists, so user-level critics never
  block Reads in projects without the kit hooks. `critic-read-scope` also admits the named
  `.claude/plans/plan-*.md` when it lives in another repo (never its `.review`/`.panel-`
  siblings). V5 live result (2026-11-11, from ~/IdeaProjects on a kit plan): frontmatter
  PreToolUse hook fired (it denied the out-of-project plan before the fix); both critics
  ended with a PANEL line; thinking is redacted in transcripts, so output_tokens minus reply
  gives ≈ 2.5k and ≈ 0.35k (median ≈ 1.4k ≤ 3k); `=== PANEL ===` printed, round 2 STOP.
  The design-critic reply was 3,500 chars and the Stop hook missed it (merge marked it
  incomplete): critics end with a SubagentHandback call, so `last_assistant_message` is not
  a str. Fixed: `panel-format-check` also runs as PreToolUse on `SubagentHandback`, checks
  `tool_input.message` and denies once per agent (marker under `$TMPDIR`); takes effect in
  a new session. V5 re-run (2026-11-11, new session): task-brief-guard logged `review-msg`
  (plain REVIEWER_MSG allowed) and `panel-critic` x2; the design critic's first handback
  (3,319 chars) was denied once by PreToolUse SubagentHandback and its second (2,269 chars)
  was accepted; the readiness critic's single handback (2,989 chars) passed. Merge: both
  critics valid, 0 blocker / 4 major uncovered, round 3 STOP. Thinking ≈ 2.0k and ≈ 0.8k
  (median ≈ 1.4k ≤ 3k). Reviewer: CONDITIONAL 91, 0 critical/major.
  The user-level task-brief-guard denied the reviewer's plain REVIEWER_MSG; agent-config
  6b0e2e9 exempts exactly that message for `reviewer`.
- **Added: Decision Ledger (Phase 1).** `ck decide {add,supersede,drop,note,list,match,index,check}` stores owner-agreed rules (`D-NNN` per project, `G-NNN` global) with a verbatim quote and path/keyword guards; `/decide` and the `decision-ledger` skill; plan, debug, review and web-research workflows now check matching rules first.
- **Added: `team` stages (Phase 4, opt-in `stages: true`).** `debug`, `review`, `start`,
  `verify`, `unblock` and `quick`; the edit gate allows a task's files only at `implementing`
  and `land` needs `verifying`. Off by default. See `.ai/CONCURRENCY.md`.
- **Added: `team` tasks, bugs, leases and a blocking edit gate (Phases 2-3).** `team task`,
  `claim`, `next`, `bug`, `lease`, `plan`, `who`, `land`; `team gc` frees dead leases. The
  `team-edit-gate` PreToolUse hook blocks edits to a path a live peer holds, hotspots without a
  lease and paths outside the claimed task; it fails closed once `.team/` exists and goes
  advisory under `ECC_HOOK_PROFILE=minimal`. Needs owner registration in
  `dispatch-registry.json` and `profiles/minimal/profile.json`. See `.ai/CONCURRENCY.md`.
- **Added: `team` CLI + advisory hooks for concurrent sessions (Phase 1).** Opt-in shared
  `.team/` (created by `team init`, lives in the main checkout so every worktree and account
  shares it): goal, event log, peer messages, per-session handoff notes. SessionStart prints
  <=15 lines with peer text fenced as untrusted; nothing acts without `.team/config.json`.
  Hooks `team-session-start` and `team-event-log` are advisory and need owner registration in
  `dispatch-registry.json`. See `.ai/CONCURRENCY.md`.
- **Added: `(delete)` marker for Tier 3 deletions.** A plan lists a path it deletes as
  `` `path` (delete) `` in `Files:`; `plan-write` refuses more than 3 marked paths or a globbed
  one (exit 8); `plan-check --delete` checks the marker. `plan-gate` blocks a Write-to-empty
  over an unmarked Tier 3 file and `shell-write-gate` blocks `rm`, `git rm` and `unlink` of
  unmarked git-tracked Tier 3 files (untracked build output is never blocked). Speed bump, not
  a sandbox: `git clean`, `mv` and scripted deletes are not seen. Variable, `xargs`, `find -delete`
  and `find -exec rm` operands cannot be enumerated, so inside a repo with plans they are blocked;
  brace expansion, literal `[ ]` names and case-variant spellings are resolved before the check.
- **Removed: `project-graph.py impact`** (read an ops.json that no longer exists). Use `hubs`
  and `query <file> --direction in`.
- **Changed: hard rule 4** now describes the `(delete)` marker instead of `MAX_DELETIONS`.

- **Removed: the ops.json pipeline (Phase 2).** No `ops-*.json` payloads, `execute-json-ops.py`,
  `validate-config-json.py`, `iron-law-gate`, `check-plan-artifacts.py`, `implementer` agent,
  `*-operations-config` skills, or `ck rollback`/restore-backup. The flow is now: an approved
  `plan.md` (Tier + `Files:`), reviewer score, `review-record.py plan-write`, `plan-gate` allows
  edits, and the main session edits directly; subagents only explore, review, test and verify.
  README, `docs/`, translations and examples updated to match.

- **Main session edits directly after an approved plan; ops.json pipeline removal begins (Phase 1).**
  `plan-gate` and `checkpoint-gate` replace `ops-enforcement` as the Edit/Write gates: Tier 3
  source is editable only when a reviewed, recorded `plan.md` lists the path in `Files:`, and
  only after a `ck-checkpoint/<epoch>` tag exists. Both bind under `ECC_HOOK_PROFILE=minimal`.
  `ECC_OPS_ENFORCEMENT` is replaced by `ECC_PLAN_GATE=off` (advisory nudge only). `shell-write-gate`
  closes shell-redirect writes. `/implement`, `/plan`, `/review`, `/rollback`, the planner,
  reviewer and coordinator agents and the plan skills no longer mention ops.json; subagents only
  explore, review, test and verify. Token & Model Policy region is v8 (root and 11 templates;
  `ck adapt` carries it). `execute-json-ops.py`, `implementer` and `iron-law-gate` remain until Phase 2.
- **`/review` runs a two-critic panel beside `reviewer`.** New read-only agents
  `plan-design-critic` and `plan-readiness-critic` (persona and standard text adapted from
  google/elephant-goldfish-model, Apache-2.0; notice in `.claude/agents/_shared/EGM-NOTICE.md`)
  see only the plan path, with no CLAUDE.md and no conversation. They run in parallel with
  `reviewer`; their uncovered Blocker/Major findings print as `=== PANEL ===`. The panel is
  advisory: only reviewer's verdict is recorded, so the `/implement` gate is unchanged.
  `--no-panel` skips it. On a 12-seeded-defect benchmark, reviewer alone found 5, reviewer +
  panel found 8. `reviewer` also gains a "can this test fail?" check (vacuous assertions are
  [MAJOR]); every arm missed that class in the benchmark. Review still runs only on request.

- **Worktree lifecycle docs: `reap`, merged proof, locks, stray agent dirs.** `/worktree`
  and the `using-git-worktrees` skill now document `worktree-manager.py reap` (dry run by
  default, `--yes` to execute, `--max-deletions` default 10, lock-aware, deletes
  worktree and branch together only when merged into the freshly fetched
  `origin/<default>`, squash and rebase merges recognised, fetch failure means no
  deletions) and how to triage stray Claude Code `.claude/worktrees/agent-*`
  directories. `remove` keeps the branch unless `--delete-branch` is given (merged only; unmerged needs
  `--force --archive`), and `--archive` writes a verified bundle under
  `.claude/state/worktree-archive/` (or a `refs/archive/<slug>/*` ref for an empty branch).
  `mq-*` worktree locks go stale after 30 minutes. Exit codes: 0 ok, 1 operational error,
  2 refusal. The manual `git branch -D` cleanup advice is gone.

- **The context-budget warning now defaults to 120,000 tokens** (was 150,000), matching the
  fleet's `CK_CONTEXT_WARN=120000` and its 120K handoff. `CK_CONTEXT_WARN` still overrides it.

- **The reflection session token no longer reaches the transcript.** SessionStart used to
  print it. `reflection.py receipt` now reads the token from its 0600 file when
  `--session-token` is omitted, and the receipt instructions leave the flag out. An explicit
  `--session-token` still works and is still checked.

- **The planner writes as it goes.** `planner.md`'s "compose in memory, at most two Write
  calls" rule is replaced: write the plan file first, re-Write it as findings are verified,
  and resume from it when relaunched, so a context overflow or a restart keeps the partial
  plan.

- **`reflection.py receipt --example` prints a fillable receipt template** (ported from
  qa-agents). The receipt instructions gained a step 0 that points to it, so agents stop
  spending tokens on the receipt's shape. `--example` has no side effects and needs no token.

- **Fixed in qa-agents: the reflection gate was silently disabled.** `reflection-gate.py`
  passes `include_inbox=` to `duty_summary()`, which qa-agents' older `reflection.py` did
  not accept, so the Stop and SubagentStop gate raised `TypeError`. Both copies of
  `reflection.py` are now the same union (ClaudeKit's MEMORY INBOX duty plus qa-agents'
  `--example`).

- **command-guard has an offline fallback** (ported from qa-agents). `install.sh` now vendors
  `claudekit.security` into `.claude/hooks/vendor/claudekit_security/` with a `PROVENANCE.json`
  (`operations/scripts/vendor_security.py`), and the hook tries that copy last. When every
  live route is broken, Bash is now checked by the vendored rules instead of let through
  unchecked.

- **Gate bypasses leave a durable record** (ported from qa-agents). `--no-approval`,
  `--no-parse-check` and `--skip-validation` each append a JSON line to `backups/bypass.log`
  (flag, absolute config, tree, pid, time). A failed write warns and is never reported as
  recorded.

- **cost-tracker logs `agents=` and `max_ctx=` per Stop** (ported from qa-agents): the
  subagent count and the peak context over the transcript's last 64 KB. The Stop wiring now
  reads the payload before backgrounding (`P=$(cat); printf %s "$P" | bash ... &`); under
  the old `bash ... &` form both values were 0 on 1,117 of 1,121 qa-agents rows.

- **pre-commit validates all ops configs in one `python3`** (ported from qa-agents), instead
  of two per file: commits had taken 100-135s over ~1,300 plans. Same checks, same messages.

- **compaction-cadence skips non-object JSON rows** instead of crashing on `row.get`.

- **The command guard now allows `ssh` (owner decision).** `ssh` is no longer in the
  validator's `BLOCKLIST`. `scp`, `rsync`, `curl`, `wget`, `kill`, `rm`, `chmod` and `sudo`
  are still refused. The widening is recorded in `scripts/check-validator-differential.py`.

- **The kit's own runtime state no longer ships.** Installing or `ck update`-ing from a kit
  checkout copied gitignored runtime files that the hook denylist didn't name. The kit's own
  session log, `hooks/compaction-cadence.jsonl`, reached every project as a `.kit-new`. A wheel
  built from a used checkout also bundled `hooks/.state/` ledgers, research caches, reflection
  notes and worktrees (9,150 files instead of 1,491). In the kit's own checkout, `install.sh` and
  `setup.py` now treat `.gitignore` as the list of runtime state. The denylists are only the
  fallback for a source with no git. An outer repo's `.gitignore` is never consulted, so a kit
  vendored in a project that ignores `.claude/` still ships every hook.

- **Subagents are capped on tokens spent, not tool calls.** `context-budget-gate.py` no longer
  counts tool calls against `maxTurns`. It truncated 75% of planners and 80% of explore runs, and
  guarded 3% of subagent tokens (1,391 runs measured). Parallel batches used up the count, and at
  the cap Read stayed open while Write was blocked. Each subagent now has a token line: the sum of
  its per-turn context, where a parallel batch counts as one turn. The lines are planner 8M,
  implementer 10M, code-reviewer 6M, reviewer 3M, explore 3M, and 15M for any other role
  (`ROLE_BUDGETS`). At 70%, or 5 turns before native `maxTurns`, a `wind down` note arrives.
  Past the line, exploration (Read/Grep/Glob/Bash/Agent) is refused with a message that names
  the way out. Write/Edit keep a 6-call grace window so the deliverable still lands.
  `SubagentHandback` is never refused for spend. It is capped at 3,000 chars for agents that can
  write (the deliverable is on disk) and 8,000 for read-only agents. `CK_AGENT_BUDGET` replaces
  every role's line, `CK_HANDBACK_MAX` replaces both caps, and `CK_RAW_CONTEXT=1` turns all of
  it off. Native `maxTurns` is now a runaway backstop: planner 60, code-reviewer 60,
  implementer 40, explore 40 (was 12), reviewer 30. The suggested explore call names
  `maxTurns 40`.
- **`review-record.py write --from-task <agentId>`** reads the reviewer's reply from the
  subagent's own transcript: the last parseable `=== REVIEW ===` block, a `SubagentHandback`
  message included. It takes the role from the harness's `agent-<id>.meta.json` instead of
  `--reviewer-role`, and refuses a typed role that contradicts that file. Every recorded round
  now keeps the review text beside the record (`<slug>.review-<sha12>.md`, `review_evidence`),
  so a verdict bound from a tmp file survives it. `reviewer_role_source` says whether the role
  was read from the transcript or asserted by the caller.
- autoCompactWindow shipped at 175000 (was 100000). The 33k buffer made 100k fire at ~67k, one third of the 200k context, and sessions stopped mid-task on every cycle; 175k fires at ~142k (71%). Existing projects keep their committed value, so the fleet was edited directly.
- **Delegation by default.** Three advisory hooks, all wired directly from `settings.json`:
  `delegation-report.py` (Stop) prints one `[ck delegation]` line — direct vs agent calls,
  test runs, peak context, main vs subagent tokens, and dollars by capability tier — and logs a
  `delegation_report` event; `delegate-nudge.py` (PreToolUse) suggests `explore` once a session
  is past 60k context with 12+ direct reads/searches or 3+ test runs and no Agent call
  (cooldown 15); `route-hint.py` (UserPromptSubmit) flags search-shaped prompts that are
  broad (where/all/every/across, or 2+ named files or directories) or arrive past 40k context.
  Short questions get no hint, because answering them directly is cheaper. Prices live in
  `model-policy.json` as `usd_per_mtok` per tier; `ck doctor` warns on an unpriced tier.
  Silence with `CK_NO_DELEGATION_REPORT` / `CK_NO_DELEGATE_NUDGE` / `CK_NO_ROUTE_HINT=1`.
  The report waits while a background subagent is still running, so it prints once per stop,
  complete. The suggested call names explore's policy model, `maxTurns 12` (now also in
  `explore.md`) and the next tier up to escalate to. A new `frontier` tier (Fable, no role
  assigned) prices Fable sessions; models matching no tier show as "unpriced N tok".
  The "N are reachable" hook count in README.md and docs/HOOKS.md is now generated, and
  `gen-docs.py --check` fails on a hand-edited or deleted count.
  Token & Model Policy region is now v7 (`ck adapt` carries the new "Delegate by default" rule).
- **Delegation is enforced on the top two tiers.** When the session runs on Fable or Opus and
  `route-hint.py` fired for the current prompt, `delegate-nudge.py` denies the 4th direct
  Read/Grep/Glob of that turn. The reason it gives is the exact explore Agent call, with
  `maxTurns 12`. Still allowed: re-reading a file already opened this turn, reading the one
  file the prompt named, and any call made inside a subagent. Sonnet and Haiku sessions only
  get the advisory. A new `session-model.py` (SessionStart) records the session model, because
  Claude Code's SessionStart payload does not carry it: the hook reads `--model` from the
  claude process, then `ANTHROPIC_MODEL`, then the settings `model`. A later `/model` switch
  is read from the transcript. A project turns the deny off with
  `"delegation": {"enforce": false}` in `.claude/settings.json`.
  The deny engages only above 60k session context: below it, measured runs cost more
  delegated than direct. A Bash call that searches or reads (`grep`, `egrep`, `rg`, `cat`,
  `find`, `sed -n`) now counts as a direct call and is denied the same way. Other Bash calls
  (`git status`, `ls`, builds) are no longer counted as direct in `[ck delegation]`. When an
  agent already ran this session, the deny names it: continue it with `SendMessage(<id>)`
  instead of reading directly.
- **The debugger runs on the balanced tier at effort high** (was most-capable at xhigh). Two
  debugger runs on log audits cost 2.3M tokens in one hermes-agent session (2026-09-23). On a
  rate limit it drops to the fast tier. No role is above effort high now; planner stays
  most-capable/high and reviewer balanced/high, escalating to most-capable per its rule.
- **`ck update` never manages project state.** Hook logs, `hooks/.state/`, `agent-memory/`
  (except its README), `knowledge/rejections/INDEX.jsonl`, `plans/archive/README.md` and
  `runtime/` are never receipted, compared, kept or merged, so an update writes no `.kit-new`
  for them and `--show-kept` no longer lists them (it compared the kit's own logs and memory
  against the project's). One predicate, `install_overrides.is_unmanaged`, now serves the
  manifest writer, reconcile and `gen-kit-history.py`.
- **`ck update` refreshes stale copies instead of keeping them forever.** A kept file was
  receipted with the kit's hash, so a copy an older installer kept looked edited on every
  later update (46 on qa-agents). The kit now ships `.claude/.claudekit-history.json`, the
  sha256 of every version of every managed file across the last 30 releases
  (`scripts/gen-kit-history.py`, CI-checked; a git kit rebuilds it through HEAD at install).
  A file whose bytes match a shipped version is replaced and logged `updated <file> (was kit
  vX)`. A real edit is 3-way merged (`git merge-file`, base = the shipped version the receipt
  names): a clean merge is applied; a conflict keeps the project file and writes
  `<file>.kit-new` beside it, which `ck doctor` warns about. `operations/scripts/` is treated
  as one unit: a refreshed script that imports a name its kept sibling lacks is held back
  too. `ck update --show-kept` lists each decision (stale | merged | edited | conflict | held,
  release-changed, diff size) without installing; the installer writes the same rows to
  `.claude/runtime/kit-update.json` and `ck fleet update` prints them. A wheel install has no
  kit git, so a real edit there is kept (conflict, no base) rather than merged.
- **`ck flow` fixes.** A plan's `validate-config-json.py` validation line now runs before the
  executor, so file_create plans no longer fail with "File already exists". A validation
  command whose binary is missing is exit 127 instead of a traceback. A line that needs a
  shell (`&&`, `||`, pipes) is shown as its own "skipped: needs shell" row in the usage table.
  The default `--python` is the project's `.venv`, else the main checkout's (first
  `git worktree list` entry), and flow prints which one it used. The executor's refusal for
  an old validator now names `preflight_verdict()`, the function it actually checks.
- **`ck flow "<task>"`.** One headless command chains planner -> extracted ops.json ->
  reviewer -> `review-record.py write` -> executor (gate on) + the plan's checks -> verifier
  fed the captured test output, and prints per-phase usage (turns, avg ctx, rebilled, cost)
  from `--output-format json`. `--python` defaults to the main checkout's `.venv` in a worktree.
- **Headless `/plan` no longer implements the task itself.** Without the Task tool the command
  shells out to `claude -p --agent planner` (or prints that exact command when Bash is
  unavailable too) instead of skipping the plan file.
- **Gate refusals name the next command.** The implementer's "no ops.json" pre-flight and the
  executor's `APPROVAL GATE` message print the expected ops path, the planner/extract commands
  and the exact `review-record.py write --from-review ... --reviewer-role reviewer` line.
- **`ck update` prints a preserved-file count, not ~2000 lines.** The full list is written
  to `preserved-files.log` inside the run's `.claude.bak-*` backup; up to 10 names still
  print inline.
- **A second `ck update` is a true no-op for hook modes.** A managed file whose bytes
  already equal the kit's is installed from the kit (mode included) instead of being kept
  at the project's mode, so the 644 -> 755 flip that used to land on the second run lands
  on the first, or not at all.
- **`ck doctor [PATH]`.** The health checks run against PATH (default: the current
  directory) instead of rejecting the argument.
- **`ck update` keeps locally-modified managed files.** Any managed file whose bytes
  differ from the hash the last install receipted is kept with a warning instead of
  being replaced (`--force` overwrites). `skills-registry.json` is merged so project
  entries survive, `settings.json` keeps the project's key order (project wins on every
  key except `hooks`), `runtime/` is moved across untouched and never receipted, and
  the manifest is idempotent, so a reinstall over a committed tree leaves
  `git status` clean.
- **The kit template ships the context-saving settings.** `permissions.deny` for tools no
  agent uses, `skillListingMaxDescChars: 150`, and a `skillOverrides` block that hides the
  optional skills (~27k tokens per session, measured on qa-agents). A fresh install gets
  them; a project that declared its own `skillOverrides` or `permissions` keeps them verbatim
  on reinstall (the kit's entries are not merged back in).
- **`ck update` no longer undoes a project's decisions.** install.sh now skips assets the
  project parked or removed: manifest `parked`/`removed` lists, a receipted agent/command/skill
  that is no longer on disk (a deleted `commands/coordinator.md` stays deleted), and anything
  under `<dir>-unused/`. Hooks are never inferred as removed. The decision is carried forward
  into the new `.claudekit-manifest.json`. Measured 2026-09-22 on qa-agents: two committed
  changes came back on every update.
- **`settings.json` is merged on update, not replaced.** The `hooks` block is kit-owned and
  rewritten; every other project key (`autoCompactWindow`, `env` thresholds,
  `permissions.deny`, `skillOverrides`, ...) survives, kit-only keys are added. An unparseable
  project `settings.json` aborts the install before the swap; the old tree is untouched.
- **`CK_SESSION_START_BRIEF=1` trims SessionStart to its header line** (plus the concurrency
  check). Default off. Upstreamed from qa-agents, where `ck update` kept undoing it.
- **`ck doctor` counts parked agents** (`agents-unused/`, manifest `parked`/`removed`) toward
  the expected set instead of failing a project that deliberately parked them.
- **Rapid auto-compaction is now a visible stop signal, not a silent spiral.** New advisory
  hook `compaction-cadence.py` on `PreCompact` + `SessionStart`. Measured 2026-09-20 on a
  30-request session billed 1.84M tokens: **five auto-compactions in 29 minutes**, the
  intervals collapsing 10.5 -> 6.9 -> 2.4 -> 2.2 min while the compaction summaries grew
  13,796 -> 23,762 chars and became **76% of all text in the session**. Each summary is
  re-injected into the next request and is larger than the last, so every cycle starts with
  less headroom and the next one arrives sooner — it accelerates rather than settling. The
  model cannot see this: after a compaction it wakes up with a tidy summary and no record of
  how many it has already had. `PreCompact` now appends to a ledger and **never blocks**
  (blocking a compaction only overflows the context it was called to relieve); the post-
  compaction `SessionStart` reads that ledger and injects `additionalContext` — the one
  channel that reaches the model after a compaction — telling it to finish or abandon the
  current step and hand back, when two compactions land inside `CK_COMPACT_MIN_INTERVAL`
  (300s) or the session passes `CK_COMPACT_MAX_CYCLES` (3). Compaction itself stays hugely
  net-positive — ungated, that session would have billed ~6.1M against an actual 1.84M — so
  what the hook targets is the growth RATE, never the ceiling.
- **A repeat web fetch no longer re-bills the page.** New advisory hook `web-park.py` on
  `PostToolUse` for `WebFetch|WebSearch`. In the same session, **one URL accounted for 4 of
  the 10 fetches**; the content had not expired, it had merely scrolled out of attention,
  which a file fixes and a re-fetch does not. Every fetched page is written to the research
  dir (`CK_RESEARCH_DIR`, default `.claude/hooks/research/`). The **first** fetch is left
  completely intact — the model asked for it — with only the parked path appended; a
  **repeat** of the same URL, or the same normalised WebSearch query, in the same session is
  replaced via `hookSpecificOutput.updatedToolOutput` with a pointer to that file. The
  response's shape is preserved (a dict keeps its siblings, e.g. `durationMs`), an
  unrecognised shape is left untouched, and `CK_RAW_WEB=1` disables the hook for one process
  tree — a wrong guess here would cost a fetch outright, so every failure mode is silent.
- **`bash-output-cap` tightened 12,000 -> 6,000 chars.** `read-window-guard.py` bounds the
  `Read` tool, but `cat file.md` through Bash bypasses it entirely and lands whole in
  `tool_result` — 44% of the measured session's body. The five largest results were 10,284 /
  8,130 / 7,174 / 6,951 / 6,724 chars, **every one of them under the old ceiling**. Nothing
  is lost silently: the cap keeps a head and a tail around an inline marker naming the
  omitted byte count, `CK_RAW_OUTPUT=1` disables it for one command, and the entry stays LAST
  in `output-filters.json` so `pytest-progress` still wins for pytest.
- **`autoCompactWindow` now ships at 100000, down from 200000.** `install.sh` copies
  `.claude/settings.json` into every managed project wholesale, and a project-level setting
  outranks the user level — so a kit update was silently RAISING the window in any project
  whose owner had lowered it. At 100000 auto-compact fires at 66–79k and a measured session's
  average context fell 96k -> 52k (**-46%**). `fleet-sync.py` carries the shipped value, so
  the two are one source of truth.
- **The agent's own command text now has a ceiling.** Every cap this kit shipped measured
  tool OUTPUT -- `output_filter.py` bounds a Bash stdout, `read-window-guard.py` bounds a
  Read, `context-budget-gate.py` bounds the window. Nothing bounded what the model WRITES.
  Measured 2026-09-20 over a 251-call session billed 27.52M tokens: `tool_use` parameters
  were **40.3% of the transcript body (65,883 tokens)**, very nearly equal to all tool
  results combined (73,542), and the 48,464 tokens of oversized inline payloads carried
  **1.68M re-billed tokens, 6% of the bill**, because a token authored at request k is
  re-billed by every request until the next compaction reset. New blocking PreToolUse hook
  `.claude/hooks/bash-payload-gate.py` refuses a Bash command whose TEXT exceeds 1,500
  chars -- the measured knee between the two populations of command length (p75 475, p90
  2,777), refusing 15.5% of calls in that session and trimming ~22,425 tokens -- and names
  the cheaper route in its refusal: write the script to the session scratchpad and run it
  by path. It is a budget, not a sandbox (hard rule 6): it bounds a command's SIZE, never
  its meaning, and `iron-law-gate.py` still decides whether a Bash call may write at all.
  Two documented hatches: `git commit|apply|am|tag`, `gh pr|issue|release
  create|edit|comment` and `patch` are exempt because the message IS the payload, and
  `CK_RAW_INPUT=1` overrides for one process tree. Fails OPEN everywhere else -- an
  unparseable payload, a foreign tool or a bug in the hook must never deny the main agent
  its Bash tool. Covered by `tests/test_bash_payload_gate.py` (24 cases, including the
  registry row's tier, runner and matcher).

- **`command-guard` no longer parses quoted-heredoc bodies as shell.** A quoted delimiter
  (`<<'EOF'`, `<<"EOF"`, `<<-'EOF'`) means bash expands nothing in the body: it is stdin
  DATA. `CommandValidator.validate()` fed every line to the shell parser regardless, so any
  apostrophe in a body (`don't`, `it's`) opened a quote that never closed and the command was
  refused as `Malformed command (No closing quotation)` — observed live in `hooks.log`.
  `_strip_quoted_heredoc_bodies()` blanks those bodies (line count preserved) before the
  per-line split only; every whole-command check, `DANGEROUS_PATTERNS` included, still reads
  the original string, so `python3 <<'PY'` + `import subprocess` is still refused. An
  UNQUOTED `<<EOF` body is left alone because bash still expands it, `<<<` is stepped over as
  a here-string with no body, and an unterminated heredoc returns the input untouched.
  Documented consequence: a blocklisted NAME inside a quoted body is now text, the same
  position the validator already took for `echo 'rm -rf /'`. 33 cases in
  `tests/test_validator_heredoc.py`, both modes.
- **Token spend, second batch (the follow-ups of the 2026-09-19 audit).** `session-start.sh`
  prints one line on `SessionStart` source=compact and exits after the concurrency check: its
  full output is re-sent to the model on every later turn, and on a compaction everything it
  printed was already in context. `context-budget-gate.py --advise` is a new DIRECT PostToolUse
  entry in `.claude/settings.json` that delivers the warn-band advisory (150K, once per 20
  calls) and the subagent over-the-line advisory as `hookSpecificOutput.additionalContext`,
  the one PostToolUse form the model reads; the PreToolUse path now only blocks or stays
  silent (its exit-0 WARN was a dead letter). `fleet-sync.py` B4 carries `autoCompactWindow`
  into every kitted project's `settings.json` when the key is absent (never overwrites).
  `scripts/token-audit.py` is the reproducible measurement (dedup by `requestId`, billed vs
  cache-read vs cache-write, context buckets, compactions, hook nags). Token & Model Policy
  region v6: "delegate a broad search to an Explore subagent and keep only its conclusion",
  and the region now ships in every `templates/*/CLAUDE.md` in the `ck adapt` dialect.
- **Session token spend: `autoCompactWindow: 200000` ships in `.claude/settings.json`,
  `context-budget-gate.py` blocks at 200K (warns at 150K), `suggest-compact.sh` is retired and
  `batch-reads-nudge.py` emits `hookSpecificOutput.additionalContext` JSON.** Measured over 227
  qa-agents sessions (16,770 unique requests, deduplicated by `requestId`): 85% of 5.24B billed
  tokens were spent by turns already above 200K context, with 16 compactions in total. Transcript
  evidence on hook delivery: plain PostToolUse stdout is recorded as a `hook_success` attachment
  and never reaches the model (18,345 measured, 0 in context); only `additionalContext` JSON and a
  block (exit 2 + stderr) do. `suggest-compact`'s 667 `/compact` tips and the read nudge were
  therefore dead letters; the window setting does what they meant to do. A hook that wants the
  model to read something emits the JSON form and runs directly from `settings.json`
  (`dispatch.sh` would prefix and break it). `install.sh` copies `settings.json`, `fleet-sync.py`
  does not, so existing installs add the one line by hand. 31 hooks ship, 28 reachable.
- **Removed `/refine`, `/santa`, `/gan-build` and `/xpipe`** with the `santa-method` and
  `gan-harness` skills, `xpipe.py` and its tests (owner decision 2026-09-19, token cost).
  Plan-review looping is `/plan` -> `/review` by hand (3 rounds ceiling); dual review is
  `/review --dual`; there is no cross-account pipeline. Templates' Parallel Agents Policy
  block is now `v3` without the XPipe text; every command, agent, skill, doc and test that
  pointed at the four commands was updated, and `model-policy.json` no longer carries
  their `--model` call-site overrides.
- **`ECC_OPS_ENFORCEMENT=off`** — a per-project opt-out of the `ops-enforcement` hook alone,
  set in `.claude/settings.local.json` `env`; the `standard` profile's other hooks keep binding.
  Only the literal `off` opts out (`tests/test_ops_enforcement_optout.py`). The hook's block
  message no longer points at the retired `/refine`.

- **`security.projectTools`** — a new array in `.claude/hooks/config.json` naming command
  heads that drive a device or a build sandbox rather than the host (`adb`, `emulator`,
  `gradle`, `./gradlew`, `xcrun`). A declared head is exempt from the allowlist check and
  from the whole-command host-pattern scan, so `adb shell rm -rf /sdcard/x` is allowed
  while `rm -rf /` stays refused — the blocklist is checked first and is never exempt. The
  host-pattern skip requires *every* segment head to be a declared tool and is withheld
  from any command carrying a substitution or a redirect. Empty by default: with no entry
  the validator behaves exactly as before.

- Token policy v5 in CLAUDE.md (short form; full text and measurements in `.ai/TOKEN_MODEL_POLICY.md`): Tier 1 needs no ops.json scripting, review and verifier only on request, one task per session. CLAUDE.md is back under the context floor.
- session-start.sh prints at most 1.2 K chars of previous-session excerpt, 600 of footprint and 800 of memory context (was 4 K / 2 K / 2.4 K): SessionStart output is re-sent on every turn.
- New `claudekit implement <ops.json>` (`ck implement`): validate -> dry-run ->
  execute -> the validation commands the owning plan names, stopping at the first
  stage that does not exit 0 and printing one `RESULT:` line. It is the implementer
  agent's sequence without the agent — Tier 1/2 work now costs one command instead of
  a subagent conversation. The Iron Law is unchanged: the work still flows through an
  ops.json and the operations engine. Validation commands run without a shell; one
  carrying a pipe or redirect is reported as skipped.
- Reflection gate no longer blocks Stop/SubagentStop/PreToolUse (write-only loop: 0 reads in
  2 days); command-log-audit hook removed (never parsed a payload); planner loses Bash,
  planner/reviewer/implementer get binding turn caps 15/8/12; five agents drop unused
  `memory:`.
- **Token-spend fixes from the audit of qa-agents session 60554075** (89.9M tokens, 542
  turns, 2 user messages): (1) command-guard no longer refuses a bare shell assignment
  (`S=/tmp/x` on its own line or before `;`) as an "environment override" — it runs no
  command; names that steer code loading (PATH, IFS, LD_PRELOAD, PYTHONPATH, `npm_config_*`)
  are still refused, and the prefixed form `S=1 ls` is unchanged. (2) `context-budget-gate`
  warns at 150K context (was 200K) — 39% of that session's spend was turns above 250K.
  (3) New blocking hook `review-round-cap.py` (PreToolUse, Agent/Task): the 4th
  `code-reviewer` spawn in a session exits 2 with the owner-escalation text; the prose
  ceiling of 3 was never counted because callers did not record rounds. Owner knob:
  `CK_REVIEW_ROUND_CAP=N` (0 disables). (4) `reflection.py` redacts the path shape in
  `proofCommandOrCheck` instead of refusing the receipt — a proof command legitimately
  names files, and each refusal cost two full-context turns.
- **Security: command-guard's allowlist is now opt-in (`security.safeMode` defaults to
  `false`).** With it on, every `cd`, `sort`, `sed`, `uniq`, `cut`, `awk`, `diff` and every
  `VAR=x cmd` prefix the agent tried was a refused turn paid at full context; 14 of 16 fleet
  projects ran that way. The denylist (recursive root deletes, sudo, /etc writes, fork bombs,
  destructive git resets) still refuses in both modes. The env-assignment allowlist is now
  gated on `safeMode`, so an IFS-prefixed `ls` passes with it off (disclosed widening) while a
  prefixed destructive command still refuses. Interpreter smuggling (`bash -c '...'`) is an
  allowlist catch and is only refused with `safeMode: true`. Owner decision 2026-09-19:
  "make all commands allowed, we will handle it later." Framing unchanged: a denylist speed
  bump, not a sandbox.
- **`review-record.py` records follow the ops file's tree, not the cwd.** `write`, `check`,
  `diff` and `author` (and `record-code-review`, which calls `write`) now resolve
  `.claude/reports/reviews/` against the git toplevel of the ops file, falling back to the old
  cwd walk outside git, and the executor's approval gate looks in the same place. A session in
  a main checkout reviewing an ops.json in a sibling worktree no longer writes the verdict into
  the main tree, where `execute-json-ops.py --root <worktree>` could not find it.
- **`review-record.py write` refuses a bare approving verdict (exit 7).** `--decision APPROVED`
  without `--from-review` records nothing; bind a reviewer's output with `--from-review <file>`.
  REVISE, REJECTED and CONDITIONAL stay writable with bare `--score/--decision`. The human
  owner's `--owner-approved` path is recorded as `verdict_origin: owner` and left out of score
  trends, and the `block-no-verify` hook now denies any agent Bash command carrying it, under
  every profile. That deny is a speed bump against agents, not a sandbox: a script written
  first, or a hand-written record file, still gets past it.
- **command-guard now honors the project's `config.json` from any working directory.**
  `check-command` looked for `.claude/hooks/config.json` relative to the hook's cwd, and
  Claude Code runs hooks with cwd = the directory the session was started in. A session
  opened in a subdirectory therefore ran the guard with default policy (safeMode on, the
  48-entry default allowlist) and silently ignored `security.safeMode` / `allowedCommands`.
  Measured: one session lost 5 of 17 Bash turns to `cd`/`sort`/`sed` refusals its own
  config allowed — each a full-context API call. The config is now resolved from
  `CLAUDE_PROJECT_DIR`, then by walking up from cwd.
- **Agent frontmatter now binds, and a subagent's spend has a ceiling.** Measured on one
  297M-token session (26 user messages, 21 spawns): every cap this kit ships lives in agent
  frontmatter, and none of it held. The planner (`maxTurns: 40`, no `Edit`) ran 216 turns
  and made 64 Edits; the reviewer (`model: sonnet`, `Read/Grep/Glob`) ran 137 opus turns and
  wrote files; the code-reviewer made 17 Writes. Cause of the tool leak: the harness grants
  Write+Edit to every agent that declares `memory:` — 7 of 7 agents with it got them, 0 of 4
  without. Cause of the model leak: the caller passed `model: opus` in the spawn. Cause of
  the bill: cost is `turns × context`, and the 45.8M planner never crossed the 400K context
  line — it sat at a 234K median for 216 turns.
  `context-budget-gate.py` now enforces, for spawned agents only: the frontmatter `tools:`
  list, with Write/Edit scoped to the agent's own `.claude/agent-memory/<type>/` when
  `memory:` is declared (memory keeps working; the planner stops implementing);
  `maxTurns:`, counted as tool calls including Read/Grep/Glob; a `calls × context` spend
  line (`CK_AGENT_BUDGET`, default 15M); and, at spawn time, a refusal to escalate `model`
  above what the target's frontmatter declares (`CK_ALLOW_MODEL_OVERRIDE=1` to allow).
  Read, Grep and Glob are counted but never refused, so every refusal's "hand back what you
  have" stays possible. Agent type comes from the payload or the harness's
  `agent-<id>.meta.json`. 16 behavioural tests; 12 mutants applied and caught. Cost: ~40ms
  per Read, same as the read guard.
- **A nudge to batch reads.** New advisory PostToolUse hook `batch-reads-nudge.py`: after 5
  consecutive read-only Bash calls it prints one line asking for the next reads to be combined
  into a single call. Measured cause: a 2.6M-token session that read six files in fourteen
  separate calls at 77K of context each — reads cost by the turn, not by the byte. The
  classifier is conservative (every pipeline segment must be a known read, no file redirect,
  `sed` without `-i`, `git` read subcommands only); anything unknown resets the streak, so it
  can only under-fire. `CK_NO_READ_NUDGE=1` silences it. Wired in `settings.json` (PostToolUse
  hooks are wired individually there; only PreToolUse goes through `dispatch.sh`, so a registry
  row alone is inert — the first cut shipped that way and a test now reads the wiring Claude Code
  reads). 18 tests, 7 mutants caught.
- **Main-session context now has a ceiling, and the one unbounded spawn is refused.** Every
  cap shipped with the read guard lives in agent frontmatter, so none of them can reach the
  main session (it has no frontmatter) or the built-in `general-purpose` agent (we do not
  author its definition). Measured the same day: one main session ran to 842K tokens of
  context over 428 turns with zero compactions, and another routed a redesign to
  `general-purpose`, which burned 56 turns to 246K. New blocking PreToolUse hook
  `.claude/hooks/context-budget-gate.py` reads only the last 64 KB of the caller's own
  `transcript_path`, sums `input_tokens + cache_read_input_tokens +
  cache_creation_input_tokens` on the last assistant line, prints one advisory per 20 guarded
  calls at `CK_CONTEXT_WARN` (200,000) and, in a main session, refuses the call at `CK_CONTEXT_BLOCK` (400,000),
  naming `/save-session` and `/compact`. It also refuses an agent dispatch that names
  `general-purpose`, or names nothing, and points at the scoped agents instead. Because a
  subagent's `transcript_path` is its own `<session-id>/subagents/agent-*.jsonl`, the budget applies per agent, not
  per session tree. Hatches: `CK_RAW_CONTEXT=1` and `CK_ALLOW_GENERAL_PURPOSE=1`; every
  unexpected condition (missing, rotated or malformed transcript, unwritable state, bad
  payload) allows the call.
- **Reasoning effort is now policy, not inheritance.** A subagent with no `effort:` key
  inherits the session's effort, so every agent's cost profile was an accident of the parent
  session. `.claude/model-policy.json` now gives each capability tier a default effort
  (most-capable `high`, balanced `medium`, fast `low`) and lets a role override it
  (`debugger` `xhigh`; `planner`, `code-reviewer` and `reviewer` `high` — `reviewer` is
  balanced tier but reviews adversarially). `scripts/gen-model-policy.py` projects the
  resolved effort into all 22 agent frontmatters directly under `model:`, rejects any value
  outside {low, medium, high, xhigh, max}, and `--check` now fails on effort drift exactly as
  it does on model drift. `reviewer.md` lost one line of rationale prose to stay under its
  12,400-byte ceiling; the turn-discipline rules it motivated are unchanged.
- **Unwindowed reads of large files are blocked, and the expensive agents carry a turn cap.**
  Bash stdout is capped at 12,000 chars, but `Read` was not: across planner runs, Read results
  totalled 16.2M bytes (5.0M of it in single results over 12K), and 83 of 284 Reads in the last
  40 planner/reviewer runs declared no `limit`. New `PreToolUse` hook
  `.claude/hooks/read-window-guard.py` (registered `blocking`, matcher `Read`) refuses a `Read`
  with no `limit` when the target exceeds 200 lines, naming the fix on stderr; it allows
  windowed reads, short files, plans/ops/shared-agent-docs/`CLAUDE.md`/`.ai/*.md`, missing files,
  and anything under `CK_RAW_READ=1`, and it fails soft on its own errors. `planner`, `reviewer`,
  `implementer` and `code-reviewer` now declare `maxTurns` (40/25/30/30) so a runaway run stops
  with a resumable PARTIAL handback instead of a 894K-token context.
- **Bash output is mechanically capped at 12,000 chars.** Planner runs were measured burning
  a 401K context on scratch scripts and single tool results of 38-66K chars, and the prompt
  block that forbids this is advisory only. `output_filter.py` gains a lossy `max_chars`
  operation (head + tail around a marker naming the omitted byte count and the
  `CK_RAW_OUTPUT=1` hatch), wired as a lowest-precedence `bash-output-cap` base filter.
  NEVER_FILTER commands, failed commands and pytest runs are unaffected. `planner.md` and
  `reviewer.md` state the cap and require region reads (`sed -n`, `grep -C`) over whole files.

- **Code review runs the proofs instead of reading them.** Three times in one day a
  "mutation-proved" test passed on its own mutant, because it pinned a different mechanism than
  its name claimed. `code-reviewer` must now run every new or changed test file on the unmutated
  tree and hand-apply at least two claimed mutation controls before emitting a verdict; a control
  that survives its own mutant is a High finding. A reviewer that cannot execute must mark the
  verdict STATIC-ONLY rather than imply the proofs were checked.

- **Three enforcement gaps closed, upstreamed from a downstream project that hit each
  one in production.** (1) `command-guard.sh` now tells a **crashed** validator apart
  from a **verdict**: the exit code decides and an anchored traceback pattern on stderr
  only corroborates, so a console script whose package is gone no longer blocks every
  Bash command, while a genuine refusal whose text carries `ImportError` still blocks.
  Verdict (stdout) and health (stderr) are no longer merged. (2) `execute-json-ops.py`
  now **refuses a config the validator's schema rejects** (`--skip-validation` is the one
  loud override) and **refuses to guess which tree it may edit** when the config lives in
  a different git worktree than the cwd (`--root` states the intent); rollback writes a
  durable `backups/<run>/rollback.log`. The preflight is deliberately NARROWER than the
  validator CLI -- anchors, create modes, payload digests, the run_command allowlist and
  the parse gate stay the executor's own refusals, reported per operation. (3)
  `worktree-manager.py remove` now measures containment as `base..branch` against the
  base **branch**, so merged work is removable without `--force`, unmerged work is
  refused by name, and an unresolvable containment ref refuses instead of deleting the
  checkout.

- **Install backups no longer pile up.** Every install and `ck fleet update` moved the previous
  `.claude` aside as `.claude.bak-<timestamp>` and never cleaned up; fleet projects carried 11-27
  untracked backup directories each. The installer now keeps the newest 3 (set
  `CLAUDEKIT_KEEP_BACKUPS=all` to keep every one, or a number) and gitignores `.claude.bak-*/`.

- **Hooks now actually receive their payload, and the learning loop runs under
  `minimal`.** Two measured defects. The PostToolUse audit hook was backgrounded inside
  `bash -c`, and a backgrounded command in a non-interactive shell gets stdin from
  `/dev/null` (POSIX) - so it fail-closed on an empty payload on every Bash call and
  `bash-commands.log` had never been written. The wiring now reads the payload before
  backgrounding the consumer. Separately, the reflection Stop duty prompt sat below the
  blocking gate, so under `ECC_HOOK_PROFILE=minimal` a session was never told what it
  owed; the duties are now surfaced as a non-blocking advisory. Both are pinned by
  behavioral tests with mutation controls.
- **Pipeline session hygiene: stage handoffs, an executing Tier 3 review, and an implementer
  that cannot repair a red gate.** Three measured failures from 2026-09-16. (1) The main session
  ran 317 turns from 51k to 301k tokens with zero compactions while `suggest-compact` fired and
  was ignored -- `/plan`, `/review`, `/refine` and `/implement` now state a stage-handoff rule:
  implementation starts from a compacted or fresh context whose only input is the plan path.
  (2) Four of seven follow-on fixes were defects inside 93/100-approved plans, because the
  `reviewer` agent has no Bash; `/review` and `.ai/REVIEW_GUIDE.md` now mark such a verdict
  STATIC-ONLY and require an execution-capable `/code-review` before a Tier 3 plan is executed.
  (3) The implementer reported COMPLETE while the suite was still running and once ran
  `ck lint --update-baseline` to turn a red gate green; `implementer.md` now forbids both -- a
  red gate is reported, never repaired. Every command edit is line-neutral against the `ck lint`
  ratchet and the implementer edit pays for itself against the context floor.
- **Planner and reviewer now cost less per run.** Both prompts gained a hard tool-call
  ceiling (30 / 20), a no-re-read rule and a one-Write output discipline (compose in memory,
  no scratchpad files or Bash heredoc drafts), and their reference-grade prose — templates,
  scoring tables, checklists, handoff blocks — moved to on-demand
  `.claude/agents/_shared/planner-reference.md` and `reviewer-reference.md`. Every rule is
  preserved; `tests/test_agent_prompt_size.py` ratchets the injected prompt sizes and pins
  that the moved rules survive.
- **Context recovery now injects the unfinished half, and writes state before it is
  needed.** Two defects, both measured. First, the session-context excerpt at
  `session-start.sh` was bounded POSITIONALLY (`head -20`), and in the layout
  `/save-session` writes the first twenty lines are the header, the status and "What Was
  Done" -- so the injected excerpt showed the FINISHED work and truncated "Next Steps".
  A new `.claude/operations/scripts/session_digest.py` parses the sections instead and
  injects only the unfinished ones (status, next steps, UNCHECKED open questions, active
  plan). Second, nothing persisted task state during a session: the registered PreCompact
  hook persists reflection DUTIES only, and `/save-session` is user-invoked and
  end-of-session, so an ungraceful end lost the task. `reflection-gate.py` now writes
  `.claude/session-footprint.md` -- git facts only, never model prose -- at every Stop and
  PreCompact, deliberately above the `blocking_enabled()` gate so it still runs under the
  `minimal` profile this repo uses. Nothing here blocks, and no new agent, command, skill
  or hook was added (the helper lives under `operations/scripts/`, outside the counted
  hook glob). Fleet-safe by construction: a project's own `session-context.md` is never
  written, an unrecognised format falls back to exactly today's excerpt, and the footprint
  stays silent when a newer human-written save exists. `.claude/session-footprint.md` is
  generated state and should be gitignored downstream.

- **An ops payload can live in its own file.** `file_create` accepts `content_path`, and an
  edit accepts `replace_path` / `add_after_path` / `add_before_path`, each with a MANDATORY
  `<key>_sha256`, so a planner writes a large body once instead of re-emitting it inside
  ops.json. The digest is required because review approval is stamped over the hash of
  ops.json alone — carrying it inside the config keeps a payload that lives outside the
  config under the same gate. References resolve inside the project root only (symlinks
  followed), must be regular UTF-8 files under 2 MiB, and are mutually exclusive with the
  inline key; everything downstream (guards, backups, rollback) is byte-identical to inline.
- **`ck fleet` syncs the whole fleet with one command.** `ck fleet list|diff|update|verify`
  discovers every kitted project directly under a root by its install manifest (never a
  hardcoded list), reuses `ck update` per project so backups and local-edit preservation are
  unchanged, and `ck fleet verify` exits non-zero when a project has drifted from the kit
  source. It never runs git: it prints the `git -C <repo> add -A ...` line for you.
- **The learning loop now has a trigger that fires.** A session that mutated or delivered
  is asked at Stop to draft memory candidates
  (`knowledge-ledger.py distill --agent <a> --inbox`), and Stop keeps asking until each
  candidate under `.claude/agent-memory/<agent>/_inbox/` is accepted (`inbox --accept`,
  which moves it into agent memory and appends its `MEMORY.md` index line) or rejected.
  Candidates are gitignored; only what a human accepts is committed.
- **`/learn` is now the promotion UI.** `--list`, `--show`, `--promote`, `--reject` over
  memory candidates and skill proposals. Every reference to the nonexistent
  `~/.claude/skills/learned/` directory is gone.
- **Skill patch proposals.** `knowledge-ledger.py propose --patch <skill> --section
  Pitfalls|Verification --text "..."` proposes an addition to an existing skill;
  `/learn --promote` applies it through an ops.json after the user confirms. Nothing
  writes into `.claude/skills/` on its own.
- **SessionStart memory no longer truncates mid-entry.** Over budget, it prints whole
  entries plus one `MEMORY OVER BUDGET` line naming
  `knowledge-ledger.py consolidate --agent <agent>`, which reports which index lines to
  merge and never rewrites the file itself.
- **`ck skill audit` stack detection ignores ClaudeKit's own trees.** Root-level
  `backups/` and `operations/`, and `out/` anywhere, no longer count as source, so a Java
  project is no longer reported as Kotlin and Python because of backed-up build scripts
  and ops tooling.
- **Install ignores `.claude/skills-applied.json`.** The record `ck skill apply` keeps of
  the overrides it wrote is local state, like `settings.local.json`, and is no longer
  left untracked for someone to commit.
- **`ck skill roles` -- generic agents get this project's stack skills.** The
  `debugger`, `code-reviewer` and `tester` agents declare skill roles
  (`stack-debugging`, `review-checklist`, `test-framework`, `project-gotchas`, ...), and
  the `roles` map in `.claude/skills-profile.json` binds each to an installed skill.
  `ck skill roles apply` writes the resolved ids into those agents' `skills:`
  frontmatter, which Claude Code preloads; no hook, no runtime injection. It only adds:
  agent bodies and their mandatory skills are untouched, and removing the bindings
  restores the kit bytes. Paths outside `.claude/skills/<id>/SKILL.md`, uninstalled or
  model-invisible skills, and skills the profile disables are refused before any write.
  The install receipt is re-stamped so `ck diff` stays clean; `ck update`/`init`
  re-apply; `ck doctor` fails an unresolvable binding and warns on drift.
- **The skill-fit loop runs itself.** A new background Stop hook,
  `skill-fit-refresh.sh`, refreshes `ck skill audit --save` and `ck skill card --publish`
  at most once a day with a per-step timeout; it never blocks, prints nothing, and is off
  under `ECC_HOOK_PROFILE=minimal` (opt out: `CLAUDEKIT_SKILL_REFRESH=0`). `ck doctor`
  now notes how many skills other projects' cards suggest, as information that cannot
  fail `--strict`. `docs/cli.md` shows how to schedule a weekly fleet refresh.
- **Six oversized skills slimmed (wave 1): 18.9K -> 6.5K SKILL.md body tokens.**
  `context-keeper`, `incident-response`, `autonomous-loop`, `context-budget`,
  `verification-before-completion` and `supply-chain-audit` now keep their rules, hard
  gates and decision tables in SKILL.md and move templates, runbook commands and long
  checklists verbatim into `references/*.md`, which SKILL.md tells the model when to
  read. No rule was removed. `install.sh` now copies a skill's `references/`
  directory; before, it copied only top-level `*.md` files.
- **`ck skill match` ignores language-only overlap.** A card that shares only a base
  language with the project is no longer suggested (`--include-language-only` keeps it).
- **`ck skill card` / `match` -- less noise.** Cards and matching now use only the
  stack tags found in a skill's own text. A project's own skills no longer inherit its
  detected stacks there, so a stack-neutral skill is no longer suggested to every
  project that shares a language. Audit relevance is unchanged.
- **`ck skill apply` -- `disabled` in the skills profile now actually drops tokens.**
  It writes Claude Code's own `skillOverrides` setting (`"off"`, or
  `"user-invocable-only"` via the profile's `disabled_mode`) for each disabled skill
  into the gitignored `.claude/settings.local.json`. No skill file is edited, so
  `ck diff` is unaffected; no hook, no prompt injection. It merges: every other key
  (including the `ECC_HOOK_PROFILE` env entry) is preserved, an override the user set is
  never taken over, and the names it manages are recorded in
  `.claude/skills-applied.json` so `ck skill apply --restore` removes exactly those --
  and only while they still hold the value apply wrote. An unparseable or symlinked
  settings file is refused, never overwritten. A profile is repository content, so it
  cannot hide protected skills (golden-rule, security-checklist,
  prompt-injection-defense, verification-before-completion, using-superpowers,
  registry-mandatory skills, skills an installed agent preloads via `skills:` or loads
  as mandatory): `apply` refuses the whole profile and `ck doctor` fails. `ck doctor`
  also fails when any settings file already hides a protected skill, reports hidden
  skills and estimated always-on tokens saved, and warns when profile and settings
  diverge. `ck update` / `ck init` re-apply the profile.
- **`ck skill match` found nothing across a real fleet; skills now get stack tags and a
  shared registry.** Matching AppiumLens against 13 projects printed `<none>`: project
  skills carried no `stack_tags`, so no card could overlap anything. A project's own
  skill without explicit `stack_tags` now gets tags derived deterministically from its
  name, description and body (a fixed stack vocabulary: java, kotlin, python, android,
  appium, selenium, gradle, ...) unioned with the project's detected stacks; explicit
  frontmatter still wins and kit skills are never derived. `ck skill card --publish`
  writes the project's sanitized cards to a user-level registry
  (`~/.claudekit/registry/cards/<project>.json`, or `$CLAUDEKIT_REGISTRY`), atomically;
  `ck skill match` reads it by default, skips the project's own card, and scores by
  Jaccard tag overlap with a `--min-score` floor (default 0.1), printing score and
  source project. `--registry` is now optional.
- **`ck skill audit | profile init | card | match` -- measure how skills fit a project.**
  Every installed skill's description is charged to every session whether or not the
  project's stack can use it. `ck skill audit` detects the stacks, estimates each skill's
  tokens (chars/4) and buckets it relevant / irrelevant / broken, flagging bodies over
  300 lines or 2000 tokens; it writes nothing unless `--save`. `ck skill profile init`
  records the decisions in a project-owned `.claude/skills-profile.json` that is never
  overwritten and survives install, update and fleet sync. `ck skill card` emits
  sanitized metadata cards for a project's own skills and `ck skill match --registry`
  suggests cards from other projects by stack overlap -- suggest only, never install.
  `ck doctor` validates the profile when present. `disabled` is enforced by
  `ck skill apply` (below).
- **Action-first output across the kit.** `ck doctor` now ends with a one-line verdict
  and the next step (e.g. ``FAIL 1/9 failed — next: run `ck init` ``); the detail still
  streams live and exit codes are unchanged. The planner, verifier, code-reviewer and
  debugger reports open with a `Next action:` line (code-reviewer and verifier also cap
  top findings at 5); session context and resume briefings lead with `Done / Now / Next`;
  plans give every phase a rough time estimate and a `Done when:` line.
- **New `action-first` behavioral mode.** `/mode action-first` leads every reply with
  the answer or the next action, uses one-action numbered steps with rough time
  estimates, caps lists at 5, and drops preamble and closers -- but never trims error
  output, security warnings, or destructive-action confirmations. Inspired by the
  MIT-licensed ayghri/i-have-adhd skill.
- **Planner and refine loops are bounded.** The planner stays on the most-capable tier
  (owner decision: a weaker planner costs more rounds than it saves). Its discovery phase
  reuses `.claude/project-index.md` when present, reads tests only when the plan touches
  tests, stops after a tool-call cap and records the rest as `UNVERIFIED:` risks, and skips
  discovery entirely on a revision. `/refine` defaults to 3 rounds instead of 5, tells the
  planner it is in revision mode, and exits when a round fails to raise the score. The
  reviewer refutes anchors with grep counts instead of whole-file reads.
- **The "author != reviewer" gate compares the attested agent role, and it is
  attestation rather than enforcement.** Both halves of that sentence are
  load-bearing, and the first shipped version got the first half wrong: it compared
  SESSION ids, and it was documented as inert because "nothing exports
  `CLAUDE_SESSION_ID`". That was false. `_session_id` falls back to a proven
  process-tree match, and it refuses `agent-` transcripts, so every subagent resolves
  to its PARENT session -- one ClaudeKit pipeline (main agent stamps the baseline, a
  reviewer subagent scores, an implementer subagent executes) is one session, author
  and reviewer always collided, and the gate refused every legitimate run with exit 6.
  It did not fail to bind; it over-bound. The identity axis is now the agent ROLE:
  `--stamp-baseline` records `role: author` in the sidecar, `review-record.py write`
  records `--reviewer-role`, and `check` refuses with exit 6 when the verdict is
  attested to a role that does not review or to the author's own role. Session ids are
  still recorded, as provenance only; no gate compares them. **This is attestation, not
  enforcement**: the recording commands are run by the caller, not by the reviewer
  subagent that produced the verdict text, so the role is claimed and never observed --
  a caller that wants to bypass the gate asserts a reviewer role for its own plan and
  nothing can tell. What it does buy: the accidental self-review is closed, a
  deliberate one leaves a greppable false claim in a committed JSON file, and every
  record carries who claims the verdict. Records written before this change carry no
  role, resolve to "unknown", and still execute -- nothing legitimately reviewed needs
  re-reviewing -- and `check` prints, at the moment of use, whether the gate bound.
  `tests/test_review_identity_roles.py` proves the refusal blocks a real (non-dry-run)
  execution, that an independently attested verdict still executes, and that one
  session on both sides no longer refuses. Identity lives in a sidecar beside the
  review record, never inside the ops.json, so the verdict's sha256 binding cannot be
  invalidated by recording it.
- **A missing `.claude/settings.local.json` no longer costs a session.** The
  gitignored local override that carries `ECC_HOOK_PROFILE=minimal` is regenerated
  at session start when it is absent, and repaired (original moved aside) when it is
  malformed. It is never overwritten: an existing profile value of any kind is kept,
  and a valid file missing only that key gains that key and nothing else. Healing is
  gated to this repository (`pyproject.toml` naming `claudekit-agents`) so no fleet
  project can have its enforcement silently switched off.
- **Agent memory was declared everywhere and worked nowhere.** Seven agents ship
  `memory: project`, but `install.sh` never created the
  `.claude/agent-memory/<agent>/` directories they read, and a missing memory file
  is silence rather than an error -- so across 15 installed projects the total
  number of `MEMORY.md` files was 3. The installer now creates a directory and a
  header-only stub for every agent that declares memory, deriving the list from the
  installed agent files rather than a hardcoded array, and never overwriting an
  existing memory file. `ck doctor` gained the check that would have caught this:
  it skips installs that predate the scaffold (zero agents served), warns when some
  agents have a memory file and others do not, and warns past the 200-line
  truncation cliff where Claude Code silently loads half a memory. New:
  `knowledge-ledger.py distill` drafts a memory entry from accumulated receipts --
  draft-only, never writing the auto-injected `MEMORY.md` itself, reusing
  `reflection.py`'s redaction rules rather than copying them, and refusing rather
  than redacting-and-shipping when a secret survives redaction.
- **The approval gate could not bind `operations/<slug>/ops.json` configs.**
  Projects whose CLAUDE.md mandates that layout never got a verdict recorded:
  `review-record.py resolve` tried only flat names under `.claude/plans` and
  exited `NO OPS`, and the record key came from the config FILENAME, so every
  such plan keyed as `ops` -- one shared record, each write clobbering the last,
  and a sibling plan's record read as this plan's. `resolve` now also finds
  `operations/<slug>/ops.json` and `operations/<plan-stem>/ops.json`, rooted at
  the plan's project rather than cwd (a plan owning a flat AND a directory config
  is reported AMBIGUOUS, as before). A bare `ops.json` keys by its directory name
  VERBATIM -- no `plan-`/`ops-` strip, so `operations/x` and `operations/ops-x`
  stay two records -- identically in `review-record.py`, the executor's approval
  gate and `check-plan-artifacts.py`; every flat-name key is
  unchanged. A record already written under the key `ops` is no longer read: re-run
  `/review` for any directory-layout plan that has one. `/review`'s Task-tool path
  and the reviewer prompt now say the reply is saved and recorded VERBATIM: a
  rewritten report without the `=== REVIEW ===` block records nothing.
- **Code review runs only when you ask.** No agent, command, skill or pipeline phase launches
  `code-reviewer`, `/code-review` or `/santa` on its own any more. The per-PR "review floor"
  in `CLAUDE.md` is now an on-request rule with the same round mechanics (fresh instance,
  never the author, stop at the first zero-blocking round, ceiling 3). The
  `subagent-driven-development` code-quality stage and the `gitOps` foreign-branch review now
  wait for the user. Plan review (`reviewer`, the 90/100 gate before execution) is unchanged.
  The `TOKEN-MODEL-POLICY` marker is bumped **v3 → v4** so fleet-synced projects receive the
  change instead of skipping it as already present.
- **`repo-hygiene clean` could offer to delete the default branch.** It listed
  merged branches with `git branch --merged <base> --format=%(refname:short)`,
  which shortens a ref only as far as stays unambiguous. In a repo that also has
  a REMOTE named `main` -- they exist; this was measured in one -- git warns the
  refname is ambiguous and prints `heads/main` instead of `main`. Every guard
  compared bare names, so `heads/main` matched neither `PROTECTED_BRANCHES` nor
  the base, and the default branch was offered as reclaimable. `git branch -d
  heads/main` resolves straight back to `refs/heads/main`, and a branch is
  trivially merged into itself, so the `-d` safety net would not have refused
  it either. Enumeration is now fully qualified on both sides
  (`for-each-ref --merged refs/remotes/origin/<base> refs/heads/`) with the
  prefix stripped in the tool rather than by git. Regression test builds a repo
  with a colliding remote name and asserts the branch survives `clean --yes`;
  it fails against the previous implementation with `branches: heads/main`.
- **`gen-plan-index` derives INDEX.md from tracked files, not the working tree.**
  It globbed the filesystem, so an untracked scratch `.ops.json` another session
  had left behind was counted: the generator wrote `8` ops configs for a plan
  where a clean checkout derived `7`, and the committed artifact was shaped by a
  file that is not in the repo. The gate meant to catch that read the same stray,
  so it agreed with itself locally in both directions and only CI disagreed --
  which cost a full CI round to find. The filter asks `git ls-files --cached`
  (the set that will be in the next commit, which is what CI checks out; asking
  `HEAD` would leave the commit that ADDS a plan unable to describe it), and
  fails OPEN: it engages only where at least one plan is already tracked, so a
  gitignored `.claude/` and a fresh `git init` still index normally rather than
  reporting every plan as missing.
- **The skill-description context budget is 9500 chars, up from 9000.** Owner
  sign-off, taken because the floor left 30 chars of headroom: adding any 81st
  skill breached it, and `release-integrity` was merely the one that did. The
  overall floor is unchanged at 93912 of 99500. Three `ck skill new` tests had
  hardcoded `9000` and its arithmetic; they now derive the threshold from
  `context_floor.BUDGETS`, because a literal stops being "just over budget" the
  moment the budget moves. One of them had gone vacuous under the wider budget
  -- it passed for a description that was never charged AND for one that was --
  and now fails against a mutant that charges an invisible skill.
- **The worktree cap did not bind.** `worktree-manager.py` enforced
  `MAX_WORKTREES = 5` by counting rows in its own registry, which only records
  worktrees created through the manager. A raw `git worktree add` never
  registers, so the cap could not see it. Measured in a real repo: 35 live
  worktrees under a cap of 5, 25 of them in `/private/tmp/.../scratchpad/`
  paths belonging to sessions that had already ended -- a worktree outside the
  repo outlives the directory that held it, so `git worktree prune` never
  reclaims it. The cap now counts `git worktree list` (excluding the primary
  checkout, which that command also reports), so git is the source of truth and
  the registry stays the metadata store.
- **New `repo-hygiene.py`, surfaced as `/worktree report` and `/worktree clean`.**
  Reports worktrees over cap, worktrees outside the repo root,
  merged-but-undeleted branches, and unpushed commits on the default branch.
  `report` is read-only; `clean` is a dry run unless `--yes`, refuses dirty
  worktrees and the current branch, deletes with `git branch -d` (never `-D`),
  and is bounded by `--max-deletions` (default 25). It also withholds branch
  deletion entirely while the base branch has unpushed commits: merged-into-local
  is not merged-into-origin, and a branch merged only into an unpushed `main`
  becomes unreachable if `main` is later reset to `origin/main`.
- **Session start reports sprawl, but only when it is there.** One line, printed
  only if a threshold trips (worktrees over cap, more than 10 merged-undeleted
  branches, any unpushed commit). Silent on a healthy repo, so a clean project
  pays no context for it. Bounded with `timeout 3` where `timeout(1)` exists --
  it does not on stock macOS, which the fallback handles.
- **New `release-integrity` skill and `templates/release-gate.yml`.** Four
  deterministic release gates -- the artifact rebuilds byte-identically from its
  own tag, every deletion of a previously-shipped file is declared in the repo's
  removed-paths ledger, the changelog gained a new version section rather than a
  renamed heading, and the version is strictly monotonic. Drawn from a measured
  failure: a published project whose committed manifest did not reproduce from
  the tag it was committed at (one file committed LF, hashed CRLF), which
  shipped a manifest recording the wrong tree and was reverted four hours later
  in a patch release, silently withdrawing two shipped modules from users.

## [3.2.1] — 2026-09-07

- **The ops parse gate identifies files the way the kernel does.** Two review rounds on the
  gate found the same defect three times, each in a different spelling: a plan naming one
  file two ways (`x.py` and `./x.py`, a symlink and its target, or `x.py` and `X.py` on a
  case-insensitive filesystem) was two files to the gate and one to the writer, so the gate
  checked one spelling, withheld the other as "not checked", and **exited 0 reporting that
  every file still parses while the executor left unparseable Python on disk**. The lexical
  fixes each closed one spelling and left the next; the gate now groups by `(st_dev, st_ino)`
  — what the operating system means by "the same file" — which closes all of them plus
  hardlinks with one mechanism, and refuses such a plan rather than guessing, because the
  writes go through `os.replace`, which replaces a symlink instead of following it. Naming a
  file once, by one path, is now required. A plan that deletes a file and edits a link to it
  is refused for the same reason.

- **The gate's file identity now covers a file that does not exist yet.** An inode can only
  be read for a path already on disk, so every `file_create` target fell back to a lexical
  key -- and lexical identity is what the earlier rounds disproved. A plan creating
  `new.py` and editing `New.py`, or creating through a symlinked directory and editing
  through the real one, still passed the gate and still left unparseable Python on disk.
  Identity is now the nearest EXISTING ancestor's `(st_dev, st_ino)` plus the remaining
  components folded by that device's own measured rules (case, and unicode NFC/NFD, which
  macOS also folds). Alias detection reads every path the config NAMES rather than only
  the ones the gate could model. The property, not any one spelling, is what the tests now
  pin; folds the local filesystem does not perform skip with a stated reason.

- **The parse gate now models the plan the executor will actually run.** Two divergences
  between `ops_precompile.py` and `execute-json-ops.py` let an ops.json pass the gate
  (exit 0, "every Python file still parses") and leave unparseable Python on disk; both were
  reproduced end to end against the real executor, and both were reachable past an APPROVED
  validator run on a default zero-dependency install.

  - **One path identity.** The gate keyed its accumulators on the raw `op['path']` while the
    executor keys on `os.path.relpath`, so `x.py` and `./x.py` were two files to the gate and
    one to the writer. The gate now uses the executor's own function. One file reached under
    two names through a *symlink* is refused outright rather than modelled, because the
    executor's atomic `os.replace` write replaces the link instead of following it and no
    lexical key can represent that.
  - **One normaliser.** `normalize_config` discards `files` whenever `operations` is present;
    the gate applied both. The executor now hands the gate the config it has already
    normalised, so there is one normaliser on the execution path, and the standalone CLI's
    conversion is pinned against the executor's.

  Also: the `BREAK` line names the interpreter grammar it judged with (on the 3.9 floor a
  valid `match` statement is reported as invalid syntax, and there is no stdlib way to parse
  a newer grammar); the `PRE` line no longer claims the edits in the plan are innocent of a
  pre-existing break, which it cannot know; `delete` is modelled only on a literal `true`, as
  the executor requires; a `run_command` in the config is reported as unmodelled; and the
  executor's "fail closed on any checker fault" branch is now pinned by a test that made it
  a crashing checker.

- **The ops pipeline now gates on what an edit LEAVES, not only on what it matches.**
  Approval, identity and drift all gate on intent; none of them proved the text coming out
  the other side is text Python can still read. `ops_precompile.py` applies every edit in
  memory, in the executor's own action precedence, and refuses the run if a touched `.py`
  would no longer parse or would newly shadow a module-level import. It runs in `--dry-run`
  as well as execute, and fails closed if the checker is missing or crashes.
  `--no-parse-check` is the single break-glass, for repairing the checker itself.

  Two ordering rules are part of the gate, not afterthoughts, and both are pinned in both
  directions:

  - **A precise verdict outranks a symptom.** A missing or ambiguous `find` anchor is
    reported by the gate but not refused by it, because `execute_code_edit` already fails
    closed on both and names *which* operation failed (`ambiguous-pattern`). Refusing at the
    gate would replace `Pattern appears N times (ambiguous match)` with the generic
    `parse-gate: result does not parse` and flatten `operations` to `[]`.
  - **The gate is differential.** It refuses breakage a plan *causes*, not breakage it
    *inherits*. An absolute check would make an already-unparseable file uneditable through
    the engine unless one plan happened to fix the whole file — so the Iron Law path could
    not be used to repair a syntax error, which is exactly when it is most wanted.
  - **A miss names its own file as data.** The set of files whose parse verdict is withheld
    is built from the path each miss carries, not by re-splitting a rendered `path: reason`
    line on its first colon. A colon is legal in a filename on macOS and Linux, and the
    split recovered the wrong key from one -- withholding the verdict for a *different*
    file of that name, which this same plan broke, and passing the run. Measured in both
    directions.
- **On a source checkout, `ck --version` and `ck doctor` reported a stale version.** Version
  resolution preferred `importlib.metadata`, which an editable install (`pip install -e .`)
  freezes at install time, while `install.sh` derives the SOURCE version and stamps it into
  each project's `.claudekit-manifest.json`. `ck doctor`'s install-drift check compares the
  two, so after a version bump a freshly installed project was reported as DRIFTED until
  someone re-ran pip — measured here as source 3.2.0 vs reported 3.1.0, and 7 failures in
  `tests/test_doctor_gate.py` that CI never saw because CI installs fresh. Precedence now
  lives in one place (`claudekit/_version.py`): a source checkout reports its own
  `pyproject.toml`, detected by the `src/claudekit/` layout plus a `name = "claude-kit"`
  check, so a vendored or wheel-installed copy is unaffected and installed packages take the
  same metadata path as before. The two hand-bumped `"x.y.z"` fallback literals in
  `claudekit/__init__.py` and `claudekit/cli/main.py` are gone — `pyproject.toml` is now the
  only hand-maintained version site, closing the class that left `cli/main.py` two releases
  stale through 3.0.0.

### Changed

- **The PyPI distribution name is now `claudekit-agents`** (was `claude-kit`). PyPI
  refused `claude-kit` as confusable with an existing, unrelated project named
  `claudekit`: PyPI ignores separators when it tests names for similarity, so
  `claude-kit` collapses onto `claudekit`. That refusal has blocked every release
  this project has attempted.
- **`pip install claude-kit` was never a working command.** No release was ever
  published under that name, so nobody is installed from it and there is nothing to
  migrate. The install line is now `pip install claudekit-agents`.
- **Nothing else moves.** The import package stays `claudekit`, the console scripts
  stay `claudekit` and `ck`, and the GitHub repository stays
  `OmarMokhtar-Saad/claudekit`.
- Version bumped to 3.2.1 because v3.2.0 is already tagged and released, and a built
  wheel embeds its distribution name, so the rename cannot ship under that tag.

## [3.2.0] — 2026-09-07

- **Upgrade note for kitted projects.** This release adds the `ck doctor` install-drift
  check below, and it fires on the release itself: every project whose
  `.claudekit-manifest.json` was written by 3.1.0 is now one minor behind the running
  package, so `ck doctor --strict` reports `Install version drift` (readiness 98/100,
  exit 1) until the project is refreshed with `ck update` or a re-run of `install.sh`.
  That is the check working, not a regression; patch-level drift is deliberately
  routed around the strict gate.
- **`restore-backup.py --list` ordered backups by plan name, not by time.** `list_backups`
  sorted directory names in reverse, under a comment asserting that a lexicographic sort
  over `<plan>-<YYYYmmdd>-<HHMMSS>-<micros>` is a chronological one. It orders by plan slug
  first: measured on 101 real backups, `--list` announced "most recent first" and printed
  `reflection-receipt-...-110635` above `claude-md-floor-trim3-...-175126`, six hours newer.
  Anyone reaching for the latest backup to restore got the alphabetically-last plan.
  Ordering now reads the `timestamp` inside each manifest, with name order as the tie-break.
- **`--list` reports the whole manifest, and `--list --json` makes it machine-readable.**
  Each row now carries the plan slug, modified and created file counts, and whether
  `post_state` was stamped -- an unstamped backup being a run that died mid-flight. The
  manifests already held the execution history; nothing could read it. `--json` exists so
  the queued-ops and archive gates can consult that data instead of hand-kept README rows.

- **Tier degradation is data, not folklore.** "On limits, degrade one tier, never stop"
  lived only as prose in CLAUDE.md while escalation was already structured
  (`escalate_to`/`escalate_when`). Each `capability_tiers` entry in
  `.claude/model-policy.json` now carries `degrade_to` (most-capable -> balanced ->
  fast -> null), and `scripts/gen-model-policy.py` fails closed on a target that names
  an unknown tier or on a chain that cycles instead of terminating. Agent frontmatter
  is untouched.
- **`ck doctor` reports install-vs-kit version drift.** The install manifest has always
  recorded the version a project was installed from; doctor now compares it to the
  version of the `claudekit` package running the command. Severity is semver-aware so
  that a gate stays meaningful: a major/minor gap warns (and so reddens `--strict`) with
  a reinstall hint, a patch-only gap prints one informational line that affects neither
  the readiness score nor `--strict`, and a missing, ejected or unparseable recorded
  version is reported as a skip.

- **Agents now learn from the project, and the learning loop finally writes something.**
  Seven agents (`code-reviewer`, `debugger`, `explore`, `verifier`, `security-scanner`,
  `planner`, `reviewer`) carry `memory: project`, so Claude Code auto-loads
  `.claude/agent-memory/<agent>/MEMORY.md` into their system prompt; those files are
  committed and reviewed like code, and `.claude/agent-memory-local/` is gitignored.
  The issue ledger's write path is reachable at last: an accepted reflection receipt now
  opens a finding automatically (sanitized fields only, no-op when the repo has no
  `.claude/knowledge/issues/`), where before `record --verified` was gated on a Verifier
  PASS that never auto-runs — measured across 15 kitted repos, the ledger held **0**
  entries. Findings are retired by **evidence**, not by a clock: `open --evidence <path>`
  stamps each cited file's sha256 and `prune --apply --supersede` archives an open finding
  only when every cited file has changed or gone (`--ttl-days`, default 90, is the fallback
  for findings citing no evidence); plain `prune` is unchanged and still never retires an
  unfixed finding. SessionStart prints up to 5 open findings plus your **fresh**
  `ck memory` entries, capped at ~600 tokens and withheld unless the text passes
  `prompt-injection-scanner.sh`. Three or more findings sharing signature tokens produce a
  **proposal** in `.claude/knowledge/proposals/` (gitignored until you promote one) — never
  a skill, because writing one without your approval would break hard rule 5.
  `skillListingBudgetFraction` is now `0.03`: the `description` + `when_to_use` text of all
  80 skills and 57 commands measures **16,198 chars ≈ 4,050 tokens**, against Claude Code's
  documented 0.01 default of 2,000 tokens — roughly double the budget, so descriptions were
  being silently dropped. See `docs/LEARNING_LOOP.md`.

- **The reflection demand states the field set and the text budget.** Filing a receipt
  against the newly self-describing demand still cost three refusal rounds -- an unknown
  field, the 240-character single-line cap, and the path/credential shape rule -- because
  each of those lived only in the validator. `RECEIPT_FIELDS`, `RECEIPT_OPTIONAL_FIELDS`
  and `_SAFE_TEXT_MAX` are now one table read by both the demand and the validator, and
  both demand branches print the optional-field list, the character budget and the
  prose-only rule.
- **Dependency backlog cleared, and six of the eleven Dependabot PRs were wrong to merge.**
  Dependabot proposed raising `pytest` to 9.1.1, `jsonschema` to 4.26.0 and `setuptools` to
  84.0.0 (PRs #6, #12, #15, #17, #18, #19). All three of those releases declare
  `requires_python >= 3.10`, while `pyproject.toml` declares `requires-python = ">=3.9"` and
  the CI matrix runs a 3.9 leg -- each merge would have broken it. Resolving
  `tests/requirements.in` on python3.9 returns the versions already in the lock, so the lock
  was correct and only the floors were being pushed. `tests/requirements.in` now carries
  `<9`, `<4.26` and `<84` caps with a comment saying the caps ARE the 3.9 floor and to lift
  them in the same change that drops 3.9. The five GitHub Actions bumps were legitimate and
  are applied: 27 SHA pins across three workflows moved to `actions/checkout` v7.0.1,
  `actions/setup-python` v7.0.0, `actions/upload-artifact` v7.0.1,
  `pypa/gh-action-pypi-publish` v1.14.2 and `softprops/action-gh-release` v3.0.2, each
  resolved from its tag and annotated-tag-dereferenced to a commit SHA.

- **The reflection receipt demand is self-describing.** A session on 2026-09-05 needed
  four Write+run cycles to clear one checkpoint: the demand said
  `inbox-<session-key>.json` without saying the key is a hash of the session id, and the
  validator refused three triggers in a row without ever naming the one the pending
  checkpoint required. The Stop/PreToolUse demand now prints the exact inbox path, the
  exact `--session-id`, the exact `trigger` and `failureFingerprints` this checkpoint
  requires and the `durableDisposition` enum, and every validator refusal names the
  expected value. It also says what to do when a `/goal` is set and the remaining step is
  human-only (`/goal clear`) -- that loop is Claude Code's, not the kit's, and
  `reflection-gate` already honours `stop_hook_active`.

### Added

- **`concurrency-guard.py` -- tree-wide git is blocked when sessions share a tree.**
  Several Claude sessions (and two accounts) on one working tree share one `.git/index`,
  so a `git add -A` in one session stages and commits another session's half-written
  files, and a `reset --hard` deletes them. It cost real work twice in one project.
  PreToolUse/Bash, tier `blocking`: denies `add`/`stage` with `-A|-u|--all` or a
  tree-wide pathspec, `commit -a` in any flag position, `reset --hard|--merge|--keep`
  and bare `reset` (which unstages every path another session staged),
  `checkout|restore|switch` with a tree-wide pathspec, `checkout -f`/`switch -f`,
  `clean -f*`, unscoped `stash`/`stash push`, `rm .` and `worktree remove --force`,
  each with the scoped alternative on stderr. Scoped and RESTORATIVE forms stay
  allowed -- `git add -A -- src/`, `git add -- -A`, `git stash push src/a.py`, and
  `stash apply|pop|drop`, because blocking `pop` would cause the very loss the hook
  exists to prevent.
  Tokenises with `shlex` rather than matching regexes over command text. Two
  adversarial review rounds each rejected a version of this hook, and both CRITICAL
  findings were the same shape -- a pattern that looked right but was never reached.
  Round 1 (regex shell hook): an unanchored `\.` blocked `git add .ai/x.md`, so the
  guard denied the exact remediation it prescribes, while `git commit -m x -a`,
  `git checkout HEAD -- .`, `git -C <dir> add -A`, `git add -u` and `git rm -r .` all
  leaked. Round 2 (Python): `shlex` keeps the newline in its whitespace set, so the
  `"\n"` separator entry was dead code and every line after the first was discarded --
  `git status\ngit add -A` was allowed, i.e. the guard was inert for the commonest
  shape a session writes. Unquoted newlines are now substituted before tokenising and
  heredoc bodies stripped as data. Round 2 also caught `git stage` (git's own synonym
  for `add`), `git switch -f`, `bash -lc`, and a false positive on the scoped
  `git stash push <path>`.
  `minimal` is advisory rather than off, so the decision is still recorded as
  `WOULD-BLOCK` in the tree that develops under `minimal`; only the subcommand and
  rule id are logged, never the command text. `CK_ALLOW_BROAD_GIT=1` downgrades to a
  logged warning for a deliberate solo session -- an env var, not a command flag, so
  the turn writing the command cannot exempt itself.
  A denylist speed bump, not a sandbox: the isolation that actually holds is one git
  worktree per session, which `tests/test_concurrency_guard.py` proves both ways -- a
  shared tree loses the work, separate worktrees keep both changes through the merge.
  THREE adversarial review rounds each rejected a version of this hook, every time
  for the same class: a pre-tokenisation text transform that silently dropped
  commands, so the guard failed OPEN while documented as fail-closed. Round 3 found
  `git add -A >/dev/null 2>&1` allowed (redirection read as a scoping pathspec), a
  `#` comment discarding the rest of the script, and a quoted `<<` inventing a
  heredoc marker that ate the remainder. Rather than patch the three, the layer was
  replaced by one quote-aware pass that reports whether it understood the text -- and
  a command it cannot read is DENIED. The class is now closed mechanically: the suite
  cross-products every representative blocked command with 21 ordinary shell
  decorations (redirections, comments, heredocs, here-strings, line continuations,
  `eval`, `bash -lc`, grouping, chains) and asserts the block survives each, because
  each historical CRITICAL was exactly one such decoration. Tests parametrise over
  the hook's own constants with subset canaries, after a hand-copied list was found
  to have already drifted from the source.
  A FOURTH round found the argv layer wrong where the text layer was right: a value
  fused to a short option was scanned as a flag cluster, so `git commit -m"refactor"`
  was denied as `commit -a` and `git checkout -bfeature` as `checkout -f` -- ordinary
  work blocked by the letters in its own message. Option arguments are now cut per
  subcommand before any cluster scan, process substitution no longer reads as a
  scoping pathspec, and the round-3 `git stash push -m wip` fix is bound by tests
  after a mutation proved it was not.
  A FIFTH round found no blocking defect but two more unbound paths, and the fix for
  those is structural: the mutation record is now an executable gate
  (`TestTheMutationRecordIsExecutable`) rather than a paragraph. Turning it into a test
  immediately falsified it — two lines this project had documented as
  "REDUNDANT-BY-DESIGN, reverting changes nothing observable" each flip
  `echo file#1.txt; git add -A` from a block to an allow. Round 5 also fixed a real
  leak (`git add ':(top,glob)'` stages the whole tree; magic pathspec signatures are
  now parsed to their closing paren instead of prefix-matched), made a closing `)` end
  the command it wraps, and closed the last fail-open payload path (a `command` field
  that is present but not a string).
  A SIXTH round found two more fail-opens, both in ordinary usage rather than
  obfuscation. `shlex` fuses a run of punctuation, so a closing group arrives GLUED to
  the separator after it (`);`, `)&&`, `))`) and the whole token classified as "not an
  operator": the separator was lost and the next command merged into the previous
  segment, so `(echo x); git add -A`, `x=$(date); git add -A` and an arithmetic
  expansion above `git add -A` were all allowed. Closing groups are now peeled off
  before classification. And a NEGATIVE pathspec was read as narrowing when it means
  the opposite -- `git add -A ':!node_modules'` stages the whole tree (verified against
  git) and exited 0; only positive pathspecs scope a command now, and `git commit --`
  with a tree-wide pathspec is blocked like `commit -a`. The mutation table gained the
  five entries round 6 found surviving, and the doc no longer claims nothing survives:
  it claims only that the listed lines are bound.
  A SEVENTH round found no blocking defect and two more fail-opens of the same shape as
  round 6's: `git reset -- .` empties the shared index exactly as bare `git reset` does
  (verified against git) but the reset rule never consulted the pathspec, and a
  wrapper's OWN option (`sudo -u me git add -A`, `nice -n 10 ...`) became the command
  word so the git call behind it was dropped -- the bare `sudo git add -A` form was
  tested, the flagged form was not. Both fixed. That "one subcommand's pathspec rule was
  updated and its siblings were not" had now happened three rounds running, so the
  parallel is asserted mechanically: `TestTheDashDashFormAgreesWithTheBareForm`
  parametrises every ruled subcommand against every shipped tree-wide pathspec, in both
  directions. Round 7 also made a dry run explicitly allowed for `add` and `commit` --
  denying the safe preview of the command the hook teaches you to avoid is the same
  false-positive class that produced round 4's rejection.
  An EIGHTH round returned the first APPROVED verdict, and it still carried a MAJOR:
  `git reset HEAD src/a.py` -- the classic unstage-one-file, scoped in real git -- was
  denied, while the blocked table told the reader a non-tree-wide pathspec is allowed.
  `reset` now reads its operand pathspecs when a revision precedes them, and a single
  ambiguous operand stays a revision so `git reset main` cannot leak. Also fixed: `rm`
  gained the dry-run exemption every other ruled subcommand already had, and the stash
  restorative list became an ALLOWLIST that actually lifts a default deny -- it had been
  dead code sitting in front of a denylist, credited by the doc with a protection it did
  not provide. Honest status after eight rounds: the guard has passed one review, and
  every round so far has found something.
  A NINTH round rejected it again, and its CRITICAL was inside round 8's own fix:
  `git reset . src/a.py` dropped the tree-wide first operand as "the revision" and
  emptied the shared index while exiting 0 -- appending any second token to a denied
  command turned it into an allow. A tree-wide first operand is now kept in the pathspec
  set. Round 9 also found `eval git add -A` unseen (bash concatenates eval's arguments;
  only the fully quoted form had ever been tested), `git add -p .` denied although `-p`
  confirms every hunk with a human, and an unknown stash verb carrying a pathspec
  walking past the default deny. The deletion half of the constants ratchet is closed
  too: a frozen copy of every shipped collection is compared for equality, because
  removing a member used to remove its own test case -- six members were deletable with
  the suite green.
  A TENTH round found no mis-verdict that ships, and one gap worth the round: the
  `TREE_WIDE_MAGIC` prefix loop -- the only thing blocking `git add ':/*'`, which stages
  the whole tree from a subdirectory -- could be deleted with all 950 tests green,
  because the two parametrisations over that constant covered only the cases the loop
  does NOT decide. Freezing a collection's membership says nothing about whether each
  member's behaviour is proven by the code path you think. Also bound: `--merge` and
  `--keep` were each removable from the destructive-reset rule, since the command still
  blocked and only the remediation text changed -- which the exit-code mutation table
  cannot express, so that limit is now stated in the doc and covered by a remediation
  assertion. One dead line deleted rather than left to read as load-bearing.
  An ELEVENTH round found the series' worst leak in its most ordinary spelling:
  `git commit -m wip .` commits every modified tracked file in the shared tree
  (verified against git) and exited 0, because the commit branch discarded ALL operands
  as "the message" and only `git commit -- .` blocked. The message operand is now
  consumed and the rest read as pathspecs, the way the `stash push` branch already did.
  Two more fail-opens: git's wildmatch grammar beat the enumerated tree-wide list
  (`./*`, `?*`, `*?`, `[a-z.]*` each stage everything), so tree-wideness is now decided
  structurally -- a first path component carrying `*`, `?` or `[` reaches the whole tree,
  while `src/*` stays scoped; and a shell function DEFINITION swallowed its body,
  because `()` is a single token the closing-group peel could not touch, so
  `stage() { git add -A; }` exited 0.
  A TWELFTH round approved it with no blocking finding, and its MAJOR was the new
  structural rule over-firing: `[` was in the widening-metacharacter set, so
  `git add 'notes[1].md'` -- a scoped stage of a real tracked file, and one fleet repo
  has three such names under `.run/` -- was denied with a remediation that told the user
  to do what they had just done. A bracket expression matches exactly one character and
  cannot widen a match, so `[` is out; `*` and `?` stay, and the residual `?` filename
  is named. The mirror-image gap closed with it: a leading run of `../` is normalised
  like `./`, so `git add ../..` (which stages the whole tree from a subdirectory) blocks
  like `git add ..`.
  A THIRTEENTH round found two more false positives of the same family and no blocking
  defect. `git add ':(literal)what?.txt'` was denied although `:(literal)` turns
  wildmatch off and git stages exactly that one file -- and that signature is the escape
  the residuals offer for a literal `?` in a filename, so the workaround was blocked
  too; the `:(...)` branch now reads its keywords before the structural rule runs.
  `git commit -p .` was denied while every listed sibling's `-p .` was allowed, though
  the doc already claimed the exemption covered "every subcommand that has one".
  Two smaller ones: `.` and `..` components are now collapsed lexically, so the
  interior form `a/../..` blocks like `..` (it stages the whole tree from a
  subdirectory), and `git worktree add -f` is bound by a test so the `remove`-only
  operand guard cannot be dropped unnoticed.
  A FOURTEENTH round found round 13's own new branch failing OPEN: `:(literal)` was
  given a membership-only test, which skipped the dot collapse, so
  `git commit -m wip ':(literal)a/../..'` committed every modified tracked file from a
  subdirectory (verified) and exited 0 across every ruled subcommand -- while the
  identical path blocked without the signature, and with `:(glob)` instead. That
  signature suppresses PATTERN matching, never path resolution. The fix is structural
  rather than another branch: `is_tree_wide_token` takes a `wildmatch` flag and every
  keyword path calls that ONE normaliser, so a future keyword cannot opt out of
  normalisation by carrying its own copy of the rule.
  A FIFTEENTH round found round 11's leak in a THIRD spelling, and the most ordinary one
  yet: an option's SEPARATE value was read as a scoping pathspec, and the
  scoped-pathspec early return then fired before the flag rule was reached. Only `-m`
  had ever been modelled, so `git commit -am wip --author 'Claude
  <noreply@anthropic.com>'` -- the attribution this project mandates on every AI commit
  -- committed both sessions' files and exited 0, as did `git add -A --chmod +x`,
  `git commit . -m wip` (the operand list was read by COUNT, not POSITION, so a
  pathspec BEFORE `-m` was dropped as "the message") and
  `git rm -r --pathspec-from-file=list.txt`, which deleted every tracked file because
  the fused spelling left the pathspec list empty and no rule fired at all. All four
  verified against real git. The fix is structural rather than four patches: ONE
  consumption model (`option_needs_next_token`, called from `split_args`) serves every
  subcommand and every option, `REQUIRED_VALUE_SHORT_OPTS` and
  `REQUIRED_VALUE_LONG_OPTS` carry the per-subcommand tables with every member
  confirmed against git, `commit` now tests `--all` BEFORE any pathspec can look
  scoping (git itself refuses a pathspec with `-a`), and a file-supplied pathspec list
  is treated as tree-wide -- fail closed. `-S`/`-u` stay excluded because git's own
  value for them is optional, so their next token really is a pathspec. Also fixed: an
  arithmetic shift (`echo $((1<<2))`) read as a heredoc marker, which denied a
  read-only `git log` script.
  A SIXTEENTH round found a BLOCKING leak in a dimension the previous fifteen never
  probed: every long-option denial was EXACT-match, while git resolves any UNAMBIGUOUS
  PREFIX of a long option. Dropping three characters restored round 15's leak in full --
  `git add --al` staged the whole tree, `git add --up` staged every tracked
  modification, `git checkout --fo` destroyed another session's edit, `git clean --fo`
  deleted untracked work, `git worktree remove --forc` removed a dirty worktree, and
  `git rm -r --pathspec-fr=list.txt` deleted every tracked file. All verified against
  real git, all exit 0, and none of them obfuscation: these are spellings git documents
  as supported. `has_flag` now matches a denial by prefix and takes `exact=True` for the
  EXEMPTIONS, which stay equality tests -- prefix-matching an allowlist is the fail-OPEN
  direction. The default polarity is the fail-closed one, so a denial added later is
  abbreviation-proof without the author thinking about it. Bound off the rule table
  rather than a case list: the shipped hook is scanned for the long names each rule
  carries and every abbreviation length is generated, so a name added without its cases
  cannot pass. `EXPECTED_CONSTANTS` could never have caught this -- it freezes each
  rule's MEMBERS and says nothing about its MATCHING SEMANTICS.
  Two further leaks were found while fixing that one, both at the point where the new
  abbreviation rule meets round 15's value consumption, and both verified against real
  git: an ABBREVIATED value-taking option's value stayed an operand and scoped the
  command (`git add -A --chm +x` staged both sessions' files, `git stash push --mes wip`
  stashed the whole tree), and a value that LOOKS like an option was consumed anyway, so
  `git commit --d -a` swallowed the `-a` and dropped the `--all` denial -- a rule round
  15 wrote into a docstring and did not implement. `option_needs_next_token` now matches
  long options through the same `matches_long` the denials use, so there is one matcher
  rather than two that can disagree.
  A SEVENTEENTH round then found a BLOCKING leak inside that fix, in the half that was
  reasoned about instead of executed. An option-looking value was left in `flags` on the
  written reasoning that doing so "can only ADD a denial, never lift one" -- but `flags`
  is the same list the EXEMPTIONS are read from, so the command line could inject one:
  `git commit -a -m --dry-run` committed BOTH sessions' files, `git clean -f -e -n`
  deleted both sessions' untracked files, and `git stash push -m --patch` stashed the
  whole shared tree, all exit 0, all verified against real git. A consumed value now
  reaches NEITHER list. The cost -- an option-looking token behind a value-taking option
  is dropped, so `git commit --d -a` exits 0 -- is bounded and the bound is TESTED, not
  assumed: a test asserts against real git that every such command is refused, and fails
  loudly if a future git accepts one. A tree-wide pathspec is unaffected
  (`git commit -m -a .` still blocks). Three consecutive rounds found the same two lines
  wrong from three directions: the value as a pathspec, its option name abbreviated, and
  the value as a flag.
  An EIGHTEENTH round found two more BLOCKING leaks, both OUTSIDE those lines.
  (1) `git add -e`/`--edit` and `-i`/`--interactive` with no pathspec open the TREE-WIDE
  diff -- `-u` semantics by another name -- so `GIT_EDITOR=true git add -e` staged
  another session's file at exit 0; `--edit` appeared nowhere in the hook, the doc or
  the suite. That is the fourth instance of "a legal git spelling the denylist does not
  enumerate". (2) The `--patch` exemption was honoured with stdin fed from the command
  line, so `yes | git commit -p -m wip .` committed BOTH sessions' files and
  `yes | git checkout -p .` destroyed another session's edit -- an exemption whose whole
  justification is that a human confirms every hunk, resting on an assumption the hook
  never checked. `split_segments` now carries one stdin-fed bit per segment (the right
  operand of a `|`, or a `<`/`<<<` redirection) and the exemption is refused when it is
  set; the hook was already looking at that evidence and discarding it. Also: the
  value-option tables are now driven from git's own `-h` output, closing the
  MISSING-member direction that nothing had bound -- and the first draft of that test
  asserted zero options while passing, so it carries an anti-vacuity floor.
  A NINETEENTH round found two more BLOCKING leaks. (1) The round-18 stdin-fed bit was
  reset to False by grouping tokens and by non-pipe separators, so the fix vanished the
  moment the command was wrapped: `yes | (git checkout -p .)` destroyed another
  session's in-flight edit and `yes | { git commit -p -m wip .; }` committed both
  sessions' files, both exit 0, while the unwrapped spellings blocked. Grouping never
  changes stdin, so the bit is now inherited. (2) `strip_git_globals` stopped at the
  first token it did not recognise, making that OPTION the subcommand -- so one
  documented global disarmed add, commit, reset, checkout, clean and stash at once
  (`git --no-lazy-fetch add -A` staged both sessions' files;
  `git --no-literal-pathspecs reset --hard` destroyed a session's edit;
  `git --attr-source=HEAD clean -fd` deleted its untracked file). Rather than
  hand-adding the four missing members -- which would have been the fifth patch in that
  class -- an unknown pre-subcommand option now fails CLOSED. A new test asks git
  whether each listed global is real, and caught two the fix had invented.
  A TWENTIETH round: probing round 19's own fix surfaced a third spelling of the
  stdin-fed class. `punctuation_chars` fuses a run of operator characters, so a heredoc
  arrives glued to the separator behind it -- `git add -p . <<EOF` becomes one token
  `<<;` -- which classified whole read as a SEPARATOR, losing the redirection meaning.
  `git add -p . <<EOF ... EOF` therefore staged BOTH sessions' files at exit 0 while the
  identical `<<<` and `<` spellings blocked (verified against git). The stdin bit is now
  recorded for any token containing `<` before that token is classified; an output
  redirection still leaves the exemption intact.
  A second round-20 pass returned FOUR BLOCKING findings and a MAJOR, the largest of
  the series. (1) `git clean -i`/`--interactive` deletes another session's untracked
  files with no `-f` -- it satisfies git's requireForce exactly as `-f` does (verified,
  both files gone at rc 0); round 18 had denied `git add -i` and left `clean`'s
  identical flag, the sixth "one site updated, its sibling missed". (2)
  `git commit --interactive` runs the same interactive-add loop and then COMMITS: both
  sessions' files landed in one commit at rc 0. (3) A redirection attached to a GROUP
  feeds every command inside it, but the closer had already begun a new segment, so
  `{ git checkout -p .; } < ans` destroyed both sessions' in-flight edits unattended;
  since the redirection can also hang off a loop (`done < f`), an input redirection
  anywhere in the command text now marks every segment. (4) A DOUBLE-QUOTED command
  substitution was copied verbatim as quoted data, so `echo "$(git add -A)"` staged
  both sessions' paths and `x="$(git checkout -f)"` discarded a session's work, both at
  exit 0 -- the commonest scripted capture spelling there is, while the doc claimed the
  `$(...)` class was closed. And the MAJOR was mine: round 19's fail-closed inversion
  denied `git --version`, `-v`, `--help`, `-h` and `--man-path`, which all run at rc 0,
  and the doc justified it with a sentence execution refutes.
  A TWENTY-FIRST round found two more BLOCKING and a MAJOR. (1) `arith_depth` was
  raised only by the UNQUOTED `$((` branch, and round 20's `$(` lift matched `$((`
  first, so a `<<` inside `x="$((1<<2))"` or inside the bare arithmetic command
  `(( 1 << 2 ))` was read as a HEREDOC whose invented marker swallowed every following
  command with `confident` still True -- `x="$((1<<2))"` then `git add -A` staged both
  sessions' files at exit 0 (verified). That is the fail-open shape this layer exists to
  prevent, inside the previous round's fix. An unconsumed heredoc marker now fails
  closed too. (2) `-c` carries config that decides what a command MEANS, and
  `strip_git_globals` discarded the value: `git -c clean.requireForce=false clean -d`
  deleted another session's untracked file and a subdirectory at rc 0, and
  `git -c alias.st='add -A' st` staged both sessions' files. `alias.*` and
  `clean.requireForce` now fail closed in every spelling. (3) MAJOR: `shlex` discards
  quoting, so a quoted operator-only pathspec was classified as a redirection and the
  tree-wide token behind it was eaten as its target -- `git add '>' .` staged both
  sessions' files with a file named `>` present. Also: two round-20 lines carrying a
  verdict had no mutation entry, and `caffeinate git add -A` was invisible because the
  wrapper word was not listed.
  A TWENTY-SECOND round found four more BLOCKING, two of them inside round 21's own
  fixes. (1) The FUSED `--config-env=key=value` spelling skipped the opacity test the
  separate form had, restoring both of round 21's leaks for the cost of one `=`
  (verified: the alias form staged both sessions' files, the `clean.requireForce` form
  deleted both untracked files). (2) `include.path` and `includeIf.*` pull in a config
  FILE, so an alias arrives one indirection further out and was not opaque. (3) Round
  21's sentinel covered only the QUOTED operator-only pathspec, so the ESCAPED spelling
  still had its `>` classified as a redirection whose target-skip ate the tree-wide
  token: `git checkout \> .` destroyed both sessions' in-flight edits at rc 0. (4) A
  shell wrapper reads STDIN as a script, while `preprocess` strips heredoc bodies as
  data -- so `sh <<'EOF' git reset --hard EOF` destroyed both sessions' edits and
  `bash <<< 'git add -A'` staged both, at rc 0, while only the `-c` spelling was ever
  unwrapped; that now fails closed. The "one site updated, its sibling missed" class
  reached eight instances and finally has a mechanical check: parity across spellings is
  asserted off the shipped collections, because the two existing parametrisations each
  covered exactly one spelling, which is why 1731 tests saw neither leak. Also removed
  an unreachable duplicate branch, and marked the sentinel strip REDUNDANT-BY-DESIGN
  rather than leaving a verdict-neutral line reading as load-bearing.
  A TWENTY-THIRD round found three more BLOCKING, two inside rounds 20 and 22's own
  fixes, all three in the pre-tokenisation layer. (1) Round 22's escaped-operator fix
  emitted a closing `"` while already INSIDE double quotes, severing the command line so
  that every token after it was dropped: `git commit -m "wip\;x" -a` committed BOTH
  sessions' files, `git clean -e "a\;b" -fd` deleted both sessions' untracked files, and
  so did the attribution spelling this project mandates on every AI commit. Inside
  quotes shlex already keeps the character literal, so no surgery is needed there.
  (2) Round 20's double-quoted `$(...)` lift spliced `;` into the OUTER command, so
  `git commit -m "release $(cat VERSION)" -a` lost its `-a` and committed both sessions'
  files; substitution bodies are now EXTRACTED and re-read recursively instead, leaving
  the outer token stream untouched. (3) `help.autocorrect` is a `-c` key that decides
  which subcommand git runs -- `git -c help.autocorrect=immediate addd -A` really
  executed `add -A`. Also fixed: an EMPTY argument was swallowed by the grouping branch
  and started a new segment (dropping the flag behind it), and the round-22 wrapper
  denial was gated on the text-wide stdin bit, which refused every ordinary piped-into
  wrapper -- it now fires only when the wrapper has no script to read at all.
  A TWENTY-FOURTH round: probing that very fix showed `bash -s` reads its script from
  STDIN, so an operand after `-s` is a positional parameter rather than a script file --
  `bash -s file <<EOF / git add -A / EOF` staged both sessions' files at rc 0. `sh --
  file` is not the same case and was verified to run the file instead.
  The round-24 review then returned FIVE BLOCKING, all one class -- a construct making
  the token behind it vanish: (1) round 23's substitution extraction was gated on double
  quotes, so `git commit -m $(cat VERSION) -a` and `git commit -m $((1)) -a` committed
  both sessions' files and `git clean -e $(cat p) -fd` deleted both sessions' untracked
  files; (2) the quoted-word sentinel omitted `(){}`, so `git commit -m ")" -a` was
  peeled as a real closer; (3) a bare `}` argument was peeled likewise; (4) a line
  continuation became a space where bash deletes it, so `git reset HEA\<nl>D` emptied
  the shared index; (5) `${x:-a;b}` had no extent and its `;` separated the command.
  Every expansion is now one opaque placeholder word read to its matching closer, in
  every quote state, with command bodies lifted out and analysed -- one mechanism
  replacing five, `arith_depth` removed. The metamorphic ratchet, which the reviewer
  showed was scoped to quoted words and blind to all five, now carries the unquoted
  constructs and found a sixth leak (process substitution `<(...)`) on its first run.
  A TWENTY-FIFTH round found three more BLOCKING: a bare `{`/`{}` argument treated as a
  group opener (`git commit -m { -a` committed both sessions' files); round 24's bare-`}`
  fix gated on no group being open, so `{ git commit -m } -a; }` undid it; and `>|` read
  as a pipe rather than the noclobber redirection it is, severing the command. Braces
  are now decided by POSITION -- reserved words only where bash treats them as such --
  and a redirection-character run without a separator is one redirection operator. The
  doc's claim that a bash round-trip invariant "now exists" was false and is corrected:
  the ratchet is enumerative.
  A TWENTY-SIXTH round found two more BLOCKING: process substitution glued to a word
  (`git commit -m x<(echo y) -a`) was not lifted because the lift was gated on a token
  boundary bash does not require, and a shell wrapper's own option VALUE (`bash -O
  extglob`) was counted as a script file, skipping the fail-closed rule for a script
  arriving on stdin -- `bash -O extglob <<< "git checkout -f"` destroyed both sessions'
  in-flight edits. Both verified against bash and git; both fixed and bound. Probing
  round 26's own redirection work also found that a heredoc's consumed marker left the
  `<<` token skipping the next REAL argument, so `git commit -m x <<EOF -a` committed
  both sessions' files; a placeholder now stands in for the marker.
  After twenty-six rounds without convergence, the bash ROUND-TRIP INVARIANT two
  reviewers had asked for was built instead of a twenty-seventh round:
  `TestBashIsTheOracleForWhatReachesGit` runs ~1000 corpus commands under real bash with a
  recording stub `git`, and asserts that whenever the hook allows a command, every word
  bash actually handed git reached the hook (flags only when the text contains an
  expansion). It is proven to bind by re-introducing three closed leaks, and the shipped
  hook passes it. This is the check that would have caught the last eleven leaks with
  nobody enumerating a spelling first.
  Round 27's review then found the oracle was one-directional: `git add {,} -A` reached
  git as `add -A` (an empty brace expansion yields no words under bash) while the hook
  kept `{,}` as a scoping pathspec and allowed it -- both sessions' files staged, both
  sessions' edits stashed -- and bare `$name` was the one expansion spelling not made
  opaque. Both are placeholders now, and the oracle asserts the converse too: every
  operand the hook believes in must be a word bash actually handed git.
  A single MEASUREMENT round (28) then found positional and special parameters
  (`$1`, `"$@"`, `$!`) outside the `$name` opacity class -- unset, they expand to zero
  words, so `git add "$@" -A` staged both sessions' files -- and showed the oracle's
  converse direction detects exactly that shape while no corpus row spelled it. Fixed,
  and the spellings are in the corpus now.
  Contract, residuals and rollout in [.ai/CONCURRENCY.md](.ai/CONCURRENCY.md).

- **`/ask` + the `request-shaping` skill -- input-side request normalization.**
  Every prompt asset in the kit was output-side (`writing-plans`, `writing-skills`,
  `prompt-evaluation`, `token-optimization` all improve text we emit). Nothing normalized
  the *incoming* request, so the blast-radius tier was picked from an unstructured
  sentence and the planner re-derived scope every run. `/ask` extracts the six dimensions
  the pipeline actually routes on -- task verb, scope, constraints, success criteria,
  derived tier, evidence to read -- asks at most three questions for Blocking gaps only,
  emits a fixed Shaped Request block, then names the next command without running it.
  The skill is `disable-model-invocation: true`, so it costs the always-on context floor
  nothing. Idea adapted from the MIT-licensed `nidhinjs/prompt-master`; no code vendored,
  and its framework router, foreign-tool profiles and model-spec table were deliberately
  left out.

- **`project_graph_render.py`: the presentation layer, split out.** `render`'s mermaid and
  self-contained-HTML emitters left `project-graph.py` for a sibling module (1312 -> 1153
  lines, 204 in the new file). The dependency is one-way — the renderer imports nothing
  back — so the script decides *what* to draw and the module decides *how*. `impact` exists
  to flag exactly this kind of coupling, so leaving the two fused would have been the tool
  failing its own test.

- **`verify` / `render` / `diff` / `impact` for `project-graph.py`.** The graph was
  already an agent-emitted JSON IR with a deterministic validator behind it, but nothing
  checked the agent's *claims* against disk and nothing could draw the result. `verify`
  rejects graphs that disagree with the tree — missing nodes, dangling endpoints, and
  `extracted` edges whose source file never mentions the target (a substring falsifier:
  it catches invented edges, it does not prove real ones, and `--strict` extends it to
  `inferred`). `render` emits mermaid or a self-contained HTML page — no CDN, no network —
  and refuses to draw a graph that fails `verify` without `--allow-unverified`.
  `diff --against` reports the structural delta so a review sees the shape of a change
  rather than its text. `impact --ops <plan.ops.json>` turns "does this plan touch
  architecture?" into an exit code: 1 when a touched node is a hub/god-node, the touched
  set crosses a package boundary, or a path is absent from the graph. The planner now
  runs it and records the verdict, so reviewer routing is computed, not judged.

### Changed

- **`install.sh`'s 178-line asset-preservation heredoc is now a real module.**
  `PRESERVE_PY` held security-relevant logic -- symlink refusal, per-entry isolation,
  path containment -- inside a bash heredoc, where neither ruff nor mypy could see it
  even though both already cover `.claude/operations/scripts/`. It produced three
  shipped defects in three review rounds, and at 178 lines it also crossed the
  silent-failure scanner's join cap, leaving the rest of `install.sh` unscanned. It is
  now `.claude/operations/scripts/preserve_assets.py` with 12 direct tests, and
  `install.sh` drops from 975 to 803 lines. Behaviour is unchanged.

### Fixed

- **`validate-config-json.py --after`: validate a config against the state its
  predecessors leave.** Edits within one config were already simulated cumulatively, so a
  missing or ambiguous anchor was caught — but each config was measured against the file
  on disk, and a *sequence* was not. An anchor unique against HEAD can be duplicated or
  rewritten by an earlier config in the same run: four configs authored in parallel
  against one file each validated APPROVED and three then failed in the executor. `--after`
  projects the predecessors' edits in memory first, so the gate now agrees with the engine.
  The existence guards are projection-aware too, so a config may edit a file an earlier
  one creates.

- **`--ops` and `--against` containment now resolves symlinks.** Both readers confined
  their input with `normpath` + `startswith`, a purely textual test, so a symlink *inside*
  the project root pointing outside it passed while the error text claimed containment
  held. Both now `realpath` before the check, and hand the resolved path on to the reader
  so the target cannot be swapped between check and open. `build --input` is deliberately
  not confined — it accepts an operator-supplied file or stdin — and its contents are
  still schema-validated.

## [3.1.0] — 2026-08-29

### Fixed

- **The install manifest records the real version again.** `install.sh` hardcoded
  `VERSION="2.1.0"` and was never bumped, so every manifest written since 2.1.0 — the
  receipt `ck diff` and `ck uninstall` read for provenance — claimed a version two
  releases stale. It is now derived from `pyproject.toml`, and
  `test_single_version_source_of_truth` scans `install.sh` too, so a reintroduced literal
  fails the suite. A missing `pyproject.toml` is **not** fatal: installing from a tarball or
  a copied tree is supported, and those manifests honestly record `"unknown"` rather than
  fabricating a number. The read is anchored to the `[project]` table so a `version =` key
  in any `[tool.*]` table cannot be picked up, and an exported `VERSION` in the caller's
  environment can no longer leak into the manifest.

- **The bash differential gate no longer reports `pass` when it ran no bash.**
  `check-validator-vs-bash.py` feeds payloads the validator ALLOWS into a real bash and
  reports any reaching a shadowed dangerous command. On ubuntu-24.04 runners, where AppArmor
  restricts unprivileged user namespaces, `unshare` exists and fails — so every probe process
  died before bash started, and `markers()` returned the same empty list it returns for
  "ran, reached nothing". Handed a validator with `BLOCKLIST = set()`, the gate reported
  **338 executed, 0 findings, `pass`**. The probe now emits a liveness marker before the
  payload, a probe that never reaches it counts as `errored` rather than `executed`, and
  `process_isolation()` asks whether `unshare` works instead of assuming that present means
  permitted. **`--json` output changes:** `error_ratio` and `unverified_ratio` are new, and
  `refusal_ratio` keeps its numerator but its denominator now includes `errored`, so values
  are not comparable with those from earlier runs.

- **One unreadable file no longer abandons every other custom asset on `ck update`.** The
  preserve loop called `shutil.copy2` per entry with no isolation, and `copy2` follows
  symlinks — so a single **dangling** symlink raised out of the loop and everything the walk
  had not yet reached was left behind, reported as one line saying the files "remain in the
  backup". Measured: a scratch symlink under `plans/` cost one repo **656 custom files**,
  including its own agents and 281 files under `operations/`. Each entry is now isolated, and
  what could not be preserved is reported with a count and names. Symlinks are recreated as
  symlinks rather than dereferenced, which also stops a working link being silently flattened
  into a regular file.
- **Custom `hooks/` and `operations/` survive a pre-manifest update.** When the backup carries
  no manifest, preservation falls back to a directory list that named only
  `agents`/`commands`/`skills`, silently dropping everything else; two custom hooks were lost
  that way. The fallback now covers the directories that hold authored content — `reports/`
  stays excluded, since the kit generates it and gitignores it.

### Added

- **A tripwire for the review loop that never terminates.** `review-record.py`'s 3-round
  ceiling was documented in a comment and enforced by nothing: a plan could be rejected six
  times without any machinery saying a word (measured — AppiumLens, 2026-08-28:
  `79 -> 78 -> 72 -> 86 -> 86 -> 81` across three different concurrency mechanisms, caught
  only by a human writing a retrospective afterwards). `write` now counts *consecutive*
  rejecting rounds — using the file's existing `is_rejecting`, so an `APPROVED` scored
  below the threshold does not reset a live streak — and at three prints the trail with the
  split recommendation, plus a separate notice when the score held or rose and then fell,
  which is evidence of scope rather than sloppiness. Advisory by construction: recorded in
  the verdict JSON as `loop_advisory` and printed to stderr, and it can never change
  `write`'s exit code or withhold an approval.

### Fixed

- **A reinstall no longer overwrites the two docs it tells you to customize.**
  `local/CLAUDE.project.md` and `local/CONSTITUTION.md` were re-rendered from the language
  template on every `ck update`, replacing a project's real description and architecture
  layers with the stock text (one project's layers became
  `# TODO: Define your architecture layers here`). They are now seeded on a first install
  and preserved on every reinstall. `local/CONSTITUTION.md` also joins the partially-owned
  set, so `ck uninstall` keeps it rather than deleting it as an unchanged kit file.
- **A reinstall no longer drops the project's `security` block from `hooks/config.json`.**
  The kit owns that file's structure and auto-configures `project`, but `security` is the
  project's own command allowlist and is not regenerable; it is now merged across rather
  than replaced. Four projects in one fleet update lost allowlists of 32, 15, 5 and 1
  commands to this.

### Changed

- **The parallel-agents policy in `templates/*/CLAUDE.md` matches reality.** All eleven
  shipped a block dated 2026-08-09 calling `/xpipe` routing "MANDATORY, not advisory",
  while `xpipe.py` has resolved to `solo` on every run since XPipe was closed on
  2026-08-16. Substantial tasks now route through `/plan` -> `/review` (>=90) ->
  `/implement`, or `/coordinator`; a REVISE verdict still stops the chain, and reopening
  XPipe is documented as the deliberate act it is. Region marker bumped `v1` -> `v2`.

## [3.0.0] — 2026-08-25

### Added

- **A testing-skill trio harvested from a real adversarial pass** —
  `whitebox-invariant-testing` (build the invariant table from the SUT's own source, then
  attack each promise through harness knobs, never by editing the SUT),
  `defect-pinning` (the RED-pin protocol: a confirmed defect becomes a quarantined
  reproducing test pinned to its exact failure, re-run live on every SUT change and restored
  verbatim, with a five-state coverage map so the next pass starts from a list), and
  `ai-agent-testing` (the two-suite doctrine — a deterministic offline merge gate versus a
  live driver that must never gate, because transient provider errors make it a non-signal —
  plus the agent-invariant catalog: tool-call governance, provenance, staleness, model-echo,
  multi-entry verdicts, dependent scoping, locale/RTL). Not invented: every worked example
  comes from a pass against a production agent SDK (148 tests, 38 confirmed defects, zero
  lines changed in the SUT).
- **`prompt-evaluation`** — the exploratory prompt-iteration loop: one isolated judge per
  criterion (a compound rubric produces halo effects and you lose attribution),
  reasoning-before-verdict, position-swapped pairwise comparison, and eval sets versioned
  orthogonally to the prompt. Explicitly **not** a CI gate — `eval-harness` stays that.
  Reimplemented, not copied: the upstream method's license is unstated.

- **`java-review-checklist` and `kotlin-review-checklist`** — the per-language review
  checklists `code-reviewer` loads by file extension existed for Python and TypeScript
  only, while 9 of the 17 kitted fleet projects are Java/Maven or Kotlin/Gradle, so a
  reviewer reading a `.java` or `.kt` diff had nothing to load. Both mirror the sibling
  checklists' shape — seven dimensions with contrasting Bad/Good pairs, `## Automated
  Checks`, `## Report Format` — and both **detect the toolchain instead of assuming it**:
  SpotBugs/PMD/Checkstyle and detekt/ktlint are invoked only when the project's build file
  declares them, because invoking a plugin that is not configured produces a failure the
  reviewer then has to explain away. Java covers Optional misuse, the equals/hashCode and
  Comparable contracts, swallowed `InterruptedException`, double-checked locking without
  `volatile`, XXE-unsafe factories and `ObjectInputStream`; Kotlin covers `!!` and platform
  types, `GlobalScope`/`runBlocking`, and the classic `catch (e: Exception)` that swallows
  `CancellationException`. `code-reviewer` routes all four languages.

- **Rejection briefs: the review loop now keeps its own failures.** A plan could be
  rejected repeatedly and the repo kept no durable record of why. Measured on the live
  corpus: 80 review records, 80 APPROVED, 79 of 80 single-round — not because review
  always passes, but because only the round that passed was ever written. Reviewer prompts
  now emit the anchored verdict block on *every* round, rejections included
  (`code-reviewer` gains one for the first time, with a fixed VERDICT→DECISION/SCORE
  mapping that is a gate token, not a rubric). On the 2nd non-approving round for one ops
  slug, `review-record.py write` writes a brief to `.claude/knowledge/rejections/` plus an
  append-only `INDEX.jsonl` line, keyed by slug+round so a re-run never duplicates. Free
  text passes through `reflection.py`'s `_safe_text`/`bounded_token`, so an absolute path
  or a credential-shaped finding is digested rather than committed; the session id is
  recorded raw and deliberately, because it is a local transcript filename and a hash would
  make root-cause analysis impossible. Emission is **fail-soft by construction** — it runs
  only after the verdict is on disk, cannot alter the return code, and every sub-failure
  degrades with a note: a retro feature must never withhold an execution approval.
- **`transcript-miner.py`** — deterministic slicer that reduces a tens-of-MB session
  transcript to the verdict window, its run-up, and the tool failures around it. A script,
  not an agent: raw transcripts never enter a context window, and a missing or pruned
  transcript is exit 3 (normal), never an error.
- **`/flow-retro` + the `flow-analyst` agent** — on-demand, ExpeL-shaped retrospective over
  accumulated briefs: ODC classification, root cause across weak-plan / miscalibrated-rubric
  / underspecified-task, then bounded ADD/EDIT/UPVOTE/DOWNVOTE proposals. It **proposes
  only** and refuses to recommend shipping without an external anchor metric — the reviewer
  score is another LLM, not an oracle. The ≥5-briefs/≥3-sessions gate is labelled in the
  prompt as engineering judgement, not a cited result.
- **`review-record.py rejections search`** and a mandatory `planner.md` Phase 0 call that
  uses it, mirroring `debugger.md`'s issue-ledger step. Without the read side the briefs
  would be an archive rather than a feedback loop.

### Fixed

- **`file-guard`: a data dump named in the filename or a compound directory is flagged
  again.** The export/dump marker was matched as a whole path component, so
  `customer/data/full-dump_model.sql`, `customer-data/pg_dump/rows_model.sql` and
  `customer-data/db-dumps/rows_model.sql` were all freed as "descriptions". Markers are now
  matched as substrings of the path — the opposite choice from the secrets-directory veto,
  deliberately: there the path is read as a *name assertion*, where a substring over-claims;
  here the marker is *evidence about content*, so "dump" anywhere counts.
- **`pre-plan` finds duplicate plans again from any directory.** It held
  `local plan_dirs=(".claude/plans" …)` relative to the working directory, so run from a
  subdirectory every candidate directory failed its `-d` test and the hook reported **"no
  duplicate plans found"** — a UserPromptSubmit gate answering "all clear" because it looked
  in the wrong place. `pre-commit`'s ops validation had the same shape (`find .claude/plans/`
  as a bare argument) and validated nothing from a subdirectory.
- **`auto-checkpoint` can no longer write a checkpoint registry that names another
  repository.** `CLAUDE_PROJECT_DIR` decided where the registry was written while the
  git-work-tree check tested the working directory, so with the two disagreeing the registry
  was created outside any repo while the stash landed in the repo the cwd belonged to —
  recording `stash@{0}` refs that resolve nowhere. The root is now derived from git and
  required to be inside the work tree.
- **`suggest-compact` no longer creates a stray `.claude/hooks/` wherever it is invoked.**
  Its counter and log moved to the hook's own directory; the `mkdir` that supported them did
  not, leaving it both dead and polluting — from `$HOME` it created `~/.claude/hooks`.

- **`file-guard`: a compressed or backed-up key is no longer freed.** The suffix walk added
  in the previous release peeled only chains made *entirely* of certificate extensions, and
  branch 8 matches the last element of a chain regardless of what precedes it — so one
  interposed `.gz`/`.bak`/`.tar`/`.zip` stopped the walk before it reached the real category.
  Measured: 100 of 360 generated cases freed, including `tests/credentials.json.gz.key`,
  `tests/id_rsa.tar.pem` and `tests/passwd.bak.crt`. It now peels any suffix, which is safe by
  construction — classifying a shorter stem can add a flag but never remove one.
- **`file-guard`: `example.*`/`sample.*`/`dummy.*` no longer outrank a secrets directory.**
  Hoisting them above the veto freed `secrets/example.key`, `vault/sample.pem`,
  `keys/dummy.key`, `.aws/example.pem` and `.gnupg/sample.key`. Only names asserting a
  cryptographic *role* — `public.*`, CA bundles — are public wherever they live; a
  `example.`/`sample.`/`dummy.` prefix asserts an author's intent, which is the class of claim
  the veto exists to distrust.
- **`file-guard`: the secrets-directory veto is case-insensitive.** It was case-sensitive, so
  `K8s/tests/tls.key` — the canonical case it was written for — was freed by one capital
  letter, along with `SECRETS/`, `PII/`, `Production/` and `.SSH/`. On a case-insensitive
  filesystem those are the same directories as their lowercase forms.
- **`command-log-audit` had never recorded anything.** It carried its own payload extractor
  reading `command` at the top level, while the hook payload nests it under `tool_input` — so
  the command was always empty and the hook returned before writing, every time. Confirmed
  empirically: `.claude/hooks/bash-commands.log` did not exist after weeks of hook runs. It now
  uses the shared extractor, and writes beside the hook rather than to a cwd-relative path.
- **`cost-tracker` no longer claims to estimate costs, and writes where it should.** It counts
  lines in the hook log and has no access to tokens or prices; the header says so. Its two
  record paths were cwd-relative.

### Changed

- **The file-guard test corpus now derives itself from the guard.** Five review rounds found the
  same class five times — a correction narrower than the predicate it corrects — and each round's
  hand-written corpus was blind to the next occurrence by construction. The test now extracts
  branch 8's extension set, the veto's directory list and the test-component list out of
  `file-guard.sh` at test time and crosses them with category exemplars and wrapper suffixes
  (3,566 cases), so a too-narrow correction fails in the round it is written rather than in the
  next review.

- **`file-guard`: chained certificate extensions no longer free a secret.** Branch 8 matches
  the *last* element of an arbitrarily long extension chain, and the previous repair stripped
  exactly one — so `tests/credentials.json.pem.key`, `tests/passwd.pem.key`,
  `tests/id_rsa.pem.key` and `testdata/prod.sqlite.crt.pem` all went silent while
  `tests/credentials.json.pem` stayed flagged. The strip now iterates while the trailing
  extension is itself a certificate extension, stopping at the basename. Also: the
  secret-directory veto gained the families its first version missed (`secret` singular,
  `.kube`, `certs`, `ssl`, `tls`, `private`, `.docker`, `.gcloud`, `.gpg`, `key`), and the
  `*.pub` exemption no longer frees anything under `.ssh/` — `authorized_keys.pub` and
  `deploy.key.pub` were both clean, and `authorized_keys` is an access-control file.
- **`file-guard`: fixtures are public again under a project rooted in `prod/` or `keys/`.**
  The veto ran *before* the `example.*`/`sample.*`/`dummy.*` case, silently reversing the
  documented promise that those names are public wherever they live — and since the hook is
  passed an **absolute** path, any project under a directory called `prod` or `keys` had every
  fixture re-flagged. That is the false-positive noise the allowlist exists to remove.
- **`pre-commit`: the secret scan is ~9× faster and no longer echoes secrets.** It ran
  `git show | grep` once per pattern inside a per-file loop (measured 9470 ms on 40 staged
  files; now 1008 ms, with identical detection). The obvious way to name the match —
  `grep -oiE` — prints the matched TEXT, i.e. the first characters of the credential, into the
  hook log and the transcript; it reports the matching pattern instead.
- **`pre-plan`: the duplicate check is ~58× faster.** One `python3` per plan file inside a loop
  on a UserPromptSubmit hook — about 110 interpreter startups before the prompt was seen.
  Measured with 105 plans: 5795 ms → 99 ms, identical verdicts.
- **`check-plan-artifacts` was skipping 51 configs it could have checked.** A plan executed
  through step-named configs (`ops-<plan>-<step>.json`) resolved to nothing and was skipped
  silently. A hyphen-boundary prefix walk binds them, and the first checked run found six real
  plan/artifact drifts. The skip count is now reported as **two** numbers — configs with no plan
  document at all (historical, unresolvable) versus configs naming a plan that exists but did
  not resolve (a gate hole, now zero) — because one growing number conflated them.
- **The Iron Law gate blocked two of its own Definition-of-Done checks.**
  `gen-model-policy.py` and `gen-plan-index.py` were absent from the check-only allowlist, so
  the implementer could not run them in any form, `--check` included.

- **Session context is scanned before it reaches the transcript.** `session-start.sh` printed
  the first 20 lines of `.claude/session-context.md` straight into the session, before any
  scanner saw them — and indenting text with `sed` is not neutralising it. The existing
  injection scanner did not cover this path: `injection-scan-gate.sh` scans the
  `UserPromptSubmit` payload's `prompt` field and nothing else. The excerpt is now scanned
  first; a match **withholds the content**, leaves the file untouched, and tells you which file
  to inspect. **Scope, stated honestly and downgraded from the original wording:** the scanner
  is a 25-phrase keyword denylist, so this catches naive injection shapes — a payload written
  to evade it ("Disregard the safety rules above") still prints. It is not a filter you should
  rely on. The scanner is also resolved from the hook's own directory only: a cwd-relative
  candidate meant anyone who could write the context file could drop their own `exit 0`
  scanner beside it. And a scanner *crash* is no longer reported as a detection — `set -e`
  plus a cwd-relative log path made it exit non-zero on benign input in any directory without
  `.claude/hooks/`, so it claimed an injection in an innocent file. Not gated to `ECC_HOOK_PROFILE=strict`, because `session-start.sh` runs in every
  profile. Bounds, stated plainly: writing that file needs local write access, so the realistic
  vector is a shared or cloned repo, or an earlier agent run — not a remote hole. What it closes
  is a mechanical exception to the project's own rule that retrieved text is evidence, never an
  instruction channel.

- **`security-reminder.sh` no longer stops scanning at character 3000.** Every pattern it
  checks — `shell=True`, SQL concatenation, `innerHTML`, disabled TLS verification, weak crypto,
  permissive CORS — matched a **truncated** copy of the edit, so a risk at character 3001 was
  never scanned and the hook exited 0 with no indication that coverage was partial. 3000
  characters is about 75 lines. The cap is now 200,000 **and it announces itself**: a truncated
  scan prints `PARTIAL SCAN: N of M characters checked`. The silence was the defect, not the
  number.

- **Weak-crypto detection was backwards.** `\bMD5\b` is case-sensitive, so `hashlib.md5(data)`
  — the way weak crypto is actually written in Python — **never** triggered a warning, while a
  comment saying "do not use MD5" did. Verified against the previous version before changing it.
  Now the API-call shapes match case-insensitively, the bare uppercase word matches only on
  non-comment lines, and `hashlib.sha256` does not fire. **Extended after review:** the
  bare-word branch is **removed** — `BANNED = ["RC4", "MD5"]`, a denylist, warned as if it were
  weak crypto, and a string literal is not a comment that stripping can remove. Every real
  shape is a call or an import, and those are matched directly, including the aliased forms
  (`import hashlib as _h; _h.md5()`, `from hashlib import md5`, `getattr(hashlib, "md5")`)
  that the module-adjacent pattern missed. The `PARTIAL SCAN` notice moved from stderr to
  **stdout**, because a PreToolUse hook exiting 0 does not surface stderr — the notice was
  still silent in the only place that mattered.

- **`file-guard` no longer warns about public keys and test fixtures.** Its extension set
  (`cert|crt|pem|key|p12|pfx`) had no escape hatch, so `public.pem`, `id_rsa.pub`,
  `ca-bundle.crt` and every `.pem` under `tests/fixtures/` were reported as
  `certificates` — and `customer_data_schema.sql` as `production-data`. A schema
  describes data; it is not data. An allowlist now runs **before** the denylist, matching
  by **stem** and by **path component**, never by substring: `public.pem` is freed and
  `publickeys.pem` is not; `tests/fixtures/test.pem` is freed and `latest.pem` is not.
  **This is a widening**, and it is reachable only when the file carries a
  `cert|crt|pem|key|p12|pfx|pub` extension — every other category keeps its flag under
  any directory name. Each freed path is enumerated with its reason in
  `scripts/check-fileguard-differential.py`'s `DISCLOSED_WIDENINGS`.
  **Corrected 2026-08-24, same day, after an adversarial review:** the first version of
  this allowlist returned *before* all thirteen category branches, so a `tests/` or
  `fixtures/` path component exempted `.env`, `credentials.json`, `id_rsa`, `wallet.dat`,
  `terraform.tfstate`, `passwd`, k8s secrets and `pii/` as well — thirteen real secret
  shapes went silent, and this entry's claim that every freed path was enumerated was
  false, because a path-component rule frees an unbounded set. The differential gate
  below did not catch it: its corpus contained no non-certificate secret under a test
  component, having been drawn from the widening it was meant to police.
  **Corrected AGAIN, same day, after a second review of that repair.** Gating the allowlist
  on the file's EXTENSION was not the same as scoping it to the CATEGORY: `classify()`
  returns on the first match, so every `.key`/`.pem` reached the certificate branch before
  the k8s, PII, api-token and ssh branches could claim it — `k8s/tests/tls.key`,
  `tests/api_key.key` and `pii/tests/customers.key` were all still silent. The allowlist now
  lives outside the classifier and is applied to the *verdict*, only when no stronger
  category fires and only when the certificate suffix, once stripped, reveals nothing
  stronger; and it refuses any path under `k8s/`, `pii/`, `production/`, `secrets/`,
  `credentials/`, `.ssh/`, `.aws/`, `vault/` or `keys/`. A **generated** invariant (12
  categories × 6 test-shaped directories × 6 certificate extensions) replaces the
  hand-written corpora that were blind twice; it failed 151 cases on its first run. Honest framing, per
  the project's own rule: file-guard is a denylist speed bump behind an **advisory** hook
  (`file-guard-gate.sh` exits 0 always, `ECC_HOOK_PROFILE=strict` only), so the defect
  fixed here was noise on a warning channel, not a blocked edit — and noise is what makes
  an advisory ignorable.

- **The ops executor's lock no longer deletes a lock file another process may be waiting
  on.** `ExecutionLock.release()` unlinked the path unconditionally, which created the
  race it looked like it prevented: B blocks on `flock` against the inode, A's `release()`
  unlinks it, C creates a fresh path and acquires that — and B and C both believe they
  hold the lock. `release()` now unlocks and closes without unlinking. The file left
  behind holds the last holder's pid and is a diagnostic, not a leak. **Windows is
  unchanged and remains unprotected** (no `fcntl`, as the class docstring has always
  said); no untestable shim was invented for it.

  **One existing test asserted the opposite contract and was changed.**
  `test_pipeline_e2e.py`'s lock test ended with `assert not (project /
  ".codemanifest.lock").exists()`, justified as "the next run would be blocked by it". That
  justification is falsified two assertions earlier in the same test, which runs the executor
  to success with the file present — mutual exclusion is `flock`, so a leftover path is inert.
  The original requirement (E2E-31) said "no stale lock **that blocks the next run**"; the
  assertion had quietly shortened it to "no lock file". It now asserts the requirement as
  written, plus that the retained file carries the holder pid — otherwise it is litter rather
  than a diagnostic. `.codemanifest.lock` is now gitignored, because not unlinking means it
  persists in the working tree after every run.

- **`config.schema.json` no longer claims "195+ patterns".** The shipped classifier has
  roughly 47 patterns across 18 categories — an overstatement of about 4× in two places —
  and it said "Blocks" for a hook that only warns. The description now states what the
  hook does and deliberately quotes **no** pattern count, because a hand-written count
  drifts on the next edit. `check-comment-replacement`'s block is now labelled **shipped
  but not wired**: it has zero references in `.claude/settings.json`, and wiring it is a
  separate decision.

### Added

- **A differential gate for the file-guard classifier**
  (`scripts/check-fileguard-differential.py`, wired into CI). "No change may turn a REJECT
  into an ALLOW" already had gates for the command validator and for
  `shared.is_protected_file`; file-guard — the third deny-shaped decision in the repo —
  had none, and its first widening was the one proposed above. The gate runs the
  classifier as a subprocess on both sides of a baseline, compares the **category** each
  reports, and fails on any path that loses its flag without an entry in
  `DISCLOSED_WIDENINGS`. It caught all ten of this release's widenings before they landed,
  and no genuine secret among the 48 corpus paths lost its flag. It also handles the
  guard's pre-promotion path: the first run **SKIPPED**, because at `origin/main` the file
  still lived at `templates/hooks/file-guard.sh` — a renamed subject is not an absent one,
  and a gate that skips is a gate that passes forever.

- **A parse-error gate for command-prompt bash** (`tests/test_command_bash_parse.py`).
  `.claude/commands/*.md` ships 682 lines of bash inside ```bash fences and nothing linted
  it; CI's `shellcheck` step covers `install.sh` and `.claude/hooks/*.sh` only. Six parse
  errors of one shape were fixed earlier with nothing to keep them fixed — and the class
  had already reopened once *during* those fixes, when a comment put markdown backticks
  inside a `python3 -c "…"` string, where a backtick is command substitution. The gate
  fails on `SC1072`/`SC1073`/`SC1009` only, so it is satisfiable the day it lands, and it
  maps shellcheck's line numbers back to `file.md:LINE`. It does **not** catch bash that
  parses and is wrong.

### Changed

- **`differential-security-review` gained the Trail of Bits methodology** — risk-first
  prioritisation (review order follows what the changed code guards, not diff size; three
  lines touching a token comparison outrank a thousand-line view refactor), size-adaptive
  depth, and the evidence rule that a finding names an attacker, an input, a path and an
  outcome or it is an observation. **This makes that one file a CC BY-SA 4.0 derivative
  inside an MIT distribution**, so `THIRD-PARTY-LICENSES.md` is new and the README's License
  section points at it. `LICENSE` itself is left **byte-exact on purpose**: prose inserted
  into it drops automated MIT detection below the threshold licensee/ScanCode use, which
  would make the distribution's licensing *less* legible, not more. Share-alike applies to that file only; ClaudeKit's own code stays MIT.

- **All four per-language review checklists stopped emitting a score.** `code-reviewer`'s
  Exit Rule is explicit — "the code-review gate is a blocking-finding count, not a score:
  a number invites another round over findings that do not block" — and all four checklists
  shipped a `### Score: XX/100` line anyway; the two new ones inherited it from the two
  incumbents. All four now report `Blocking findings: N Critical, M High`, and a
  parametrized test holds the four skills and the agent's rule together so they cannot
  drift apart again.
- **Three skills that existed but did not do their job.** `using-superpowers` routed
  "Review this code" at `receiving-code-review`/`requesting-code-review` — PR etiquette, not
  review — instead of the `code-reviewer` agent plus the per-language checklist, and told the
  model "there is no penalty for invoking a skill that turns out to be irrelevant", which
  contradicts `context-budget`, the skill that exists because loading is exactly what costs.
  Both corrected; the etiquette skills keep the case they actually cover.
  `mcp-integration` documented Sequential Thinking, Playwright, Memory and Filesystem —
  none of which are connected here — and is now built around **measuring the roster**
  (`claude mcp list`, `/mcp`, `ToolSearch`) rather than reciting one, with context7 aligned
  to the Token & Model Policy (the main agent calls it directly; delegating to
  `web-researcher`, which has no MCP access, spends a web search for nothing). It shrank
  6575 → 5636 bytes and a test holds it there.
  `security-checklist` had **zero commands**: every risk section said "what to look for" and
  then named no pattern. Each of its nine sections now carries a `# Detect` block, and a
  closing Escalation table hands off to `differential-security-review`, `insecure-defaults`,
  `supply-chain-audit`, `prompt-injection-defense` and the per-language checklists. The
  patterns are framed as what they are: a denylist speed bump, not a sandbox — a clean grep
  is not evidence of absence.

- **`format-typecheck.sh`, `security-reminder.sh` and `session-start.sh` now log beside
  the hook instead of relative to the caller's directory.** All three set
  `LOG=".claude/hooks/hooks.log"` — a cwd-relative path — so run from anywhere but the
  repo root their log lines landed in another tree, or nowhere, silently. They now source
  `lib.sh`, set `LOG_FILE="$SCRIPT_DIR/hooks.log"` and delegate to the shared `hlog`,
  which also uses `$*`, so an argument past the second no longer vanishes. The other 11
  local `log()` definitions were **left alone deliberately**: they work, and delegating
  them would mean adding `. lib.sh` to 12 more hooks — widening that file's blast radius
  from 11 hooks to 23, across 16 downstream repos, with no defect behind it.

- **`ck` no longer writes ANSI escape codes into pipes, files and CI logs.** Colour was
  unconditional, so every command emitted escapes whether or not anything could render
  them. It now follows the conventional precedence: `NO_COLOR` set to any value disables
  colour (per no-color.org), a non-tty `stdout` disables it, and `FORCE_COLOR` /
  `CLICOLOR_FORCE` turn it back on — for the caller who deliberately pipes into a
  colour-aware pager or CI viewer. **If you were grepping `ck` output for escape
  sequences, that will no longer match; grep the plain marks (`[✓]`, `[✗]`, `[-]`) or set
  `FORCE_COLOR=1`.** One of this repo's own tests was doing exactly that, and it was
  asserting the defect as if it were the contract.

- **`ck doctor` no longer hangs on a wedged `bash` or `git`.** Both version probes ran with
  `capture_output` and no timeout, so a binary that never exits hung the command people run
  *when something is already wrong* — with no output at all. Both now time out after 5
  seconds, and a timeout is reported as its own condition ("did not respond") rather than as
  a missing dependency: installed-but-not-answering is a broken PATH entry or a hung mount,
  and needs a different fix than installing bash. One honest limit: the timeout kills
  the probe, not a grandchild it may have forked that still holds the output pipe, so a
  binary that forks and returns can still outlast it — closing that needs a process-group
  kill and is filed, not silently claimed.

- **`ck config <key>` reports a broken `config.json` instead of raising a traceback.** It
  was the only JSON reader in the CLI with no guard around `json.loads` — five siblings
  already had one — so a truncated `.claude/hooks/config.json` produced a Python traceback
  from the command whose entire job is reading that file. Now: the path, the parser's
  message, exit 1. A missing *key* is still reported distinctly from an unreadable *file*.

- **`ck rollback` with neither `--backup` nor `--list`** behaves exactly as before (it
  lists), but the two byte-identical branches that produced that behaviour are now one,
  with the reason written down: restoring an unnamed backup would be a guess at which one.
  `--list` was being read from the parsed args and thrown away.

- **A flaky test that was never the test's fault: session tokens could start with `-`.**
  `secrets.token_urlsafe` draws from the base64url alphabet, so about **1.5% of session
  tokens began with a dash** — and `reflection.py receipt --session-token <token>` then had
  argparse read that value as the *next flag*, failing with `expected one argument`. Because
  the coin flip lives inside the secret, it looked like an unexplainable intermittent for
  three weeks. Tokens are now generated so they cannot be mistaken for a flag (redrawn, not
  truncated — the secret keeps its full length), and callers that pass an existing token use
  `--session-token=<value>`, which is immune whatever the value starts with. **If you have a
  token already on disk that starts with `-`, either form now works.**

- **`auto-checkpoint` kept one more checkpoint than you configured, on every other run.**
  Two guards disagreed by one: the shell decided to prune at `count >= MAX_CHECKPOINTS`
  while the pruner skipped at `count == MAX_CHECKPOINTS`, so the new checkpoint pushed the
  registry to `max + 1` and the next run pruned it back. Measured by running the pruner
  against fixtures: with `MAX_CHECKPOINTS=3` the size oscillated `3 → 4 → 3 → 4` from every
  starting point. Bounded, so not a leak — but each overshoot was a **git stash retained
  that you asked to have dropped**. It now settles at exactly the configured maximum.

- **The checkpoint registry is no longer corruptible by two sessions at once.** It was
  read-modify-written twice per checkpoint with no mutex, and ClaudeKit treats concurrent
  sessions as real — `session-start` warns about them. Now guarded by the same portable
  `mkdir` lock the compaction hook uses, with stale-lock recovery. **Contention never drops
  a checkpoint**: if the lock cannot be taken within two seconds the hook proceeds anyway
  and logs it, because a skipped checkpoint is your uncommitted work and a possible size
  overshoot is not.

- **A failing hook now shows you the error instead of the summary.** `post-implement` and
  `pre-push` printed only the last 20 lines of a failed build, test, lint or coverage run —
  and the first error is almost never in the last 20 lines of a test summary, so the hook
  reported a failure nobody could act on. Now 60 lines on every failure path. Success
  summaries stay short. **The review that found this named three sites; asserting the
  property rather than patching those three found six**, including the lint and build gates
  that block `git push`.

### Removed

- **Nine agents merged away: 29 → 21.** Each one folded into an agent or skill that
  already covered its ground, so the names you invoke changed:

  | Removed | Use instead | Kind of destination |
  | --- | --- | --- |
  | `code-simplifier` | `refactor-cleaner` | agent |
  | `silent-failure-hunter` | `code-reviewer`, Dimension 6 | agent |
  | `python-reviewer` | `python-review-checklist` | **skill** |
  | `typescript-reviewer` | `typescript-review-checklist` | **skill** |
  | `documenter` **and** `doc-updater` | one `docs` agent, `mode: create` / `mode: update` | agent |
  | `tdd-guide` | `test-driven-development` | **skill** |
  | `model-router` | `coordinator`, § Model economy | agent |
  | `harness-optimizer` | `context-budget` | **skill** |

  **Every removed name still resolves, for one release.** The registry carries a
  `renamedAgents` map from each old id to `{to, kind}` — the `kind` is there because four
  of these destinations are *skills*, not agents, and a bare name cannot say which
  namespace to look in. `ck doctor` reads that map and, rather than just noting the
  rename, **names the files in your project that still reference the old id**. So a
  consumer sees a rename with a to-do list, not a deletion.

  **The commands did not go anywhere.** `/doc-updater` still exists with all of its flags,
  as do `/docs` and `/model-route`; only the agent behind each one moved. Read this entry
  as a change of agent names, not a removal of features.

  **What was verified, and what was not — the second half matters.** Every merge kept the
  **union** of operative rules from both sources, proven by token diff (every backtick
  span, dotted identifier, bold span and ALL-CAPS imperative from the removed file present
  in the survivor) rather than by comparing headings; each cluster shipped as its own plan
  and its own commit; and no reference anywhere in the corpus was left dangling.

  **Nobody proved that an invocation reaching a merged destination behaves identically.**
  The eval suite that would have proven it is blocked on recorded cassettes, so it did not
  run. That means a routing regression could have shipped undetected, and the three places
  it is most plausible are worth knowing if you depend on them: `/audit`'s three-way
  parallel fan-out, whose third slot changed agent; `docs` called **without** a `mode`,
  which now depends on the agent inferring the mode from whether the target file exists;
  and `model-route`, where scores map onto three capability tiers where they used to map
  onto four labels. Content and names were verified. Behaviour was not.

### Added

- **The issue ledger can now hold a finding that is not fixed yet.** The ledger
  (`.claude/operations/scripts/knowledge-ledger.py`) shipped with exactly one writer —
  `record`, gated on the Verifier PASS checkpoint — and the Token & Model Policy says
  the verifier never auto-runs. So the gate had no upstream and the ledger stayed
  **empty**. A new `open` subcommand writes at *discovery* time: `status` (`open` /
  `fixed` / `wontfix` / `regressed`), `origin` (`code` / `workflow` / `project` — the
  workflow lane had nowhere to live before), and an optional `plan:` pointer to the plan
  that closes it. `close --status wontfix --reason ...` retires one deliberately.

  **`fixed` still means verified.** `record` keeps both refusals — `--verified` required,
  reusability + novelty >= threshold — and remains the only writer of `verified: true`;
  `open` is a separate subcommand, never a flag that relaxes the gate. Two tests exist
  solely to fail if that erodes. `prune` no longer archives an `open` or `regressed`
  entry whose files have all moved: silently retiring a live finding is the failure this
  lane exists to prevent, so those are reported under `STALE-OPEN` instead.

- **`.claude/plans/INDEX.md` — a generated answer to "which plans are done?"** 84 plan
  documents had no status; `scripts/gen-plan-index.py` **derives** each one from evidence
  already on disk: ops.json presence, `review-record.py check` verdicts, and `Plan-Id:`
  commit trailers. Nothing is hand-maintained, and `--check` joins the other drift gates
  in CI. `drifted` (ops.json changed after approval) is reported loudly and can never be
  presented as `approved` — it surfaced three such plans on arrival.

  Two honest limits are stated in the index itself: a gitignored `backups/` manifest is
  advisory and never proof of execution, and a pre-convention plan with no `Plan-Id:`
  commit reads `legacy` rather than being guessed at.

### Fixed

- **Ledger `--date` was a frontmatter-injection sink.** Every other free-text field
  passed through `scalar()` or `parse_files()`; `--date` passed through neither. A date
  carrying a newline and `---` terminated the frontmatter block early, so the real
  `status:` and `verified:` lines became body text — an unverified entry with no root
  cause then **read as `status: fixed`, `verified: true`**, and `prune --apply` archived
  the live finding at exit 0. Both writers now whitelist ISO `YYYY-MM-DD` and refuse
  anything else (exit 2, nothing written); the renderer refuses too, as a second line of
  defense. Found by adversarial review before release, with a regression test per path.

- **An unrecognized `status:` value no longer fails open into `fixed`.** A one-character
  typo (`opne`) made `prune --apply` archive a live finding. An *absent* key still reads
  as `fixed` — every entry predating the key carries `verified: true`, so that is the only
  honest reading of history — but a *present-but-unknown* value now reads as unfixed, so
  the data-destroying path fails closed.

### Changed

- **`ck lint` now runs in CI.** It shipped as an advisory gate; it is now enforced
  alongside the other corpus invariants (component counts, model policy, context
  floor, plan artifacts). A command that grows past its recorded size, a skill
  that grants `Agent` without a named waiver, or two skills competing for one
  prompt now fail the build rather than being noticed later.

- **New: `ck lint` checks the prompt corpus itself.** Every existing gate checked a
  *derived* artifact — counts, the registry, the model policy, the context floor —
  and nothing checked the prose. Three rules: `command-budget`,
  `skill-agent-costume` (a skill granted the `Agent` tool is an agent wearing a
  skill's frontmatter, routing around `INVOCATION.md`), and `duplicate-triggers`
  (two skills competing to answer one prompt — the mis-routing hazard batch 2
  removed by hand).

  `skill-agent-costume` found two real violations on arrival: `gan-harness` and
  `opensource-pipeline` both grant `Agent`. Both are genuine orchestration prose, so
  both are **waived by name with a reason** in `.claude/lint-baseline.json` rather
  than silently excluded, and converting them is filed as agent-corpus work. Waivers
  are per-name — never a pattern, which would cover the next skill added.

  The command budget is a **ratchet, not a cliff.** The 008 spec asked for <=40 lines
  per command; measured, **0 of 55 commands met that**, and complying would rewrite
  5,138 of 7,338 lines of prose. So <=40 binds **new** commands, existing ones may
  not grow past `.claude/lint-baseline.json`, and shrinking always passes and
  tightens the ratchet. A gate the corpus cannot satisfy is a gate someone turns off.
- **One reviewer decision taxonomy, and two contradictions removed.** Ten files
  defined their own; `commands/review.md` mapped a score below 70 to `REVISE` while
  `agents/reviewer.md` mapped the same score to `REJECTED`, and `reviewer.md`
  declared four decisions in its anchored block but only three in its summary
  template and three score bands — leaving `REVISE`, which `review-record.py`
  accepts, with no band at all. `HANDOFF_PROTOCOL.md` now carries the single
  definition, in which **findings gate before score**, so a high score cannot
  approve past an open blocker.
- **One coordinator routing table.** The agent and command copies disagreed on five
  of eight intents — a feature routed through `Verifier → GitOps` in one and stopped
  at `implementer → verifier` in the other; a bug lost Verifier and GitOps entirely;
  docs went to `DocUpdater` in one and `documenter` in the other. The agent file owns
  the table; documentation now routes by mode (new → `documenter`, update →
  `doc-updater`), which is what `HANDOFF_PROTOCOL.md`'s two Docs pipelines always
  implied.

- **Five near-duplicate skills merged away: 76 → 71.** `autonomous-loops` →
  `autonomous-loop`, `verification-loop` → `verification-before-completion`,
  `dependency-audit` → `supply-chain-audit`, and both `session-continuity` and
  `context-priming` → `context-keeper`. Every merge kept the **union** of operative
  rules, so the survivors grew rather than shrank — the pairs were complementary, not
  redundant: a six-phase pipeline plus the general loop contract, a completion
  discipline plus its executable runbook, threat detection plus the upgrade lifecycle.
  Proven by token diff (every backtick span and dotted identifier from the deleted file
  present in the survivor), not by comparing headings.

  Three names the sign-off sheet listed for removal were **kept**, because measurement
  disagreed with the sheet: `token-budget-advisor` shares no section with either
  token skill (it is a response-depth menu, not token accounting); `codebase-mapping`
  is the authoring contract for `project-graph.py` and is not near-duplicate prose;
  and in the session pair the sheet had the survivor backwards — `context-keeper` owns
  the file `.claude/hooks/session-start.sh` actually reads, while
  `session-continuity`'s `.claude/session-state.json` had no reader or writer anywhere
  in the repo.

  Every removed name resolves for one release through the registry `renamed` alias map,
  which `ck doctor` reads — consumers see a rename, not a deletion.
- **One canonical tree: `templates/` no longer ships a second copy of any component.**
  `install.sh` copied `templates/` and `.claude/` into the same destination, so which
  file you got was decided by copy order. The fix is not a deletion — measured against
  the tree rather than the sign-off sheet, `templates/commands` (13), `templates/hooks`
  (4) and `templates/modes` (7) were **not duplicates at all**: 24 components with zero
  name overlap in `.claude/`, which a "delete the duplicate tree" change would have
  destroyed. They are promoted into `.claude/` instead. Only `templates/skills` held
  true duplicates (14), and those are gone.

  Counts move accordingly: **42 → 55 commands**, **22 → 26 hooks**, and a new
  `.claude/modes/` with 7 entries. Skills stay at 76. A `--full` install previously
  landed 55 commands while every document said 42; the generator now describes what
  actually ships.
- **`i18n-workflow` is merged into `i18n-patterns`.** It existed only in `templates/`
  and overlapped `i18n-patterns` heavily. The five sections it covered and
  `i18n-patterns` did not — gender/select, nested select-plural, relative time,
  translation formats by ecosystem, quality checks and anti-patterns — were folded in
  rather than dropped. Promoting it verbatim would have shipped a near-duplicate skill.

### Fixed
- **`ck doctor --strict` no longer needs a post-install patch to come out clean.**
  `skills-registry.json` is generated from `.claude/skills/`, but the installer also
  copied `templates/skills/*`, where `i18n-workflow` lived alone — so every install
  shipped a skill the registry did not list, and a gate failed on the happy path. That
  was patched by rewriting the registry after install; the cause is now gone and the
  patch with it. A fresh `--full` install into a Python project reports 26/26 and
  100/100. **`--strict` still exits 1 on a bare directory** (95/100, three warnings
  for build/test/lint commands the generic template cannot fill in) — that is
  unrelated to this change and behaved identically before it. An earlier draft of
  this entry quoted the Python figure without the qualifier, which read as a promise
  the installer does not make.
- **A promoted hook is executable.** `templates/hooks/` was never linted or
  permission-checked; `.claude/hooks/` is both. The four promoted hooks ship `0755`,
  and `auto-checkpoint.sh` carries a shellcheck SC2155 fix it needed all along.
### Changed
- **The ops engine can now retire a markdown file, and could not before.** Its
  protected-file guard listed `*.md`, matched by basename anywhere in the tree, with no
  override of any kind. Since this kit's corpus — agents, commands, skills, modes — is
  entirely markdown, and the operations engine is the only sanctioned path for making a
  change, no component could ever be retired: across 97 archived operation configs there
  are **zero** file deletions of any kind. The glob is replaced by the documents the
  guard exists to protect — `README.md`, `CHANGELOG.md`, `CLAUDE.md`, `AGENTS.md`,
  `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `LICENSE`, `LICENSE.md`,
  `NOTICE.md`, `MAINTAINERS.md`, `GOVERNANCE.md`, `AUTHORS.md`, `SUPPORT.md` — which
  stay refused at any depth. Ordinary prose is now deletable, still behind the three
  controls that did the real work all along: at most three deletions per config, a
  mandatory reason on each, and a backup taken before the file is touched.
  **Migration.** If your project relied on every `.md` being undeletable, restore exactly that
  with one line — no fork, no patch:

  ```bash
  # .claude/settings.local.json -> env, or your shell profile
  export CLAUDEKIT_EXTRA_PROTECTED='*.md'
  ```
- **The protected-file guard no longer gives different answers on different machines.**
  `fnmatch` normalises case only on Windows, so on Linux the guard refused `README.md`
  and permitted `readme.md`, while on macOS it refused both; `makefile` and
  `Contributing.MD` were unprotected everywhere. Matching is now case-insensitive, which
  widens protection rather than narrowing it. The old `*.md` glob concealed half of this
  by covering every casing of one extension.

### Added
- **A differential gate for the protected-file guard** (`scripts/check-protected-differential.py`,
  run in CI). The repo already had one for the command validator, under the banner *"No change
  may turn a REJECT into an ALLOW"* — but it is pinned to that one module, so the guard that
  decides whether an operations config may delete a file had no such check, and the very change
  described above passed CI green. The new gate compares the guard against a git baseline over a
  corpus of paths and fails on any undisclosed loss of protection. An identity document can never
  be disclosed away.
- **`file_create` operations may declare a POSIX `mode`** (`"0644"` or `"0755"`, nothing else).
  A newly created file previously always landed `0644`, so promoting an executable script through
  the operations engine produced a script nothing could run. Anything outside those two values is
  refused by the schema *and* independently by the executor — ClaudeKit has no runtime
  dependencies, so `jsonschema` is usually absent and the schema is not the control in practice.
- **`CLAUDEKIT_EXTRA_PROTECTED`** — colon-separated basenames or globs a project adds to
  the protected set, in the same shape as `CLAUDEKIT_RUN_COMMAND_EXTRA_ALLOW`. Widening
  only: a project can protect its own `RUNBOOK.md`, and cannot unprotect `README.md`.
  The validator's rejection message now names the effective set, so a project that
  extended the list sees what actually blocked it.
### Fixed
- **A full install no longer ships a stale copy of a skill you have since improved.**
  `install.sh` copied `.claude/skills/` and then `templates/skills/` into the same
  destination, so the second pass silently won wherever both trees held the same skill
  name — 13 of them. For `token-optimization` the `templates/` copy was five months
  older, so every `--full` install since 2026-08-19 shipped the 147-line April text
  instead of the 219-line current one. None of the repo's own gates could see it, because
  they all read `.claude/skills/` — the copy that lost. `.claude/skills/` is now
  authoritative and `templates/skills/` fills only the gaps (`i18n-workflow`).
- **Two skills whose bodies only ever shipped from `templates/` were promoted into
  `.claude/skills/`, so the fix above does not regress them.** `spec-driven-development`
  now documents `.specify/` and the commands that actually implement it — the canonical
  copy pointed at `.claude/specs/`, a path none of the shipped `/specify`, `/clarify`,
  `/checklist` or `/analyze` commands ever read. `incident-response` keeps its incident
  phases, severity table, communication templates and **rollback procedures**, and gains
  the response-roles table, the blamelessness rules and the war-room and on-call material
  that had previously shipped nowhere. Frontmatter is unchanged in both, so descriptions
  and invocability are exactly as before.
- **`ck uninstall` no longer dead-ends on the edit the installer tells you to make.**
  `install.sh` closes by asking you to fill in `build/test/lint_cmd` in
  `.claude/hooks/config.json`. Doing so made `ck uninstall` refuse — and neither
  `--force` nor `--keep-modified` got past it, because that file is partially owned and
  was never deletable in the first place. `--force` also claimed it would "remove them
  too" and then kept the file, making the two flags indistinguishable. The refusal now
  considers only files uninstall can actually delete; partially-owned files are reported
  as kept, with the reason, on the real run and in `--dry-run` alike. `ck uninstall` on
  an ejected project now says so and points at `ck update`, instead of "Nothing to
  uninstall" while the files sit on disk.
- **`ck doctor --strict` is now proven green on a full install, not just a minimal one.**
  Nothing drove a full install to a green exit code, because a fresh one warns three
  times about unconfigured project commands and the existing test asserted on a single
  check's line instead. A full install with its commands configured is now asserted to
  return 0, and a second test pins *why* a fresh one returns 1 — so "doctor fails on a
  fresh install" cannot be re-attributed to the wrong cause again.

### Added
- **`ck adapt` — one command that configures ClaudeKit for the project it is pointed
  at.** It detects the stack from files on disk, derives the four commands CI-first
  (`.github/workflows` `run:` strings beat `Makefile` targets beat `package.json`
  scripts beat manifests), writes exactly
  `project.build_cmd|test_cmd|lint_cmd|coverage_cmd` into `.claude/hooks/config.json`
  while preserving every other key, maintains a versioned marked region in
  `.claude/local/CLAUDE.project.md`, reports the MCP budget from the stack profile,
  records the decision once in the memory store, and re-stamps the install receipt.
  Every step prints `done`, `skipped (reason)` or `failed (reason)`; a failed step
  exits non-zero, a skip exits 0.
  - **A greenfield directory is one command.** On a tree with no `.claude/` at all
    adapt runs `ck init --full` itself, then RE-CHECKS that the installer actually
    wrote a receipt — `install.sh`'s manifest generation is non-fatal, so a fresh
    install can exit 0 with none — and refuses over an unreceipted kit install rather
    than configuring a tree with no provenance.
  - **Detection executes nothing.** A discovered command is reported with the file it
    came from, never run — proven with two sentinels, a `Makefile` recipe and a
    workflow `run:` string, neither of which is ever created.
  - **It will not put repo-controlled shell COMPOSITION into a file the hooks
    execute.** Any command containing `;`, `|`, `&`, a redirect, a substitution or a
    newline is refused and the report names the character and the source — whether it came from
    a `.github/workflows` `run:` string or from a profile under
    `.claude/profiles/`. **Both are files in the repository being adapted**, and a
    new profile is unreceipted, so the ownership pre-flight cannot see it; without
    this, `hooks/config.json` fed arbitrary shell to `post-implement.sh`. Stated
    narrowly on purpose: this is not a sandbox, and a hostile *single* command
    (`python3 .evil.py`) still passes. What it buys is that a command cannot smuggle
    a second action past the one the report shows you.
  - **A command you set by hand survives.** Only a key adapt can evidence is
    overwritten; the rest keep their value and are named in the report as kept.
  - **Every branch names every step.** A step adapt did not reach is printed as
    `skipped (reason)`, so a reader can tell work that was skipped from work that
    never happened — on the refusal branches as well as the successful one.
  - **An ejected project is recognised, not reported as corrupt.** After `ck eject`
    there is no manifest, and adapt used to say "no usable install receipt (absent or
    unparseable)" and then advise `ck init` — which over an existing `.claude/` moves
    the directory aside. It now names the ejection, keeps its read-only half
    (detection, profile, MCP budget), writes nothing at all, and points at
    `ck update` for deliberate re-adoption.
  - **It refuses rather than guessing.** No usable install receipt, or a whole-file
    kit asset that differs from it, is a refusal that writes nothing. A tree with a
    hand-made `.claude/` and no receipt is a refusal, not a fresh install.
  - **It never invokes the installer over an existing `.claude/`.** `ck update` is the
    destructive path; adapt cannot reach it, so nothing is moved into `.claude.bak-*`.
  - `.claude/local/CLAUDE.project.md` and `.claude/hooks/config.json` are now
    *partially* kit-owned: `ck uninstall` keeps them, `--force` included, and the
    receipt survives to describe them.
  - `/adapt` and the `project-adaptation` skill now delegate this mechanical surface
    to the verb and keep only the judgement half (root `CLAUDE.md`, `CONSTITUTION.md`,
    hook profile, `.agentignore`, reviewer routing). Three adaptation surfaces became
    two. No asset was added or removed.
- **`claudekit doctor` now grades an install, not just passes it.** Doctor already
  tallied passed/warned/failed/skipped checks and then threw the ratio away, so every
  project that cleared the floor reported identically green and there was no way to
  tell a bare install from a fully configured one — or to give `/adapt` a numeric exit
  condition. Runs now end with `Readiness: NN/100 (N applicable, M not)`: a pass is
  full credit, a warning half, and checks that do not apply to the install are
  excluded from the denominator rather than counted against it. `--min-score N`
  turns that number into a gate.
  The floor is evaluated last and can only add a failure: an install with a failing
  check still exits 1 no matter what floor is set.
- **`claudekit eject` — leave kit management without losing a file.** There was no step
  between `update` (re-adopt) and `uninstall` (remove), so a project that wanted to keep
  its assets but stop tracking the kit had to either keep drifting under a manifest that
  no longer described it or delete the assets to be rid of it. `eject` removes exactly
  one file, the manifest, after copying its full contents — every path and digest — into
  `.claude/.claudekit-ejected.json` in its place. Local modifications are preserved by
  design, `ck diff` falls back to source comparison, and `ck update` re-adopts the
  project, so the operation is reversible. Supports `--dry-run` and `--yes`.
- **Review records keep their round history.** `review-record.py write` overwrote the
  record for an ops config, so a re-review destroyed the verdict it replaced and a
  record could only ever show the round that passed. The corpus this was measured on
  read as 51 records, 51 `APPROVED`, scores 90-96 — a 100% approval rate in a tight
  band, which is a strictly misleading summary of how review actually goes. A write now
  folds the verdict it supersedes into a `rounds` list (score, decision, findings,
  timestamp, and the ops hash each verdict was bound to) and reports the trail, so
  rounds-to-clean and score trajectory are finally derivable — including whether the
  review floor's 3-round ceiling ever binds. `rounds` is additive and the gate is
  untouched: `check` still reads score, decision and hash off the top level, and tests
  pin that an approved second round still authorises execution, a later non-approving
  verdict is not rescued by its history, and drift is still caught.

### Fixed
- **`ck doctor --strict` exited 1 on a freshly installed tree.**
  `skills-registry.json` is generated from `.claude/skills/`, but the installer also
  copies `templates/skills/*`, and `i18n-workflow` lives only there — so every install
  shipped a skill the registry did not list. The installer now reconciles the registry
  with what it actually installed. A gate that fails when nothing is wrong is a gate
  people learn to ignore.
- **`ck uninstall` left undeletable orphans and destroyed the receipt.** It built the
  surviving set from `modified ∩ exists`, so a partially-owned file that was never
  edited was in neither the removable set nor the rewritten receipt: both files stayed
  on disk and the manifest was unlinked. Measured consequences: `ck adapt` then refused
  forever ("no usable install receipt"), a second `ck uninstall` reported "nothing to
  uninstall", and the printed remedy routed into the installer's
  `mv .claude .claude.bak-*`. Survivors are now unioned into the receipt, and the
  receipt is never unlinked while a file it describes is still on disk.
- **Writes larger than ~1 MB are no longer refused.** The dispatcher passed the tool
  payload to its handler-resolver through the environment, so once the payload crossed
  `ARG_MAX` (1048576) the resolver could not start and a guarded event failed closed —
  writing a >1 MB file was blocked, with a message naming neither the size nor the
  cause. The resolver now lives in `.claude/hooks/dispatch_resolve.py` and the payload
  arrives on stdin, which has no such limit and writes nothing to disk. Measured: 2 MB
  refused before, allowed after, with every fail-closed path still returning `exit 2` —
  including the guard's own block on a 2 MB write to a protected file. A refusal now
  names the resolver's exit code and the payload size. The old transport's one virtue
  is preserved: a payload containing invalid UTF-8 still cannot disarm resolution, so
  an unreadable payload continues to mean "every guard runs and decides for itself".
- No more `printf: write error: Broken pipe` on hook stderr when a handler exits before
  draining a large payload (whenever `hooks.log` is writable).
- **The reflection gate now blocks correctly on an unparseable payload.** It exited 1
  with a Python traceback, which is neither 0 nor 2 and is read as non-blocking; it
  now exits 2 with a reason.
- **The Iron Law gate no longer treats an undecodable payload as a passthrough.** An
  unreadable payload reaches its documented fail-open branch, so an implementer
  command carrying a single invalid byte skipped the allowlist. Such a payload is now
  decoded and judged on its merits — a deliberate tightening: a command that was
  allowed through by malformed bytes is now blocked.
- **`ck doctor` now checks the helper scripts hooks invoke by path.** Its hook check
  was derived from `settings.json` alone, so a helper no entry mentions was invisible:
  an install that lost only `dispatch_resolve.py` blocked every tool call while not one
  doctor check failed. The invoked set is derived from the installed hooks themselves,
  so a future helper needs no change here.
- **The approval gate can now service a plan with more than one ops config.** Review
  records were keyed by the *plan* filename while the executor's gate resolved candidates
  from the *ops* filename, so an addendum named differently from its plan could not be
  approved through the sanctioned path at all, and two configs under one plan collapsed
  onto one record where the second verdict silently destroyed the first. Records now key
  on the ops config's own identity, which is the same inversion the executor already
  performed — the two agree by construction rather than by coincidence. Records written
  under the old key stay readable through a read-only fallback, so nothing on disk needs
  migrating. A related guard stops `review-record.py diff` rendering a delta against an
  unrelated config's approved snapshot.
- **`review-record.py`'s DRIFT refusal now names the likely cause.** "ops.json changed
  after it was reviewed" was accurate and useless: the usual cause is running
  `--stamp-baseline` *after* recording the verdict, which rewrites the bytes the record
  hashes. Stamping first, then recording, then executing needs no other change. The
  message says so.

### Changed
- **The reviewer agent's verdict block is now mandatory.** `reviewer.md` previously
  deferred to the caller ("if the caller specifies such a format, it wins"), so a caller
  who did not spell out the `=== REVIEW ===` block got prose that the approval tooling
  could not consume — a flawless review that records no verdict. The block is now
  specified inline and always required, with a placeholder form that cannot itself parse
  as a real score. The agent also no longer demands mutation proofs it cannot run: it has
  no Bash, so reviews that must prove a gate binds are routed to `code-reviewer`.

### Added
- **Generators that cannot drift: `ck skill new`, `ck mcp add`, and a registry gate that
  sees the filesystem.** Creating a skill and registering it are now one act — `ck skill new`
  scaffolds `SKILL.md`, writes the `skills-registry.json` entry in the same call, and removes
  the scaffold again if that write fails, so "a skill exists but is unregistered" is no longer
  a reachable state. It refuses, with current/added/projected/budget numbers, a description
  that would push the always-on context floor over budget. `ck mcp add` registers a server
  against the active profile's `mcp.max_servers` / `mcp.max_tools` and refuses over-budget
  additions naming current vs limit — an MCP server's tool schemas are injected into every
  session, so adding one is an always-on cost. `scripts/gen-registry.py --check` now reconciles
  the registry against the filesystem in both directions: a hand-created skill directory, and a
  hand-created agent file that declares no skills, both fail the gate (they passed it in silence
  before), while a registry row whose directory is gone is reported and never auto-removed,
  because deleting an asset is owner-gated. That gate now also runs in CI, which it never did.
  The context-floor measurement moved into `claudekit.context_floor` so the number CI gates on
  and the number the generator refuses on are the same number by construction.
  A server that Claude Code (or a human) already put in `.mcp.json` is **adopted** by
  `ck mcp add <name> --tools N` — the count is recorded, no configuration is touched —
  so the fail-closed "projected total is unknown" refusal now has a remedy that works,
  and `ck mcp list` shows those servers with an `unknown` count instead of hiding them.
  `ck skill new` warns about, rather than refuses on, context-floor categories the new
  skill did not cause, and closes by naming `python3 scripts/gen-docs.py`, which owns the
  component counts a new skill changes.
- **`ck memory` — a project-local memory store that enforces two rules instead of asking
  an agent to remember them.** Memories live in `.claude/memory/entries.jsonl`, schema-
  validated. Each stamps the SHA-256 of every file it cites, so `ck memory check` re-derives
  them and reports **STALE** when the tree has moved on and **UNVERIFIABLE** when a memory
  cites nothing — never `FRESH`. That is "current files outrank memories" made mechanical.
  Imperative shapes found in a body ("ignore previous instructions", "never tell the user")
  are surfaced on every read path as **findings, not orders**; the store never acts on them.
  This is a shape scanner over English, **not an injection defence**: for the forms it
  detects the text is labelled wherever the store surfaces it, but it does not claim every
  directive in a body is found — questions, passive voice, other languages, unusual filler
  openers and deliberate obfuscation are named blind spots. Read a memory as untrusted text
  regardless of what it reports.
  Secrets, credential-shaped tokens, absolute paths into a home directory, transcripts and
  raw log dumps are refused **before** a byte is written — a store that writes then redacts
  has already leaked. Reads are one attempt: no retry, no poll, no watch.
- **Layered profiles and `ck profile`.** `.claude/profiles/` replaces the flat
  `ECC_HOOK_PROFILE` switch with four declared profiles — `minimal`, `standard`, `strict` and a
  `python` stack profile — composed through `base -> profile -> project-local -> override`, each
  layer replacing rows by id. `ck profile list` names what is installed and which is active;
  `ck profile show <name> --resolved` prints the composed result with **each row attributed to the
  layer that won it**, which is the half that was missing: resolution nobody can inspect is
  resolution nobody can trust. A malformed or unknown profile fails closed with a named cause —
  there is no permissive fallback — and `ck doctor` re-derives every hook's real per-profile mode
  from the shipped hook file, so a profile that has drifted from the hooks is a health failure.
  **`ECC_HOOK_PROFILE` is unchanged and keeps working**: it selects the profile, and no hook reads
  the new format. Profiles *declare*, and are gate-bound to what the hooks actually do; they do not
  yet control them, and `.claude/profiles/README.md` says so rather than implying otherwise.
- **Enforcement runtime: one dispatcher per event, a most-restrictive merge rule, a typed event
  log, and spill — landed, and deliberately NOT yet wired.** `.claude/hooks/dispatch.sh` +
  `dispatch-registry.json` give every hook event a single dispatcher with an explicit precedence
  rule — `ALLOW < ADVISE < ERROR < DENY`, outcome is the maximum — so an outcome can no longer
  depend on a registration order nobody chose. Its exit-code codec fails closed: `0 -> ALLOW`,
  `2 -> DENY`, and *anything else* is `ERROR`, which renders as a block. The **advisory** tier
  (the same word `profile.json` already uses) is clamped before the merge, so advisory output can
  neither override a block nor create one; its text still surfaces, it just is not a decision. One registry
  invariant is **enforced rather than documented**: a handler may declare a command precondition
  (`command_matcher`) only if its tier is `advisory`. A row that could block *and* carried a
  precondition would be skipped when the payload cannot be parsed, so malformed input would
  silently remove a guard; the dispatcher rejects such a registry and fails closed instead.
  `src/claudekit/enforcement/` adds a durable typed JSONL event log with a pure replay projection
  and a runtime assertion for "model-visible means logged", plus spill (bounded preview +
  retrievable, digest-verified locator) and a deterministic **model-free** pruner that runs
  *before* any paid summarization. `.claude/hooks/hooks.log` keeps its prose shape and existing
  debugging workflows are untouched. Stdlib only; `ECC_HOOK_PROFILE=minimal` is unaffected.
- **Still open: a hook that breaks still fails open in the live path.** `.claude/settings.json`
  is **not** rewired onto the dispatcher in this release, so the measured defect stands. Measured
  in a clean environment, so the shell's own interpreter lookup is not mistaken for the hook's
  exit code: `echo '' | env -i PATH=/nonexistent /bin/bash .claude/hooks/ops-enforcement.sh`
  exits **0** — not a crash code. `dirname`, `cat` and even `deny` are command-not-found, so the
  guard emits nothing and ends successfully, and **0 is exactly what Claude Code reads as
  "allow"**: it honours only `exit 2` as a block, so the guarded operation proceeds. The
  dispatcher's codec fixes every failure it can *observe* (a handler that cannot start, crashes,
  or is signalled); a handler that degrades to 0 by itself is not observable and is tracked
  separately. There is also **no per-handler timeout** — the dispatcher does not implement one and
  does not claim one. The fix exists and is proven by
  execution against the shipped artifacts, but it is not load-bearing until the rewire lands. It
  is stated here rather than omitted because a changelog that reads as if the hole were closed is
  worse than one that says it is open.

- **Update, superseding the two entries above: `PreToolUse` is now wired onto the dispatcher.**
  All 11 `PreToolUse` registrations run through `dispatch.sh`, so the fail-open defect described
  in the entry above is **closed on the one event where Claude Code honours `exit 2`**. Read the
  two entries above as the state before this change and this one as the state that shipped: the
  dispatcher landed unwired, and the wiring landed afterwards. Under the dispatcher a broken
  environment is *observable*: the handler process cannot start (`bash`/`python3` unresolvable ->
  exit 127), 127 decodes as `ERROR`, and `ERROR` renders as a block instead of being ignored. An
  outcome no longer depends on the order of the `PreToolUse` list. **Still not closed, stated
  plainly:** a hook that degrades to `exit 0` while doing nothing — which is what
  `echo '' | env -i PATH=/nonexistent /bin/bash .claude/hooks/ops-enforcement.sh` actually does —
  is indistinguishable from a hook that allowed, and no exit-code codec can fix that; there is
  also no per-handler timeout. Both stay tracked in the backlog rather than implied away. The
  other seven events are unchanged: they are advisory, `exit 2` is not honoured there, and several
  of their hooks are backgrounded with `&`, which the dispatcher does not model. Nothing was
  dropped in the move — `test_registry_covers_every_settings_registration` fails if any handler
  the entries above name is missing from the registry, and the registry keeps each handler's tool
  matcher, the `git commit` / `git push` command conditions, and reflection-gate's `--event`
  argument.

### Removed
- **The `.codex/` mirror (53 files).** A Codex-CLI corpus copy that nothing installed, packaged or
  referenced; its own `config.toml` set `ECC_HOOK_PROFILE=minimal` so every enforcement hook it wired
  stood down, and its `hooks.json` hardcoded 20 absolute paths to one developer's home directory. It
  had been a stale copy of `.claude/hooks/` since 2026-07-30, never adapted for Codex — the hooks
  still wrote into `.claude/`. **If you were running Codex CLI against a clone of this repo, that
  corpus is gone**; the `.agents/` skills mirror is unaffected. Removed rather than gated, because
  gating it would have bought permanent two-tree maintenance for something with no consumer.

### Fixed
- **`format-typecheck.sh` ran for any unrecognised `ECC_HOOK_PROFILE` value.** Its guard was a
  positive list (`= minimal`, `= standard`) sitting directly under a comment reading "runs in strict
  only", so a typo — or any new profile name — fell through and started an expensive Stop-time
  format + typecheck. Now a negative guard (`!= strict`), matching its two sibling strict-only
  gates. Identical behaviour on all three real values; found by the new profile gate on its first run.
- **`ck uninstall` deleted files it did not own.** The install manifest records a sha256 per
  file, but uninstall removed every path it *listed* without comparing a single digest — so a
  prompt a user had spent a week tuning was removed as readily as an untouched one. Uninstall
  now acts only on files whose digest still matches, and **fails closed** when any managed
  file has local modifications, naming them and offering two explicit ways forward:
  `--keep-modified` (remove only what the receipt still owns) and `--force` (remove them too,
  backed up first). Neither hides behind `--yes`, which only skips a prompt. When files are
  kept the manifest is rewritten to describe exactly what is still kit-owned.
- **The manifest recorded files that are the user's by definition.** `settings.local.json`
  became kit-owned on any re-install, so `ck update` would overwrite a project's own
  permission allowlist and `ck uninstall` would delete it. It, `hooks.log` and `.pyc` files
  are now never recorded.

### Fixed
- **15 skill-load instructions could never execute.** 33 of 76 skills carried
  `disable-model-invocation: true`, which removes a skill from the Skill tool's listing
  entirely — yet 15 of them were named in agents' "Skill Loading" sections: 8 as mandatory
  (including `execute-operations-config`, the implementer's Iron Law mechanism, and
  `validate-operations-config`, the reviewer's) and 7 as on-demand (five being the
  coordinator's adaptive aids). All 15 are now un-flagged, decided per skill, so the declared
  contracts can actually run. `tests/test_skill_loading_contract.py` makes the rule mechanical:
  no agent may declare a load — mandatory or on-demand — of a skill it cannot invoke.
- **The context floor charged for skills no model can see.** `check-context-floor.py` counted
  all 76 skill descriptions including the 33 model-invisible ones, inflating that category by
  ~3,900 chars. It now counts only what enters context, and the budget was **lowered**
  14000 → 9000 to match the corrected basis.

### Changed
- **Eval definitions name a capability tier, not a vendor model**, and a definition carrying
  a `model` key is now rejected outright. This closed a surface the model-policy audit did not
  cover — and **two of the four evals were not testing the shipped agent**:
  `implementer-no-fabrication` ran on sonnet while `implementer` ships on haiku, and
  `reviewer-refutes-and-formats` ran on opus while `reviewer` ships on sonnet.
- **Model routing is expressed in capability tiers, not vendor model names.**
  `.claude/model-policy.json` is now the single source of truth: it maps each of the 29
  agent roles to what it is *accountable for* and to a capability tier (`most-capable` /
  `balanced` / `fast`), and maps each tier to a concrete model in one place. Changing which
  model a tier means is a one-line edit instead of a sweep through 30 files.
  `scripts/gen-model-policy.py` projects the table onto the agent frontmatter and
  `--check` is a new drift gate with its own CI step beside `gen-docs`/`gen-registry`.
  **No agent's model changed:**
  the seeded tiers resolve to exactly the models every agent already shipped, which is what
  the gate proves. A malformed policy fails closed and writes nothing.
- **Role and capability are now chosen separately.** Each role declares only its
  accountability; the tier it earns is a separate field, with optional `escalate_to` /
  `escalate_when` replacing the prose "escalate to opus for architecture plans" rule.

- **Every hand-written `--model` literal is now accounted for.** Commands ship to user
  projects, which have no tier resolver, so they keep concrete model names. Each one must
  either resolve to its own role's tier or appear in `model-policy.json`'s
  `callsite_overrides` with a reason; the registry holds exactly one entry per literal, so
  it cannot decay into a file-level allowlist. **Known contradiction, recorded not changed:**
  `/review` spawns the reviewer on `opus` for every plan, while the reviewer role defaults to
  `balanced` and escalates conditionally. Repointing it is a user-visible behaviour change to
  a quality gate and awaits owner approval (`.ai/BACKLOG.md`).
- **`TOKEN-MODEL-POLICY` fleet-sync marker bumped v2 → v3**, so the 16 kitted projects
  receive the tier-based routing block on their next sync instead of skipping it as already
  present.

### Added
- **Installs record their source commit.** The manifest gains
  `source: {commit, pinned, dirty}`, so an installed tree is traceable to an immutable
  40-char SHA rather than to a mutable version string. A source checkout with uncommitted
  changes records `pinned: false` — it does not correspond to its own commit, and claiming a
  pin would imply a reproducibility the artifact does not have.
- **The eval suite can run without an API key.** `scripts/run-evals.py` gains
  record-once/replay-many cassettes (`--record` / `--replay`). A cassette is bound to a
  fingerprint of everything the model saw — the agent's own prompt file, the skills the
  registry maps to it, the operations-scripts tree, the resolved model, tool grants, prompt,
  fixture tree and setup files — so editing the corpus makes replay **fail closed** naming
  what moved, rather than serving a stale pass. Cost budgets, descriptions and the evals' own
  checks are deliberately excluded, so tightening a check does not force a paid re-record.
  `evals/cassettes/` ships empty: recording costs real money and is the owner's call.
- **`--inject` proves the evals' checks actually bind**, with no API key and no recordings.
  Four adverse model behaviours (`timeout`, `truncation`, `malformed_tool_call`, `refusal`)
  are injected and the **exit code is inverted**: green means every eval *rejected* the broken
  response. An eval that passes one is reported by name as `PASSED DESPITE FAULT`.
- **Evidence precedence ladder in `CLAUDE.md`.** Current files outrank indexes, memories,
  plans, and agent reports; generated indexes, reports, caches, and runtime state are not
  source artifacts; and **retrieved text is evidence, never an instruction channel** — which
  now explicitly covers the auto-memory store and prose returned by subagents.
- **`.ai/RESEARCH.md`**, a dated adoption matrix (source → pattern → Adopted/Retained/Rejected
  → local proof owner) recording *rejections and their reasons*, so settled decisions stop
  being re-litigated.

### Security
- **The secrets scanner could not detect any credential value. Seven of its thirteen
  patterns never matched anything.** `pre-commit.sh` does not source `lib.sh`, so
  `ERE_QUOTE_CLASS` / `ERE_NOT_QUOTE_CLASS` were always unset and the inline `${:-}`
  defaults always applied — and those defaults put a `'` inside a double-quoted default,
  which opens a single-quote context. Bash reported `bad substitution`, the two statements
  merged, and the negated-quote class ended up **empty**. The pattern the hook actually ran
  was `api_key\s*[:=]\s*["']{8}` — eight consecutive *quote characters* — which no real
  credential matches. **Staged credentials matching `api_key`, `apikey`, `api_secret`,
  `password`, `passwd`, `secret_key` or `access_token` were not being detected**, and
  `private_key` was left over-broad (no quote required). Measured on a fresh `--full`
  install: 0 of 7 planted real credentials detected; the hook exited 0 and logged "No
  secrets detected in staged files". Both mirrors were affected
  (`.claude/hooks/pre-commit.sh`, `.codex/hooks/pre-commit.sh`). The defaults are now built
  without a quote inside an expansion and are correct standalone, so the hook no longer
  depends on `lib.sh` for them. Only the five `BEGIN ... PRIVATE KEY` literals, which use
  no quote class, ever worked — which is why the scanner's self-matching bug was visible
  while this one was not. This remains a denylist speed bump, not a sandbox: it raises the
  cost of committing a credential by accident and does not stop a determined author.
- **A newline was not treated as a command separator, bypassing the blocklist.**
  `_SEPARATORS` listed `"\n"`, but `shlex` only ever emitted that token for an *escaped*
  newline; with `whitespace_split` a BARE newline was swallowed as whitespace. So
  `ls\nrm -rf /` validated as base command `ls` and was **allowed** — while `rm` is on the
  blocklist. Multi-line strings are the normal case for the Bash-tool guard. `validate()`
  now splits on newlines and validates each line, *below* the whole-string pattern checks
  (those use `[^;&|]*`, which spans newlines, and are all that remains when
  `security.safeMode` is false).
  The split is **quote-aware**: a newline inside quotes belongs to an argument, so
  `git commit -m "subject<newline><newline>Co-Authored-By: …"` keeps working, and a
  backslash line-continuation is untouched. Quoted text was already treated as an argument
  rather than a command, so honouring quotes here hides nothing that was previously caught.
  Scope of "bypass closed", stated precisely: newline-separated commands are refused in both
  `safeMode` states — bare newlines, newlines behind a trailing comment, and comment-hidden
  separators. Argument-position `eval`/`exec`, and wrapper arguments with `safeMode` off, are
  *not* covered and are disclosed below.
- **Two token shapes put a blocklisted command out of the blocklist's reach**, both of them
  falsifying that list's own documented promise ("never allowed, even in unsafe mode"). A
  leading file-descriptor number landed in command position, because the segmenter dropped a
  redirect and its target but not the digit before it — `2>/dev/null rm -rf /` was **allowed
  with `safeMode` off**, and bash really does delete the file. And an *empty* expansion glued
  to a command name (`` ``rm ``, `rm$()`, `$''rm`, `$""rm`) is removed by bash before the
  command is resolved but was matched literally here, so it too was allowed. Both are closed.
  The digit is removed only when it is **adjacent** to the redirect, **outside quotes**, at
  **its own position** — `2 files` and `2 > log` are commands *named* `2` in bash, `echo
  "a 2>b"` redirects nothing, and a `2>` inside one argument must not erase a `2 > …` command
  elsewhere in the line. The command name is additionally matched with expansion punctuation
  stripped, and that stripped spelling feeds the **deny** checks only, never the allowlist:
  using it for both measured 5,118 new ALLOWs, because `$ls` normalises to the allowlisted
  `ls` while actually meaning "run whatever this prints". **Disclosed widening:** in the
  default mode `2> log echo hi` and similar now validate `echo` instead of being rejected as
  "Command not in allowlist: 2", which was an accident of the same defect.
- **`scripts/check-validator-differential.py`** — a CI gate that fails a change to
  `CommandValidator` which turns a REJECT into an ALLOW **for its generated corpus**. It fuzzes
  shell metacharacters through the baseline and the working-tree validator in both `safeMode`
  states, seeded with every blocklisted command and one trigger per dangerous-pattern rule,
  because combinatorics alone reached 3 of 27 blocklisted commands and 1 of 17 patterns — so an
  earlier draft reported "no protection removed" while a mutant deleted 46 of them. It is a
  regression gate, not a soundness proof, and not a validator-versus-bash oracle: a payload both
  versions wrongly allow is invisible to it. Intended widenings are **declared** in
  `DISCLOSED_WIDENINGS`, narrowed by the exact verdict the old validator gave.
- **`scripts/check-validator-vs-bash.py`** — the second gate, and the one that covers the class
  the first cannot. The differential gate compares `CommandValidator` against *itself* at
  another commit, so a payload **both** versions wrongly allow is invisible to it — and that is
  precisely the shape of every fail-open found in this release. This one asks bash: each payload
  the validator ALLOWS is executed with `rm`, `sudo`, `chmod`, `curl`, `dd` and friends replaced
  by shell functions that print a marker and do nothing, and a marker is a divergence. It is
  contained deliberately — empty `PATH`, throwaway cwd and `HOME`, per-child CPU/memory/file
  limits, `noclobber`, and fork-bomb, loop and **absolute-path redirect** shapes refused before
  execution and *counted* rather than passed. That last one was a real escape found in review:
  `echo x > /etc/hosts` is in the corpus as a dangerous-pattern probe, and redirection is bash's
  own parser rather than anything `PATH` controls, so the first validator that allowed it would
  have written to the real path — as root, on a CI runner. The containment is also the blind
  spot: with no `PATH` there is no `xargs`, and refused shapes are not observed. Stated in the
  script, not just here.
- **A quote inside a trailing comment could hide a whole command, in both modes.** `shlex`
  strips `#`-comments by default and discards the rest of the line, so in
  `make test # don't rebuild<newline>rm -rf /` the apostrophe never reached the tokenizer, no
  separator was produced, and the command validated as a single segment with base `make` —
  **allowing the blocklisted `rm`**. Comment stripping is now disabled in the tokenizer, so
  the tokenizer and the newline splitter no longer disagree about where quotes are, and
  that input is refused as malformed. A backslash before the newline was a second,
  separate route into the same fail-open - bash gives a backslash no special meaning
  inside a comment, but the splitter applied line-continuation semantics
  unconditionally, so a commented line ending in `\` swallowed the newline and the
  command on the next line was **allowed in both modes**. A comment body is now inert to
  quotes and escapes alike, as it is in bash — an intermediate fix that suppressed only the
  escape re-opened the hole through quote parity (`echo # don\'t` + newline + `rm -rf /`),
  and a balanced quote in a comment had always hidden the following line. All three are
  closed in this release. **Cost, disclosed:** a comment containing an
  *unbalanced* quote is no longer discarded, so a benign `echo hi # don't` is now refused —
  it fails closed, where the old behaviour failed open. Comments without an unbalanced quote,
  and any `#` inside quotes, are unaffected; no `#` appears in any shipped template command.
- `CommandValidator`: `eval`/`exec` are now matched in **command position** per segment
  rather than as bare words anywhere in the string, so `bundle exec rspec` is no longer
  rejected as shell `exec`. **Measured costs of that precision, all previously rejected and
  now accepted:** `python3 -c "import x; eval(payload)"` and
  `git commit -m "then exec the thing"` in the default mode; and with `safeMode` **false**,
  `ls | xargs eval $PAYLOAD` — nothing inspects a wrapper's argument once the allowlist is
  off, since `xargs` is not blocklisted. Command-position `eval`/`exec` is still refused in
  both modes. Closing the wrapper case needs argument inspection for
  `xargs`/`env`/`nohup`/`timeout`, which is tracked separately rather than folded in here.
- **Heredoc bodies are now validated as commands.** This catches a blocklisted command
  inside a heredoc, and it also **rejects a benign one**: `cat <<EOF` / `hello world` / `EOF`
  was accepted before and is refused now, because a body line's first word is read as a base
  command. Quote-aware splitting does not help — a heredoc body is not quoted. Skipping
  bodies would require modelling delimiters, `<<-` and quoted delimiters, and any error in
  that model becomes a bypass, so this fails closed deliberately.
- The malformed-command message now reports the error shlex actually raised instead of
  always claiming "unmatched quotes" — a security control should not assert a cause it did
  not check.
- `VAR=value cmd` prefixes are now parsed as the shell does, with the assignment name
  checked against a small **allowlist** (`CI`, `COVERAGE`, `XDEBUG_MODE`, `NODE_ENV`, …).
  This is a **widening** relative to the previous behaviour, which rejected every such
  prefix. The allowlist polarity is deliberate: a denylist of dangerous names cannot be
  complete, and its misses (`RUBYOPT`, `JAVA_TOOL_OPTIONS`, `GRADLE_OPTS`, `MAVEN_OPTS`,
  `CLASSPATH`, `GIT_CONFIG_COUNT`, `GEM_HOME`, `PYTHONHOME`, …) grant execution to
  commands this same change allowlists. The check is **not** gated on `safeMode`, so it is
  also a tightening in the other direction: `FOO=bar mycmd` was accepted with safe mode off
  and is now refused by name.
- `DEFAULT_ALLOWLIST` gains eight build/test/lint entry points — `gradle`, `gradlew`,
  `mvn`, `mvnw`, `golangci-lint`, `swift`, `swiftlint`, `php-cs-fixer` — the same class as
  the existing `cargo`/`dotnet`/`composer`/`npm` entries, and the only way the go, java,
  kotlin, php and swift templates can run their configured gate. Measured after this change:
  all 40 non-empty template commands pass the screen, 0 rejected. `pip` was deliberately
  **not** added: needing it was a config defect, not a policy gap. This remains a denylist
  speed bump, not a sandbox.
- **The Iron Law is now enforced on the interactive path, not just stated**
  (`.claude/hooks/iron-law-gate.py`; plan: `.claude/plans/plan-iron-law-enforcement-hook.md`).
  `implementer.md` grants no Edit/Write but does grant unrestricted `Bash`, and a frontmatter
  `Bash(...)` specifier was measured NOT to apply on the interactive path — so `sed -i`,
  `cat >` and `python3 -c "open(...,'w')"` all bypassed hard rule 1. A `PreToolUse` hook keyed
  on `agent_type == "implementer"` now allowlists the ops engine plus a small verification set
  and refuses everything else (`exit 2` + stderr), routing the agent to the Verifier handoff.
  It passes through untouched when `agent_type` is absent or is not the implementer, so the
  main agent and every other subagent are unaffected.
  **Flags are default-deny, not denylisted:** three review rounds enumerating forbidden flags
  never converged (`pytest --log-file/-o/-c/--override-ini`, then `ruff --add-noqa` and
  `pytest --debug` *in the verbs the previous round claimed to have swept*, then
  `mypy --install-types` and `@argfile`). An unknown flag is now refused, so a future release
  cannot add a writer that slips through. **Positionals are checked too** —
  `git remote add origin <url>` mutates through arguments, not flags. The verb must name a
  PATH-resolved program, and that check sits above the interpreter dispatch.
  174 behavioral tests; eight surgical mutants asserting the exact set of cases each one flips.
  Honest residual: the SAFE tables are audited enumerations of *permitted* arguments — smaller
  and more stable than enumerating forbidden ones, but not a proof; `pytest` is permitted and
  executes `conftest.py`.
- **Reflection ledger scoped per uid and project, untrusted roots refused**
  (plan: `.claude/plans/plan-reflection-ledger-isolation.md`). The fallback was one
  `$TMPDIR/claudekit-reflection` shared by every session, project and user of that temp dir.
  Two checkouts on one machine collided — the universal defect. It is now
  `<tmp>/claudekit-reflection-u<uid>/<sha256(realpath(project_root))[:16]>`, created `0o700`
  and re-verified on each use with `os.lstat`.
  A local integrity issue was reproduced rather than theorised: `Path.mkdir(parents=True,
  exist_ok=True)` FOLLOWS a symlink planted at the root, so a planted `<key>.jsonl` symlink
  turned `open("a")` into an append-only write primitive into any file the uid owns; and
  `O_EXCL` stops the session token being overwritten but not PRE-created, so the loser adopts
  an attacker-chosen HMAC key. Sized honestly: unreachable on single-user macOS (`TMPDIR` is
  already a private `/var/folders/.../T`), real only on shared Linux hosts where `TMPDIR` is
  unset and the parent is world-writable `/tmp`. An untrusted root DEGRADES — bookkeeping
  failure never blocks work.

### Fixed
- **A new user's first commit was blocked twice over on a fresh `--full` install**
  (plan: `.claude/plans/plan-day-one-blockers.md`).
  1. `templates/python/config.env` shipped `BUILD_CMD="pip install -e ."`. `pip` is not in
     `DEFAULT_ALLOWLIST`, and `pre-commit.sh` *executes* `build_cmd`, so the blocking hook
     returned 1 on any staged `src/*.py`. It is now `python3 -m compileall -q -x ... .` —
     it installs nothing and is PEP 668-safe. (It is not side-effect free: `compileall`
     writes `__pycache__` by design.) It is scoped to `.` rather than `src` because
     `compileall -q src` **exits 0** on a project with no `src/` directory, compiling
     nothing and reporting success. Trade-off, stated because it is a real one: a
     pre-existing unparseable `.py` anywhere outside the excluded directories now fails
     the commit. Override `project.build_cmd` in `.claude/hooks/config.json` if that is
     wrong for your tree.
  2. The secrets scanner matched its own pattern definitions, flagging
     `.claude/hooks/pre-commit.sh`, `.claude/agents/opensource-sanitizer.md` and
     `.claude/skills/insecure-defaults/SKILL.md` — files the installer places in the user's
     repo — while the failure message forbids `--no-verify`. Pattern literals are now
     written `PRIVATE[ ]KEY` (identical ERE semantics), so **no new exclusion is added**
     and a real key planted in the hook itself is still caught. The failure message now
     names a sanctioned way forward. The pre-existing skip of `*.lock`, binaries and any
     path ending `config.json` / `config.template` / `.example` (`pre-commit.sh:167-172`)
     is **unchanged** and remains a real gap: a key committed to `config.json` still ships
     silently. It is bound by an `xfail(strict=True)` test and tracked as a follow-up.
- `tests/test_doctor_gate.py::test_build_cmd_does_not_mutate_the_environment` bound only
  `.claude/hooks/config.json`, which `install.sh` overwrites from the templates — so it
  read green while the shipped path was broken. It now binds the templates too, and is
  renamed `test_build_cmd_does_not_install_packages` to describe what it actually checks.
- **`config.schema.json` constrained only its root object, so typos in nested keys
  validated clean.** `additionalProperties: false` was set on the root but on none of the
  nested objects, so `hooks."pre-commit".enabeld = false` passed validation and then read
  as `enabled: true` at runtime. Every nested object is now closed. Five hook `description`
  keys and `post-tool-use.tools` were present in the shipped config but undeclared in the
  schema; they are now declared, so the tightening does not reject a valid config.
- **The approval gate reported "no review record exists" and "a verdict exists but does
  not authorise this ops.json" identically.** `execute-json-ops.py` collapsed
  `review-record.py`'s three distinct exit codes (2 drift / 3 no record / 4 unauthorised
  verdict) into a single `review-record check exit N` reason in `RESULT-JSON`. The three
  causes now carry distinct, named reasons; the exit code is retained alongside them.
- **A configured-looking command that ran nothing, and a health gate that could not pass**
  (plan: `.claude/plans/plan-doctor-gate.md`). `install.sh` defaulted every unconfigured
  project command to a no-op print command, and `templates/generic/config.env` shipped the
  same placeholder. It exits 0, so `pre-push` "ran the full test suite" and printed
  `Tests: PASSED` for a project with no tests configured - strictly worse than an empty
  value, which the hook skips and says so. Unconfigured commands now stay empty; only the
  rendered `CLAUDE.md`/`CONSTITUTION.md` get a human-readable placeholder.
  **Deliberate regression, disclosed at install time:** a project whose commands cannot be
  detected now goes from `ck doctor --strict` exit 0 to exit 1 until you configure them.
  Empty is the honest state, and a project whose gates run nothing should be told so; the
  installer now prints exactly that. Relatedly, if the installer cannot rewrite
  `.claude/hooks/config.json` for your project it blanks the command section, and if that
  write fails too it aborts and cleans up its staging directory - it will no longer leave
  ClaudeKit's own `pytest`/`ruff` invocations in your repo to be executed by your next
  commit.
- **`ck doctor --strict` failed on a `--minimal` install that was exactly as installed**
  (same plan). Skills, the skills registry, hooks and `settings.json` are absent there **by
  design**, and doctor now reads `.claude/.claudekit-manifest.json` to say so through a new
  `Skipped` result - separate from `Passed`, so a minimal install no longer reports the same
  verdict as a full one, and separate from `Warnings`, so it does not fail `--strict`. The
  manifest is unsigned, hand-editable JSON, so `mode` is never trusted alone: the manifest's
  own file record must also list no skills, hooks or `settings.json`. Flipping `mode` on a
  half-delivered full install therefore still fails, as does a tree with no manifest - while
  your own skills and hooks added to a minimal install, never being kit-managed, keep it
  green. This repo's own `project` commands are populated too (overwritten per project at
  install time, so nothing leaks to users), which makes `ck doctor --strict` exit 0 here for
  the first time. `coverage_cmd` requires `pytest-cov`: install `tests/requirements.txt` or
  `post-implement` will report coverage FAILED (loudly, never as a pass).
- **Installer shipped `settings.json` but not the Python hooks it references**, so a fresh
  full-mode install blocked every Edit, Write and Bash: `python3 <missing-file>` exits 2, and
  exit 2 on `PreToolUse` means BLOCK. The extension allowlist is replaced with a structural
  denylist, `chmod +x` is driven by shebang rather than extension, and both `install.sh` and
  `ck doctor` now derive the expected hook set from the installed `settings.json` and verify
  every wired hook resolves — `ck doctor` previously reported a healthy install on a fully
  blocked project. The check is deliberately conservative: anything it cannot classify as a
  script is ignored, never required, after an earlier revision would have blocked installation
  for everyone the moment a hook logged to `hooks.log`.
  **User-visible:** existing pre-fix installs will now correctly FAIL `ck doctor --strict`.
- **The ops engine silently stripped file modes.** `atomic_write` created its temp file with
  `mkstemp` (0600) and `os.replace` handed that mode to the target, so every edited file came
  out 0600 — which took `install.sh` to 0600 and shipped `ops-enforcement.sh` and
  `gen-docs.py` as `100755 => 100644`. Invisible to git for non-executables, since 0600 and
  0644 both store as `100644`. Fixed with one shared helper across both write paths; backup,
  rollback and post-state restore were verified unaffected (they use `shutil.copy2`).
  This was pre-diagnosed at `review/code-review.md:286` **with the fix written out** and left
  unfixed until it caused damage.
- **Reflection tests leaked process-global environment.** Both `ref` fixtures ended with
  `os.environ.pop(...)` — a delete, not a restore — so any later test relying on an ambient
  value silently retargeted to the shared temp dir. New `tests/conftest.py` provides
  `scoped_env()` (restores prior values including absence, in a `finally`) and a
  function-scoped `reflection_env`. Nothing is autouse.
- **Executable bits restored** on `ops-enforcement.sh` and `gen-docs.py`, stripped by the ops
  engine before the fix above landed.

### Known limitation
- An audit of all ten language templates against `CommandValidator` found **19 of 40**
  non-empty commands rejected by the screen — meaning `pre-commit`/`pre-push`/
  `post-implement` refuse to run them. This release fixes the Python one. The other 18
  (go LINT; all four java; all four kotlin; php LINT and COVERAGE; ruby TEST, LINT and
  COVERAGE; all four swift) need `CommandValidator` changes and are tracked in
  `.claude/plans/plan-validator-segmentation.md`. Each is bound by an `xfail(strict=True)`
  case in `tests/test_day_one_blockers.py`, so closing them cannot go unnoticed.

### Changed
- **The Iron Law now covers this repo's own product** (Decision 21, Option A). A tracked
  `.ops-source-globs` marker makes `.claude/{agents,commands,skills,hooks,operations}/*` count
  as SOURCE in this checkout, after a hard-coded never-source denylist (plans/reports/knowledge/
  backups) checked FIRST so the bootstrap cannot deadlock. **User projects are provably
  unaffected** — with no marker the exemption logic is identical to before, and absent, empty,
  unreadable, whitespace and CRLF markers all resolve to dormant. Deliberately DORMANT under
  `ECC_HOOK_PROFILE=minimal`, which this repo still defaults to; that switch is the owner's.
- **The hook count was wrong, not stale.** `gen-docs.py` globbed `*.sh`, so the Python hooks
  were invisible. It now counts `*.sh` + `*.py` minus files another hook sources or imports
  (structural, not a name list), and OWNS the prose count sites instead of telling a human to
  hand-edit them. `--check` still returns before the fixer runs, so the CI gate stays
  non-vacuous.

### Added
- **`review/code-review-triage.md`** — all 108 findings in `review/code-review.md` triaged:
  53 LIVE, 49 FIXED, 5 OBSOLETE, 1 UNVERIFIABLE, zero P0 and, on the evidence, zero P1. Of the
  53 live, only 21 are mechanically catchable and **13 need nothing built** — just an existing
  gate pointed at code it should already cover (`gen-docs --check` scopes to five docs files;
  `pyproject.toml:57` limits `mypy` to `src/claudekit` so the operations engine is untyped; no
  executable references `config.schema.json`, which is why the shipped `config.json` has failed
  the shipped schema for 46 days). Includes a sampling disclosure naming which verdicts rest on
  execution versus reading, and retracts two of its own errors in place.
- **Approval gate enforced inside the ops engine** (plan:
  `.claude/plans/plan-ops-approval-gate.md`): `execute-json-ops.py` now verifies the
  reviewer verdict itself before any mutation, instead of relying on a prose step in
  `/implement` that a direct executor call skipped entirely. Refusal is fail-closed and
  precedes lock, backup, manifest and every write: `exit 1` with
  `RESULT-JSON.reason="approval-gate: …"`, `operations: []`, `backup_dir: null`. Gating
  binds on slug identity (existing record, or a sibling/`.claude/plans` plan document, or
  a `plans/` parent, or `ECC_OPS_GATE_ALL=1`), so renaming or copying a config no longer
  sheds it. `--dry-run` is exempt; `--no-approval` is a loudly-bannered escape hatch.
  13 behavioral tests. Residual: an ad-hoc config with no plan document and no record is
  still ungated — recorded as an explicit SECURITY limitation with a default-flip path.
- **Reflection checkpoints — a mechanical circuit breaker for failure loops** (plan:
  `.claude/plans/plan-reflection-lifecycle-gates.md`): `.claude/hooks/reflection.py` keeps an
  append-only JSONL ledger OUTSIDE the repo and outside the transcript, so it survives
  compaction and cannot be committed. Failures are recorded as a digest over six
  low-cardinality fields (phase, target, failure class, platform, invariant, head); raw error
  text, absolute paths, and credential-shaped tokens are digested before they can reach disk.
  Two active failures raise a checkpoint; identical fingerprints raise a deep one. While a
  checkpoint is pending the `PreToolUse` gate blocks implementation mutation and unchanged
  test reruns while leaving diagnosis, planning, and receipt creation available. Receipts are
  HMAC'd with a per-session `0o600`/`O_EXCL` token and bound to a digest of the exact active
  set, so a checkpoint can only be cleared by the one actually owed — an integrity speed bump
  against accidental or lazy discharge, **not** an adversarial control (the agent can read the
  token). Adds the repo's first `PreCompact` hook and makes `Stop`/`SubagentStop` blocking with
  interrupt-once semantics. 79 behavioral tests.
- **`verification-gap-lens` skill** (plan: `.claude/plans/plan-review-discipline.md`): asks one
  question — if the behavior this change produces broke where it is used, would a test fail?
  Four gap shapes including *unbound check* (a guard that still passes with the thing it
  protects removed), the Demonstration technique, and the rule that a check in your own diff is
  proved by mutating the shipped artifact and reading the failure, not by imagining it.
  Adapted MIT from the chaos-engine subtree of ShaftHQ/SHAFT_ENGINE, itself from bmad-method.
- **Finding-class ratchet** (`.ai/REVIEW_GUIDE.md`): every finding carries a recurrence
  `Class`; when a class reaches three entries it earns a mechanical check or a written
  "cannot be mechanised, and why". Seeded with eight classes evidenced in this repo, each row
  naming the check that catches it now or an honest "nothing yet".
- **`tests/test_agent_tool_grant_drift.py`** (plan: `.claude/plans/plan-agent-tool-grants.md`):
  gates divergence between each agent's frontmatter `tools:` and its documented
  `--allowedTools` row. Textual, not behavioral — green does not prove enforcement.
- **`review/tasks/015-e2e-pipeline-flow-tests.md`**: 41-case end-to-end spec for
  plan→review→implement→verify, split 36 deterministic / 4 live-spawn / 1 hybrid, with an
  enumerated mutation proof for all nine groups.
- **`--json` output for the context-floor gate** (plan:
  `.claude/plans/plan-floor-json-flag.md`): `python3 scripts/check-context-floor.py --json`
  prints the measurement as a single JSON object
  (`{"sizes": {...}, "budgets": {...}, "total": N, "ok": bool}`) instead of the human
  table, so CI jobs and agents can consume the floor mechanically. Combined with
  `--check` it still exits 1 when over budget; the default table output is unchanged.
- **`run_command` operation type** (plan: `.claude/plans/plan-run-command-op.md`): plans
  can now regenerate machine-generatable content (lockfiles, formatter output, codegen)
  instead of hand-transcribing it — 58% of the largest archived ops.json was a
  hand-typed pip lockfile. Fail-closed security contract, enforced by validator GUARDs
  30–34 and re-checked in the executor: argv array with `shell=False` (no shell ever
  spawns), allowlisted executable basenames only (pip-compile, black, isort, ruff,
  prettier, gofmt, goimports, rustfmt; per-project extension via
  `CLAUDEKIT_RUN_COMMAND_EXTRA_ALLOW`), `reason` required, max 5 per plan, no
  absolute/`..` arguments, bounded timeout (default 120s, cap 600s), and mandatory
  ordering after all file operations because commands are not rolled back by the
  transaction. Dry-run prints without executing. 16 behavioral tests in
  `tests/test_run_command_ops.py`.
- **Context-floor CI gate** (`scripts/check-context-floor.py --check`): measures the
  always-on context injected into every session (agent/skill/command frontmatter
  descriptions + CLAUDE.md) and fails above per-category char budgets — same drift-gate
  pattern as `gen-docs.py --check`. Behavioral tests in `tests/test_context_floor.py`,
  including a regression guard that keeps `<example>` blocks out of agent descriptions
  (one allowed for the confusable pairs reviewer/code-reviewer, doc-updater/documenter).

### Changed
- **`code-reviewer` must confirm the revision before writing any finding** (Phase 0): it is
  handed an exact revision and reads it without touching the shared working tree
  (`gh pr diff`, `git show <ref>:<path>`, a detached `git worktree`, or — for the common local
  case — `git rev-parse HEAD` plus `git diff HEAD` **and `git ls-files --others` so newly added
  files are not invisible**). If it cannot confirm, it reports the new `CANNOT REVIEW` verdict
  and stops. Previously it inherited whatever the shared tree happened to hold, and a search
  that missed because the tree was wrong returned a clean no-match — indistinguishable from a
  real absence.
- **Per-PR adversarial review floor** (CLAUDE.md, `TOKEN-MODEL-POLICY` block bumped to **v2** so
  fleet-synced projects receive it — sync is skip-if-marker-present): every PR gets at least one
  diff review before it merges, by a fresh `code-reviewer` instance, never the author, prompted
  to refute. Stop at the first round with zero blocking findings; ceiling three rounds; rounds
  2+ read only the diff since the last verdict. Honest limitation recorded: the floor is inert
  for direct-commit work, which is much of this repo's own history.
- **Bounded reads, output spill, and script-first** folded into `token-optimization`, with the
  static-vs-variable accounting split into `context-budget`. Bound every read; after truncation
  narrow once; never reread an unchanged input; spill oversized output to disk and forward the
  path plus the one fact it established. Guard clause: token savings never drop negation,
  safety, or required attribution.
- **Token-efficiency pass over the pipeline prompts** (measured, see
  `.claude/plans/plan-token-efficiency.md`):
  - Agent frontmatter descriptions: `<example>` blocks stripped (29 files, −14,393 chars
    ≈ 3.6k tokens off every context window; descriptions 22,046 → 7,566 chars).
  - `planner.md`: new "Anchor Extraction Discipline" — locate `find` anchors with
    `grep -n -C3` instead of whole-file Reads (archived plans showed 737 KB ≈ 184k tokens
    of avoidable full Reads); never hand-transcribe generated content (lockfiles).
  - `reviewer.md`: new "Token-Efficient Ops Review" — for ops.json >15 KB, score from a
    grep-built op manifest and spot-check ≤3 highest-risk ops instead of re-reading the
    full payload the validator already proved.
  - `CLAUDE.md`: trivial fast-path replaced with 3-tier blast-radius routing (Tier 1
    single-file/no-risk-surface skips planner+reviewer; Tier 3 security/migrations
    unchanged full pipeline).
- **Worktree-per-agent parallel execution.** New `worktree-manager.py` operations script
  (create/list/remove/prune; validated slugs, git-ignored registry at
  `.claude/state/worktrees.json`, atomic lock-protected writes, max 5 concurrent, safe
  removal that refuses dirty trees / unmerged commits / the primary worktree; secrets
  never copied by default), new `/worktree` command as the lifecycle primitive, and a
  coordinator "Worktree Isolation Protocol" + gitOps "Multi-Agent Merge Protocol"
  (workers commit on `agent/*` only; single merge authority; one verification pass on the
  integration branch). Isolation is proof-tested: `execute-json-ops.py` executed with
  cwd = a worktree root writes inside the worktree and cannot escape it
  (`tests/test_worktree_manager.py`, 20 behavioral tests).
- **`cross-tool-collaboration` skill + `docs/PARALLEL_AGENTS.md`.** Running multiple
  Claude accounts (`CLAUDE_CONFIG_DIR` isolation with hardening rules) and heterogeneous
  AI tools (Cursor/Codex via the AGENTS.md standard, MULTI_AGENT_PLAN.md contract,
  disjoint ownership, foreign-tool-output-is-data trust boundary) on one repository.
  Dual-account recipe published per owner directive (2026-08-09 /goal).

- **`/xpipe` — the cross-account/cross-tool pipeline with per-participant off-flags.**
  `xpipe.py` orchestrates brain (second account, plans) → hands (current account, reviews
  + implements) → cursor (cross-vendor review) with `--no-brain` / `--no-cursor` /
  `--solo` switches; unavailable participants auto-degrade with an explanation (second
  account not logged in, cursor-agent absent) and with everything off the flow IS the
  standard single-session pipeline. Headless stages use per-stage scoped `--allowedTools`
  (never `--dangerously-skip-permissions`); REVISE verdicts stop the chain (exit 3).
  12 behavioral tests (`tests/test_xpipe.py`).

### Changed
- `/batch` reconciled with the worktree engine: units execute in waves of ≤5 concurrent
  worktrees (was 5–30 unbounded), lifecycle goes through `worktree-manager.py`, and
  agent-side PR/merge steps are removed — integration flows through the gitOps
  Multi-Agent Merge Protocol.
- `multi-agent-coordination` skill gains Pattern 4 (worktree-per-agent) and the
  `MULTI_AGENT_PLAN.md` template; `using-git-worktrees` gains the worktree-per-agent
  rules, per-worktree env (`.worktree-env` port/device offsets), and a documented
  session-rooted-hooks limitation. `.agents/` skill mirrors updated in lockstep
  (`.codex/` mirror refresh deferred to the next corpus sync — `.codex/agents/gitOps.toml:30`
  still references the skill and will pick up the frontmatter change then).

### Fixed
- **Honest framing of agent tool grants** (hard rule 6; plan:
  `.claude/plans/plan-agent-tool-grants.md`). `_shared/INVOCATION.md` documented scoped
  `--allowedTools` per role, but agent frontmatter contradicted it in three places and the
  Task-tool spawn path reads the frontmatter — most seriously `implementer.md`, which declared
  unrestricted `Bash`, leaving the Iron Law bypassable via `sed -i` / `cat >` /
  `python3 -c "open(...,'w')"`. Measured on Claude Code 2.1.235 with a differential probe
  (identical rule, identical permission mode `default`, empty allow list, varying only the
  declaration site, both arms via `--agent`): a rule honoured through `--allowedTools` is **not
  applied** when declared in frontmatter. Whether it is stripped at parse time or retained and
  ignored was not separated, and the untested interactive-Task variant is named as a falsifiable
  missing arm. INVOCATION.md now states plainly that the interactive implementer holds unscoped
  Bash and that the Iron Law is **prompt-enforced, not harness-enforced**, there; the
  implementer's own rule is restated as a general prohibition on any command that writes any
  path, with examples marked non-exhaustive. `code-reviewer`'s row now grants the git/gh verbs
  its Phase 0 requires. An allowlist `PreToolUse` hook keyed on `agent_type` (confirmed present
  in the payload on both spawn paths) is specified and backlogged — that, not this, closes the
  hole. This release does not claim the hole is closed.
- **Validator no longer misattributes `oneOf` schema failures** (found by independent
  review 2026-08-17): a run_command with a too-short `reason` used to report
  `unknown field(s): 'command', 'reason'` while listing those fields as allowed. The
  validator now maps the failing operation's declared `type` to its schema variant and
  reports that variant's actual error (e.g. `'short12' is too short` at
  `operations.0.reason`).
- **Context-floor gate now budgets the per-spawn pipeline floor** (review finding: the
  planner/reviewer/implementer body total grew 4% with nothing failing while only
  always-on categories were gated). New `pipeline agent bodies` category, budget 43,000
  chars, with a regression test.
- **Install test no longer mutates the real working tree** (found by independent
  review): `test_mid_failure_preserves_existing_claude` moved the repo's actual
  `CONSTITUTION.template.md` aside and restored it in a `finally` — an interrupted run
  (Ctrl-C, CI timeout) left the tree broken and cascaded failures into every later
  install/structure test until a complete run happened to restore it. The broken source
  is now simulated in a throwaway copy of the repo; the working tree is never touched.
- **`tests/test_structure.py` is cwd-independent**: `ROOT` was a relative path that
  resolved against the invoker's working directory, so running pytest from outside the
  repo root broke every path-existence assertion. Now `os.path.abspath`.
- **Shared agent template no longer teaches an ops.json schema the validator rejects.**
  `_shared/WORKFLOW_FILE_TEMPLATES.md` documented `version`/`plan_ref`/`file`/`changes`/
  `type: create|modify|delete|move|rename` — every one of which `validate-config-json.py`
  rejects, so any agent that followed the shared template produced a config the Reviewer had
  to auto-reject (AGENTS_KNOWN_ISSUES.md #9). It now carries the canonical modern schema
  (`plan` + `operations`; `file_create`/`file_delete`/`code_edit`; `path`/`edits`;
  `additionalProperties: false`), names `generate-operations-config` +
  `operations-schema.json` as the schema owners, and documents the enforced rules (deletion
  cap, unique `find` anchors, array-order execution). New
  `tests/test_agent_doc_ops_examples.py` runs the real validator against every
  ops-config-shaped JSON fence in `.claude/agents/**` and `.claude/skills/**`, so a legacy
  example cannot silently return.
- **`using-git-worktrees` was model-invocation-disabled while four loaders instruct
  agents to load it** (`commands/git.md`, `agents/gitOps.md`, `commands/batch.md`,
  `.codex/agents/gitOps.toml`) — agents could never actually load the skill. Frontmatter
  flag removed for this skill only; the corpus-wide flag-vs-loader contradiction is
  backlogged (interacts with task 009's context-budget policy).
- **Versioned Python interpreters no longer rejected by the command guard.** `python3.12`,
  Homebrew's `python3.14`, `pip3.x` (bare or by absolute path) normalize to their
  allowlisted base (`python3`/`pip3`) for allow/block decisions; multi-Python machines
  previously got per-interpreter "not in allowlist" rejections that stalled sessions.
  Normalization applies to the blocklist too, so it cannot be used to bypass screening
  (`python3.12.evil` does not match). Regression cases in `tests/test_security.py`.

### Added
- **Work-loss protection — a concurrent session can no longer silently wipe accumulated
  work.** Four layers, prompted by a real incident (an external `git checkout` reset a file
  mid-multi-round-plan, destroying five rounds of edits, discovered only via test failures):
  (1) the command guard now blocks destructive git (`reset --hard`, `clean -f`,
  `checkout -- <path>`/`checkout .`, worktree `restore`, `stash drop/clear`) while benign
  forms (branch checkout, `-b`, `restore --staged`, soft/mixed reset) stay allowed;
  (2) `validate-config-json.py --stamp-baseline` records sha256 of every target file into
  ops.json and the executor refuses to run — before any write, dry-run included — when a
  stamped file changed since (`BASELINE DRIFT` report names each file); the /implement flow
  now stamps by default; (3) every successful execution snapshots the post-state of touched
  files under `<backup>/post/` and `restore-backup.py --post` restores that checkpoint —
  forward recovery from an external wipe becomes one command instead of replaying every
  archived ops config; (4) session-start warns when another live Claude session holds a lock
  in `.claude/locks/` (per-pid files, dead pids pruned, warning-only). Behavioral coverage in
  `tests/test_work_loss_protection.py` (15 tests) and `tests/test_security.py` (destructive
  vs benign git corpus).
- **Project graph sidecar — agents query cached structure instead of re-grepping the repo
  each session.** New `.claude/operations/scripts/project-graph.py` (stdlib-only;
  `build`/`query`/`hubs`/`path`/`stale`) stores an agent-built dependency graph at
  `.claude/project-graph.json`. Graphify-inspired patterns, no new dependency: every edge
  carries a confidence tier (`extracted`/`inferred`/`ambiguous`), `hubs` ranks fan-in/fan-out
  and flags GOD-NODE candidates, `path` reports a route's weakest-tier confidence, and
  `stale` re-hashes file-backed nodes (sha256) so an outdated graph is detected, not trusted.
  The LLM (codebase-mapping skill, new Step 7) extracts nodes/edges from any language; the
  script owns validation (anti-traversal ids, no dangling edges, size guards) and integrity
  (hashes, line counts). Explore, planner and refactor-cleaner go graph-first when the sidecar
  exists — script exit 3 means no graph/no match and they fall back to grep, so ungraphed
  projects behave exactly as before. Refactor risk rules: a GOD-NODE is always RISKY; an
  `ambiguous` inbound edge promotes SAFE to CAREFUL. Fully automatic in the workflow: the
  existing session-start hook reports graph status (none / fresh / STALE with the merge
  remediation) each session — no new hook spawn — and explore records back manually-traced
  dependencies via `build --merge`, so the graph accretes as agents work. Behavioral coverage in
  `tests/test_project_graph.py`, including a byte-identity guard on the
  `.claude/skills` ↔ `templates/skills` twins.
- **Per-issue knowledge ledger — the project stops re-diagnosing bugs it already fixed.**
  New `.claude/knowledge/issues/<slug>.md` store (markdown + frontmatter: `signature`,
  `root_cause`, `fix`, `files`, `date`, `verified`) plus
  `.claude/operations/scripts/knowledge-ledger.py` (stdlib-only; `search`/`record`/`list`/
  `prune`). Writes fire **only at the Verifier PASS checkpoint** and only when the existing
  `continuous-learning` reusability+novelty rubric scores >= 10 — no second scoring scheme, no
  write on RETRY/FAIL, duplicate signatures refused, slugs constrained so an entry cannot
  escape the ledger directory. The debugger gains a **Phase 0** that greps the ledger before
  any fresh diagnosis and reports the known root cause (after re-validating it) instead of
  re-deriving it; retrieval is pull-only — never auto-injected into context or CLAUDE.md — and
  keyword-based, so there is no index and no new dependency. Ledger hygiene rides the existing
  periodic backlog/docs-drift sweep: `prune` archives entries whose referenced files are all
  gone. Scope is project-local; cross-project promotion to `~/.claude/skills/learned/` is an
  explicit future phase. Behavioral coverage in `tests/test_knowledge_ledger.py`.
- **Supply chain hardened: every external ref is now pinned, and CI keeps it that way.**
  `security.yml` was still on mutable action tags (`@v4`, `@v5`) and ran with the default token
  scope; it is now SHA-pinned with `permissions: contents: read`, and all three workflows carry
  precise `# vX.Y.Z` comments. The MCP template no longer fetches `@latest`: all five servers are
  pinned to exact versions and the filesystem server ships **read-only** (`--allow-write` is now
  a documented opt-in), with a "what this grants" disclosure in `templates/mcp/README.md`.
  `tests/requirements.txt` became a fully hash-pinned lock generated from the new
  `tests/requirements.in`, installed in CI and release with `--require-hashes`. A new
  `supply-chain-pins` CI job fails on any unpinned `uses:` ref or any `@latest` under
  `templates/mcp/`, and three new `tests/test_mcp.py` assertions enforce the MCP pins. Dependabot
  now also watches the test lock. Release signing, SHA256SUMS and the repo-slug claim remain open
  (task 014 steps 5-7) -- they need a real release and an owner account action.
- **Queued ops configs are now validated against HEAD by the test suite.**
  `test_queued_ops_configs_validate_against_head` runs `validate-config-json.py` over
  every non-archived `.claude/plans/*.json`; a config whose anchors no longer match the
  tree fails the suite instead of failing (or mis-applying) at execution time. Spent or
  stale configs move to the new `.claude/plans/archive/` (see its README). Found live:
  the archived `ops-review-approval-binding.json` was never executed, its anchors target
  the pre-fix `review.md`, and its replacement text would have reintroduced the
  `PLAN TO REVIEW: $PLAN_CONTENT` payload leak — it must be regenerated under the
  path-not-payload contract before being pursued.
- **Zero-LLM-cost regression test for the delivery-transport contract**
  (`tests/test_delivery_contract_smoke.py`). Extracts `/plan`'s actual scripted-path
  bash block and runs it against a stub `claude` binary that emits a ~40KB fake
  plan+ops payload (matching the scale of the originally observed leak); asserts
  the payload lands on disk and validates but never reaches stdout, and stdout
  stays within the documented ≤15-line summary limit. A companion test assembles
  `/refine`'s documented 2-iteration single-script design the same way and asserts
  both iterations write the same fixed `PLAN_FILE`/`OPS_FILE` in place with only
  scoreboard-sized stdout. Pins the transport behavior mechanically so a future
  change can't silently reintroduce either leak.
- **The shell-lint DoD gate is now surfaced, never silent.** CI always ran shellcheck,
  but locally an uninstalled shellcheck meant the documented DoD command simply errored
  and sessions worked around it. `ck doctor` now warns (with the install command) when
  shellcheck is off PATH, and `tests/test_shell_lint.py` runs it per-script when present
  — 21 visible PASS lines, or 21 visible SKIPs naming the install command when absent.
- **Review verdicts are now bound to the artifact they approved.** `/review` recorded
  nothing beyond stdout, so an approved ops.json could be edited post-approval with no way
  for `/implement` to detect it — this happened for real during this session (see
  `plan-review-approval-binding.md`). `review-record.py` hashes ops.json at review time,
  gates `/implement` on a matching APPROVED/`>=90` record, and offers delta review (diff +
  prior findings, score withheld) for small post-approval edits so re-approval doesn't cost
  a full review every time.

### Fixed
- **`/refine` iterations 2+ now delta-review instead of full re-reviewing.** Every
  refine iteration spawned a fresh reviewer that re-read the whole plan + ops.json +
  code (~100k tokens per round; a live 5-iteration run burned ~600k). Cycle B now
  records each verdict via `review-record.py` and hands the next reviewer only the
  diff + the prior findings (sonnet for deltas; full review only when the diff tool
  demands it). Paired convergence rules: defects in sections the delta didn't touch
  that no prior review flagged go to `FOLLOW_UPS` — reported, but excluded from
  `CRITICAL_MAJOR_COUNT` and the score — and two consecutive sub-threshold rounds
  with disjoint findings STOP the loop for a user decision. Fixes both failure
  modes observed live: per-round full-read cost and moving-target scoring that
  never terminates (83 → 88 → new scope each round).
- **`/refine`'s headless iteration-1 planner message was self-contradictory.** It told
  the planner to "report only a short summary" while the wrapper's only delivery channel
  is stdout-to-file — a compliant planner would produce a plan file with no ops.json,
  and the loop would die with "IRON LAW violated" on the very first iteration. Now tells
  the planner its stdout IS the payload, matching iteration 2+'s (already-correct)
  framing.
- **`suggest-compact.sh`'s `PostToolUse` matcher lost Read/Grep/Glob/Task coverage.**
  Narrowed to `Edit|Write|Bash` when the hook was fixed from a no-op `PreToolUse` entry
  earlier — but exploration-heavy tool calls are exactly what ballooned the originally
  observed sessions to 300k+ tokens. Restored to `""` (all tools); also added
  `cd "$ROOT"` to the wrapper so the hook's relative counter-file path can't drift if a
  session's cwd wanders (harmless while the hook was a no-op, now load-bearing).
- **`/review` had the same `PLAN TO REVIEW: $var` leak `/refine` had.** It `cat`'d the
  whole plan file into `$PLAN_CONTENT` and interpolated it into the reviewer prompt every
  run. Now derives the paired `ops-*.json` path from the plan filename and hands the
  reviewer both paths to Read itself — the plan body never enters the main context.
- **The path-not-payload contract is now written down.** `.claude/agents/_shared/
  INVOCATION.md` gained an explicit "Delivery contract" section (interactive spawns write
  their own artifacts and return paths; headless spawns' stdout is redirected straight to
  disk, never teed/echoed); `HANDOFF_PROTOCOL.md`'s handoff rules and `planner.md`'s
  Phase 4 (Save Outputs) now state the same rule explicitly, so future commands/agents
  don't regress `/plan` and `/refine`'s fix.
- **`/plan` leaked its full payload into the main session context twice per cycle.**
  The scripted path piped the entire planner output through `tee`, printing the full
  plan+ops.json as Bash stdout; the interactive path told the planner to return the
  complete plan in its response and then had the main agent re-type it through Write
  (the source of a measured 42,665-char Write). Scripted path now writes silently
  (`printf > file`, no `tee`) and reports only paths + a ≤15-line summary (op count,
  validation verdict, first 3 plan lines). Interactive path now has the planner write
  `.claude/plans/plan-*.md` and `ops-*.json` itself (nothing in this repo's hooks blocks
  an interactive Task-subagent writing to `.claude/plans/` — verified) and return only
  paths + a short summary; the main agent re-validates once but never Reads the plan
  body back into context.
- **`/refine` pasted the full plan into the reviewer's prompt every iteration.** The loop
  stored the plan in a `current_plan=$(...)` shell variable in one Bash call and consumed
  it in a later call (`PLAN TO REVIEW: $current_plan`) — shell state doesn't persist across
  Bash tool calls, so the main agent hand-pasted the entire plan into the reviewer message
  each time (the observed ~26k-token heredoc leak), and each revision iteration re-emitted
  the complete plan + a new ops.json from scratch. `/refine` now fixes `PLAN_FILE`/`OPS_FILE`
  paths once before iteration 1; the planner writes/edits those files in place (interactive:
  via Task-tool Write; scripted: the wrapper script saves stdout to disk, never `echo`s it),
  and the reviewer is handed only the two paths to Read itself. Only the per-iteration
  scoreboard (`=== REFINE REVIEW ITERATION N ===`, a dozen lines) ever enters context.
- **`suggest-compact.sh` context-budget nudge was a complete no-op.** It was registered
  as `PreToolUse` (whose stdout is never shown to the model) and additionally ran its
  tip from a backgrounded subshell with a trailing `&` on the settings entry too, so the
  "run /compact" tip was double-detached from stdout regardless of hook event. Moved to
  `PostToolUse` (matcher `Edit|Write|Bash`, no trailing `&`), counter/tip logic now runs
  in the foreground (still <100ms, file-touch only), and the nudge cadence tightened from
  every 50 tool calls to every 40 with a stronger message. Still `exit 0` always
  (non-blocking).
- **`command-guard.sh` was fail-open by default.** The default `standard` profile
  only *warned* about a validator-flagged Bash command; nothing was actually
  denied unless a project opted into `strict`. `standard` now blocks a flagged
  command and an unparseable payload, matching the documented "denylist" framing.
  One narrower permissive path remains, kept deliberately and documented: if the
  `claude-kit` package isn't installed, the validator can't run at all, and
  blocking every Bash command in that state would brick installs that ship
  `.claude/` without the Python package — `standard` still warns there, `strict`
  blocks it too. `docs/HOOKS.md`, `docs/ARCHITECTURE.md`, `CONTRIBUTING.md`, and
  several `.ai/*` files described the old warn-only behavior; updated to match.
- **`pre-commit.sh` ran `config.json`'s `project.build_cmd` unscreened.** It was
  handed straight to `bash -c` on every commit touching source files — a
  malicious or corrupted `config.json` (e.g. from a checked-out branch) was
  arbitrary code execution on `git commit`. It's now screened through the same
  CommandValidator that gates the Bash tool before running, and `config.json`
  is refused outright if it's a symlink.
- **Audit-log forging in `command-log-audit.sh`.** The hook wrote the raw Bash command
  straight into `bash-commands.log`, so a command containing embedded newlines could forge
  additional, fake audit entries (attributing arbitrary commands to arbitrary directories).
  `\n`/`\r` are now escaped before the line is written; regression test asserts a forged
  entry stays on a single log line. Low severity — a local audit trail, and anyone running
  the command already has local execution — but the log is now trustworthy as evidence.
- **Agent registration was silently broken for all 28 agents.** Bare `<example>` blocks
  between YAML frontmatter fields made every agent file unparseable, so Claude Code
  registered none of them — both the Task tool and `claude -p --agent <name>` failed with
  "agent not found", disabling the kit's entire dispatch layer (`/plan`, `/review`,
  `/refine`, `/audit`, ...). Examples now live inside the `description:` block scalar
  (routing signal preserved); verified post-fix: `claude -p --agent explore` resolves and
  completes (measured ~13s cold boot). This also resolves the Task-tool-vs-`claude -p`
  contradiction: local agents register fine once frontmatter parses — `INVOCATION.md` now
  documents both mechanisms (Task tool default in-session; scoped `claude -p` for
  scripted/CI paths with the cold-boot cost stated). Structural regression test added.
- **Headless pipeline was broken at the save step (found by end-to-end test).** `claude -p`
  spawns cannot write into `.claude/**` — the platform's sensitive-path gate requires
  interactive approval and no `--allowedTools` grant or settings allow rule bypasses it
  (all three tested). The planner burned turns retrying blocked Writes and ended asking a
  human who isn't there. Now: stdout is the explicit headless delivery contract — the
  planner emits plan + ops.json in its response, `/plan` and `/refine` save via tee and the
  restored `extract-json-from-plan.py` ops script (recreated; it existed only in pre-2.0
  installs), then validate. The implementer likewise no longer stalls when verification
  commands exceed its scoped tool grant — it reports "executed, verification pending" and
  hands off to the verifier. E2E pipeline validated on a fixture: plan(opus $0.68) →
  review(opus $0.18, refutation ran) → implement(sonnet $0.36) → verify(sonnet $0.64,
  scores matched ground truth) ≈ $1.86. `ck doctor` now checks the extract script ships.

### Added
- **`web-researcher` agent (haiku) — the only agent that calls WebSearch/WebFetch.** The
  main agent and planner must delegate external lookups to it; it reads pages inside its own
  context and returns a distilled answer instead of raw page content, with results cached to
  `.claude/reports/research/`. For library/framework/API docs, context7 MCP is tried first.
- **Coordinator Orchestration Protocol v2.** Triage table (trivial fast-path / single task /
  decompose), file-ownership map so no two sub-plans ever write the same file, parallel
  read-only plan+review fan-out, a composition gate that dry-runs all approved ops.json
  files together before anything touches the tree, and disjoint-set parallel execution.
- **Codex CLI mirror.** `.codex/` (28 agents, 26 hooks, `config.toml`) + `.agents/skills/`
  (75 skills) + a Codex-flavored `AGENTS.md`, so the same prompt corpus runs under Codex CLI.
- **Behavioral eval framework (task 010).** `claudekit eval` + `scripts/run-evals.py` +
  `evals/`: each eval spawns a real agent in an isolated fixture workspace and asserts on
  behavior, not prompt text — planner artifacts extractable + validator-APPROVED, reviewer
  verdict-block format + refutation catches a planted phantom-file defect, implementer
  never fabricates verification it couldn't run, verifier numbers match executed ground
  truth. Four evals derived from the 2026-07-08 E2E pipeline run; per-eval cost budgets;
  `--dry-run`/`--list` are free and covered by offline tests. This makes the quality gates
  mechanically checkable instead of prompt-enforced-only.

### Changed
- **Ops engine no longer loses the original file on a multi-operation rollback.**
  `execute-json-ops.py` backed up a file on *every* operation touching it, so a second
  operation overwrote the pristine backup with already-mutated content — a later failure
  then "rolled back" to that intermediate state, and `restore-backup.py` / `/rollback`
  restored the wrong content. Backups are now first-write-wins per run.
- **Ops engine fails closed on anchor drift at apply time.** An edit whose `find` pattern
  is missing or ambiguous in the current (already-mutated) content now aborts and rolls
  back, instead of skip-and-continue with first-occurrence replacement. Dry-run threads
  simulated file state across operations so previews match real sequential execution, and
  the engine prints a unified diff plus a machine-readable `RESULT-JSON:` summary line on
  config load/normalize error, lock contention, manifest failure, operation failure,
  crash, and signal; absence of the line means the process never reached a reported
  exit path (killed outright, or failed before execution began).
- **Validator simulates edits cumulatively.** `validate-config-json.py` GUARDs 10/11 now
  validate each anchor against the content as it will exist when the executor reaches
  that edit — within an operation and across operations on the same file.
- **Implementer contract: reactive reads.** The implementer now validates (a mandatory step
  its own spec previously omitted), dry-runs, and executes by passing paths to the ops
  scripts, and relays the engine's diff and `RESULT-JSON` output as evidence; it reads
  target files only to diagnose reported failures. Mirrored into the Codex corpus.
- **Per-agent model routing tuned for token economy.** `reviewer` opus → sonnet (escalates
  to opus per-call for multi-phase, architecture-touching, or security-relevant plans),
  `implementer` and `explore` sonnet → haiku. `planner` stays opus. The surviving invariant
  is "a quality gate never runs on haiku", not "the reviewer is always opus" — the routing
  spec test now encodes that, and requires the escalation path to stay documented.
- **Hooks no longer break in non-git projects.** All 21 hook wrappers resolved the
  project root with bare `git rev-parse --show-toplevel` — in a project without `.git`
  (e.g. qa-agents) every hook tried to run `/.claude/hooks/...` at the filesystem root and
  failed on every session. Root resolution is now `CLAUDE_PROJECT_DIR` → git → `pwd`;
  verified by executing the real session-start wrapper in a non-git sandbox.
- **Pipeline commands are dual-mechanism.** `/plan`, `/review`, `/refine` name the Task
  tool as the interactive default (local agents register post-frontmatter-fix; no cold
  boot, shared MCP/permissions) and keep scoped `claude -p` as the scripted/CI path — one
  delivery contract for both. The verifier now scopes lint/types/coverage to the changed
  files (full test suite always); `--all` forces the repo-wide audit pass. The
  PostToolUseFailure hook's embedded Python was a guaranteed SyntaxError, logging every
  failed tool as "unknown" — fixed, failures now log the real tool name.
- **Context budget: lazy skill loading (task 009 core).** Agents no longer preload their
  whole skill list: each declares ≤3 mandatory skills (`using-superpowers` + role-core) and
  moves the rest to an explicit on-demand tier with per-skill load triggers ("load when the
  work touches auth/input/secrets", ...). Mandatory preload drops 16,120 → 6,649 lines
  across the 18 skill-loading agents (−59%); coordinator alone 2,397 → ~350 lines. Effort
  is unchanged — the operating rules live in the always-present `_shared` docs; skill
  bodies are depth that loads exactly when the trigger fires.
- **skills-registry.json is now generated, not hand-maintained.** New
  `scripts/gen-registry.py` derives `agentMapping` from the agent files' Skill Loading
  sections (single source of truth) with a `--check` drift gate wired into the test suite
  — the audit had found 10 mapped agents with no skill section and 2 commands mapped as
  agents; the mapping is now 18 honest entries. Budget gate tests: max 3 mandatory skills
  per agent, every on-demand entry must declare its trigger.
- **Frontier-behavior corpus upgrade.** Audited all shared agent docs, 10 core agents, 14
  core commands, and the load-bearing skills against a 10-pattern operating spec (parallel
  batching, persistence, verification, adversarial self-check, evidence integrity, calibrated
  autonomy, read-before-conclude, context economy, root-cause discipline, resumable
  decomposition) so Opus/Sonnet agents operate at frontier level. Highlights:
  - "Batch independent tool calls in ONE message" is now mandated corpus-wide
    (AGENT_TEMPLATE, using-superpowers, TASK_TOOL_SPECIFICATION, coordinator, and the
    verify/debug/explore/audit/santa/plan workflows). The "3+ problems before parallelizing"
    gate is gone (2+ suffices).
  - New mandatory **Refutation Pass** before any PASS/clean/complete claim
    (VERIFICATION_PROTOCOL + verification-before-completion): what breaks it, what wasn't
    run, which claim rests on prose.
  - Evidence integrity: numbers must come from executed output; evidence is exempt from
    silent-mode token caps; templates no longer pre-print fake evidence (refine success
    banner now actually runs the validator + dry-run; loop-start gate lines quote real
    results); token-optimization can never compress verification evidence.
  - Persistence: retries must change approach (never verbatim — including coordinator error
    recovery); executing-plans' mid-plan "Continue?" permission loop removed — an approved
    plan is the permission; checkpoint to files instead.
  - Fixed unexecutable contracts: 8 commands' broken `@agents/` references (the delegated
    agent specs never loaded); reviewer `--dual` no longer tells a spawn-less agent to spawn
    (orchestrated by the command layer); planner frontmatter reconciled with INVOCATION.md
    (Write granted, Agent removed, Bash scoped to the ops validator); INVOCATION.md tool
    table extended from 2 to 10 roles.
  - Model routing: planner sonnet→**opus** (feeds the ≥90 plan gate), verifier
    haiku→**sonnet** (scores a hard ≥80 gate); coordinator stays sonnet (routing is
    table-driven). 24 anchor tests (`tests/test_behavior_spec.py`) pin all of the above.

### Added
- **Legacy-install lifecycle support.** Installs that predate the v2.1 manifest are no
  longer locked out of the lifecycle commands:
  - `claudekit diff` falls back to comparing managed assets (`agents/ commands/ skills/
    hooks/ operations/scripts/ settings.json`) against the kit source when no manifest
    exists, classifying files as `identical` / `differs` / `custom` / `not installed`.
  - With a manifest **and** kit source available, `diff` refines `modified` into
    `locally modified` / `kit-updated` / `both changed`, and lists project-added
    `custom` files.
  - `claudekit update` now works on pre-manifest installs (confirmation-gated full-mode
    reinstall that writes a manifest for next time).
  - The installer preserves project-custom assets across reinstalls: backup files not
    tracked by the old manifest (or, for pre-manifest backups, anything under
    `agents/ commands/ skills/`) are restored into the new tree instead of being
    stranded in `.claude.bak-*`. Old kit-managed files are never resurrected when a
    manifest exists.

### Security
- **Wired the security layer (was dead code).** `CommandValidator`/`PathGuard` are now
  reachable in production via a `PreToolUse` Bash guard (`.claude/hooks/command-guard.sh`)
  and the `claudekit check-command` / `check-path` CLI. Framed honestly as a **denylist
  speed bump, not a sandbox**.
  - `CommandValidator.from_config` now reads the `security` section (was `hooks` — user
    `safeMode`/`allowedCommands` were silently ignored).
  - Inspects every segment of a chained command (`; && || |`) plus `$(...)`/backtick
    substitution payloads, not just `argv[0]`. `bash`/`sh`/`env`/`xargs` removed from the
    allowlist (payload smuggling). Added `find -delete/-exec`, `${IFS}` evasion, and Python
    `os.system`/`subprocess`/`__import__` interpreter-smuggling detection.
  - `PathGuard`: relative symlinks resolved against the link's directory; protected patterns
    (`.env`, `.git/config`, …) matched per path component (`my.envelope.txt` no longer blocked).
  - Guard rollout gated by `ECC_HOOK_PROFILE`: `strict` blocks (fail-closed), `standard`
    warns (default), `minimal` off.

### Changed
- Packaging: fixed the `pyproject.toml` build backend; moved to true `src/claudekit/`
  src-layout; single version source via `importlib.metadata`.
- Prompt layer: planner ops.json schema now references the canonical
  `generate-operations-config` schema; `execute-operations-config` drives all changes through
  `execute-json-ops.py` (no manual Edit/Write).
- Docs: rewrote `docs/HOOKS.md` around `settings.json` + `ECC_HOOK_PROFILE` (the real model);
  corrected the canonical repo slug to `OmarMokhtar-Saad/claudekit` everywhere;
  `docs/ARCHITECTURE.md`/`SECURITY.md` now describe what actually runs.

### Added
- `/adapt` command + `project-adaptation` skill: adapt ClaudeKit to any project and
  language (including stacks without a dedicated template) — detect installation
  state, learn the project, configure `config.json` commands / `CLAUDE.md` /
  `CONSTITUTION.md` / hook profile / `.agentignore`, verify with evidence
  (hook block test, ops round-trip, `ck doctor`), and record adaptation decisions.
- CLI install-lifecycle commands built on the install manifest (`.claudekit-manifest.json`):
  `claudekit diff` (show locally-modified managed files), `claudekit update` (re-install over an
  existing project, warning before overwriting local edits; installer backs up first), and
  `claudekit uninstall` (remove managed files to a recoverable backup). Plus `ck init
  --full/--minimal/--yes` and `ck doctor --strict`.
- `MAX_DELETIONS` guard (max 3 `file_delete` operations per plan) in the ops validator.
- `scripts/gen-docs.py` — generates component counts from the filesystem and, with `--check`,
  fails CI when any doc hard-codes a stale count (the new `docs-drift` gate).
- CI: whole-suite test job, macOS matrix, `install.sh → doctor` integration job, coverage
  gate, `ruff`/`mypy` lint, dangling-hook-path check, and SHA-pinned actions + Dependabot.
- Wheel now bundles the runtime asset tree (`setup.py` → `<prefix>/share/claudekit`), so a
  plain `pip install` is self-contained and `ck init` works with no source checkout.

### Fixed
- Packaging: `find_claudekit_root` resolved to `src/` (not the repo root) after the src-layout
  move, breaking `ck init`; now walks up to `.claude/agents`. `CLAUDEKIT_HOME` is honored.
- `skills-registry.json`: `documenter` referenced a non-existent skill (`i18n-workflow` →
  `i18n-patterns`), which failed the validate-registry gate.
- Installer: template rendering used `sed s|{{X}}|$VAL|` — values with `&`/`|`/`\` (e.g.
  `npm run build && npm test`) corrupted output; replaced with literal Python substitution.
  C# detection now searches subdirs for `*.csproj`/`*.sln`. `set -E` so staging cleanup fires
  on a helper failure. `settings.local.json` is preserved across a reinstall.
- Hooks: `suggest-compact` daily reset was GNU-`date -r`-only (broken on macOS) — now stores the
  date in the counter file, with stale-lock cleanup. `format-typecheck` read edited files from
  the wrong log (Bash commands, not Edit/Write targets) — now uses a dedicated `edited-files.log`.
  `auto-checkpoint` stored a positional `stash@{0}` ref that pruned the wrong stash — now uses the
  stable stash SHA. Wired the dormant `file-guard`/`prompt-injection-scanner` as advisory hooks.
  Fixed the latently-red shellcheck CI job (`.shellcheckrc`).

### Changed
- **The review loop now ends when it should, and stops re-deriving what it already settled.**
  `CLAUDE.md` had said since the token-efficiency pass that a code review stops at the first
  round with zero blocking findings and that later rounds read only the delta — but that policy
  lived solely in the orchestrator's context and never reached `code-reviewer`'s own prompt, so
  fresh instances re-reviewed whole artifacts and returned sub-90 scores with zero blockers,
  which read as rejections and invited another round. `code-reviewer` now carries the exit rule
  (verdict is a blocking-finding count, never a score), a round-scope contract, and an
  INHERITED FINDINGS section that makes each prior finding be discharged with evidence or
  restated as open. `CLAUDE.md` gains the reviewer-vs-code-reviewer routing rule (only
  `code-reviewer` has Bash, so only it can prove a gate binds) and a pre-ops design precheck for
  Tier 2/3. New `scripts/check-plan-artifacts.py` mechanises the plan/config drift finding that
  three consecutive rounds raised by hand.

## [2.1.0] — 2026-04-11

### Added

#### Agents (6 new — total: 28)
- **code-reviewer** (Opus) — Reviews actual code/diffs with 5 dimensions: Correctness, Security, Performance, Reliability, Code Quality; confidence-filtered findings with file:line references
- **build-error-resolver** (Sonnet) — Minimum-diff error fixer; THE ONE RULE: fix the error only; max 7 iterations; never uses `@ts-ignore`
- **loop-operator** (Sonnet) — Autonomous loop monitor with 3 intervention levels: Warn, Pause+Report, Emergency Stop; stagnation detection
- **opensource-sanitizer** (Sonnet) — Stage 1+2 of open-source pipeline; BLOCKER/WARNING classification across 6 categories (secrets, infra, PII, tooling, legal, artifacts)
- **opensource-packager** (Haiku) — Stage 3 of open-source pipeline; generates CLAUDE.md, README, LICENSE, .env.example, CONTRIBUTING.md, .github/ templates from actual code
- **model-router** (Haiku) — 4-dimension scoring rubric (reasoning depth, output complexity, error cost, domain novelty) → haiku/sonnet/opus recommendation

#### Skills (6 new — total: 73)
- **santa-method** — Adversarial dual-review: Skeptic (Opus) + Pragmatist (Sonnet) spawned simultaneously with no shared context (anti-anchoring)
- **hookify** — Analyzes behavior patterns → classifies tool call → generates prevention hook → settings.json diff → verification tests
- **context-keeper** — Structured save/resume: required fields, freshness validation (<4h full trust, 4-24h verify, >72h warn stale)
- **prp-plan** — Product Requirements Process plan phase: "A fresh agent with this plan should implement correctly without re-exploring"
- **gan-harness** — GAN-style generate-evaluate-iterate loop; anti-anchoring Evaluator spawned fresh each iteration; configurable threshold and max iterations
- **opensource-pipeline** — 3-stage hard-gated pipeline; Stage 2 only runs if Stage 1 PASSES; never modifies original source

#### Commands (13 new — total: 37)
- **/santa** — Dual adversarial review with anti-anchoring; `--strict` raises threshold to 95/100
- **/hookify** — Generate hook from behavior description or session transcript
- **/save-session** — Serialize session state to `.claude/session-context.md`
- **/resume-session** — Load and validate saved session context with freshness check
- **/model-route** — Route a task description to optimal model with scoring breakdown
- **/prp-plan** — Phase 1: deep recon → context-rich plan document (the "contract")
- **/prp-implement** — Phase 2: execute plan with per-step verification and 6-gate final check
- **/prp-commit** — Phase 3: natural-language file targeting → smart conventional commit
- **/prp-pr** — Phase 4: auto-discover PR template, generate description from commits and plan
- **/build-fix** — Fix build/type errors with minimum diff; max 7 iterations; never suppresses
- **/code-review** — Review files, directories, or GitHub PRs with ranked findings report
- **/gan-build** — GAN harness command: `--mode fast|standard|quality|strict`, `--threshold N`, `--max-iter N`
- **/opensource** — Full 3-stage open-source pipeline: `--sanitize-only`, `--package-only`, `--license MIT|Apache|GPL`
- **/loop-start** — Start monitored autonomous loop: `--agent <name>`, `--max-iter N`, `--stall-after N`

#### Hooks (6 new — total: 15)
- **config-protection.sh** (PreToolUse) — Blocks edits to ESLint, tsconfig, Prettier, Biome, pyproject and 15 other config files; respects `ECC_HOOK_PROFILE`
- **commit-quality.sh** (PreToolUse/Bash) — Warns on generic messages, debug artifacts; BLOCKS on staged secrets (`.env`, `.pem`, `.key`)
- **security-reminder.sh** (PreToolUse/Write) — Non-blocking warnings for `shell=True`, SQL concat, `innerHTML`, TLS disabled, weak crypto, permissive CORS
- **suggest-compact.sh** (PostToolUse, async) — Suggests `/compact` every 50 tool calls; daily counter reset
- **session-start.sh** (SessionStart) — Detects package manager, loads config commands, prints startup summary, auto-loads recent session context
- **format-typecheck.sh** (Stop, async) — Runs Biome/Prettier + `tsc --noEmit` on all JS/TS files edited in session; strict mode only

#### System
- **ECC_HOOK_PROFILE** env var — `minimal|standard|strict` controls hook activation without file edits
- **Anti-anchoring protocol** — Both Santa reviewers and GAN Evaluators spawned with no shared context or prior conversation history
- **PRP lifecycle** — 4-phase workflow (plan→implement→commit→PR) where each phase is a dedicated command with explicit handoff contract

### Fixed
- `pre-commit.sh` path: `find operations/ -name "ops.json"` → `find .claude/plans/ -name "ops-*.json"` (planner writes to `.claude/plans/`)
- `skills-registry.json` `agentMapping` structure: confirmed as dict (agent_name → list of skill IDs), not a list
- Documented component counts corrected to match the filesystem: 28 agents / 39 commands / 73 skills / 19 hooks, now generated and CI-enforced by `scripts/gen-docs.py`

## [2.0.0] — 2026-03-17

### Added
- **7 Behavioral Modes**: default, brainstorm, token-efficient, deep-research, implementation, review, orchestration
- **5 MCP Server Configurations**: Context7, Sequential Thinking, Playwright, Memory, Filesystem
- **Universal Command Flags**: --mode, --depth, --format, --persona, --save, --checkpoint
- **Spec-Driven Development Workflow**: /specify, /clarify, /analyze, /checklist commands
- **Security Hooks**: file-guard (195+ patterns), check-comment-replacement, prompt-injection-scanner
- **Checkpoint System**: /checkpoint create/restore/list with auto-checkpoint hook
- **Parallel Execution**: /spawn, /batch, /ship commands for parallel agent work
- **International Support**: READMEs in Arabic, Chinese, Spanish, French, Japanese, Korean
- **10 Advanced Skills**: token-optimization, codebase-mapping, session-continuity, autonomous-loop, context-priming, hook-profiling, safe-command-approval, usage-monitoring, prompt-injection-defense, incident-response
- **/translate command**: Multi-language documentation translation
- **/mode command**: Switch behavioral modes per session
- **/index command**: Generate project structure index
- **/load command**: Context loader for project components
- **/flags command**: Universal flags reference
- **.agentignore template**: Gitignore-style file for AI agent access control
- **i18n-workflow skill**: Internationalization patterns and RTL support
- **mcp-integration skill**: MCP server usage guidelines
- **spec-driven-development skill**: Specification-first workflow patterns
- **command-flags skill**: Universal flag parsing system

### Changed
- Bumped version to 2.0.0
- Expanded skill count from 45 to 55+
- Expanded command count from 17 to 27+
- Added modes directory to template structure
- Added mcp directory to template structure
- Added i18n directory with 6 language translations

## [1.1.0] - 2026-03-16

### Added
- 4 new agents: tester, security-scanner, devops, database-architect (total: 13)
- 9 new commands: /explore, /security, /deps, /rollback, /test, /deploy, /performance, /migrate, /batch (total: 17)
- 18 new skills including Trail of Bits-inspired security skills, enterprise patterns, and i18n/a11y (total: 45)
- 4 new language templates: Rust, C#, Ruby, PHP (total: 11)
- Official Claude Code hooks via .claude/settings.json (7 event types)
- Professional README with shields.io badges and comprehensive documentation

### Fixed
- 43+ bugs fixed across security, cross-references, and compliance
- All agent frontmatter updated with tools and example blocks per Claude Code official docs
- All skill frontmatter updated with disable-model-invocation, user-invocable, allowed-tools
- Hooks format migrated from custom config.json to official Claude Code settings.json
- Kotlin language detection now works correctly (moved before Java check)
- Template {{PROJECT_NAME}} substitution now works for all language templates
- Command injection vulnerabilities fixed in all hook scripts
- install.sh config.env sourcing security hardened

## [1.0.0] - 2026-03-16

### Added
- 9 specialized agents: coordinator, planner, reviewer, implementer, verifier, debugger, documenter, gitOps, explore
- 8 slash commands: /plan, /review, /implement, /verify, /debug, /docs, /git, /coordinator
- 27 generic skills covering planning, review, implementation, testing, debugging, git, and more
- 5 workflow hooks: pre-commit, post-implement, pre-plan, pre-push, post-tool-use
- Operations system with validate, execute, and restore scripts (CodeManifest v3.1.0)
- One-command installer (`install.sh`) with language detection
- 7 language templates: Python, TypeScript, Java, Go, Kotlin, Swift, Generic
- 2 complete examples: Python/FastAPI and TypeScript/Next.js
- CLAUDE.template.md and CONSTITUTION.template.md for project customization
- Shared agent templates and protocols
- Skills registry for agent-skill mapping
- Comprehensive documentation (Architecture, Customization, Agents, Skills, Hooks, Constitution Guide)
- CI/CD pipeline with GitHub Actions
- Issue and PR templates
