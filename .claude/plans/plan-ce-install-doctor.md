# Plan: ChaosEngine audit batch 1 - install .gitignore + ck doctor

Status: ready for review (nothing executed yet)
Tier: 3
Branch: fix/ce-install-doctor (worktree /Users/omarmokhtar/IdeaProjects/claudekit-ce-install-doctor, base origin/main 510331b2)
Next step: Step 1 (install.sh). Step line ranges are in each step header.

Files: `install.sh`, `src/claudekit/cli/main.py`, `.claude/plans/INDEX.md` (delete), `tests/test_install_gitignore_state.py`, `tests/test_doctor_bad_config_inputs.py`, `tests/test_doctor_warn_records.py`, `tests/test_doctor_fix_next_loop.py`, `tests/test_doctor_id_disambiguation.py`, `tests/test_plan_index_not_tracked.py`, `changelog.d/fix-ce-install-doctor.md`

(10 paths. `.claude/plans/INDEX.md (delete)` is `git rm --cached` only: the working copy stays on disk, the .gitignore line stays. No settings.json, no hook-registration, no `doctor_report.py` edit.)

## Agreed rules checked

MEASURED 2026-12-15 by the main session from this worktree: `ck decide match --path <f>` for every source file on `Files:` (install.sh, src/claudekit/cli/main.py) printed nothing, rc 0, so no project or global rule is path-scoped to them. `ck decide match --text` probes ("Stop hook definition of done test command config", "parallel tests lock timeout memory budget", "full suite on the Pro one at a time") return only G-034 (games tests: n/a, not games) and G-036 (independent work in parallel; full suites one at a time per G-035): both are run-process rules and this plan follows them (targeted tests per step, one full suite per branch run by the parent). G-040 applies (300-line source / 200-line test caps, no module-level mutable state, one helper for repeated checks) and is handled in the steps. G-041, G-042, G-019: not touched. No active rule is contradicted.

## Phase 0 - design precheck
Ownership model: install.sh owns the target project's `.gitignore` block (ENTRIES), and `ck doctor` (`_doctor_checks` in main.py) owns the check records that feed both the human log and `doctor --json`; `doctor_report.build_report` only reshapes `tally["records"]`. The value of C-F1/A-F11/A-F17 sits in install.sh ENTRIES; of D-D1/D-D2/D-D3 in main.py check sites; D-D11 and D-D13 carry no product code (a test and an index removal). The files named above cover all of it, so the model fits. Note D1 changes what D11 tests: once the three `config.json: X not configured` warnings become records, a fresh install produces real id collisions (same slug `config-json`), so `_disambiguate` stops being dead code on a normal install.

Prior searches (Phase 0 rule): the planner tools here have no Bash, so `review-record.py rejections search` and `knowledge-ledger.py search` were NOT run. UNVERIFIED: implementer runs `python3 .claude/operations/scripts/review-record.py rejections search "install gitignore doctor"` and `python3 .claude/operations/scripts/knowledge-ledger.py search "doctor fix_next gitignore"` before Step 1; a hit is a prior to re-read, not a proof.

## Scope / Written up
All 8 rows re-checked against the worktree; none is already fixed on origin/main and none is inapplicable.

Written up (not changed, with reason):
- `.claude/session-receipt.json`: row 7 says add it (C tester only, not seen in the M run). The kit's own `.gitignore` does NOT ignore it and `handoff_receipt.py:1-10` never says it is local. Plan follows the row and adds it; flagged as an OWNER DECISION below because the twin file `session-context.md` is tracked on purpose.
- Doctor reads at main.py:370, 588, 699, 992, 1010, 1187, 1259, 1277 are other JSON/text reads inside doctor; only the settings.json (804, 824) and config.json (886) sites are in the D2 row. Not widened. UNVERIFIED whether `registry.read_text()` at :699 (`json.loads(registry.read_text())`, catch not seen) crashes on non-UTF-8; left for a later batch, mention in Risk.
- D-D3 profile.json half: only the failing check sites in main.py are changed; `doctor_report.py` fallback table (`:42-44`, `ck update`) is left as is because it is still right for missing files.

## Step 1 - C-F1 + A-F11 + A-F17: install.sh target .gitignore (commit 1)
File: install.sh. Region: lines 1113-1139 (`ENTRIES=(` at 1116, closing `)` at 1128).
Current (install.sh:1116-1128): ENTRIES holds `.claude/reports/`, `.claude/hooks/hooks.log`, `.claude/profiles/local.json`, `.claude/locks/`, `.claude/worktrees/`, `.claude/skills-applied.json`, `.claude.bak-*/`, `.claude-core.lock`, `backups/`, `operations/**/state.json`. It lacks every runtime path hooks write.
Root cause: ENTRIES was written once and never extended as hooks gained state; the kit's own `.gitignore` already ignores `.claude/state/` (:84), `.claude/hooks/.state/` (:37), `.claude/runtime/` (:93), `.claude/project-map.md` and `.claude/project-map.cache.json` (:99-100), but an installed project does not inherit that file. Result: `git add -A` tracks task ledgers (absolute work_root + notes), read-dedupe, loop-detect and review-risk state.
Fix: insert after `"operations/**/state.json"` (before `)` at 1128), one entry per line, 4-space indent, same quoting:
```
    ".claude/state/"
    ".claude/hooks/.state/"
    ".claude/runtime/"
    ".claude/project-map.md"
    ".claude/project-map.cache.json"
    ".claude/session-receipt.json"
    "__pycache__/"
```
Do not touch the loop at 1130-1138: it is bash 3.2-safe (`grep -qF` + `>>`), and appends only missing entries to an existing `.gitignore`.
Regression test: new `tests/test_install_gitignore_state.py` (style of tests/test_install.py: `subprocess.run(["bash", INSTALL_SCRIPT, tmp, "--minimal", "--force", "--yes"])`, `ECC_HOOK_PROFILE=minimal`, `git init` the target).
- `test_installed_gitignore_ignores_runtime_state_hooks_write` docstring: "Old behaviour: the install block listed only 10 paths, so .claude/state/, .claude/hooks/.state/, .claude/runtime/, project-map.*, session-receipt.json and __pycache__/ showed up in `git status`." Parametrize the 7 paths: create each file (`.claude/state/tasks/s1.json`, `.claude/hooks/.state/read-dedupe-sx.json`, `.claude/runtime/loop-detect-x.json`, `.claude/project-map.md`, `.claude/project-map.cache.json`, `.claude/session-receipt.json`, `.claude/hooks/__pycache__/x.pyc`), then assert `git check-ignore -q <path>` rc 0 and that `git status --porcelain -uall` lists none of them.
- `test_reinstall_adds_only_missing_entries_once`: pre-seed a user `.gitignore` containing `.claude/state/` and `node_modules/`, install, install again; assert `node_modules/` kept, `.claude/state/` appears exactly once, the other six appear exactly once. Docstring: "old behaviour n/a (idempotence guard for the new entries)".
- Optional end-to-end (only if the minimal install ships them, else skip with a reason): run `python3 -m claudekit.handoff_receipt write --root <proj>` with `PYTHONPATH=src` and assert `git status --porcelain -uall` is clean of `session-receipt.json`.
Red-before/green-after: `python3 -m pytest tests/test_install_gitignore_state.py -q` - before the install.sh edit: the 7 parametrized cases fail (`git check-ignore` rc 1) and the idempotence test fails; after: all pass. Do the red run first by writing the test file before the install.sh edit and stashing nothing (plan-gate allows test files; install.sh edit comes after the red run).
Other checks: `shellcheck install.sh`; `python3 -m pytest tests/test_install.py tests/test_install_backup_retention.py -q`.
Commit: `fix(install): ignore hook runtime state in the target .gitignore (C-F1, A-F11, A-F17)`.

## Step 2 - D-D2: ck doctor crash on wrong-typed / non-UTF-8 config (commit 2)
File: src/claudekit/cli/main.py. Regions: 800-813 (settings.json), 822-827 (settings text), 882-896 (config.json).
Current:
- main.py:804 `data = json.loads(settings.read_text())` then 805 `data.get("hooks", {}).keys()`, 807 `except json.JSONDecodeError`. A non-UTF-8 file raises `UnicodeDecodeError` (not caught); `[]` raises AttributeError at 805; `{"hooks": []}` raises at 805.
- main.py:824 `settings.read_text(encoding="utf-8")` with `except OSError` at 825: a non-UTF-8 settings.json that survived 804 would still raise `UnicodeDecodeError` here (it is a ValueError, not OSError).
- main.py:886 `data = json.loads(config.read_text())`; 887 `project = data.get("project", {})`; 889 `project.get(...)`; 895 `except json.JSONDecodeError`. `[]` and `{"project": []}` raise AttributeError.
Root cause: only `JSONDecodeError` is caught and nothing validates the shape of the parsed value; `read_text()` also uses the locale encoding.
Fix:
1. 804: `json.loads(settings.read_text(encoding="utf-8"))`; after parse, `if not isinstance(data, dict): check("settings.json", False, "must be a JSON object")` else `hooks = data.get("hooks", {})`; `if not isinstance(hooks, dict)` -> same failing check ("\"hooks\" must be an object"); else the existing pass line. Replace `except json.JSONDecodeError as e` (807) with `except (ValueError, OSError) as e` (JSONDecodeError and UnicodeDecodeError are ValueError; message `Invalid JSON: {e}` for JSON errors, `Unreadable: {e}` otherwise - keep one branch with `type(e).__name__` is acceptable).
2. 825: `except (OSError, UnicodeDecodeError):`.
3. 886: same `encoding="utf-8"`; `except (ValueError, OSError)` at 895; before 887: `if not isinstance(data, dict): check("Hooks config.json", False, "must be a JSON object")` and skip the rest; `project = data.get("project", {})`; `if not isinstance(project, dict): check("Hooks config.json", False, "\"project\" must be an object")` and skip the command loop. `_check_config_schema(data, check)` (894) is only reached for a dict.
Keep failing-check wording starting with the existing labels (`settings.json`, `Hooks config.json`) so id slugs and the `_INSTALL_NAMES` fallback still match.
Regression test: new `tests/test_doctor_bad_config_inputs.py`. Reuse the helpers by `from test_doctor_json import ck, install, BASH` (pattern of test_doctor_json_ids.py:5). Cases (parametrized): config.json = `[]`; `{"project": []}`; settings.json = bytes `\xff\xfe\x00bad`; config.json = bytes `\xff\xfe\x00bad`; settings.json = `[]`; settings.json = `{"hooks": []}`.
- `test_doctor_reports_a_failing_check_instead_of_a_traceback` docstring: "Old behaviour: AttributeError/UnicodeDecodeError traceback, rc 1, no verdict line (human mode); `--json` gave checks: [] and verdict 'doctor failed: ...'." Asserts: `Traceback` not in stdout+stderr; last stdout line matches `^FAIL .+ — next: .+$`; rc 1; and with `--json`: `checks` non-empty and contains a fail whose name starts with `settings.json` or `Hooks config.json`, `verdict` does not start with `doctor failed`.
Red-before/green-after: `python3 -m pytest tests/test_doctor_bad_config_inputs.py -q`; before: all 6 fail (traceback); after: pass. Also `python3 -m pytest tests/test_doctor_json.py tests/test_doctor_json_ids.py tests/test_doctor_gate.py -q`.
Commit: `fix(doctor): report wrong-typed or non-UTF-8 config as a failing check (D-D2)`.

## Step 3 - D-D1: config.json "not configured" warnings get check records (commit 3)
File: src/claudekit/cli/main.py. Region: 886-893 (the loop; after Step 2 the line numbers shift by roughly +10, find by the text).
Current (main.py:889-892): for `build_cmd`, `test_cmd`, `lint_cmd` an empty value runs `warn(f"  config.json: {cmd_name} not configured")` then `checks_warned += 1`. `warn` (main.py:114) only prints; so the tally counts it (summary warned=4, applicable=31) while `tally["records"]` has no row (28 checks, 1 warn), and `--strict --json` can fail on warnings with no `checks[]` row and no `fix_next`.
Root cause: the counter is bumped by hand instead of going through `check()` (main.py:528-552), which is the only place that appends to `tally["records"]` and sets `first_warn_cmd`.
Fix: replace both lines with
`check(f"config.json: {cmd_name} not configured", "warn", f"set project.{cmd_name} in .claude/hooks/config.json, or run: ck adapt", fix_cmd="ck adapt")`.
Delete the manual `checks_warned += 1` (check() already does it; leaving it double-counts). Keep the name prefix `config.json:` exactly: tests/test_doctor_gate.py:683 filters on `"config.json:" in w` and :590/:115 match `not configured`.
UNVERIFIED: that `ck adapt` writes build/test/lint commands for an adopted project. main.py:1508-1520 (`_adapt_read_only`: "the four commands") and :1635 (`cmd_adapt`: "Configure ClaudeKit for the project it is pointed at") suggest it; implementer confirms with `ck adapt --help` and a run on the temp install, and if it does not set the commands, drop `fix_cmd` and keep the hint only (then `fix_next` would fall back to `ck update`, which does not help - so in that case pick `ck config` per its help, whichever actually writes the value).
Consequence to expect: the three ids all slug to `config-json`, so `doctor_report._disambiguate` (doctor_report.py:74-82) now suffixes them with `-<8 hex>`; ids stay unique and stable.
Regression test: new `tests/test_doctor_warn_records.py` (same helpers; use `install(tmp_path, "--minimal")` and, if the minimal install ships `hooks/config.json`, otherwise the `--full` flag; blank the three commands by editing the file).
- `test_every_counted_warning_has_a_checks_row` docstring: "Old behaviour: summary.warned counted the 3 config.json warnings but checks[] held only 1 warn, so a --strict --json failure had no listed cause." Asserts: `sum(1 for c in checks if c["status"]=="warn") == summary["warned"]`; `len(checks) == summary["applicable"] + skips`; three entries named `config.json: build_cmd|test_cmd|lint_cmd not configured`, each with non-empty `fix_next`; `len({c["id"] for c in checks}) == len(checks)`.
- `test_human_log_keeps_the_config_json_warning_lines`: run without `--json`; the stdout still contains `config.json: build_cmd not configured`.
Red-before/green-after: `python3 -m pytest tests/test_doctor_warn_records.py -q` - before: first test fails (warn rows 1 vs warned 4); after: passes. Then `python3 -m pytest tests/test_doctor_gate.py tests/test_doctor_json.py tests/test_doctor_json_ids.py -q`. Watch `test_doctor_gate.py:671` (`only strict warnings are the blank commands`) and the verdict text: `first_warn_cmd` may now be `ck adapt` in a warn-only run - check any test asserting `fix the first [!] line above`.
Commit: `fix(doctor): record the config.json not-configured warnings as checks (D-D1)`.

## Step 4 - D-D3: fix_next must not point at `ck update` where update does not fix it (commit 4)
File: src/claudekit/cli/main.py. Sites: settings.json invalid (main.py:808, after Step 2 the same call), Hooks config.json invalid/unreadable (main.py:896 after Step 2), `Profile declarations` (909-910) and `Profile declarations match hook guards` (917-918).
Current: none passes `fix_cmd`, so `doctor_report.fix_next_for` (doctor_report.py:85-94) falls through `FIX_NEXT_FALLBACKS` (:42, regex alternation `settings\.json|Hooks config|Profile declarations`) to `ck update` (:42-43). Evidence (D:126): a locally modified config.json / empty `profiles/strict/profile.json` is "kept" by `ck update` (rc 0, check still failed); invalid settings.json makes `ck update` exit 1 because `install_overrides.py:176-180` fails closed ("project settings.json is not a JSON object ... fix or remove it").
Root cause: the fallback table assumes update repairs every install-file failure; main.py:2290-2297 shows update keeps locally modified managed files unless `--force`, and install_overrides refuses to overwrite a user-owned settings.json.
Fix (explicit `fix_cmd` at the failing sites; table and `doctor_report.py` untouched):
- `settings.json` that does not PARSE (JSON syntax error, non-UTF-8): `fix_cmd = "python3 -m json.tool " + shlex.quote(str(project / ".claude" / "settings.json"))` (absolute, project-qualified, so it works from any cwd). It is honest about what it does: it is a diagnostic that prints the exact parse-error location and exits non-zero; it does not repair. Hint text: "shows where the JSON is broken; fix it by hand (the file is user-owned), then re-run doctor".
- `settings.json` that parses but is WRONG-TYPED (top level not an object, or `hooks` not an object): `json.tool` would exit 0 and mislead, and `fix_cmd=None` is NOT an option: `fix_next_for` (doctor_report.py:85-94) treats a falsy fix_cmd as "use the table", and the `.*` row (:43) turns it back into `ck update`. So this check passes an explicit, read-only diagnostic `fix_cmd` built in main.py: `"python3 -c " + shlex.quote(_SETTINGS_TYPE_PROBE) + " " + shlex.quote(str(settings_path))`, where `_SETTINGS_TYPE_PROBE` is a module constant `"import json,sys; d=json.load(open(sys.argv[1])); print('top level:', type(d).__name__); print('hooks:', type(d.get('hooks')).__name__ if isinstance(d, dict) else 'n/a'); sys.exit(1)"`. It prints the offending types and exits 1 (the problem is not fixed by running it), so it never claims a repair. The hint names the problem: "settings.json parses but <field> is a <type>, expected an object; fix by hand, then re-run doctor". doctor_report.py stays untouched.
- Invalid/unreadable `Hooks config.json` and the two Profile failures (`fix_cmd` uses `shlex.quote` only for the settings path; add `import shlex` to main.py, absent today; config.json hint carries the allowlist-loss warning from Risk): `fix_cmd="ck update --force"` (main.py:3105 flag; backs up first per main.py:1643 and restores the shipped file).
Regression test: new `tests/test_doctor_fix_next_loop.py` with `CLAUDEKIT_HOME=<repo root>` added to the env (see D:67 setup), so `ck update` runs against this checkout.
- `test_fix_next_for_broken_config_json_actually_repairs_it` docstring: "Old behaviour: fix_next was `ck update`, which kept the modified file (rc 0) and left the check failing." Steps: install; write `{bad` into `.claude/hooks/config.json`; `doctor --json`; take the `fix_next` of the `Hooks config.json` check; assert it is not `ck update`; run it (replace the leading `ck ` with `python3 -m claudekit.cli.main`, add the project path and `--yes`); re-run doctor; assert the `Hooks config.json` check is no longer `fail`.
- `test_fix_next_for_invalid_settings_json_is_not_ck_update`: write `{bad` into settings.json; assert the fix_next starts with `python3 -m json.tool ` and contains the absolute settings path; run it as a subprocess with cwd = `tmp_path` (NOT the project, proving it is cwd-independent) and assert it exits non-zero with a parse-error message (old behaviour: `ck update` -> rc 1 "Installation failed").
- `test_wrong_typed_settings_json_has_no_misleading_fix_cmd`: write `[]` into settings.json; assert the check fails, its hint says "expected an object", and its fix_next starts with `python3 -c ` and contains the absolute settings path, and is not `ck update` or a `json.tool` command; run fix_next as a subprocess with cwd = `tmp_path` and assert rc 1 and stdout contains `top level: list` (old behaviour: `ck update`). Keep `tests/test_doctor_fix_next_loop.py` at or under 200 lines (shared install setup in one module-scoped fixture); if it would go over, stop and ask before adding a file.
- `test_profile_json_failure_fix_next_repairs_it` (full install only; mark with the same skip rule the other full-install tests use, `@pytest.mark.skipif(BASH is None)`): empty `.claude/profiles/strict/profile.json`; same loop as config.json. If building a full install per test is too slow, copy the `full_project` approach from tests/test_doctor_gate.py:613 via a module-scoped fixture.
Red-before/green-after: `python3 -m pytest tests/test_doctor_fix_next_loop.py -q`; before: the config.json and profile tests fail (fix_next == `ck update`, check still failing after it); after: pass. Then `python3 -m pytest tests/test_doctor_json.py tests/test_doctor_gate.py tests/test_doctor_json_ids.py -q` (VERDICT regex test_doctor_json.py:19 and RUNNABLE prefixes :18 - `python3 ` is in RUNNABLE, `ck ` too).
Open design note for the reviewer: `--force` overwrites local edits after a backup; that is the point of the fix but is the behaviour the owner may want a different hint for. Flagged under Owner decisions.
Commit: `fix(doctor): fix_next for broken config/profile/settings points at a command that repairs it (D-D3)`.

## Step 5 - D-D11: test for the `_disambiguate` collision suffix (commit 5, test only)
File: tests/test_doctor_id_disambiguation.py (new). Code under test: src/claudekit/cli/doctor_report.py:74-82 (no product change).
Current gap (D:143-146): the only id test on a real install (tests/test_doctor_json_ids.py:49) asserts uniqueness on a collision-free minimal install, so removing the suffix line passes 15 tests.
Mutant to apply (the audit's): in doctor_report.py:82 replace `c["id"] = c["id"] + "-" + _short_hash(c["name"])` with `pass`. Run before the test exists: `python3 -m pytest tests/test_doctor_json_ids.py tests/test_doctor_json.py -q` -> `15 passed` (survives). Restore with `cp /tmp/ce-1-doctor_report.orig src/claudekit/cli/doctor_report.py` (copied before mutating), then `git diff --exit-code -- src/claudekit/cli/doctor_report.py` must print nothing.
Killer test (calls `doctor_report.build_report` the way test_doctor_json_ids.py:43 does, with records, so the whole `check_id -> _disambiguate` path runs):
- `test_colliding_check_ids_get_distinct_stable_suffixes` docstring: "Old behaviour: no test covered the suffix; removing it left every collision as duplicate ids." Exact expected ids (computed in planning round 2 with `doctor_report.check_id` and `_short_hash` at 510331b2):
  - Run 1 records `Hook helper: foo (3 invoked)` and `Hook helper: bar (3 invoked)` -> ids exactly `hook-helper-e55c8816` and `hook-helper-18eeef77`.
  - Run 2 records `Hook helper: foo (4 invoked)` and `Hook helper: bar (3 invoked)` -> `foo` is still exactly `hook-helper-e55c8816` (the parenthesised count is dropped before hashing, so the id is stable across runs).
  - Run 3 records `config.json: build_cmd not configured` and `config.json: test_cmd not configured` -> exactly `config-json-9a64770d` and `config-json-da2f736d`.
  The mutant (suffix -> `pass`) yields two `hook-helper` ids and fails the first assert.
- `test_unique_ids_are_left_unsuffixed`: records with distinct slugs keep the bare slug.
Extra mutants this test must also kill (apply each, run, restore): (a) `counts[c["id"]] > 1` -> `>= 1` (suffixes unique ids; killed by the unsuffixed test), (b) `_short_hash(c["name"])` -> `"00000000"` (identical suffixes; killed by the distinct-ids assertion).
Red-before/green-after: with mutant `pass` applied, `python3 -m pytest tests/test_doctor_id_disambiguation.py -q` -> FAIL; on the clean tree -> PASS. Record both outputs in the commit message.
Commit: `test(doctor): pin the check-id collision suffix (D-D11)`.

## Step 6 - D-D13: stop tracking the gitignored plan index (commit 6)
Step files: `.claude/plans/INDEX.md` (delete from the index only), tests/test_plan_index_not_tracked.py (new).
Current: `.gitignore:25` is `/.claude/plans/INDEX.md`, its header (INDEX.md:3) says "gitignored, never commit it", yet the file exists in this fresh worktree checkout of origin/main, which for an ignored path means it is tracked. UNVERIFIED by git (planner has no Bash): implementer confirms with `git ls-files .claude/plans/INDEX.md` (expect one line) before Step 6.
Root cause: added in #138 (ab46db26) by `git add -f`/before the ignore line existed; the generator rewrites it so every run dirties a tracked file.
Fix: `git rm --cached .claude/plans/INDEX.md` (keep the ignore line and the working file). Do not run the generator in the commit.
Regression test `tests/test_plan_index_not_tracked.py`:
- `test_gitignored_plan_index_is_not_tracked` docstring: "Old behaviour: .claude/plans/INDEX.md was tracked although .gitignore ignores it, so gen-plan-index.py dirtied a tracked file." Skip when ROOT has no `.git` or git is missing. Assert `git ls-files -- .claude/plans/INDEX.md` stdout is empty, and that `git check-ignore -q .claude/plans/INDEX.md` rc 0 (ignored and untracked is the consistent state).
Red-before/green-after: before `git rm --cached`: `python3 -m pytest tests/test_plan_index_not_tracked.py -q` fails; after: passes. Also `python3 scripts/gen-plan-index.py --check` and `python3 -m pytest tests/test_plan_index.py -q` still pass.
Commit: `chore(plans): stop tracking the gitignored plan index (D-D13)`.

## Step 7 - changelog fragment (commit 7)
File: changelog.d/fix-ce-install-doctor.md, format per changelog.d/README.md:8-15 (heading `### ` + title, then `- ` bullets, no blank lines, two-space continuation indent). Existing titles in `[Unreleased]` include `### Fixed` (CHANGELOG.md:30), so use it:
```
### Fixed
- Install: the target project's .gitignore now also ignores .claude/state/, .claude/hooks/.state/, .claude/runtime/,
  .claude/project-map.md, .claude/project-map.cache.json, .claude/session-receipt.json and a global __pycache__/
  entry (it matches __pycache__ directories anywhere in the project, not only under .claude/).
- Doctor: a wrong-typed or non-UTF-8 settings.json or hooks/config.json is reported as a failing check, not a traceback.
- Doctor: the three config.json "not configured" warnings now appear in `--json` checks[] with a fix_next.
- Doctor: fix_next for a broken config.json, profile.json or settings.json names a command that repairs it, not `ck update`.
- Plans: .claude/plans/INDEX.md is no longer tracked (it is generated and gitignored).
```
Check: `python3 scripts/build-changelog.py --check`. Never edit CHANGELOG.md directly.
Commit: `docs(changelog): fragment for the install/doctor audit fixes`.

## Testing strategy
Per-step commands above. Full gate after Step 7, from the worktree root:
```
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
shellcheck install.sh .claude/hooks/*.sh
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/gen-model-policy.py --check
python3 scripts/check-context-floor.py --check
python3 scripts/gen-plan-index.py --check
python3 scripts/build-changelog.py --check
```
Counts: do not hand-edit; new test files may change a generated test count - if `gen-docs --check` reds, run `python3 scripts/gen-docs.py` and commit that output in the same step.
Python is 3.9-target: no `X | Y` annotations, no match, stdlib only. New test files keep the repo conventions (one concern per file, under 200 lines, force `ECC_HOOK_PROFILE`).

## Validation (quick)
HARD acceptance (Done when): `python3 -m pytest tests/test_doctor_gate.py -q` passes, including `test_the_only_strict_warnings_on_a_fresh_full_install_are_the_blank_commands` (tests/test_doctor_gate.py:671); if Step 3 changes the strict-warning set, that test is updated in the same commit to the new exact set, never skipped or loosened. `grep -n '^import shlex' src/claudekit/cli/main.py` returns one line: Step 4 adds `import shlex` to the stdlib block (main.py:4-12, after `import shutil`); it is absent today. `git log --oneline origin/main..HEAD` shows exactly 7 commits, one per concern; `git status` clean; `git ls-files .claude/plans/INDEX.md` empty and the file still on disk.

## Rollback
Each concern is its own commit: `git revert <sha>` per step. Step 6 revert re-adds the tracked index. No data migration; a project that already ran the new installer keeps the extra .gitignore lines (harmless).

## Risk assessment
- install.sh is a hub (`ck update` runs it); the edit is a 7-line array extension, loop unchanged; shellcheck + test_install* cover it. The dedupe `grep -qF "$entry"` is a substring test, so a user line like `/foo/.claude/state/` suppresses our entry (pre-existing behaviour, not widened).
- Adding bare `__pycache__/` and `.claude/session-receipt.json`: the latter is an owner decision (below); a project that deliberately commits the receipt must remove the line.
- main.py is large and shared: D1 changes human output from the 2-space-indented `[!]   config.json: ...` to the standard `check()` form and adds a `fix_cmd` that can become `first_warn_cmd`, changing the WARN verdict "next:" text; tests/test_doctor_gate.py and test_doctor_json.py are the guards - run them after each of Steps 2-4.
- D3 `ck update --force` overwrites local edits after a backup. UNVERIFIED that `--force` restores `hooks/config.json` and `profiles/*/profile.json` (they are listed as managed, per D:126); the loop test proves it or fails red.
- UNVERIFIED: `ck adapt` as the D1 fix_cmd (see Step 3).
- `ck update --force` on an UNPARSEABLE `hooks/config.json` drops the project's `security` allowlist from the live file: the preserve block (install.sh:825-851) `json.load`s the old file, which raises, and the branch only prints `Could not preserve the security block in hooks/config.json (see the backup)`. The data survives only in the `--force` backup. So the Step 4 hint text for the config.json fix_cmd must say: "restores the shipped file; your security allowlist is NOT carried over from a broken file - copy it back from the backup ck update names". `test_fix_next_for_broken_config_json_actually_repairs_it` also asserts the update output contains `Could not preserve the security block` (so the loss is loud, never silent). install.sh is not changed in this batch (owner item 2).
- Prior-search CLIs (rejections/knowledge ledger) not run; prior hits unknown.
- Evidence files from the audit were read in the owner checkout and are not copied; the audit repros are "unconfirmed until replayed" (D:50); each red-before run in Steps 1-6 is that replay.
- Hub impact: `project-graph.py` was not run (no Bash); main.py is the CLI entry hub, so Step 2-4 changes widen blast radius to every `ck doctor` consumer (`doctor --json` schema is unchanged: same keys, more `checks[]` rows).

## Owner decisions surfaced (not decided here)
1. Should `.claude/session-receipt.json` be ignored in installed projects? Row 7 says yes; the kit's own `.gitignore` does not, and the tracked twin `session-context.md` is intentionally committed.
2. D3: is `ck update --force` (backup then overwrite) the wanted hint for a broken config.json/profile.json, or should doctor point at a narrower repair?

## Code quality
No new module-level mutable state; no new files over 300 lines (new test files are small); one shared helper import (`test_doctor_json`) instead of copied install code; no new dependencies; counts untouched.
