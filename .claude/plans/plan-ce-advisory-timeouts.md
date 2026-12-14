# Plan: advisory PostToolUse timeouts + read-dedupe trial wiring

Status: revised after review round 1 (REVISE 86). Next step: Step 1. Ledger searches done (Phase 0).
Steps are under "## Implementation steps"; Step 6 is the only owner action.

Tier: 3 (hook registration is the enforcement layer; settings.json is owner-only)

Files: `.claude/plans/plan-ce-advisory-timeouts.md`, `tests/test_advisory_hook_timeouts.py`, `tests/test_apply_advisory_timeouts.py`, `tests/test_structure.py`, `.claude/operations/scripts/apply_advisory_timeouts.py`, `.claude/settings.json` (WRITTEN BY THE OWNER ONLY, Step 6), `.claude/hooks/read-dedupe.py` (docstring only, Step 7), `.claude/hooks/README.md` (one note, Step 7), `docs/HOOKS.md` (Step 7), `README.md` (gen-docs count, Step 7), `changelog.d/ce-advisory-timeouts.md`

## Agreed rules checked

`ck decide match "hooks settings timeout"` run by the main session 2026-12-14: no match (rc 0, empty). Injected rules: G-040 (no module-level mutable state in the new script, files under 300 lines; observed), G-036 (parallel tracks; observed); G-041/G-042/G-034 not applicable. No active rule contradicted.

## Phase 0 precheck

Prior searches run by the main session 2026-12-14. `review-record.py rejections search hook timeout settings posttooluse`: only unrelated review-panel briefs (missing Code Quality section, Files: entry used only conditionally); this plan has a Code Quality section and every Files: entry is used. `knowledge-ledger.py search hook timeout`: 3 matches, all keyword-only on "hook" (cwd-relative config read, audit hook parse failures, subprocess env); none about hook timeouts. No prior fix to reuse.

Design precheck: the model is "one template, one source". `.claude/settings.json` IS the product template: `install.sh:520-536` copies it (fresh install) or merges it through `install_overrides.py settings` (kit hooks replace the project's; `tests/test_install_settings_template.py:77` asserts the installed `hooks` equal the kit's). There is no second template or generator, so no stop condition applies, and a `timeout` key added to an entry propagates to every install with no installer change (install_overrides.py contains no hook-key whitelist: its only `timeout` hits are subprocess args at :337 and :351). The value of this change sits in exactly three places: settings.json (owner-only), the tests that read it, and the gen-docs counts. The count test `tests/test_structure.py:382-394` derives `published - UNWIRED` and compares to the "N are reachable" prose in README.md and docs/HOOKS.md, so wiring read-dedupe moves the count 51 -> 52 and the docs must follow (gen-docs owns it, hard rule 8).

## Overview

(Q2) Give every PostToolUse hook an explicit `timeout` of 5 or 10 seconds so a hung advisory hook cannot stall a tool turn for the platform default (60 s per the owner's decision text; UNVERIFIED beyond that). (Q6) Wire `read-dedupe.py` as a PostToolUse trial with matcher `Read|Edit|Write|MultiEdit|NotebookEdit`.

## Scope

In: the eight existing PostToolUse entries (settings.json:129-202) plus one new entry. Out: every other event. Blocking hooks are out of scope; the classification below shows PostToolUse has none, so scope is the whole event. PostToolUseFailure (settings.json:373) is a different event and untouched.

## Classification (from source)

settings.json: no `"timeout"` key exists anywhere in the file today (grep of the whole file). Per-hook line = the settings.json entry line.

| # | settings.json line | Script | Class | Evidence (exit codes) | Timeout |
|---|---|---|---|---|---|
| 1 | 131-136 (Edit/Write/Bash) | post-tool-use.sh | advisory | post-tool-use.sh:7 "Advisory only: always exits 0", :44 `exit 0` | 5 |
| 2 | 140-145 (Bash) | output_filter.py | advisory (rewrites output, fail-soft) | output_filter.py:24 fail-soft, :382 `return 0`, :386 `sys.exit(main())` | 10 |
| 3 | 149-154 (Bash) | batch-reads-nudge.py | advisory | batch-reads-nudge.py:21 advisory line, :172 additionalContext JSON | 5 |
| 4 | 158-163 (Read|Grep|...) | context-budget-gate.py --advise | advisory in this mode (its PreToolUse mode blocks with exit 2, :44, but that is a different registration) | context-budget-gate.py:51, :836 "PostToolUse mode ... exit 0", :856 | 10 |
| 5 | 167-172 (WebFetch|WebSearch) | web-park.py | advisory (rewrites output) | web-park.py:162,166,169,175,179,198 all `return 0` | 10 |
| 6 | 176-181 ("") | team-event-log.py | advisory (telemetry) | team-event-log.py:22,26,30,40,41 `return 0`, :45 | 5 |
| 7 | 185-190 ("") | loop-detect.py | advisory | loop-detect.py:5 additionalContext warning, :78 | 5 |
| 8 | 194-199 (Edit|Write) | post-edit-diagnostics.py | advisory (fail-open ruff) | post-edit-diagnostics.py:9 "Fail-open everywhere", :21 `TIMEOUT_S = 10`, :63 | 10 |
| 9 | NEW | read-dedupe.py | advisory | read-dedupe.py:2 "(advisory)", :16 "exit 0 always, nothing on stderr, fails open" | 5 |

Result: all nine PostToolUse hooks are advisory; none is blocking. hooks/README.md:143 corroborates (`PostToolUse | FAIL_OPEN`). Step 1 pins this with a test so a future blocking PostToolUse hook cannot slip in under the "advisory" label. Value rationale: 10 for hooks that do I/O or spawn a subprocess (output rewrite, park-file write, ruff, transcript read); 5 for pure state or log writers. Note post-edit-diagnostics already caps ruff at 10 s internally (:21), so a 10 s hook timeout equals it; both fail open. Unit trap: `.claude/hooks/README.md:231` shows `"timeout": 10000` for `config.json` (milliseconds); settings.json `timeout` is seconds. The script and tests use seconds only.

## Prerequisites

Worktree /Users/omarmokhtar/IdeaProjects/claudekit-ce-advisory-timeouts on branch ce/advisory-timeouts (off origin/main). Plan approved and recorded (plan-gate). Ledger searches already run (Phase 0).

## Implementation steps (tests first)

### Step 1 - tests (main session)
File: tests/test_advisory_hook_timeouts.py (new, under 200 lines; shared helper functions in the file, no module-level mutable state)
Action: create.
Details:
- helper `post_tool_use_entries()` loads `.claude/settings.json` and returns `[(matcher, command, hook_dict)]` for `hooks.PostToolUse`; helper `script_of(command)` extracts the `.claude/hooks/<name>` token with `re.findall(r"\.claude/hooks/([A-Za-z0-9._-]+)", command)` (same pattern as tests/test_structure.py:302).
- `test_every_post_tool_use_hook_is_advisory`: scan CODE only, never prose. For a `.py` script, parse it with `ast` and assert no `Call` to `sys.exit`/`exit` whose first arg is the constant 2 and no `Return` of the constant 2 (docstrings and comments are not nodes, so context-budget-gate.py:44 and :78, which say `exit 2` in prose, do not match). For a `.sh` script (post-tool-use.sh), drop each line from the first unquoted `#` and assert no remaining line matches `\bexit 2\b`. Additionally assert context-budget-gate is registered with `--advise`. Must be GREEN on the current tree: run it before Step 2 and fix the scanner, not the hooks, if it is red.
- `test_every_post_tool_use_hook_has_a_bounded_timeout`: each hook dict has an `int` (not bool) `timeout` with `5 <= timeout <= 10`. RED until Step 6.
- `test_read_dedupe_is_wired_as_a_post_tool_use_trial`: exactly one entry whose command names `read-dedupe.py`; its matcher equals `Read|Edit|Write|MultiEdit|NotebookEdit`; the command does not contain `dispatch.sh` (read-dedupe.py:13-14 says run directly); the entry carries a timeout. RED until Step 6.
- Script tests go in a SECOND file, tests/test_apply_advisory_timeouts.py (new, under 200 lines), so each file stays small. They are GREEN immediately, use a tmp_path copy of settings.json (never the real one), and run the script as a subprocess: first run applies timeouts to all eight entries and adds the read-dedupe entry and prints a non-empty unified diff; second run changes nothing, prints an empty diff, exits 0 (idempotent); an entry already holding an in-range timeout is kept as is; an out-of-range value (e.g. 60) is replaced; a settings file whose json round-trip is not byte-identical, or invalid json, makes the script exit 3 and leave the file byte-identical; `--check` exits 1 with no write when a change is needed and 0 when not; non-PostToolUse events are byte-identical before and after.
Done when: `python3 -m pytest tests/test_advisory_hook_timeouts.py tests/test_apply_advisory_timeouts.py -q` shows exactly the two RED tests above failing and everything else passing (write the script tests first, then Step 3 turns them green).

### Step 2 - unwire bookkeeping (main session)
File: tests/test_structure.py
Action: delete the `"read-dedupe.py": (...)` entry at lines 238-240 of the `UNWIRED` dict (the 3 lines beginning `"read-dedupe.py": (`). Nothing else in the file changes: the derived-count test (:382-394) reads the dict, so it follows automatically.
Done when: `pytest tests/test_structure.py::TestHookWiringIsHonest -q` is RED for `test_every_hook_is_wired_or_declared_inert` (read-dedupe unreachable) and `test_the_published_reachable_count_matches_the_docs` (expects 52, docs say 51). Both are expected red until Steps 6-7.

### Step 3 - the owner script (main session)
File: .claude/operations/scripts/apply_advisory_timeouts.py (new, stdlib only, py3.9, under 300 lines)
Action: create.
Details:
- CLI: `apply_advisory_timeouts.py [--check] [settings_path]`. Default path = `Path(__file__).resolve().parents[2] / "settings.json"` (the `.claude` dir of the checkout the script lives in).
- Load text, `json.loads`; require `json.dumps(doc, indent=2, ensure_ascii=False) + "\n" == original text`; if not, print why and exit 3 without writing (keeps the diff to the intended lines only; if the real file fails this guard the plan is amended, see Risk).
- Table `TIMEOUTS = {"post-tool-use.sh": 5, "output_filter.py": 10, "batch-reads-nudge.py": 5, "context-budget-gate.py": 10, "web-park.py": 10, "team-event-log.py": 5, "loop-detect.py": 5, "post-edit-diagnostics.py": 10, "read-dedupe.py": 5}`; unknown PostToolUse scripts get 10. A hook gets its table value when `timeout` is absent or not an int in 5..10; a valid existing value is left alone.
- If no PostToolUse hook names `read-dedupe.py`, append one entry: matcher `Read|Edit|Write|MultiEdit|NotebookEdit`, hook `{"type": "command", "command": <same bash -c ROOT=... python3 "$ROOT/.claude/hooks/read-dedupe.py" form as settings.json:144>, "timeout": 5}`.
- Print `difflib.unified_diff` of old vs new text to stdout. Without `--check`, write via temp file in the same dir plus `os.replace` when there is a change; with `--check`, write nothing and exit 1 if a change is needed. No change: print "already applied", exit 0.
- Only touches `hooks.PostToolUse`.
Done when: the script tests of Step 1 pass.

### Step 4 - lint
Run `ruff check tests/ .claude/operations/scripts/` and `mypy`. Done when both are clean.

### Step 5 - pre-owner dry run (main session)
Run `python3 .claude/operations/scripts/apply_advisory_timeouts.py --check`; it must exit 1 and print the diff the owner will apply (9 `timeout` lines plus one new entry, nothing else). Paste the diff into the handoff for the owner to eyeball before Step 6.

### Step 6 - OWNER applies (main session does NOT run this)
The single command, run from the worktree:

`! python3 /Users/omarmokhtar/IdeaProjects/claudekit-ce-advisory-timeouts/.claude/operations/scripts/apply_advisory_timeouts.py`

It prints the diff, writes `.claude/settings.json`, and is safe to run twice. Afterwards the main session commits `.claude/settings.json` (a `git add` is not a settings edit; if a guard refuses that commit, the owner runs it with `!`: UNVERIFIED which). Done when `python3 -m pytest tests/test_advisory_hook_timeouts.py -q` is fully green.

### Step 7 - post-apply follow-ups (main session, after Step 6)
- `python3 scripts/gen-docs.py` (write mode) so README.md:227 and docs/HOOKS.md:4 say 52 (it rewrites stale counts, gen-docs.py:349-363). Then `python3 scripts/gen-docs.py --check`. Run `git status`: if gen-docs touched any path outside the Files list, stop and amend the plan instead of committing it.
- docs/HOOKS.md: add one table row for `read-dedupe.py` near the row at :147 style (PostToolUse Read/Edit/Write/MultiEdit/NotebookEdit, advisory, 5 s, trial). Docs prose at :9 "Three ship unwired" becomes consistent (55 - 52 = 3); do not rewrite it.
- .claude/hooks/read-dedupe.py: replace docstring lines 17-19 ("SHIPS UNWIRED ... Owner wiring: ...") with one line saying it is wired as a PostToolUse trial and the timeout is 5 s. Docstring only; no code change.
- .claude/hooks/README.md: one note near :36 stating every PostToolUse entry carries a `timeout` of 5-10 s (settings.json, seconds) and pointing at the test.
- changelog.d/ce-advisory-timeouts.md: "Changed: every PostToolUse hook has an explicit timeout (5-10 s); Added: read-dedupe.py wired as a PostToolUse trial." Mention it reaches installs through the settings template.
Done when: full validation below passes.

## Testing strategy

Behavioral over structural (CLAUDE.md): the script tests run the script as a subprocess on a temp copy and assert file outcomes and exit codes; the repo-state tests assert the real settings.json. The advisory premise test is static (source scan) because hooks write state into the repo tree when run without a sandbox; it is a floor, not a proof, and the classification table cites the exit paths.

## Validation commands

```
python3 -m pytest tests/test_advisory_hook_timeouts.py tests/test_structure.py tests/test_install_settings_template.py tests/test_settings_registry_parity.py tests/test_read_dedupe.py tests/test_read_dedupe_mutants.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/check-context-floor.py --check
shellcheck install.sh .claude/hooks/*.sh
ck doctor --strict
```

Expected sequence: after Step 2 exactly four tests are red LOCALLY (two in test_structure, two repo-state tests in test_advisory_hook_timeouts.py; all explained above); after Steps 6-7 zero red.

Commit and push ordering (zero-failures rule): no commit ever contains a red test. Commit A (after Step 3, pushable): the script, tests/test_apply_advisory_timeouts.py, and tests/test_advisory_hook_timeouts.py WITHOUT the two repo-state tests (only the green advisory scan). The two repo-state tests and the test_structure.py UNWIRED removal stay uncommitted in the worktree until the owner runs Step 6. Commit B (after Steps 6-7): settings.json, the two repo-state tests, the test_structure.py change, and the Step 7 docs, all in one commit, with the full suite green. The PR is opened after Commit A and stays draft until Commit B lands, so CI on the PR is green at every pushed SHA.

## Rollback plan

Before Step 6: `git checkout -- tests/test_structure.py` and delete the two new files; settings.json was never touched. After Step 6: `git checkout origin/main -- .claude/settings.json` (owner, via `!`) or `git revert` the settings commit; re-add the three UNWIRED lines; re-run `python3 scripts/gen-docs.py`. The timeout keys are inert extras for Claude Code versions that ignore them (UNVERIFIED), so a revert is never urgent.

## Risk assessment

- Owner-only gate: the edit is applied by a script the main session wrote. Mitigation: the script touches only `hooks.PostToolUse`, prints the diff, supports `--check`, refuses on any non-byte-stable round trip, and Step 5 shows the diff beforehand.
- Round-trip guard may fail on the real file (formatting differs from `json.dumps(indent=2)`). Then the script exits 3 with nothing written; the fix is a plan amendment (switch to a line-based insert), not a guess. Step 5 reveals this before the owner is asked.
- A timeout kills a hook mid-run. For output rewriters (output_filter.py:24 fail-soft) the original output passes through; web-park.py could leave a partial park file (UNVERIFIED, it writes before rewriting; its `return 0` paths at :162-198 show no atomic write). The 10 s cap is the owner's decision; flagged only.
- post-edit-diagnostics.py timeout (10 s) equals its internal ruff cap (:21); whichever fires first, the hook is silent. Not a regression.
- Hook `timeout` semantics (seconds, default 60, kill behavior, event exit handling) are taken from the owner's brief and are UNVERIFIED against Claude Code documentation.
- read-dedupe trial adds one hook invocation to every Read/Edit/Write (`read-dedupe.py:20` stdlib, state one JSON per session under `.claude/hooks/.state/`, git-ignored per :11). If it nags, `CK_NO_READ_DEDUPE=1` silences it (:16).
- Blast radius: settings.json is the installed template, so the change ships to every install on next `ck update`/install. No GOD-NODE graph query was possible (no shell tool); UNVERIFIED.
- Docs count churn: the reachable count and the "Three ship unwired" prose must land together with settings.json or `test_structure` and `gen-docs --check` stay red; Step 7 follows Step 6 for that reason and the branch is not to be merged between them.
- Prior rejections/knowledge ledger: searched 2026-12-14 (Phase 0); no related finding.

## Code quality

Script is a single-purpose stdlib module with pure functions (load, normalise, apply, diff) and a thin `main`; no module-level mutable state; table is a constant dict. Tests are split by job to stay under 200 lines: repo-state tests in test_advisory_hook_timeouts.py, script behavior in test_apply_advisory_timeouts.py.

## What the main session commits vs what the owner runs

Main session commits: Commit A (script, script tests, advisory scan test) before the owner step; Commit B (settings.json, repo-state tests, tests/test_structure.py, Step 7 files) after it. See the ordering note under Validation commands. Owner runs: exactly the one `!` command in Step 6 (the only write to settings.json).

HANDOFF TO: reviewer
