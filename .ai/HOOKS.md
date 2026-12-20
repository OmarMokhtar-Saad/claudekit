# Hooks Catalog

19 hook scripts in `.claude/hooks/` + `lib.sh`, wired through `.claude/settings.json` (the **only** place hooks are registered — `hooks/config.json` is legacy for hook definitions but remains the live source of `project.*` commands: `build_cmd`, `test_cmd`, `lint_cmd`, `coverage_cmd`). User-facing doc: `docs/HOOKS.md`. Opt-in hooks (auto-checkpoint, check-comment-replacement, post-implement) live in `.claude/hooks/` and ship UNWIRED (see `UNWIRED` in `tests/test_structure.py`).

## Contract

- Hook receives the tool-call payload as **JSON on stdin** (never env vars — the historic env-var assumption meant telemetry was dead until v2.1).
- Exit codes: `0` allow · `2` **block** (message on **stderr**) · anything else = non-blocking error. Blocking hooks **fail closed**: if they can't parse the payload they block rather than allow.
- Enforcement gated by `ECC_HOOK_PROFILE`: `minimal` (enforcement off — kit development), `standard` (default; command-guard BLOCKS — warn-only was a fail-open default, fixed 2026-07-30), `strict` (also blocks when the validator is unavailable).
- Shared helpers in `lib.sh`: `resolve_root` (git toplevel with fallback), `hlog` (append to hooks.log, logs parse failures), `deny` (stderr + exit 2), `plan-lib.sh` (plan parsing for `plan-gate.sh`).

## Lifecycle

```mermaid
sequenceDiagram
    participant U as User prompt
    participant CC as Claude Code
    participant Pre as PreToolUse hooks
    participant T as Tool
    participant Post as PostToolUse hooks
    U->>CC: UserPromptSubmit → injection-scan-gate, pre-plan
    CC->>Pre: Edit/Write → plan-gate, checkpoint-gate, config-protection,<br/>security-reminder, file-guard-gate
    CC->>Pre: Bash → command-guard, block-no-verify, commit-quality,<br/>pre-commit (git commit), pre-push (git push)
    alt any exits 2
        Pre-->>CC: BLOCKED (stderr reason)
    else all exit 0
        CC->>T: execute
        T->>Post: post-tool-use (telemetry), command-log-audit
    end
    Note over CC: SessionStart → session-start.sh<br/>Stop → final checks, cost-tracker, desktop-notify, format-typecheck<br/>SubagentStop / PostToolUseFailure → inline log entries
```

## PreToolUse — blocking enforcement

| Hook | Matcher | Blocks when |
|------|---------|-------------|
| `plan-gate.sh` | Edit/Write | Tier 3 source edited without an approved, unchanged plan.md listing the path in `Files:` (the plan gate). Binds under every profile. |
| `checkpoint-gate.sh` | Edit/Write | Tier 3 edit with no `ck-checkpoint/<epoch>` tag. |
| `config-protection.sh` | Edit/Write | Modifying protected configs (package.json, pyproject.toml, tsconfig…). Anchored patterns; creating a **new** pyproject.toml is allowed (was a false-positive bug). |
| `file-guard-gate.sh` | Edit/Write | Touching sensitive paths (`.env`, keys, `.git/config`) — delegates to PathGuard semantics. |
| `command-guard.sh` | Bash | Command fails `claudekit.security` validation. `strict`=block, `standard`=warn, `minimal`=off. |
| `block-no-verify.sh` | Bash, Write, Edit | `git commit/push --no-verify` (git-scoped, quote-stripped); receipts and queue-inbox paths (path fields for Write/Edit, whole command for Bash; every profile). |
| `commit-quality.sh` | Bash | Non-conventional commit message; also blocks staged secrets (proven by test `4ef8d38`). bash-3.2 safe (`tr`, not `${VAR,,}`). |
| `pre-commit.sh` | Bash (`git commit`) | Staged secret patterns (incl. single-quoted — `\x27` fix), build failure on source changes. |
| `pre-push.sh` | Bash (`git push`) | Test/lint/build failures (commands from config.json `project.*`). |
| `security-reminder.sh` | Edit/Write | Non-blocking advisory: prints security notes for sensitive-looking edits. |
| `suggest-compact.sh` | (all PreToolUse, async) | Never blocks; suggests `/compact` based on `compact-counter.txt`. Stale-lock and macOS `date` bugs fixed. |

## UserPromptSubmit

| Hook | Purpose |
|------|---------|
| `injection-scan-gate.sh` | Scans prompt content for injection patterns (pairs with the `prompt-injection-defense` skill patterns). |
| `pre-plan.sh` | On "plan X" phrasing: warns about duplicate/existing plans in `.claude/plans/`. |

## PostToolUse / telemetry (never block)

| Hook | Purpose |
|------|---------|
| `post-tool-use.sh` | Reads stdin JSON; records modifications to `edited-files.log`, revalidates touched ops files, feeds cost tracking. |
| `command-log-audit.sh` | Appends executed Bash commands to the audit log (async). |
| `.claude/hooks/output_filter.py` | The one PostToolUse hook that **rewrites** rather than observes: returns `hookSpecificOutput.updatedToolOutput` with a filtered `stdout`. Wired in the PostToolUse block of `settings.json`. |
| `post-edit-diagnostics.py` | PostToolUse `Edit\|Write\|MultiEdit`, advisory: runs ruff (concise) on the edited file, at most 2000 chars of `additionalContext`, fail-open. Wired in `settings.json` (matcher `"Edit|Write"`). |
| `loop-detect.py` | PostToolUse (all tools), advisory: advises on the 3rd identical call within the last 20, then again every 6 calls while it persists, at most 3 times per key; state in `.claude/runtime/loop-detect-<session>.json`. Wired in `settings.json`. |
| `queue-session.py` | SessionStart, advisory: work id + session title + adopt file; off in `minimal`; wired in `settings.json` by `scripts/queue-register-hooks.py`. |
| `queue-events.py` | UserPromptSubmit, advisory: records the owner's typed `/queue approve\|drop\|pause\|resume` as a grant file; injects this session's new queue events (5 lines + "+N more"); off in `minimal`; wired by `scripts/queue-register-hooks.py --hook events`. |
| `brief-contract-gate.py` | PreToolUse `Agent\|Task` via the dispatch registry (`dispatch-registry.json:61`); blocks only under the `strict` profile; exempts `plan-design-critic` and `plan-readiness-critic`. |
| `retry-receipt-gate.py` | PreToolUse `Agent\|Task`; dispatched via the `dispatch-registry.json` row (tier blocking); blocks under every profile a redo/retry brief with no `Live state:` receipt. Ported from ChaosEngine VERIFY-DROPPED. |

**Pointer-then-read (E5).** The memory store is capped (`MAX_STORE_BYTES=262144`); older entries move to
`entries.archive.jsonl`. Keep pointers (ids, titles) in context and read the full entry on demand instead of loading
bodies up front.

**On hold (E2).** Apply only after a real Grep payload is captured: the `output_filter.py` PostToolUse row, matcher `"Bash"` -> `"Bash|Grep"`. Revert: `"Bash"`.

**Single-rewriter invariant (load-bearing).** The host runs PostToolUse hooks in parallel
against the ORIGINAL tool output and resolves competing `updatedToolOutput` values
last-write-wins, so a second rewriter — or an *identity* rewrite returned "just to pair an
assertion" — can silently clobber a real one. `output_filter.py` must stay the only hook in
this repo that returns that field, and it returns nothing at all when it has no change to
make. `tests/test_output_filter.py::TestWiring::test_it_is_the_only_hook_that_can_rewrite_output`
pins this; it is prose plus one test, not a gate, and is stated that way rather than
overclaimed.

## SessionStart / Stop

| Hook | Purpose |
|------|---------|
| `session-start.sh` | Detects language, loads config, prints startup summary, auto-loads recent `.claude/session-context.md`. |
| Stop inline script (settings.json) | Warns on uncommitted changes; logs session end. |
| `cost-tracker.sh` | Aggregates usage into `cost-tracker.log` (async). |
| `desktop-notify.sh` | OS notification that the session ended (async). |
| `format-typecheck.sh` | Runs formatter/typechecker from config.json commands (async). |
| `post-implement.sh` | After implementation flows: runs tests/coverage (invoked by workflow, not settings.json event). |

Inline settings.json snippets also log SubagentStop and PostToolUseFailure events to `hooks.log`.

## State & log files (gitignored where appropriate)

`hooks.log` (all hook activity — first stop when debugging), `cost-tracker.log`, `edited-files.log`, `compact-counter.txt`. Historic leak: a 159 KB hooks.log was once committed (audit item 24); keep logs out of git.

## Opt-in hooks (shipped in `.claude/hooks/`, UNWIRED)

`auto-checkpoint.sh` (periodic stash checkpoints — records stash SHAs, not `stash@{0}`), `file-guard.sh`, `prompt-injection-scanner.sh` (standalone ancestors of the wired gate hooks), `check-comment-replacement.sh` (blocks the "replaced code with a comment" anti-pattern).

## Known issues

- 9–15 process spawns per tool call; roadmap §2.4 wants one dispatcher per event (~100 ms/call saving). Do not "fix" this by silently dropping hooks.
- `hooks/config.json` header says deprecated (for hook *definitions*) yet its `project.*` section is load-bearing for 6+ hooks — confusing but intentional; docs/HOOKS.md explains.
- loop-operator's autonomous-loop block-list is still narration-enforced, not hook-enforced (roadmap item 19).
