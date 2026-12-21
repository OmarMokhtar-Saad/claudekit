# Plan: ce2-new (batch N: bugs confirmed by the section 4-6 probes that no other batch owns)

Status: ready for review (revision 1)
Tier: 3 (blocking hooks, lib.sh shared by hooks, adapt writer, CI policy tests)
Plan-Id: ce2-new
Branch: fix/ce2-new (worktree claudekit-ce2-new, from origin/main 755b0cd5)

Files:
  `.claude/hooks/team-edit-gate.py`
  `.claude/hooks/README.md`
  `.claude/hooks/checkpoint-gate.sh`
  `.claude/hooks/lib.sh`
  `.claude/hooks/command-guard.sh`
  `.claude/hooks/file-guard-gate.sh`
  `.claude/hooks/injection-scan-gate.sh`
  `src/claudekit/adapt/commands.py`
  `tests/test_failure_policy.py`
  `tests/test_team_edit_gate_payload.py`
  `tests/test_adapt_non_utf8_sources.py`
  `tests/test_checkpoint_gate_race.py`
  `tests/test_hook_log_foreign_cwd.py`
  `tests/_workflow_policy.py`
  `tests/test_workflow_policy.py`
  `.ai/BACKLOG.md`
  `changelog.d/fix-ce2-new.md`

## Agreed rules checked
`ck decide match` was run for the batch topics (hook fail-closed, checkpoint tag, hook log root, adapt decoding, workflow tests): no project rule matched; only G-027 (general goal flow) on one query. No contradiction. Phase 0 priors (`review-record.py rejections search`, `knowledge-ledger.py search`): no match or unrelated slugs. A miss is unknown, so every cite below was re-read in this worktree. G-040 is followed: new tests are small files split by job (two of them add a helper module), each under 200 lines; no module-level mutable state in Python.

## Phase 0: design precheck
Model: each row is an independent defect in a different owner area (one hook, one shell lock-free tag, one shared shell lib, one adapt reader, CI text tests, one stale doc cite). The value of each row sits in the file the row names plus its test; no row needs a settings or hook-registration edit, and none touches another batch's file (read-dedupe, dod-stop-gate, loop-detect, dod_cmd, profiles.py, install.sh, build-changelog, cli main.py, session-start.sh, review-risk, flake_triage, failure-classify, git_checks, git_state*, concurrency-guard are all untouched). Rows 1-4 are Tier 3 (blocking hooks, `lib.sh` sourced by 11 hooks, adapt writer). `src/claudekit/cli/main.py` (batch S) calls `adapt.detect` at line 1740 with no handler around it; that fact decides row 2 (see below).

## Overview
| Row | Root cause (re-read here) | Outcome |
|---|---|---|
| 1 team-edit-gate | `.claude/hooks/team-edit-gate.py:53` `payload.get`, and `:54` `ti.get`, assume dicts; `json.loads` of `[]`, `null`, `42`, `"x"` succeeds and the next line raises AttributeError, rc 1 (not a block). The unparsable-JSON branch (`:51-52`) returns 0, and the hook sits in the `UNRESOLVED_FAIL_OPEN` baseline (`tests/test_failure_policy.py:32`) | Fix: every malformed payload blocks, exit 2 + stderr (Step 1) |
| 2 adapt non-UTF-8 | `src/claudekit/adapt/commands.py:142` and `:203` `read_text(errors="replace")` turn an invalid byte into U+FFFD, which lands in `test_cmd` | Fix: a source with any non-UTF-8 byte is skipped with a warning (Step 2) |
| 3 checkpoint race | `.claude/hooks/checkpoint-gate.sh:72-75`: tag name is `ck-checkpoint/$NOW` (epoch seconds); a second run in the same second fails `tag -a` on the existing tag and denies | Fix: an existing same-second tag counts as a fresh checkpoint (Step 3) |
| 4 hook log root | `.claude/hooks/lib.sh:29` default log path is `$(resolve_root)/.claude/hooks/hooks.log`, and `command-guard.sh:30`, `file-guard-gate.sh:18`, `injection-scan-gate.sh:18` do the same; `resolve_root` (`lib.sh:14-21`) is git toplevel of the cwd | Fix: log beside the hooks (Step 4) |
| 5 CI workflow test gap | 10 of 11 mutants of `security.yml` / `ci.yml` stay green (`tests/test_ci_workflow_gates.py:56-79` only pins `|| true`, `==` pins, upload `if: always()`, baseline flag) | Fix: policy tests that kill all 10 (Step 5) |
| 6 stale cite | `.ai/BACKLOG.md:44` cites `reflection.py:964-977`; the rule is now `pending_checkpoint` at `.claude/hooks/reflection.py:982-990` | Fix (Step 6) |
| 7 dispatch timeout | `.claude/hooks/dispatch.sh:64-74` states there is no per-handler timeout | Owner decision, answered below by a pick; no step |

## Step 1 - row 1: team-edit-gate fails closed on any malformed payload
Step files: `.claude/hooks/team-edit-gate.py`, `.claude/hooks/README.md`, `tests/test_failure_policy.py`, `tests/test_team_edit_gate_payload.py`.

Design decision (settled here): a payload that is not a JSON object, or whose `tool_input` is neither absent/null/object, or that is not parsable JSON at all, is a malformed payload and BLOCKS (exit 2, at most 3 stderr lines, hlog BLOCK) whether or not `.team/config.json` exists. Why: CLAUDE.md hard rule 2 and the repo's A4 policy (`tests/test_failure_policy.py:1-7`: "every blocking PreToolUse hook fails CLOSED on a malformed payload"); real Claude Code never sends such a payload, so the cost is nil, and this hook has no cwd to test for opt-in when the payload is unreadable. Not changed: an empty stdin or `{}` (no path) still exits 0, and a well-formed payload in a repo without `.team/config.json` stays a silent no-op (the docstring contract, `test_no_config_is_silent_allow`). Under `ECC_HOOK_PROFILE=minimal` `block()` already degrades to WOULD-BLOCK + exit 0 (`:40-42`); unchanged.

Edits to `team-edit-gate.py` (`main`, lines 48-57):
- Replace the `except ValueError: return 0` branch (`:51-52`) by `return block("unreadable tool payload: refusing an unverified edit", "-")`.
- After the parse add `if not isinstance(payload, dict): return block("tool payload is not a JSON object: refusing an unverified edit", "-")`.
- Replace `ti = payload.get("tool_input") or {}` by `ti = payload.get("tool_input"); if ti is None: ti = {}`, then `if not isinstance(ti, dict): return block("tool_input is not an object: refusing an unverified edit", "-")`. (`[]`, `""`, `0`, `false` are not objects and now block; only absent/null/`{}` pass through to the existing no-path exit 0.)
- Update the module docstring line 5-7 to say malformed payloads fail closed too.
- `str(ti.get("file_path") ...)` at `:54` stays; a non-string `file_path` is already stringified.

`.claude/hooks/README.md:137-139`: change "`panel-guard` and `team-edit-gate` currently exit 0 on malformed stdin" to name only `panel-guard`.

`tests/test_failure_policy.py` (two one-line edits): `:32` `UNRESOLVED_FAIL_OPEN: set = {"panel-guard"}`; `:86` `assert len(UNRESOLVED_FAIL_OPEN) <= 1`. No other line changes (batch H may touch the same file for panel-guard; keep the diff to those two lines to merge cleanly).

New `tests/test_team_edit_gate_payload.py` (< 120 lines; runs `team-edit-gate.py` as a subprocess in a plain tmp dir, `ECC_HOOK_PROFILE=standard`, `LOG_FILE` in tmp):
- `test_malformed_payload_blocks[stdin]`, stdin in `[]`, `null`, `42`, `"x"`, `true`, `{not json`, `{"tool_input": "x"}`, `{"tool_input": [1]}`, `{"tool_input": 5}`: rc 2, non-empty stderr, no "Traceback", stderr at most 3 lines. Old behaviour: the first six non-object cases and the three bad `tool_input` cases exit 1 with an AttributeError traceback (`[]`/`null`/`42`/`"x"`/`true`: `list`/`NoneType`/`int`/`str`/`bool` has no `.get`; `tool_input` cases: `str`/`list`/`int` has no `.get`); `{not json` exits 0.
- `test_well_formed_noop_payloads_still_pass[stdin]`, stdin in empty string, `{}`, `{"tool_input": null}`, `{"tool_input": {}}`, `{"tool_input": {"file_path": "/tmp/x.py"}}` (no `.team`): rc 0, stderr empty (guards against over-blocking).
- `test_minimal_profile_degrades_to_would_block`: `[]` under `ECC_HOOK_PROFILE=minimal`: rc 0 and a `WOULD-BLOCK` line in the log.
Red-first: run the new file on the unedited hook; record in the PR body that the first group fails (rc 1 / rc 0). After the edit, `tests/test_failure_policy.py` fails until its baseline lines are edited (that is the designed shrink signal, `:69`).
Done when: new file green, `tests/test_failure_policy.py tests/test_team_edit_gate.py tests/test_team_stages.py -q` green.

## Step 2 - row 2: adapt never writes a command derived from undecodable bytes
Step files: `src/claudekit/adapt/commands.py`, `tests/test_adapt_non_utf8_sources.py`.

Design decision (settled here): decode strictly; a command-evidence source (one workflow file, the Makefile, package.json, pyproject.toml) that contains any non-UTF-8 byte contributes NO commands, and `warnings.warn("<rel>: not valid UTF-8; its commands were ignored", UserWarning, stacklevel=2)` names it. Alternatives and why not: (a) fail clearly like prose and config.json (`fileio.read_text_strict` raises `AdaptError`): `adapt.detect` is called at `src/claudekit/cli/main.py:1740` outside any `AdaptError` handler (the handlers are at 1858, 1945, 1992), so raising there would be a traceback, and fixing it needs a file batch S owns; also a Latin-1 comment in a Makefile should not abort adaptation of the docs and hooks. (b) drop only the bad line: inside a `run: |` block a dropped line in the middle of a backslash continuation would leave a truncated command (`pytest \` then dropped line gives `pytest`), which is still a guess. Whole-source skip is the conservative reading of the module's rule "never a guess" (`commands.py:225-227`). The user sees the warning and can set the command by hand.

Edits to `commands.py` (now 247 lines; stays under 300):
- New helper `_read_source(path: Path, rel: str) -> Optional[str]`: `path.read_bytes().decode("utf-8")`; on `UnicodeDecodeError` call `warnings.warn(...)` and return None; on `OSError` return None (as today). Add `import warnings`.
- `_workflow_commands(path)` (`:141-144`): `text = _read_source(path, rel)` where `rel` is `".github/workflows/" + path.name`; None gives `return found`; `lines = text.splitlines()`.
- `_commands_from` (`:202-205`): read the text only in the three branches that use it (Makefile, package.json, pyproject.toml); `tox.ini`, `Cargo.toml`, `go.mod`, `pom.xml`, `build.gradle` never used the text, so they must not read it (a non-UTF-8 `build.gradle` comment would otherwise warn for nothing). Implementation: compute `text` once before the branch chain only when `rel in ("Makefile", "package.json", "pyproject.toml")`, `if text is None: return found`.

New `tests/test_adapt_non_utf8_sources.py` (< 150 lines; imports `adapt` the way `tests/test_adapt.py:20-23` does; unit level through `adapt.detect(tmp_path)` so no CLI helpers are needed):
- `test_non_utf8_workflow_line_is_not_written_as_a_command`: `.github/workflows/ci.yml` bytes `b"jobs:\n  t:\n    steps:\n      - run: pytest \xff -q\n"`; `with pytest.warns(UserWarning, match="not valid UTF-8")`; `detect(...).commands` has no `test_cmd`, and no value anywhere contains `\ufffd`. Old behaviour: `test_cmd == "pytest \ufffd -q"`.
- `test_non_utf8_makefile_is_ignored_with_warning`: `Makefile` = `b"# caf\xe9\ntest:\n\techo t\n"`: warns; no `test_cmd`. Old: `test_cmd == "make test"` (decoded with replacement; this row is a deliberate behaviour change, documented in the changelog).
- `test_valid_utf8_non_ascii_still_works`: same Makefile written UTF-8 (`café`): no warning (`warnings.catch_warnings(); simplefilter("error")`), `test_cmd == "make test"`. Guard against over-skipping.
- `test_unused_sources_are_not_read`: `build.gradle` with `b"// \xff\n"`: no warning, `build_cmd == "gradle build"`.
- `test_end_to_end_config_json_has_no_replacement_character`: import the module-level `project` fixture (`tests/test_adapt.py:506-507`) and `ck()` (`tests/test_adapt.py:461`) by name: non-UTF-8 workflow, run `ck adapt`, rc 0, `hooks/config.json` bytes contain no `\xef\xbf\xbd`.
Red-first: run on the unedited module; the first two fail with the old command values.
Done when: the new file and `tests/test_adapt.py -q` green; `ruff` and `mypy` clean.

## Step 3 - row 3: concurrent same-second checkpoint is not a failure
Step files: `.claude/hooks/checkpoint-gate.sh`, `tests/test_checkpoint_gate_race.py`.

Edit (`checkpoint-gate.sh:72-75`, bash 3.2 safe): when `tag -a` fails, before `deny`, poll for the tag:
```
if ! ck_git tag -a ...; then
    _try=0
    while [ "$_try" -lt 5 ]; do
        if git -C "$ABS_ROOT" rev-parse -q --verify "refs/tags/ck-checkpoint/$NOW" >/dev/null 2>&1; then
            hlog "INFO" "checkpoint ck-checkpoint/$NOW already created by a concurrent run (before $REL)"
            exit 0
        fi
        _try=$((_try + 1)); sleep 0.1
    done
    deny "CHECKPOINT GATE -- could not tag ..."   # unchanged text
fi
```
Why: the tag name is epoch seconds, so an existing tag of this second IS a restore point taken a moment ago; the loser's dangling `stash create` object is harmless and the winner prunes. The 0.1 s poll (max 0.5 s inside the 5 s budget) covers the winner still holding `refs/tags/...lock`, where the tag is not visible yet. The deny stays for every other failure (tag really absent after the polls). `sleep 0.1` works on macOS and GNU.

New `tests/test_checkpoint_gate_race.py` (< 150 lines). Deterministic, not timing-based: temp git repo with `.claude/plans/` and a tracked, modified `src/a.py` (recipe from `w/race.sh:3-8`: payload `{"tool_name":"Edit","tool_input":{"file_path":"<repo>/src/a.py"}}`, `CLAUDE_PROJECT_DIR=<repo>`, `CK_CHECKPOINT_FRESH_SECONDS=0` so the freshness exit at `:53-55` is bypassed, a PATH shim `date` that prints a fixed epoch for `+%s` and execs the real `date` otherwise, hook run by `bash <repo-hooks>/checkpoint-gate.sh`; copy the hooks directory into the temp repo as `tests/test_hook_log_delegation.py:63-65` does).
- `test_second_run_in_the_same_second_is_allowed`: run twice with the pinned epoch; run 1 rc 0 and tag `ck-checkpoint/<E>` exists; run 2 rc 0, stderr empty, still exactly one tag, hooks.log has the "already created by a concurrent run" line. Old behaviour: run 2 exits 2 with "could not tag the checkpoint ck-checkpoint/<E>".
- `test_four_parallel_runs_all_pass`: 4 `subprocess.Popen` runs started together with `CK_CHECKPOINT_FRESH_SECONDS=0` and the pinned epoch: all rc 0 (old: `2 2 0 2` pattern from the probe). Pinned epoch makes the collision certain.
- `test_a_real_tag_failure_still_blocks`: PATH shim `git` that exits 1 when its args contain `tag` and `-a`, otherwise execs the real git (path baked in at test time); rc 2 and "could not tag the checkpoint" in stderr, no tag exists. Guards the fail-closed path.
Red-first: tests 1 and 2 fail on the unedited script; test 3 passes both before and after.
Done when: the file and `tests/test_plan_gate_hooks.py tests/test_pipeline_e2e.py -q` green; `shellcheck .claude/hooks/checkpoint-gate.sh` clean.

## Step 4 - row 4: hook log lands beside the hooks, not in the cwd repo
Step files: `.claude/hooks/lib.sh`, `.claude/hooks/command-guard.sh`, `.claude/hooks/file-guard-gate.sh`, `.claude/hooks/injection-scan-gate.sh`, `tests/test_hook_log_foreign_cwd.py`.

Design decision (settled here): follow the convention 20 hooks already use and `tests/test_hook_log_delegation.py` pins (`LOG_FILE="$SCRIPT_DIR/hooks.log"`, `format-typecheck.sh:30`): the log lives next to the hooks that write it. This fixes the confirmed symptom (log written under the cwd's repo when cwd differs from the project) and does not depend on `CLAUDE_PROJECT_DIR`. `resolve_root` itself is NOT changed: it is the policy root for `plan-gate.sh:19`, `checkpoint-gate.sh:20`, `dispatch.sh:184` and others, and making it prefer `CLAUDE_PROJECT_DIR` would change which repo those gates inspect (and 57 test files set that variable); that wider change is not needed to fix the log and is left as a write-up (below).

Edits:
- `lib.sh`: at top level after the header add `CK_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"`; line 29 becomes `local logf="${LOG_FILE:-$CK_LIB_DIR/hooks.log}"`.
- `command-guard.sh:30`, `file-guard-gate.sh:18`, `injection-scan-gate.sh:18`: `LOG_FILE="${LOG_FILE:-$SCRIPT_DIR/hooks.log}"` (an explicit `LOG_FILE` from the environment is still honoured; `ROOT=$(resolve_root)` lines and the `$ROOT/.claude/hooks/...` fallback candidates stay as they are).
Blast radius: only the default when `LOG_FILE` is unset changes; every hook that sets `LOG_FILE="$SCRIPT_DIR/hooks.log"` is untouched. Installed projects have hooks at `<project>/.claude/hooks`, so their log path is unchanged.

New `tests/test_hook_log_foreign_cwd.py` (< 150 lines, modelled on `tests/test_hook_log_delegation.py:56-85`: copy the hooks dir to `tmp/kit/.claude/hooks` ignoring `*.log`; create `elsewhere/.claude/hooks/` so a stray write would land a file; `git init` in `elsewhere`; env has `CLAUDE_PROJECT_DIR=tmp/kit`, `LOG_FILE` removed):
- `test_hlog_default_lands_beside_lib_sh`: `bash -c '. kit/lib.sh; HOOK_NAME=t hlog INFO probe'` from `elsewhere`: `kit/.claude/hooks/hooks.log` contains `probe`; `elsewhere/.claude/hooks/hooks.log` does not exist. Old: the line is in `elsewhere`.
- `test_command_guard_logs_beside_the_hook`: `bash kit/.../command-guard.sh` with stdin `{not json` (deterministic deny, `command-guard.sh:40-42`), standard profile: rc 2; the BLOCK line is in the kit log, none in `elsewhere`.
- `test_gates_use_script_dir_log_default[file-guard-gate.sh|injection-scan-gate.sh]`: structural, mirroring `test_no_local_log_definition_remains`: the file contains `LOG_FILE="${LOG_FILE:-$SCRIPT_DIR/hooks.log}"` and not `$ROOT/.claude/hooks/hooks.log`. (Both gates exit early outside strict and log only on rare paths, so a behavioural run would be vacuous; the structural form is the repo's precedent.)
Red-first: the first two fail on the unedited tree (log appears in `elsewhere`).
Done when: new file plus `tests/test_hook_log_delegation.py tests/test_command_guard_crash.py tests/test_hook_stdin_wiring.py tests/test_hook_delivery.py -q` green; `shellcheck .claude/hooks/*.sh` clean.

## Step 5 - row 5: tests that kill the workflow mutants
Step files: `tests/_workflow_policy.py`, `tests/test_workflow_policy.py`. The workflow files themselves are not edited.

Design: pure text checks (stdlib only, no YAML library), written as `violations(name, text) -> list[str]` in the helper module so the same function runs on the real file and on mutated text. The test file proves each check kills its mutant in-process (no `git checkout`, no file writes), which is the red-first evidence and cannot rot silently: each mutation's `old` string must be found in the real workflow, else the test fails with "mutation target moved".

`tests/_workflow_policy.py` (< 150 lines) checks, for `ci.yml` and `security.yml` unless noted:
1. Top-level `permissions:` block is exactly `contents: read`; every job-level `permissions:` block (ci.yml `evals`, `:318-319`) has only `read` values; no line matches `:\s*write` or `write-all`. Kills `sec_perm_write`, `ci_perm_write`.
2. Every `uses:` ref is `@<40 hex>` (local `./` actions excluded). Kills `sec_unpin_checkout`. (Checked: all 17 `uses:` lines in the two files are pinned today.)
3. `on:` block: `pull_request` has `branches: [main]`; `push` has `branches: [main]` (security.yml and ci.yml); a `schedule` with one 5-field cron is present in both files. Kills `sec_no_schedule`, `sec_pr_branch`.
4. security.yml bandit command: contains `-ll`, and every path between `-r` and the next `-` flag is an existing directory under the repo root. Kills `sec_bandit_drop_ll`, `sec_bandit_path_typo`.
5. security.yml pip-audit step: contains `-r tests/requirements.txt` (and that file exists), and the set of `--ignore-vuln` ids equals `{PYSEC-2026-1845, PYSEC-2026-3447, GHSA-xmj3-9gf7-h52w}` exactly. Kills `sec_pipaudit_drop_r`, `sec_ignore_extra`. A deliberate new ignore therefore needs this set edited in the same PR (message says so). No date-based expiry assertion (a time bomb); the YAML comment owns the 2027-03-01 deadline.
6. Every job in both files has `timeout-minutes` with 1 <= N <= 60 (today 15-45). Kills `sec_timeout`.
`persist-credentials: false` after each checkout stays covered by the existing mutant killer; add it to the check list as 7 so the 11th mutant is in the same table (every `actions/checkout` step is followed by `persist-credentials: false`).

`tests/test_workflow_policy.py` (< 150 lines):
- `test_real_workflows_have_no_violations[ci.yml|security.yml]`: `violations(...) == []`.
- `test_each_mutation_is_caught[mutant]`: the 11 `(file, old, new)` triples from `w/wf_mut.sh:13-30` (bandit drop `-ll`, path typo `scriptz`, `contents: write` in both files, persist-credentials removed, `timeout-minutes: 360`, extra `--ignore-vuln PYSEC-0000-0000`, `pip-audit` without `-r`, `actions/checkout@v7`, schedule block removed, `branches: [nope]`). Assert `old in text`, mutate with `text.replace(old, new, 1)`, assert `violations(...)` is non-empty and mentions the expected check id.
Red-first evidence: the 10 survivors are named in `/private/tmp/.../p6/REPORT.md:18`; here, run the new tests with `violations` returning `[]` (stub) to show every mutant case fails, and record it in the PR body.
Done when: both new files green; `ruff check tests/` clean; existing `tests/test_ci_*.py tests/test_security_workflow_concurrency.py` still green.

## Step 6 - row 6: stale cite in BACKLOG
Step files: `.ai/BACKLOG.md`. Line 44: `reflection.py:964-977` becomes `reflection.py:982-990` (the `pending_checkpoint` branch: `same = len(set(fingerprints)) == 1` then `"deep" if same else "task"`, read at `.claude/hooks/reflection.py:982-990`), and keep the function name `pending_checkpoint` in the text so a later line shift is still findable. Done when: `sed -n 44p .ai/BACKLOG.md` shows the new range and `python3 scripts/gen-docs.py --check` is clean.

## Step 7 - changelog
Step files: `changelog.d/fix-ce2-new.md` (format per `changelog.d/README.md`; use the existing `### Fixed` heading if `[Unreleased]` differs):
```
### Fixed
- `team-edit-gate` now blocks (exit 2) on a malformed payload instead of crashing with exit 1 or allowing the edit; `ck adapt` ignores (with a warning) a CI/Makefile source that is not valid UTF-8 instead of writing a corrupted command into hooks/config.json; `checkpoint-gate` no longer blocks parallel Tier-3 edits that start in the same second; hook logs are written next to the hooks, not into the cwd's repo; new tests pin the CI workflows' permissions, action pins, triggers, bandit and pip-audit settings.
```
Check: `python3 scripts/build-changelog.py --check`.

## Row 7 (owner question, no step): a per-handler timeout inside `dispatch.sh`
Facts: `dispatch.sh:64-74` states there is none and why (no `timeout(1)` on macOS, a bash 3.2 background-and-kill wrapper cannot kill descendants without a process group, `pre-commit`/`pre-push` legitimately run for minutes). `.claude/settings.json` gives a `timeout` to all 9 PostToolUse entries and to no PreToolUse (`:91-127`, 4 entries), UserPromptSubmit, SessionStart, Stop, PreCompact entry.
Recommendation (pick): do NOT build a timeout in `dispatch.sh`, and do NOT add a settings timeout to the PreToolUse dispatcher now. Reasons: the one measured stall had a cause and was fixed at the cause; a timeout on the blocking dispatcher would cap `pre-push` (minutes) or be set so high it bounds nothing; and in Claude Code a timed-out hook is, as I understand it, a non-blocking error, so a bound would turn a hung blocking guard into an allowed call, trading a stall for a fail-open (UNVERIFIED here: check the hooks documentation for timeout semantics before changing any value). The gap stays documented at `dispatch.sh:64-74` and in `.ai/BACKLOG.md`.
If the owner nevertheless wants a bound on the non-blocking prompt/session hooks only (settings edits are owner-only), the line is, run from the repo root and reviewed with `git diff` afterwards because it re-serialises the file:
`! python3 -c "import json,pathlib;p=pathlib.Path('.claude/settings.json');d=json.loads(p.read_text());[h.setdefault('timeout',30) for e in d['hooks']['UserPromptSubmit'] for h in e['hooks']];p.write_text(json.dumps(d,indent=2)+'\n')"`

## Write-ups (no step, nothing edited)
- `#123` COLUMNS truncation of `ps`: Linux-only (PR closed 2026-12-14). Main already handles it differently (`.claude/hooks/session-model.py:74-76` `ps -ww`, `/proc` cmdline first), but `tests/test_delegation_layer.py:627` has no COLUMNS guard and macOS `ps` never truncates, so only Linux CI can show a regression. Belongs to batch H's area; not testable here.
- memory-budget 199 vs 200: platform truncation of real Claude Code, `memory-budget.py:14` still says UNCONFIRMED. Not testable here.
- Latency items (A:154-170, B:178-182, C timings, E T3d): need an idle machine.
- A-F21 (8 MB payload / expired PostToolUse timeout): needs the real runtime.
- Sidechain tool calls in receipts and read-dedupe: needs a real subagent runtime.
- Eval preregistration tamper-proofing: needs an owner design decision.
- `resolve_root` ignoring `CLAUDE_PROJECT_DIR` (the policy root, not the log): left as is (Step 4); gates run with a cwd that differs from the project would inspect the cwd's repo. Worth its own plan with the 57 test files that set the variable in view.

## Testing strategy
Behavioural: every row's test runs the real hook script or adapt reader and asserts exit code, stderr, tags, log files or the detected command map; row 5 runs the real workflow text through mutated copies in memory. Targeted: `ck-bg python3 -m pytest tests/test_team_edit_gate_payload.py tests/test_failure_policy.py tests/test_team_edit_gate.py tests/test_team_stages.py tests/test_adapt_non_utf8_sources.py tests/test_adapt.py tests/test_checkpoint_gate_race.py tests/test_hook_log_foreign_cwd.py tests/test_hook_log_delegation.py tests/test_command_guard_crash.py tests/test_workflow_policy.py tests/test_ci_workflow_gates.py -q`. Full suite once in the main session (the race and log tests run `git` and `bash`; none is marked serial).

## Validation commands
`python3 -m pytest tests/ -q`; `ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `mypy`; `shellcheck install.sh .claude/hooks/*.sh`; `python3 scripts/gen-docs.py --check`; `python3 scripts/gen-registry.py --check`; `python3 scripts/build-changelog.py --check`; `python3 scripts/gen-plan-index.py --check`; on macOS `/bin/bash -n` on each edited `.sh` (system bash is 3.2).

## Rollback plan
Single PR on fix/ce2-new; `git revert` restores every old behaviour. No settings, registry, manifest or state-file format changes, so a mixed install is safe (the hooks are read per invocation).

## Risk assessment
- Row 1 blocks where it used to allow on unparsable stdin (`{not json`). Real Claude Code always sends an object, so the visible risk is a harness test that feeds garbage to the hook; the A4 test is the only registry-driven one and is updated. `minimal` profile still never blocks.
- Row 2 changes behaviour for projects whose Makefile or workflow has any non-UTF-8 byte (comments in Latin-1): their make/CI commands are no longer derived and a warning says so. Accepted: a wrong command written into a file the hooks execute is worse than a missing one.
- Row 3: a same-second tag created by an unrelated earlier run in a non-race case is also accepted; that tag is equally fresh, so no restore point is lost. The polling loop adds at most 0.5 s only on the tag-failure path.
- Row 4 touches `lib.sh` (sourced by 11 hooks): only the default of an unset `LOG_FILE` changes. Hooks run from a copied or symlinked kit log beside the copy, which is the intended meaning.
- Row 5 tests are text-level, so a legitimate workflow refactor (renamed job, reflowed step) fails them and needs the helper adjusted; the mutation table fails loudly ("mutation target moved") rather than passing vacuously. All 17 current `uses:` and 9 timeouts were read and satisfy the checks.
- Graph hubs: `lib.sh` is a hub (11 hooks); the other files are leaves. UNVERIFIED: `project-graph.py hubs` was not run (discovery cap), the count comes from `grep resolve_root|lib.sh` over `.claude/hooks/`.
- Other batches' files are not edited. `tests/test_failure_policy.py` lines 32 and 86 are the only overlap risk with batch H (panel-guard); the diff there is two lines.

## Code quality
No module-level mutable state in Python (the one new shell variable `CK_LIB_DIR` is a constant set once at source time); each new test file is under 200 lines and splits by job; the workflow policy keeps one checker function shared by the real-file test and the mutant test; every changed script stays bash-3.2 safe.
