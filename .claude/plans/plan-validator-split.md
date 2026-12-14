# Plan: split command_validator.py (812 lines) into modules under ~300 lines, no behaviour change

Tier: 3 (security validator and its fail-open gates)
Files: src/claudekit/security/command_validator.py, src/claudekit/security/command_rules.py, src/claudekit/security/git_checks.py, src/claudekit/security/shell_parse.py, src/claudekit/security/heredoc.py, scripts/check-validator-differential.py, scripts/check-validator-vs-bash.py, tests/validator_tree_helpers.py, tests/test_validator_differential.py, tests/test_validator_vs_bash.py, tests/test_validator_split.py, tests/test_validator_loaders.py, CHANGELOG.md, .claude/plans/plan-validator-split.md

## Status / next step

- Status: revision 2 (round 1: reviewer 84 REVISE; design and readiness critics 0 blockers, 3 majors each). Changes: heredoc.py added (measured sizes), every MODULE.read_text site listed, import-driven baseline siblings with fail-loud semantics, loader tests assigned to Step 2, mypy added, base SHA pinned. Next step: Step 1.
- Base: `origin/ce/validator-perf` at fa3c31e335838b6253a61e6d332de90fd23b721b (the worktree HEAD); `git fetch origin` first.
- Step map: 1 package-aware gate loaders, 2 test helper, mutation tests, loader tests, 3 the split, 4 split-pins test, 5 changelog.
- Open owner decisions: none. Stacked on PR #146 (branch `ce/validator-perf`); the base of this PR is that branch.

## Agreed rules checked

G-040 (split source files over ~300 lines by job, one helper for repeated checks, no module-level mutable state) is the reason for this plan. G-041, G-042, G-034 do not apply (no UI, no game tests, no Allure). G-036 is met: this is a separate branch from the perf fix. Repo hard rules apply: stdlib only, py3.9, behavioural tests, Tier 3 plan first.

## Overview

`command_validator.py` is 812 lines: 165 of rule data, 70 of git checks, 270 of shell text parsing, 300 of the `CommandValidator` class. Pure refactor: every function body, regex, set and comment moves verbatim. No verdict changes.

The hazard that shapes the plan: the fail-open gates treat the validator as ONE FILE.
- `scripts/check-validator-differential.py` loads `command_validator.py` by path (`spec_from_file_location`) for the working tree, and fetches the baseline with `git show REF:src/.../command_validator.py` into a temp file. A facade with relative imports would not import from there; and after this PR merges, the next PR's baseline is the facade, whose siblings the gate would not fetch, so `--require-baseline` would fail CI.
- `scripts/check-validator-vs-bash.py` loads by path the same way (`_load`), including mutant copies in `tmp_path`.
- Tests mutate the source text of the single file (`BLOCKLIST = {`, `DANGEROUS_PATTERNS = [`, `def validate(self, command: str)`) and load the mutant from a temp path to prove the gates fire. Those mutants need their sibling modules beside them.

So the gates and their tests are rewired first (Steps 1-2, green on the unsplit file), then the split (Step 3), so a red gate always points at one cause.

## Target layout (all in `src/claudekit/security/`, flat, relative imports only)

| module | content (current line ranges of command_validator.py) | est. lines |
|---|---|---|
| `command_rules.py` | module docstring pointer, DEFAULT_ALLOWLIST, BLOCKLIST, `_GIT_RISKY_KEY`, `_first`, `_SEG`..`_WRITE`, DANGEROUS_PATTERNS (18-175); `_SHELL_BUILTIN_DENY`, `_ENV_ASSIGN_RE`, `_SAFE_ENV_ASSIGN_NAMES`, `_EXEC_STEERING_ENV_NAMES`, `_SEPARATORS`, `_REDIRECTS` (245-288) | ~215 |
| `git_checks.py` | `_GIT_WORD_RE`, `_RESTORE_WORD_RE`, `_SEGMENT_SPLIT_RE`, `_git_restore_args`, `_git_restore_violation`, `_CRED_*`, `_cred_piece_violates`, `credential_url_violation` (176-244) | ~75 |
| `shell_parse.py` | `_EXPANSION_PUNCT`, `_strip_adjacent_fds`, `_expansion_stripped_base`, `_split_unquoted_newlines` (290-430); plus new module-level `command_substitutions(command)` and `split_segments(command)` holding the bodies of the two static methods (including the long docstring) | ~200 |
| `heredoc.py` | `_HEREDOC_OPEN_RE`, `_quoted_heredoc_delimiters`, `_strip_quoted_heredoc_bodies` (431-512), moved verbatim; imports only `re`/`typing` (decided now, not a fallback: the shell text block measured 223 lines before the moved bodies) | ~90 |
| `command_validator.py` | module docstring (kept), `CommandValidator` (514-812) with `_command_substitutions` and `_split_segments` kept as `@staticmethod` one-line delegates to the shell_parse functions, and re-exports of every name the old module exposed | ~280 |

Measured on the base: rules block 158 + env block 44 lines, shell text 223 lines (heredoc ~82 of them). If any module still measures over 300 after Step 3, the class's own callers call `shell_parse` directly (the staticmethods stay); no other fallback. The pin is `<= 300`.

Import graph (no cycles): `command_validator` -> `command_rules`, `git_checks`, `shell_parse`, `heredoc`; `shell_parse` -> `command_rules`; `heredoc` imports no sibling; `git_checks` imports only `re`/`typing`. Neither new module imports `claudekit.security.__init__`, so a loaded-by-path copy never reaches the installed package.

Compatibility: `command_validator.py` re-exports with `from .x import (...)  # noqa: F401` plus `__all__` listing, at least: `DEFAULT_ALLOWLIST`, `BLOCKLIST`, `DANGEROUS_PATTERNS`, `CommandValidator`, `credential_url_violation`, `_git_restore_violation`, `_git_restore_args`, `_quoted_heredoc_delimiters`, `_strip_quoted_heredoc_bodies`, `_split_unquoted_newlines`, `_strip_adjacent_fds`, `_expansion_stripped_base`, `_ENV_ASSIGN_RE`, `_SAFE_ENV_ASSIGN_NAMES`, `_EXEC_STEERING_ENV_NAMES`, `_SHELL_BUILTIN_DENY`, `_SEPARATORS`, `_REDIRECTS`. Re-exports are ordinary names bound to the same objects (no module-level mutable state is added; the existing constants move unchanged). Before Step 3 the implementer greps `tests/`, `scripts/`, `src/` for every `command_validator` import and `monkeypatch`/`patch` target and confirms each name is covered (tests today import: `CommandValidator`, `DANGEROUS_PATTERNS`, `_git_restore_violation`, `credential_url_violation`, `_quoted_heredoc_delimiters`, `_strip_quoted_heredoc_bodies`, `_split_unquoted_newlines`, `_strip_adjacent_fds`; no test patches module attributes).

## Steps

### Step 1 - gate scripts load a module with siblings (still the single file)
Both scripts' `_load(name, path)`:
- purge `sys.modules` keys equal to `name` or starting with `name + "."` first (a re-load of a mutant under the same name must not see stale submodules);
- `spec_from_file_location(name, path, submodule_search_locations=[str(Path(path).parent)])`, register `sys.modules[name] = module` BEFORE `exec_module` (relative imports need the parent present). `check-validator-differential.py` does not register today; add it.
- if `exec_module` raises, purge `name` and `name.*` from `sys.modules` again and re-raise (no partial registration left behind).
`check-validator-differential.py` baseline: keep `_baseline_source(ref, root)` returning the entry file text (existing test monkeypatches it). Add `_baseline_siblings(ref, root) -> Dict[str, str]`: siblings are found by import, not by an exclusion list: read the entry file text, take its relative imports (`^from \.(\w+) import`), fetch `src/claudekit/security/<name>.py` with `git show`, and repeat on each fetched file until no new names (transitive closure over a name set, so no loops). On an old monolith ref there are no relative imports, so the result is `{}`. `run()` writes `cv_baseline.py` plus each sibling under its own name into the temp dir. Failure semantics: a relative import whose file is missing at REF raises `RuntimeError`; `run()` already turns a baseline exception into status `skipped` with the cause, and the implementer confirms by reading `main()` that `--require-baseline` makes `skipped` exit non-zero (if it does not, make it so in this step and say so in the CHANGELOG). A missing sibling is therefore red under `--require-baseline`, never a silent pass. If `git show` of the entry file fails, the existing `skipped` path is unchanged.
Behaviour on the unsplit file is identical; the existing gate tests must stay green.

### Step 2 - test helper, mutation tests, loader tests
New `tests/validator_tree_helpers.py` (the one helper for repeated checks, under 80 lines):
- `VALIDATOR_DIR` = `src/claudekit/security`; `VALIDATOR_MODULES` = `command_validator.py` plus those of `command_rules.py git_checks.py shell_parse.py heredoc.py` that exist (so Step 2 runs on the unsplit tree).
- `mutated_validator(tmp_path, edit)`: copies those files into the fixed directory `tmp_path / "cv_tree"`, calls `edit(files: Dict[str, str])` which mutates the text map in place, writes back, returns `tmp_path / "cv_tree" / "command_validator.py"`.
- `replace_once(files, old, new)`: asserts `old` occurs exactly once across all files (message "anchor is not unique; update this test" kept), replaces it.
- `replace_span(files, start_anchor, end_anchor, new)`: the end anchor is searched from the start anchor onward in the file holding the start anchor. Existing slices keep their anchors: `BLOCKLIST = {` .. first `}` after it; `DANGEROUS_PATTERNS = [` .. first `\n]` after it.
Every `MODULE.read_text()` site is rewritten (afterwards `grep -n "MODULE.read_text"` finds nothing in the two files): `test_validator_differential.py` lines 43 (the `_mutate` helper), 83 (identical-copy test: copy through `mutated_validator` with a no-op edit), 132 (BLOCKLIST gut), 142 (DANGEROUS_PATTERNS empty); `test_validator_vs_bash.py` lines 45 (BLOCKLIST slice), 63 (BLOCKLIST gut), 77 (always-raises `validate`). The `check.compare(MODULE, holed, FAST)` calls (differential 54, 77, 84, 137, 147, 187) keep their shape. `_module()` at differential line 97 calls the script's `_load("cv_for_probe_check", MODULE)` (decided). Mutants, anchors and assertions stay identical.
New `tests/test_validator_loaders.py` (under 150 lines), runnable before and after the split:
- purge test: load a mutant (BLOCKLIST emptied) under name `cv_x`, then the shipped tree under the same name via each script's `_load`; the second module's `BLOCKLIST` is non-empty and the first's is empty (stale submodules do not leak).
- failed-load cleanup: `_load` of a file that raises at import leaves no `name`/`name.*` key in `sys.modules`.
- baseline from a split-shaped ref: in a temp git repo (`git init`; commit 1 holds a copy of the real security dir; commit 2 changes one comment line in the entry file), call `check.run(<commit-1 sha>, 2, repo)` with the script's `MODULE_PATH` monkeypatched only if the temp layout differs (it does not: the copy keeps `src/claudekit/security/`); assert `status == "pass"`, not `"skipped"`. `pytest.skip` when git is absent.
- missing sibling: same repo, but commit 1 omits one sibling the entry imports; assert `status == "skipped"` with the missing name in `reason`, and that the script's `main()` returns non-zero (argv set with `monkeypatch.setattr(sys, "argv", [..., "--require-baseline"])`; `main` takes no argument). On the unsplit tree (Step 2 time) these two tests are marked `skipif` no sibling exists, and un-skip themselves after Step 3 by the same condition, so nothing is edited later.
- `check-validator-vs-bash._load` loads a mutant tree from `mutated_validator` and its `CommandValidator` validates a command.
`test_validator_differential.py` (294 lines) and `test_validator_vs_bash.py` (324) stay over 200 lines: both predate this plan, and splitting them would bury the anchor rewrite in the diff, so the split is a follow-up named in the PR description. All new tests are separate files under 200 lines.
Run `pytest tests -k validator` here: the base count (565) plus the new loader tests.

### Step 3 - the split
Create the four modules by moving the line ranges in the table verbatim (`sed -n 'a,bp'` into the new file; do not retype). Each new module gets a one-paragraph docstring naming its job. In `command_validator.py` replace the moved text with `from .command_rules import ...`, `from .git_checks import ...`, `from .shell_parse import ...`, `from .heredoc import ...`; keep the class text unchanged except that `_command_substitutions` and `_split_segments` become one-line delegates. `shell_parse.split_segments` and `command_substitutions` are the old bodies (same `shlex` settings, `commenters = ""`, same `_REDIRECTS`/`_SEPARATORS` imported from `command_rules`). Needed imports (`re`, `shlex`, typing) per module; ruff F401/F811 clean. `CommandValidator._split_segments` stays callable as `CommandValidator._split_segments(cmd)` (tests and `_all_heads_are_project_tools` use it).
Check immediately: `wc -l` of each module under 300; `python3 -c "import claudekit.security.command_validator as m; ..."` every re-exported name resolves.

### Step 4 - split-pins test
New `tests/test_validator_split.py` (under 100 lines):
- every name in the compatibility list resolves from `claudekit.security.command_validator` and is the same object as in its home module (`is`), so a later edit cannot fork a copy;
- each module `<= 300` lines (reads the files; this is the lint-equivalent the repo lacks for source size);
- no module imports `claudekit.security.command_validator` back (import-cycle pin: parse each sibling with `ast` and assert it has no import of `command_validator`);
- `CommandValidator._split_segments("a && b | c")` equals `[["a"], ["b"], ["c"]]` (verified against the base: today's actual output) and `_command_substitutions("x $(y) `z`")` equals `["y", "z"]`.
Verdict equivalence for the whole validator is carried by the existing 565 tests plus both differential gates (below), not duplicated here.

### Step 5 - changelog
`CHANGELOG.md` Unreleased: "Changed: split `claudekit.security.command_validator` into `command_rules`, `git_checks`, `shell_parse` and the validator class; import path unchanged; fail-open gates load the module with its siblings." Do not edit `.claude/plans/INDEX.md` (not committed, #143).

## Testing

- `pytest tests -k validator` (565 passed on base; same or more, +Step 4 tests). No full suite.
- Whole-gate proof of no verdict change, run from the worktree against the base: `python3 scripts/check-validator-differential.py --baseline origin/ce/validator-perf --max-len 3 --require-baseline` (baseline is the monolith, current is the split; must report pass with 0 regressions and `payloads` equal on both sides) and `python3 scripts/check-validator-vs-bash.py --max-len 2` WITHOUT `--allow-execution` is skipped by design, so only the differential is run locally; CI runs the execution variant.
- Direct equivalence run (scratch, not committed): load the monolith from `git show origin/ce/validator-perf:...` and the split tree, compare `(allowed, reason)` for `payloads(3)` in both safe modes: reasons must be identical, not only verdicts.
- `git fetch origin` first; `mypy` (config in pyproject; re-exports and `__all__` must type-check); `ruff check` on every changed/new file; `python3 scripts/gen-docs.py --check`; `wc -l` of the four modules.
- Mutation proof that the rewired gates still bind: the existing mutation tests (gutted BLOCKLIST, emptied DANGEROUS_PATTERNS, always-raising `validate`) now mutate the split files and must still report their failures; run them after Step 3 and confirm by temporarily reverting one anchor edit in a scratch copy that the test goes red.

## Security

No validator logic changes. Risks, with mitigations: (1) a gate that silently stops comparing real code after the split: mitigated by Steps 1-2 landing first, the `payloads` equality check, and the mutation tests; (2) `--require-baseline` failing on the next PR because siblings are not fetched: mitigated by import-driven `_baseline_siblings` with fail-loud semantics, covered by the split-shaped-baseline and missing-sibling tests in `tests/test_validator_loaders.py`; (3) stale `sys.modules` entries making a mutant load the real submodules: mitigated by the purge in `_load`, covered by the purge test in `tests/test_validator_loaders.py`.

## Rollback

Revert the PR; nothing outside `src/claudekit/security/`, the two gate scripts, tests and the changelog changes. The base branch is untouched.

## Alternatives considered

- **Leave one file.** Rejected: G-040 owner rule, and the file is the review-history hot spot.
- **Subpackage `security/validator/`.** Rejected: moves the file the gates and docs pin by path, bigger diff, no benefit for four modules.
- **Make the gates concatenate the split files into one text.** Rejected: tests the concatenation, not the shipped import graph; hides import-cycle and missing-export bugs.
- **Keep the class in one file and move only data.** Rejected: leaves 590 lines; the parsing helpers are a separate job.
