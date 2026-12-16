# ClaudeKit Hooks

Workflow hooks that validate and enhance the development process. Hooks run at key lifecycle points to enforce quality, prevent secrets from leaking, and track tool usage.

## Quick Setup

1. Configure your project commands in `config.json`:
```json
{
  "project": {
    "build_cmd": "npm run build",
    "test_cmd": "npm test",
    "lint_cmd": "npm run lint",
    "coverage_cmd": "npm test -- --coverage"
  }
}
```

2. Make hooks executable:
```bash
chmod +x .claude/hooks/*.sh
```

3. Hooks run automatically at their trigger points. No further setup needed.

## Hook Reference

| Hook | File | Trigger | Blocking | Purpose |
|------|------|---------|----------|---------|
| Pre-Commit | `pre-commit.sh` | Before git commit | Yes | Validate ops configs, check secrets |
| Post-Implement | `post-implement.sh` | After implementation | No | Run build, tests, lint, check coverage |
| Pre-Plan | `pre-plan.sh` | Before plan creation | No | Detect duplicate plans |
| Pre-Push | `pre-push.sh` | Before git push | Yes | Full validation suite |
| Post-Tool-Use | `post-tool-use.sh` | After Edit/Write/Bash | No | Track modifications |

Python hooks outside `config.json` (see `docs/HOOKS.md`): `post-edit-diagnostics.py` (PostToolUse Edit/Write, advisory ruff), `loop-detect.py` (PostToolUse, advisory repeat-call warning), `brief-contract-gate.py` (PreToolUse Agent/Task via dispatch, blocking under `strict` only). E2 (`output_filter.py` matcher `Bash|Grep`) is on hold.

Every PostToolUse entry in `.claude/settings.json` carries an explicit `timeout` of 5-10 s (seconds), and all of them are advisory; `tests/test_advisory_hook_timeouts.py` pins both.

## How Hooks Work

### config.json

All hooks read their configuration from `config.json`. The `project` section contains the commands that hooks execute. If a command is empty (`""`), the corresponding step is silently skipped.

```
config.json
  ├── hooks      → Hook definitions (command, enabled, timeout, blocking)
  ├── global     → Global settings (disabled, logLevel, logFile)
  └── project    → Project commands (build_cmd, test_cmd, lint_cmd, coverage_cmd)
```

### Helper Function

Every hook includes a `get_project_config` helper that reads commands from `config.json`:

```bash
get_project_config() {
    local key="$1"
    local config=".claude/hooks/config.json"
    if [ -f "$config" ] && command -v python3 &>/dev/null; then
        python3 -c "import json; c=json.load(open('$config')); print(c.get('project',{}).get('$key',''))" 2>/dev/null
    fi
}
```

This means you configure your commands once in `config.json` and all hooks use them.

## Hook Details

### Pre-Commit (`pre-commit.sh`)

Runs before every `git commit`. Blocking -- a failure prevents the commit.

**Steps:**
1. Scans staged file diffs for secret patterns (`api_key`, `password`, `secret`, `token`, `private_key`, PEM headers)
2. Runs `build_cmd` if source files changed (skips for docs-only changes)

**Exit codes:**
- `0` -- All checks passed
- `1` -- Validation failed (secrets detected, or build failure)

### Post-Implement (`post-implement.sh`)

Runs after implementation completes. Non-blocking -- reports results but does not prevent workflow continuation.

**Steps:**
1. Runs `build_cmd`
2. Runs `test_cmd`
3. Runs `lint_cmd`
4. Runs `coverage_cmd` (advisory)

**Output:** Summary table showing PASS/FAIL for each step. Exit 1 if build, tests or lint fail. `/code-review` calls this script as its gate (Step 2b; `--skip-gate` bypasses it).

### Pre-Plan (`pre-plan.sh`)

Runs before plan creation. Non-blocking -- warns about duplicates but does not prevent plan creation.

**Steps:**
1. Receives the plan name as an argument
2. Normalizes the name (lowercase, strip separators)
3. Searches `.claude/plans/` and `operations/` for existing plans
4. Computes word-overlap similarity (threshold: 70%)
5. Warns if a similar plan already exists

### Pre-Push (`pre-push.sh`)

Full validation before pushing to remote. Blocking -- a failure prevents the push.

**Steps:**
1. Warns if pushing to `main` or `master` (non-blocking warning)
2. Warns about uncommitted changes (non-blocking warning)
3. Prints a one-line advisory when the pushed commits change source code but no test file (non-blocking, fails open; `operations/scripts/src-no-test.py`)
4. Runs `test_cmd` (blocking)
5. Runs `lint_cmd` (blocking)
6. Runs `build_cmd` (blocking)

### Post-Tool-Use (`post-tool-use.sh`)

Tracks tool usage after Edit, Write, NotebookEdit, and Bash invocations. Non-blocking.

**Steps:**
1. Logs the tool name and target file to `hooks.log`
2. If a Bash command involves git, logs the git operation

### Failure policy

Blocking PreToolUse hooks fail closed (exit 2) on a malformed payload. These
fail open by design (exit 0), each for a stated reason:

- `read-window-guard`: advisory-grade size guard (read-window-guard.py:18-20).
- `bash-payload-gate`: size guard; no payload means no size (bash-payload-gate.py:41).
- `context-budget-gate`: a measuring gate (context-budget-gate.py:72-79).
- `review-round-cap`: returns 0 without a parsable payload (review-round-cap.py:84-86).

Stop/SubagentStop reflection-gate fails open on a malformed payload by design
(reflection-gate.py, so the operator can always end a turn). `panel-guard`
currently exits 0 on malformed stdin; it is tracked in the
shrink-only `UNRESOLVED_FAIL_OPEN` baseline in `tests/test_failure_policy.py`.

By event (pinned by `tests/test_fail_closed_events.py`):

| Event | Policy | Reason |
|---|---|---|
| PreToolUse | FAIL_CLOSED | every handler runs through `dispatch.sh`; a blocking-tier crash, missing file or signal exits 2 |
| PostToolUse | FAIL_OPEN | the tool already ran; telemetry or rewrite only |
| PostToolUseFailure | FAIL_OPEN | the tool already failed; telemetry only |
| UserPromptSubmit | FAIL_OPEN | a crashed advisory must not wedge a session |
| SessionStart | FAIL_OPEN | a crashed advisory must not wedge a session |
| PreCompact | FAIL_OPEN | blocking semantics unverified (dispatch-registry.json) |
| Stop | FAIL_OPEN | a crashed reflection check must not trap the operator in an un-endable turn |
| SubagentStop | FAIL_OPEN | a crashed reflection check must not trap the operator in an un-endable turn |

### Credential protection

`file-guard-gate` is advisory under the strict profile and off in standard. It always exits 0 and only warns
(file-guard-gate.sh:3-9, :20, :40-43); it never blocks a read or a write. The classes
`classify()` reports are: env-files, credential-files, ssh-keys, api-tokens,
cloud-configs, database-files, cicd-secrets, certificates, password-files,
crypto-wallets, sensitive-backups, production-data, k8s-secrets.

Real read protection is the `permissions.deny` entries in `.claude/settings.json`:
`Read(~/.ssh/**)`, `Read(~/.aws/**)`, `Read(**/.env)`. The owner applies them (agents do not edit settings files). A blocking
file-guard-gate is a separate decision and is not part of this hook set.

## dod-stop-gate

`dod-stop-gate.py` is a Stop hook. Four checks run over the main-session transcript tail; their
findings are joined into ONE combined message.

Modules: the gate holds the verdict and the transcript scan; `dod_cmd` command text;
`dod_paths` edit paths; `dod_report` message wording; `dod_loaders` sibling loads;
`dod_checks` extra checks. Verdict-bearing code stays in the gate because the mutant
tests anchor on it.

**Verification (always on).** Blocks session end ONCE (exit 2) when code files were edited and
no passing verification followed. An edit is an Edit/Write/MultiEdit/NotebookEdit on a code-extension
path, or a Bash call that visibly writes a named code file (redirect, `tee`, `sed -i`, `cp`/`mv`,
inline script). After the last edit the latest test run must have passed: a later passing lint or
reviewer call does not clear a failed test. With no test run after the edit, a passing lint or
verifier call still satisfies the gate; no receipt at all, or a failed latest receipt, blocks.

**Review, delivery-status, learning-loop** (`.claude/hooks/dod_checks.py`). Each reads an env mode
`off|warn|block`; an unknown value (a typo) falls back to the default. They apply only when code was
edited, and ignore commands whose tool result failed.

| Check | Env | Default | Finding |
|---|---|---|---|
| review | `CK_DOD_REVIEW` | `warn` | a `git push` or `gh pr create` ran after the last edit and no `code-reviewer`/`reviewer` subagent ran after that edit (a verifier is not a review) |
| delivery-status | `CK_DOD_DELIVERY` | `warn` | code was edited after the last `git commit`/`push`/PR, so the delivered state is stale (needs an earlier delivery in the tail) |
| learning-loop | `CK_DOD_LEARNING` | `off` | the session's reflection ledger has no `reflection-receipt` with a `durableDisposition` |

Output: blocks (the verification gate, or any check set to `block`) go to stderr with exit 2.
Warnings and the context-warn downgrade go to stdout as a `systemMessage` JSON line with exit 0
(exit-0 stderr is never shown to the user). Blocks and warnings appear in the single combined message.

**Limits of reading only the transcript.** Only the last 8 MiB is read, so a very old edit or
delivery can be missed (never a false block). Commands are matched textually: a commit made by a
script, an alias, or outside the session is invisible, and edits made through an unrecognised
shell path are not seen. The learning check is silent ("unknown") for a missing session id, an
untrusted, symlinked or foreign-owned ledger, or a loader failure.

Off under the `minimal` profile (declared in `.claude/profiles/minimal` as `off`,
`profiles.GUARDED_HOOKS`); `stop_hook_active` allows the retry (a false value, including the
string "false", does not count); at or above `CK_CONTEXT_WARN` it downgrades to an advisory (G-010).

It FAILS OPEN: any internal error, unreadable transcript, missing `transcript_path` or
deadline overrun (5 s) exits 0.

Wired in `.claude/settings.json` as a direct Stop entry right after `reflection-gate.py`
(it also has a dispatch row under Stop, advisory, and a direct Stop entry at
`settings.json:386`); its own guard turns it off under `ECC_HOOK_PROFILE=minimal`. Both Stop
gates honour `stop_hook_active`, so a stop is interrupted at most once.

## Configuration

### Disable a Single Hook

Set `enabled: false` in the hook definition:
```json
"pre-commit": { "enabled": false }
```

### Disable All Hooks

Set `disabled: true` in the global section:
```json
"global": { "disabled": true }
```

### Change Log Level

```json
"global": { "logLevel": "debug" }
```

Available levels: `debug`, `info`, `warn`, `error`

### Change Log Location

```json
"global": { "logFile": ".claude/hooks/hooks.log" }
```

## Project Command Examples

| Language | build_cmd | test_cmd | lint_cmd | coverage_cmd |
|----------|-----------|----------|----------|--------------|
| Python | `pip install -e .` | `pytest tests/ -v` | `ruff check .` | `pytest --cov=src` |
| TypeScript | `npm run build` | `npm test` | `npm run lint` | `npm test -- --coverage` |
| Java | `./gradlew build` | `./gradlew test` | `./gradlew check` | `./gradlew jacocoTestReport` |
| Kotlin | `./gradlew build` | `./gradlew test` | `./gradlew detekt` | `./gradlew koverReport` |
| Go | `go build ./...` | `go test ./...` | `golangci-lint run` | `go test -coverprofile=cover.out ./...` |
| Swift | `swift build` | `swift test` | `swiftlint` | `swift test --enable-code-coverage` |

## Adding a Custom Hook

1. Create a shell script in `.claude/hooks/`:
```bash
#!/bin/bash
set -e

get_project_config() {
    local key="$1"
    local config=".claude/hooks/config.json"
    if [ -f "$config" ] && command -v python3 &>/dev/null; then
        python3 -c "import json; c=json.load(open('$config')); print(c.get('project',{}).get('$key',''))" 2>/dev/null
    fi
}

echo "Running custom hook..."
# Your logic here
exit 0
```

2. Make it executable: `chmod +x .claude/hooks/my-hook.sh`

3. Register in `config.json`:
```json
"my-hook": {
  "command": "./.claude/hooks/my-hook.sh",
  "enabled": true,
  "timeout": 10000,
  "blocking": true
}
```

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Hook not running | Check `"enabled": true` in config.json |
| Hook failing silently | Check `.claude/hooks/hooks.log` |
| Hook too slow | Increase `timeout` or set `"blocking": false` |
| Permission denied | Run `chmod +x .claude/hooks/*.sh` |
| python3 not found | Install Python 3 or adjust the helper function |
| Wrong build command | Update the `project` section in config.json |
| Secrets false positive | Review the pattern list in `pre-commit.sh` |
