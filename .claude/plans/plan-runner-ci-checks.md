# Implementation Plan: Pro queue runner runs the CI `checks` job before the suite

## Status / next step
- **Status:** revision 2 (round 1 review REVISE 86 addressed), in review. main 4b9ac0a5.
- **Next step:** Step 1 (pins file + tool verification)
- **Step map (search `### Step N`):** 1 pins + tools; 2 guards; 3 registry; 4 CLI script; 5 ci.yml +
  CI layout tests; 6 id grammar; 7 runner pre-pass module; 8 worker wiring + config; 9 infra-fault
  verdicts (dispatcher + bisect); 10 docs, changelog, .ai state; 11 deploy and restart (owner steps)
- **Open owner decisions:** (a) a red check skips the suite (planned); (b) a tool or environment
  fault requeues the batch through the existing lost path instead of reading as red (Step 9, needs
  the Air dispatcher updated); (c) Pro needs `shellcheck`; (d) redeploy of `ck` on Air and Pro (Step 11)

Tier: 3
Reason: changes `runner_args.py`, the runner's one trust boundary (id grammar), and the verdict
logic that decides what lands on main (D-001).

## Agreed rules checked
- `ck decide match` (run by the reviewer for this plan) matched only G-040. G-040 (clean start:
  gates, no module-level mutable state, files under 300 lines, test files under 200, shared test
  setup in a helpers folder, one helper for repeated checks): honoured, and the touched.
- D-001 and D-002 appear in the owner briefing for this task but did not match: noted as context.
  D-001 (green batch auto-lands): the Pro verdict now equals CI's `checks` job, which is what the
  G1 oracle compares. D-002 (20 min target): checks add about 1-2 min (UNVERIFIED, measured in
  Step 11); a red checks pre-pass skips the suite, so a red batch gets faster.
- G-046, G-041: not touched.
- Prior searches (`review-record.py rejections search`, `knowledge-ledger.py search`): UNVERIFIED,
  the planner had no shell. The implementer runs both with "runner ci checks mypy pre-pass" before
  Step 1 and records hits in the PR. Silence is not evidence.

Files:
- `scripts/ci-tool-pins.txt`
- `scripts/ci_checks_tools.py`
- `scripts/ci_checks_guards.py`
- `scripts/ci_checks_registry.py`
- `scripts/ci-checks.py`
- `.github/workflows/ci.yml`
- `src/claudekit/queue/runner_args.py`
- `src/claudekit/queue/runner_checks.py`
- `src/claudekit/queue/runner_config.py`
- `src/claudekit/queue/runner_work.py`
- `src/claudekit/queue/dispatch_reconcile.py`
- `src/claudekit/queue/bisect.py`
- `tests/test_ci_job_layout.py`
- `tests/test_ci_guard_bodies.py`
- `tests/ci_checks/__init__.py`
- `tests/ci_checks/helpers/__init__.py`
- `tests/ci_checks/helpers/loader.py`
- `tests/ci_checks/test_tools.py`
- `tests/ci_checks/test_guards.py`
- `tests/ci_checks/test_registry.py`
- `tests/ci_checks/test_cli.py`
- `tests/ci_checks/test_tool_pins_single_source.py`
- `tests/queue_flow/test_runner_check_ids.py`
- `tests/queue_flow/test_runner_checks.py`
- `tests/queue_flow/test_runner_checks_wiring.py`
- `tests/queue_flow/test_runner_checks_config.py`
- `tests/queue_flow/test_infra_fault_verdicts.py`
- `docs/queue-flow/INSTALL.md`
- `changelog.d/runner-ci-checks.md`
- `.ai/SESSION_STATE.md`
- `.ai/CHANGELOG_AI.md`

(31 paths. `tests/queue_flow/helpers/runner_fakes.py` is NOT touched: it already has what the tests
need, see Step 8.)

## Overview
G1 failed because batch b-20261221-ecb372 (PR #233 head 1f5dcbaa) passed the Pro pytest suite
while GitHub CI's `checks` job (mypy) failed. The runner only builds pytest argv
(`src/claudekit/queue/runner_work.py:151-155` `_argvs`, `runner_passes.py:21-26` `build_passes`).
Fix: one repo-owned script, `scripts/ci-checks.py`, owns the list of static checks. CI's `checks`
job runs that script, and the runner runs the same script as a pre-pass in the batch worktree and
fails the batch on any red check.

Answer to "must we use the oracle?": the oracle (G1) is the 7-day gate that compares the Pro
verdict with CI. This plan does not change it and does not depend on it; it makes the Pro verdict
match CI so the oracle can pass. See Alternatives for the option of gating on CI instead.

## Goals / Non-Goals
- **Goals:** (1) the Pro verdict for a claudekit batch fails whenever CI's `checks` job would fail;
  (2) one list of checks, so CI and the Pro cannot drift; (3) a red check is bisectable like a red
  test; (4) a broken Pro environment (missing or wrong-version tool) is never blamed on PR members;
  (5) fail closed: nothing is skipped silently.
- **Non-Goals:** changing the pytest recipe; the coverage, evals, package-smoke,
  install-integration and `versions` jobs; changing the oracle's counting rules; making the Pro
  wait for GitHub; pinning `shellcheck`.

## Alternatives considered
1. **Gate on the CI result instead of rerunning checks on the Pro** (oracle or dispatcher waits for
   GitHub's `ci-ok` before landing). Pro: no tool setup on the Pro, one source of truth. Con: landing
   then waits on GitHub queue time and availability, which breaks the 20 minute target (D-002) and
   the point of the Pro runner as the independent gate; the G1 oracle exists to prove the Pro
   verdict equals CI, which only holds if the Pro runs the same checks. Rejected, but cheap to add
   later as an extra gate.
2. **A `make`/`tox` target instead of a registry script.** Pro: familiar. Con: needs make or tox on
   the Pro and in CI, gives no per-check ids (so no `checks:<id>` for the failed-tests list and
   bisect reruns), cannot inject fakes in tests, and one dependency more. Rejected.
3. **Parse `ci.yml` and run its `run:` blocks on the Pro.** Con: YAML is not stdlib, blocks are
   bash heredocs and an apt step, and a parser is exactly the drift risk we remove. Rejected.
4. **Checks after the suite, or both always.** Pro: complete report. Con: a trivially red batch
   (a type error) burns the whole 10+ min suite first; D-002. Chosen: checks first, red skips the
   suite; the cost is that two kinds of red arrive over two rounds. Checks first is also fast
   (about 1-2 min, UNVERIFIED).
5. **Treat a tool fault as red** (what exit 125 does today, see Decision 4): it would bisect and
   blame members for a broken machine. Rejected; Step 9 routes it through the lost path.

## Phase 0: design precheck
Ownership model: the check list lives in one place (the script's registry), in the repo, so it
ships with each batch commit and the worktree always runs the checks of the commit under test.
Value sits in: the registry (what is checked), `ci.yml` (calls it), `runner_work.py` (runs it before
the suite), and three places that read a result: `runner_args.py` (id grammar), `batch.py:119-133`
(`apply_red` drops ids that are not valid test ids), and `bisect.py`. A bare `checks:mypy` would be
dropped by `apply_red`, the entry would carry no failed tests, and `bisect.py:84-85` would abort
("no failed tests to rerun"), releasing members to loop. And `dispatch_reconcile.py:55` judges any
exit other than 0 as red, including fault exit 125, so a broken tool would be blamed on members.
So the grammar, the verdict and bisect must change together, and the Air dispatcher runs the same
modules (deploy order in Step 11). The model covers every one of these files.

## Scope
- **In scope:** script + registry + guards + tool-pin verification; CI calls it; runner pre-pass
  for `start` and `failing` jobs; check-id grammar; infra-fault verdict handling; opt-in config key;
  docs; deploy steps.
- **Out of scope:** see Non-Goals. The CI `test`/`coverage`/`versions` jobs keep their
  `pip install ruff==0.16.5` line (they need ruff only; `versions` runs Python 3.9); a test (Step 5)
  forces those lines to equal the pins file.

## Decisions
1. **One script, one registry, keeps going.** Each check is a subprocess or an in-process guard;
   a failure is recorded and the next check still runs. Tool output lines are indented two spaces,
   so only the script's own summary lines can match the worker's `^(FAILED|ERROR) (\S+)` parser
   (`runner_work.py:29,112-116`).
2. **Check ids** are `checks:` + `[a-z][a-z0-9-]{0,39}`; `is_test_id` accepts them, so `apply_red`,
   `bisect.py`, `fit_tests`, the board and the GitHub surface work unchanged. A red check prints a
   column-0 line `FAILED checks:<id>`.
3. **Script exit codes (the contract):** 0 all green; 1 at least one check failed (red, blamed on
   the commit); 2 usage error or an unknown `--only` id (infrastructure: e.g. a bisect worktree
   whose script predates the id); 3 environment fault (a tool missing, on the wrong version, a
   pins file unreadable, `shellcheck` missing). A fault prints `FAULT checks:<id>: <reason>` (never
   `FAILED`) and the other checks still run. If a red and a fault coexist, the exit is 3 (fault
   wins: the verdict is not trustworthy); the reds are still printed.
4. **Infra fault is not red.** Today `dispatch_reconcile.py:55` returns `red` for any non-zero
   exit, so even a suite fault (125, `runner_work.py:28`) is treated as red. For checks the worker
   maps script exit 2 or 3, and a missing script, to `Outcome(EXIT_FAULT, infra_fault=True)`;
   `result.json` gets `"infra_fault": true` and an empty `failed_tests`. Step 9 makes `judge` map
   that to the existing `lost` verdict (`apply_lost`, `batch.py:144-152`: cancel, requeue, attempts
   + 1, after 3 an owner-action item "runner lost 3 times") and makes bisect abort instead of
   naming a culprit (`bisect.py:107-108` `_Abort`). Result: never bisected, never blamed on
   members, and the owner sees it after 3 tries. Un-updated dispatchers fall back to today's
   behaviour (red), the safe direction.
5. **Behaviour by job kind.**
   - `start`: all checks first, then the suite; a red or fault skips the suite (log line says why).
   - **docs-only readers mode:** checks still run in full (a docs change is what `gen-docs`,
     `gen-plan-index`, `check-context-floor`, `check-rule-owners`, `build-changelog` and the
     registry check can break, and they are cheap). Reader tests still replace the full suite.
   - `failing` (bisect rerun): `job.tests` may mix pytest ids and check ids. Check ids run first as
     `ci-checks.py --only <ids>`; pytest ids run as today; a job with only check ids skips pytest
     (empty pytest targets would run all of `tests/`, so `_argvs` must guard it).
6. **Tool pins, single source:** `scripts/ci-tool-pins.txt` holds `ruff==0.16.5` and `mypy==2.5.0`.
   The `checks` job installs with `pip install -r scripts/ci-tool-pins.txt`; the script reads the
   same file and compares `python -m <tool> --version` with it. Tools run as `sys.executable -m
   ruff|mypy`, so the runner venv interpreter is used, not whatever PATH finds. Mismatch or missing
   module is a FAULT (Decision 3) with the message `... run: <python> -m pip install -r
   scripts/ci-tool-pins.txt`. Never a skip. The other three jobs keep their ruff line; a test makes
   every `pip install ruff==X` in `ci.yml` equal the file. `shellcheck` is not pip-installable and
   CI takes the apt version; not pinned; missing = FAULT ("brew install shellcheck").
7. **mypy determinism.** Facts: `pyproject.toml:65-68` sets `python_version = "3.9"`,
   `ignore_missing_imports = true`, `files = ["src/claudekit", ".claude/operations/scripts"]`, no
   plugins, no stub packages; the CI `checks` job installs only ruff and mypy. The Pro venv has
   extra packages (jsonschema etc.) that could change inferred types. Chosen: the registry runs
   `python -m mypy --no-site-packages` in both CI and the Pro (same argv, so CI and Pro agree and
   missing imports are `Any` as in CI's bare environment). The argv is pinned by a registry test.
   Step 4's done-when proves it: mypy output on main is identical in a clean venv and the Pro venv
   (Step 11). If the flag misbehaves on mypy 2.5.0, fallback decision: drop the flag and document
   that the Pro venv must hold only the pinned tools (`pip list` check in `--preflight`).
   Note `scripts/` is not in mypy `files`, so the new scripts are linted by ruff only; they are
   still fully annotated. `src/claudekit/queue/runner_checks.py` IS type-checked (3.9 target: use
   `typing.List/Optional/Tuple`, no `X | Y`).
8. **Opt-in runner config key** `checks_script` (a `scripts/...py` path, default `""` = off). Set,
   the pre-pass runs; a missing script is an infra fault, not a skip. Existing runner tests build
   configs without it and stay unchanged.
9. **Shared deadline:** the pre-pass is its own `run_passes([argv], env)` call (the single-argv
   branch, `runner_passes.py:143-144`, so no test-count logic applies). The suite call uses
   `dataclasses.replace(env, budget_s=<remaining>)`; lease renewal, cancel and timeout are shared.
   Offsets are `pre.offsets + res.offsets`, so `failed_tests` tails each segment separately.
10. **macOS suitability:** no step is Linux-only. The apt install step is Linux plumbing and stays
    in `ci.yml`. Inline `grep -E` guards are ported to Python (Step 2), so no shell dialect risk.
    `bash install.sh --help` is bash 3.2-safe (repo rule). `gen-plan-index` and `gen-kit-history`
    need full git history: the worktree comes from the Pro's mirror clone
    (`runner_git.py:83-87`); UNVERIFIED that it is full, proven by the Step 11 dry run.

## Prerequisites (decisions recorded)
- Branch from main 4b9ac0a5; `ck receipt` then `ck ship`; never `gh pr merge`.
- Test layout is settled: `tests/queue_flow/__init__.py` and `tests/queue_flow/helpers/__init__.py`
  exist, `tests/__init__.py` does not. New dir mirrors it: `tests/ci_checks/__init__.py` and
  `tests/ci_checks/helpers/__init__.py`; imports are `from ci_checks.helpers.loader import ...`.
  pytest finds `tests/ci_checks` through the existing config; no config edit.
- mypy `files` is `src/claudekit` and `.claude/operations/scripts`; `scripts/` is not type-checked.
- `scripts/gen-docs.py` does not count `scripts/*.py` (grep found only usage text); the implementer
  re-runs `python3 scripts/gen-docs.py --check` after Step 4 to confirm no count moves. If a count
  moves, run the generator (never hand-edit) and report the generated paths in a plan revision.
- `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md` are updated per the CLAUDE.md DoD (Step 10).

## Implementation Steps

### Step 1: Pins file and tool verification
- **File:** `scripts/ci-tool-pins.txt`, `scripts/ci_checks_tools.py`, `tests/ci_checks/__init__.py`,
  `tests/ci_checks/helpers/__init__.py`, `tests/ci_checks/helpers/loader.py`,
  `tests/ci_checks/test_tools.py` (all Create)
- **Description:** pins data + a small module that parses it and judges installed versions.
- **Details:**
  - Pins file: comment header, `ruff==0.16.5`, `mypy==2.5.0`.
  - `ci_checks_tools.py`: `read_pins(path) -> Dict[str, str]` (strict `name==version`; any other
    non-comment line raises `PinError`); `tool_problem(python, name, want, run) -> Optional[str]`
    where `run: Callable[[Sequence[str]], Tuple[int, str]]` is injected; None when
    `<python> -m <name> --version` output holds `want` as a whole token; else a one-line message
    (missing / wrong version) ending with the pip command. `shell_problem(which)` (injected).
    `preflight(root, python, run, which) -> List[ToolFault]` where
    `ToolFault(check_id, message)`; the tool-to-check mapping: ruff -> `ruff`, mypy -> `mypy`,
    shellcheck -> `shellcheck-install` and `shellcheck-hooks`.
  - `loader.py`: `load_script(monkeypatch, name)` imports `scripts/<name>.py` (hyphenated or not)
    via `importlib.util.spec_from_file_location` after `monkeypatch.syspath_prepend(<repo>/scripts)`
    (sibling imports work); `make_root(tmp_path, files)` writes a fake repo tree. Used by every
    `tests/ci_checks/` file (one helper, no copies).
- **Tests (`test_tools.py`):** `test_read_pins_parses_both_pins`, `test_read_pins_rejects_a_range_line`,
  `test_matching_version_has_no_problem`, `test_older_ruff_is_reported_with_the_pip_command`
  (0.15.6 vs 0.16.5, the real Pro state), `test_missing_mypy_is_reported_not_skipped`,
  `test_prefix_version_is_not_a_match` (0.16.50 vs 0.16.5), `test_missing_shellcheck_is_reported`,
  `test_preflight_collects_all_faults`.
- **Done when:** `python3 -m pytest tests/ci_checks/test_tools.py -q` green; flipping the whole-token
  compare to `in` turns `test_prefix_version_is_not_a_match` red (~25 min).

### Step 2: Python ports of the inline guards
- **File:** `scripts/ci_checks_guards.py` (Create), `tests/ci_checks/test_guards.py` (Create)
- **Description:** the five checks that are bash bodies (`ci.yml:229-243`, `254-274`, `284-310`)
  become `guard_*(root: Path) -> List[str]`, returning problem lines (empty = ok); no printing.
- **Details:** `guard_settings_hooks` (valid JSON in `.claude/settings.json`; refs by
  `\.claude/hooks/([A-Za-z0-9_-]+\.sh)`; all must exist). `guard_no_skip_permissions` (regex
  `claude[^|]*--dangerously-skip-permissions` per line over `.claude/commands`, `.claude/agents`,
  `.claude/skills`, `.claude/hooks`, `templates`; skip the file `commands/loop-start.md`; message
  "Forbidden --dangerously-skip-permissions invocation found:"). `guard_ops_scripts`
  (`review-record.py`, `shared.py` exist under `.claude/operations/scripts/`). `guard_action_pins`
  (every `uses:` line in `.github/workflows/*.yml`, not `./...`, must match
  `@[0-9a-f]{40}(\s|$)`). `guard_mcp_floating` (`@latest` under `templates/mcp/`). Copy the regexes
  from the bash bodies; do not loosen them.
- **Tests (`test_guards.py`, under 200 lines; every one of the five guards has a bad-tree case that
  must return problems and a good-tree case that must return `[]`, so a flipped result goes red):**
  settings_hooks: `test_dangling_hook_reference_is_reported`, `test_invalid_settings_json_is_reported`,
  `test_settings_with_existing_hooks_is_clean`. no_skip_permissions: `test_bypass_is_flagged`,
  `test_clean_tree_passes`, `test_loop_start_is_exempt` (ports of
  `tests/test_ci_guard_bodies.py:36-53`). ops_scripts: `test_missing_ops_script_is_reported`,
  `test_present_ops_scripts_are_clean`. action_pins: `test_tag_ref_is_flagged`,
  `test_full_sha_with_comment_passes`, `test_short_sha_is_flagged`, `test_local_action_passes`
  (ports of `:56-70`). mcp_floating: `test_latest_is_flagged`, `test_pinned_version_passes`.
- **Done when:** `python3 -m pytest tests/ci_checks/test_guards.py -q` green; each guard returns
  `[]` on the real repo (~35 min).

### Step 3: The registry
- **File:** `scripts/ci_checks_registry.py` (Create), `tests/ci_checks/test_registry.py` (Create)
- **Description:** the ordered list of checks as data, built by a factory (no module state).
- **Details (fields pinned):**
  ```
  @dataclass(frozen=True)
  class Check:
      id: str                                   # [a-z][a-z0-9-]{0,39}, without "checks:"
      label: str                                # the CI step name it replaces
      kind: str                                 # "argv" or "guard" (nothing else)
      argv: Tuple[str, ...] = ()                # kind == "argv": full command, python included
      env: Tuple[Tuple[str, str], ...] = ()     # extra environment, immutable
      tool: Optional[str] = None                # "ruff" | "mypy" | "shellcheck": needs preflight
      guard: Optional[Callable[[Path], List[str]]] = None   # kind == "guard"
  ```
  `build_checks(python: str) -> Tuple[Check, ...]` returns, in ci.yml order, these 20 checks.
  `PYTHONPATH=src` for `prompt-lint` is `env=(("PYTHONPATH", "src"),)`; the CLI runs it as parent
  env + these pairs, cwd = repo root (so `src` resolves), the same effect as CI's inline
  `PYTHONPATH=src`. `python` below is the injected interpreter.

  | id | replaces ci.yml step | command |
  |---|---|---|
  | `ruff` | ruff (:198) | `python -m ruff check src/ tests/ scripts/ .claude/operations/scripts/` (tool ruff) |
  | `codex-mirror` | codex-mirror-drift (:201) | `python scripts/gen-agents-mirror.py --check` |
  | `mypy` | mypy (:204) | `python -m mypy --no-site-packages` (tool mypy; Decision 7) |
  | `docs-counts` | Component counts (:211) | `python scripts/gen-docs.py --check` |
  | `model-policy` | Model policy (:214) | `python scripts/gen-model-policy.py --check` |
  | `context-floor` | context floor (:217) | `python scripts/check-context-floor.py --check` |
  | `rule-owners` | rule owners (:220) | `python scripts/check-rule-owners.py --check` |
  | `plan-index` | Plan tree (:223) | `python scripts/gen-plan-index.py --check` |
  | `prompt-lint` | Prompt corpus lint (:226) | `python -m claudekit.cli.main lint`, env PYTHONPATH=src |
  | `settings-hooks` | hook refs (:229) | guard |
  | `shellcheck-install` | Check install script (:244) | `shellcheck install.sh` (tool shellcheck) |
  | `shellcheck-hooks` | Check hook scripts (:247) | `shellcheck` + sorted `.claude/hooks/*.sh` (tool shellcheck) |
  | `no-skip-permissions` | permission bypass (:254) | guard |
  | `ops-scripts` | Verify operations scripts (:269) | guard |
  | `install-help` | Test install script help (:275) | `bash install.sh --help` |
  | `registry` | Registry matches (:278) | `python scripts/gen-registry.py --check` |
  | `kit-history` | Kit history (:281) | `python scripts/gen-kit-history.py --check` |
  | `action-pins` | SHA-pinned (:284) | guard |
  | `mcp-pins` | MCP floating versions (:299) | guard |
  | `changelog` | Changelog well formed (:311) | `python scripts/build-changelog.py --check` |
- **Tests (`test_registry.py`):** `test_registry_ids_are_the_ci_checks_job_list` (hard-coded
  20-id list: deleting a check turns this red, the old `MOVED` table's intent),
  `test_ids_match_the_runner_grammar` (regex now; also `runner_args.is_check_id` after Step 6),
  `test_ids_are_unique`, `test_every_script_path_in_the_registry_exists`,
  `test_mypy_argv_is_the_pinned_deterministic_form` (contains `--no-site-packages`, no `src/` args),
  `test_prompt_lint_carries_pythonpath_src`, `test_each_check_is_argv_xor_guard`,
  `test_tool_checks_are_exactly_ruff_mypy_and_the_two_shellchecks`.
- **Done when:** `python3 -m pytest tests/ci_checks/test_registry.py -q` green (~25 min).

### Step 4: The CLI script
- **File:** `scripts/ci-checks.py` (Create), `tests/ci_checks/test_cli.py` (Create)
- **Description:** parse args, preflight, run checks, keep going, summary, exit code (Decision 3).
- **Details:** usage `ci-checks.py [--only ID ...] [--preflight] [--list] [--timeout SECONDS]`.
  - `main(argv, *, run, which, out, checks=None, root=None) -> int`: `checks` and `root` default to
    `build_checks(sys.executable)` and the repo root; tests inject a stub list and a fake root.
    `run(argv, cwd, env, timeout) -> Tuple[int, str]` is the injected process runner (real one
    wraps `subprocess.run`, merges stdout and stderr, catches `TimeoutExpired`).
  - Order: preflight first; a check whose `tool` has a fault is not run and prints
    `FAULT checks:<id>: <message>`; all other checks run. Each check prints `== checks:<id> ==`,
    its output indented by two spaces, then `[ok]` or `[FAIL]` with seconds. Per-check timeout
    default 300 s; a hang is a red failure ("timed out"). An exception inside a check is a red
    failure, never a crash.
  - End: `checks: N passed, M failed, K fault`, then a column-0 `FAILED checks:<id>` per red.
  - Exit: 3 if any fault, else 1 if any red, else 0; 2 on a usage error or unknown `--only` id
    (message on stderr, nothing run). `--only` accepts ids with or without `checks:`. `--list`
    prints the ids and exits 0; `--preflight` runs only the tool checks (exit 3 on a fault, else 0).
  - Under 150 lines, functions under 50, no module-level mutable state.
- **Tests (`test_cli.py`, all hermetic: stub `checks` from `loader.stub_checks(spec)`, where
  `spec` is a dict `{id: returncode}` and each stub is `Check(id, id, "argv", argv=("stub", id))`;
  the fake `run` returns `(spec[argv[-1]], "line")`):**
  `test_all_green_exits_zero`, `test_a_red_check_does_not_hide_the_others`,
  `test_two_failures_are_both_named`, `test_tool_output_lines_never_start_at_column_zero`
  (tool prints `FAILED tests/x.py::t`; the worker regex must not match it),
  `test_unknown_only_id_exits_two`, `test_only_accepts_the_checks_prefix`,
  `test_timeout_is_a_red_failure`, `test_tool_fault_exits_three_and_is_not_named_failed`,
  `test_red_plus_fault_exits_three_and_still_names_the_red`, `test_fault_does_not_stop_other_checks`,
  `test_preflight_exit_codes`, `test_prompt_lint_env_is_passed_to_run`,
  `test_script_runs_as_a_script_list_and_unknown_only` (subprocess `python scripts/ci-checks.py
  --list` prints the 20 ids; `--only no-such` exits 2; both read-only and deterministic). The
  earlier idea of running real checks on the live repo is dropped (not hermetic).
- **Done when:** `python3 -m pytest tests/ci_checks/test_cli.py -q` green; manual
  `python3 scripts/ci-checks.py` on a clean checkout with pinned tools exits 0; with a deliberate
  type error in a scratch copy it exits 1 and prints `FAILED checks:mypy`; mypy output on main is
  the same with and without extra site-packages (proves `--no-site-packages`) (~45 min).

### Step 5: CI calls the script; CI layout tests follow
- **File:** `.github/workflows/ci.yml` (Modify), `tests/test_ci_job_layout.py` (Modify),
  `tests/test_ci_guard_bodies.py` (Modify), `tests/ci_checks/test_tool_pins_single_source.py` (Create)
- **Description (line ranges at main 4b9ac0a5):** edit `ci.yml:194-195` so `Install linters` runs
  `pip install -r scripts/ci-tool-pins.txt`; keep `196-197` (`Install shellcheck`) unchanged; replace
  `ci.yml:198-313` (ruff through `Changelog files are well formed`) with ONE step,
  `- name: Static checks (scripts/ci-checks.py)`, `if: ${{ !cancelled() }}`,
  `run: python3 scripts/ci-checks.py`. Keep checkout (full history, `persist-credentials: false`).
  Update the comment at `:178-180` (the script keeps going after a red check). The other jobs'
  `pip install ruff==0.16.5` lines stay.
- **Details (tests):**
  - `test_ci_job_layout.py`: delete `MOVED` and the three tests that depend on it
    (`test_moved_check_still_runs`, `test_every_check_step_is_listed_here`,
    `test_a_red_check_does_not_hide_the_others`); their purpose moves to `test_registry.py` and
    `test_cli.py`. Keep `SETUP_STEPS`, `NOT_CANCELLED`, `_named_steps` and the job-level tests (full
    history, no `continue-on-error`, time limit, token, `ci-ok`). Add
    `test_checks_job_runs_the_script_and_nothing_else`: the only non-setup step is
    `Static checks (scripts/ci-checks.py)`, has `NOT_CANCELLED`, and `run: python3
    scripts/ci-checks.py` with no `--only` (CI cannot be silently narrowed).
  - `test_ci_guard_bodies.py`: its ONLY job after this change is to assert that the real repo
    satisfies every guard (`guard_* (REPO) == []`), so the repo stays clean; the bad-tree mutation
    cases live in `tests/ci_checks/test_guards.py`. It loads the module with
    `loader.load_script(monkeypatch, "ci_checks_guards")` (the same loader as Step 1); the
    `_named_steps` import is dropped.
  - `test_tool_pins_single_source.py`: `test_every_ruff_pin_in_ci_equals_the_pins_file`,
    `test_checks_job_installs_from_the_pins_file`, `test_pins_file_names_exactly_ruff_and_mypy`.
  - Other readers of ci.yml: the reviewer reports `tests/test_workflow_policy.py`,
    `tests/test_ci_workflow_gates.py` and `tests/test_shell_lint.py` do not assert checks-job steps.
    The implementer re-greps (`grep -rn "Check hook scripts\|Changelog files are well formed\|
    codex-mirror-drift" tests scripts docs`) and expects only the two files above.
- **Done when:** `python3 -m pytest tests/test_ci_job_layout.py tests/test_ci_guard_bodies.py
  tests/test_ci_versions_job.py tests/test_ci_parallel_suite.py tests/ci_checks -q` green;
  `python3 scripts/gen-docs.py --check` and `python3 scripts/check-context-floor.py --check` pass
  (~40 min).

### Step 6: Check ids in the runner grammar
- **File:** `src/claudekit/queue/runner_args.py` (Modify), `tests/queue_flow/test_runner_check_ids.py` (Create)
- **Description:** `is_test_id` (`runner_args.py:58-66`) also accepts `checks:<id>`.
- **Details:** add `_CHECK = re.compile(r"checks:[a-z][a-z0-9-]{0,39}", re.ASCII)` next to `_PATH`
  (line 18) and `def is_check_id(s: object) -> bool` (str, fullmatch, like `is_sha`). `is_test_id`
  returns True first when `is_check_id(s)`. `_tests` (`:95-103`) and `parse` (`:106-122`) already go
  through `is_test_id`; `MAX_TEST_LEN`, ASCII and `re.fullmatch` rules are unchanged.
- **Tests:** `test_check_id_is_a_test_id`, `test_check_id_rejects_uppercase_slash_dotdot_and_space`,
  `test_failing_command_accepts_a_mixed_list`, `test_failing_command_rejects_checks_with_a_path_part`
  (`checks:../x`, `checks:a/b`), `test_start_still_takes_no_ids`.
- **Done when:** the new file and the existing runner-args tests are green
  (`python3 -m pytest tests/queue_flow -q -k "args or bisect or batch"`) (~20 min).

### Step 7: Runner pre-pass module
- **File:** `src/claudekit/queue/runner_checks.py` (Create), `tests/queue_flow/test_runner_checks.py` (Create; unit tests only)
- **Description:** pure helpers plus the budgeted pre-pass, kept out of `runner_work.py` (232 lines).
  It never imports `runner_work` (no cycle); `Outcome` stays there.
- **Details (signatures, typing-3.9 style):**
  ```
  @dataclass(frozen=True)
  class ChecksResult:
      stop: Optional[str]          # None | "cancel" | "timeout" | "lost"
      exit: int                    # 0 green, 1 red
      infra: bool                  # script exit 2/3 or script missing
      offsets: Tuple[int, ...]

  def split_ids(tests: Sequence[str]) -> Tuple[List[str], List[str]]   # (pytest ids, check ids)
  def checks_argv(python: str, script: Path, only: Sequence[str] = ()) -> List[str]
  def remaining_env(env: PassEnv, t0: float) -> Optional[PassEnv]      # replace(budget_s=...); None if spent
  def classify_exit(code: int) -> Tuple[int, bool]                     # 0->(0,F) 1->(1,F) else->(1,T)
  def run_checks(argv: List[str], env: PassEnv, t0: float) -> ChecksResult
  def script_present(worktree: Path, relative: str) -> bool            # file, resolves inside worktree
  ```
  `run_checks` calls `run_passes([argv], remaining_env(...))` and maps `PassResult.stop`
  (`cancel`/`timeout`/`lost`) through unchanged; `remaining_env` returning None gives
  `ChecksResult("timeout", 0, False, ())`. `classify_exit(125)` and any other unexpected code is infra.
- **Tests (`test_runner_checks.py`):** `test_split_ids_keeps_order_and_separates_kinds`,
  `test_checks_argv_all_and_only`, `test_remaining_env_subtracts_elapsed`,
  `test_remaining_env_none_when_spent`, `test_classify_exit_table` (0, 1, 2, 3, 125, -9),
  `test_script_present_rejects_a_symlink_escaping_the_worktree`.
- **Done when:** `python3 -m pytest tests/queue_flow/test_runner_checks.py -q` green; `mypy` clean
  on the module (~25 min).

### Step 8: Wire the worker and the config key
- **File:** `src/claudekit/queue/runner_config.py` (Modify), `src/claudekit/queue/runner_work.py`
  (Modify), `tests/queue_flow/test_runner_checks_wiring.py` (Create),
  `tests/queue_flow/test_runner_checks_config.py` (Create)
- **Description:**
  - `runner_config.py`: add `"checks_script"` to `_KNOWN` (`:25`), field `checks_script: str = ""`
    on `RunnerConfig` (after `:50`), and `_checks_script(data)`: `""` or a fullmatch of
    `scripts/[A-Za-z0-9_.-]+\.py` without `..`, else `ConfigError("runner config: checks_script
    must be empty or a scripts/ path")`.
  - `runner_work.py` (stays under 300; expected about 265 lines after the change):
    - `Outcome` gains `infra_fault: bool = False`.
    - `_write_result`: `failed = [] if out.lost or out.infra_fault else failed_tests(...)`; when
      `out.infra_fault` add `body["infra_fault"] = True`.
    - New `_stop_outcome(self, stop: Optional[str], offsets: Tuple[int, ...]) -> Optional[Outcome]`:
      `cancel` -> `Outcome(EXIT_CANCEL, cancelled=True, offsets=offsets)`, `timeout` ->
      `Outcome(EXIT_TIMEOUT, timed_out=True, ...)`, `lost` -> `Outcome(EXIT_LOST, lost=True, ...)`,
      else None. It replaces the three inline branches at `:177-182`.
    - New `_checks(self, job: Job, env: PassEnv, t0: float) -> Optional[ChecksResult]`: returns
      None when `cfg.checks_script == ""`, or when a `failing` job has no check ids. Otherwise
      writes the log line `ci checks: running all` / `ci checks: running <ids>`; if
      `script_present` is false returns `ChecksResult(None, 1, True, ())`; else
      `run_checks(checks_argv(cfg.python, job.worktree / cfg.checks_script, only), env, t0)` with
      `only = []` for `start` and the check ids for `failing` (ids re-validated by `load_job`
      `:98-100`).
    - New `_suite(self, job, env, t0, readers, changed, pre) -> Outcome`: `renv = remaining_env(env,
      t0)`; `None` -> `Outcome(EXIT_TIMEOUT, timed_out=True, offsets=pre_offsets)`; `argvs =
      self._argvs(job, readers)`; empty (a `failing` job of check ids only) -> `Outcome(0,
      offsets=pre_offsets)`; else `res = run_passes(argvs, renv)`; `stop` via `_stop_outcome`;
      otherwise `Outcome(res.exit, offsets=pre_offsets + res.offsets, changed=..., readers=...)`.
    - `_execute` (`:163`): `t0 = env.clock()` after building `env`; `pre = self._checks(job, env,
      t0)`; if `pre` is set: `_stop_outcome(pre.stop, pre.offsets)` if any; `pre.infra` ->
      `Outcome(EXIT_FAULT, infra_fault=True, offsets=pre.offsets)`; `pre.exit != 0` -> `Outcome(1,
      offsets=pre.offsets)` (no suite, no readers); else `return self._suite(...)`. `_execute` ends
      under 40 lines.
    - `_argvs` (`:151-155`): for `failing`, targets are the pytest ids from `split_ids`; return `[]`
      when none. `start` unchanged.
  - Facts about the fakes (opened `tests/queue_flow/helpers/runner_fakes.py:83-108`):
    `FakeSpawn` already has `calls` (argv, cwd, env, logfile), `queue` (a list of `FakeProcess` used
    in order) and `suite_log` (a string or a list consumed one entry per spawn that has a logfile),
    `missing`, `next_pid`; `make_runner(tmp_path, **over)` forwards extra config keys; and
    `tests/queue_flow/test_runner_work.py:21-27,44` already use `queue` and `suite_log`. So no
    change to `runner_fakes.py`. Spawn #1 is the `caffeinate` keep-awake (logfile None), so queue
    exit codes the way `prepared()` does. The implementer re-greps `grep -n "suite_log\|queue"
    tests/queue_flow/helpers/runner_fakes.py`; if they are missing, rewrite the tests to assert on
    `spawn.calls` and add the helper path to `Files:` via a plan revision.
- **Tests, `test_runner_checks_wiring.py` (use `make_runner(tmp_path,
  checks_script="scripts/ci-checks.py")`; the worktree needs the script file, created by a small
  local fixture):**
  `test_green_checks_then_green_suite_runs_both_in_order`, `test_red_check_fails_batch_and_skips_the_suite`
  (`suite_log` `FAILED checks:mypy`, exit 1, `failed_tests == ["checks:mypy"]`, no pytest spawn),
  `test_two_red_checks_are_both_reported`, `test_tool_output_lines_do_not_become_failed_tests`,
  `test_docs_readers_mode_still_runs_checks` (`git=True`, docs-only diff via `FakeExec`; checks
  spawn first, then reader tests, `docs_readers_run` present),
  `test_failing_job_with_only_check_ids_runs_only_the_checks_script`,
  `test_failing_job_with_mixed_ids_runs_checks_then_only_the_pytest_ids`,
  `test_failing_job_pytest_ids_only_is_unchanged`,
  `test_script_exit_3_is_an_infra_fault_not_red` (exit 125, `infra_fault` true, `failed_tests == []`),
  `test_unknown_check_id_exit_2_in_a_bisect_worktree_is_an_infra_fault`,
  `test_missing_script_is_an_infra_fault`,
  `test_checks_share_the_suite_deadline` (advance the clock inside the checks pass near
  `suite_timeout_s`: result `timed_out`, suite never spawned),
  `test_lost_lease_during_checks_kills_the_group_and_writes_lost`,
  `test_cancel_during_checks_writes_cancelled`, `test_offsets_let_failed_tests_come_from_both_segments`.
- **Tests, `test_runner_checks_config.py`:** `test_checks_script_defaults_off`,
  `test_checks_script_accepts_a_scripts_path`, `test_checks_script_rejects_dotdot_absolute_and_other_dirs`,
  `test_checks_off_changes_no_spawn_argv` (equal to today's argv list).
- **Done when:** `python3 -m pytest tests/queue_flow -q -k "runner"` green, with the existing
  runner tests unchanged (proof the default-off path is intact); a mutation that ignores `pre.exit`
  turns `test_red_check_fails_batch_and_skips_the_suite` red (~55 min).

### Step 9: Infra faults are not red (dispatcher and bisect)
- **File:** `src/claudekit/queue/dispatch_reconcile.py` (Modify), `src/claudekit/queue/bisect.py`
  (Modify), `tests/queue_flow/test_infra_fault_verdicts.py` (Create)
- **Description:**
  - `dispatch_reconcile.py:52-55`: in the `state == "done"` branch, before the green/red line, add
    `if result.get("infra_fault") is True: return Verdict("lost", True, result)`. The existing
    `_apply` path then runs `apply_lost` (`batch.py:144-152`) and the best-effort `pro.cancel`
    (`:115-119`): cancel, requeue, attempts + 1, owner item after 3.
  - `bisect.py` `_complete` (`:134`): first line `if result.get("infra_fault") is True: raise
    _Abort("runner infrastructure fault")`; `_advance` already wraps it in the `except (_Abort, ...)`
    at `:87-89`, so the result is `apply_abort` (members charged and released), never a culprit.
- **Tests (`test_infra_fault_verdicts.py`; reuse the nearest existing fixtures: `grep -rn "judge(" tests/queue_flow` and the bisect test helpers):**
  `test_judge_infra_fault_is_lost_not_red`, `test_judge_exit_125_without_the_flag_is_still_red`
  (pins current behaviour), `test_judge_green_and_red_unchanged`,
  `test_bisect_infra_fault_aborts_instead_of_blaming_a_member`,
  `test_infra_fault_requeues_members_with_attempts_charged`.
- **Done when:** `python3 -m pytest tests/queue_flow -q -k "infra or judge or bisect or reconcile"`
  green (~35 min).

### Step 10: Docs, changelog, maintainer state
- **File:** `docs/queue-flow/INSTALL.md` (Modify), `changelog.d/runner-ci-checks.md` (Create),
  `.ai/SESSION_STATE.md` (Modify), `.ai/CHANGELOG_AI.md` (Modify)
- **Description:** after the docs-readers paragraph (`INSTALL.md:46-56`) add "**CI checks pre-pass
  (`checks_script`, default empty).**": what runs; a red check skips the suite; docs-only still
  runs it; bisect reruns `checks:<id>` via `--only`; infra faults (exit 2/3, missing script)
  requeue through the lost path and are not bisected; tools come from `scripts/ci-tool-pins.txt`;
  `shellcheck` needed on the Pro; `--preflight` command; deploy order Air then Pro; rollback =
  remove the key. Changelog fragment follows `changelog.d/queue-agent-ship.md` (read it first).
  `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md` get the usual end-of-work entry (CLAUDE.md
  "Docs"/DoD); read each file's tail and mirror its format.
- **Done when:** `python3 scripts/build-changelog.py --check` and `python3 scripts/gen-docs.py
  --check` pass, then the DoD list in CLAUDE.md, including `ruff check src/ tests/ scripts/
  .claude/operations/scripts/`, `mypy`, and `python3 scripts/ci-checks.py` itself (~20 min).

### Step 11: Deploy to Air and Pro, restart the oracle (owner steps; no file)
Run in a real Terminal (sudo prompts). Never `./install` on the Pro. Order matters: Air first,
because the dispatcher decides verdicts and filters failed ids with the same modules.
- **Facts:** the Pro runner venv `/Users/omarmokhtar/.local/ck-queue/venv` is Python 3.12.14 (mypy
  2.5.0 supports it); it has ruff 0.15.6 and no mypy; `INSTALL.md:240` says its `ck` is pinned at
  ea6395d. The Air dispatcher venv is `/Users/ckqueue/venv`. How each is updated is UNVERIFIED
  (`pip show claudekit-agents` in each; if a memory note "Pro code self-updates" holds, no step).
- **1. Air:** update `ck` to the merge commit (grammar, judge, bisect). Until then an infra fault
  reads as red, the safe direction.
- **2. Pro tools:** `/Users/omarmokhtar/.local/ck-queue/venv/bin/python -m pip install -r
  scripts/ci-tool-pins.txt` (brings ruff to 0.16.5, adds mypy 2.5.0); `command -v shellcheck ||
  brew install shellcheck`.
- **3. Pro code:** update `ck` in that venv to the same commit.
- **4. Preflight:** `.../venv/bin/python scripts/ci-checks.py --preflight` in the runner repo dir
  exits 0.
- **5. Dry run in a batch worktree** (under the runner's `worktree_parent`): run
  `scripts/ci-checks.py` once on main; confirm `plan-index` and `kit-history` pass (full history,
  UNVERIFIED until now) and note the wall time for D-002; compare mypy output with a clean venv
  (Decision 7).
- **6. Enable:** add `"checks_script": "scripts/ci-checks.py"` to the Pro runner config
  (`~/.claude/queue-runner/config.json`, default path at `runner_config.py:10`), then
  `ck queue oracle restart --yes`.
- **7. Prove it:** replay a head with a type error (such as 1f5dcbaa, if still reachable); expect
  exit 1 and `failed_tests: ["checks:mypy"]`; a multi-member red batch must bisect to the culprit.
  Also uninstall mypy briefly in a scratch venv to see `FAULT`, exit 3 and a requeue, not a red.
- **Rollback:** remove `checks_script` from the Pro config (suite only); restore old `ck` pins.

## Testing Strategy
- Depth: Tier 3 (+1, public CI contract and trust boundary): behavioural tests run the CLI, the
  guards against fixture trees, the worker and the verdicts against fakes; each new rule has a
  mutation case (flip the exit, loosen a regex, drop the version compare, ignore `pre.exit`).
- New tests: `tests/ci_checks/` (helpers in `tests/ci_checks/helpers/`) and `tests/queue_flow/`;
  every file under 200 lines, shared setup only in helpers.
- Whole suite once at the end (`python3 -m pytest tests/ -q`), then the DoD list. The Pro
  environment cannot be proven in-repo; Step 11 proves it with real red and fault batches.

## Validation commands
```
python3 -m pytest tests/ci_checks tests/queue_flow tests/test_ci_job_layout.py tests/test_ci_guard_bodies.py tests/test_ci_versions_job.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/ci-checks.py
python3 scripts/gen-docs.py --check && python3 scripts/check-context-floor.py --check
python3 -m pytest tests/ -q      # once, at the end
```

## Rollback Plan
- Repo: `/rollback` to the `ck-checkpoint/<epoch>` tag taken before Step 1, or revert the PR.
- Runner: remove `checks_script` from the Pro config (old suite-only behaviour).
- CI: the old step list is in git history at `ci.yml:198-313` of 4b9ac0a5.

## Risk Assessment
- **Low:** default-off config key (existing runner tests unchanged); guard ports pinned by
  bad-tree and good-tree tests for all five guards.
- **Medium:** (1) the grammar change touches the trust boundary: one fullmatch regex over
  lowercase letters, digits and `-`; `--only` ids are re-validated and unknown ids exit 2 (infra).
  (2) `ci.yml` loses per-step names in the GitHub UI; the script's `== checks:<id> ==` sections and
  `FAILED checks:<id>` lines replace them. (3) `judge` change is on the verdict path of every batch:
  it only fires on an explicit `infra_fault: true`, pinned by `test_judge_green_and_red_unchanged`.
  (4) Air must be updated before the Pro enables the key (Step 11 order). (5) `shellcheck`
  presence on the Pro, whether mirror-clone worktrees have full history (`plan-index`,
  `kit-history`) and how each venv is updated are UNVERIFIED; Step 11 proves them. (6)
  `--no-site-packages` on mypy 2.5.0 is UNVERIFIED; Step 4/11 compare outputs and a fallback is
  written (Decision 7). (7) Time added per batch (D-002); the short-circuit limits it.
- **High:** none. Blast radius: the dispatcher verdict for claudekit (D-001). `runner_args.py` is
  imported by `batch.py`, `bisect_state.py`, `runner_work.py`; no project graph was queried (no
  shell): the implementer runs `project-graph.py query src/claudekit/queue/runner_args.py
  --direction in` and lists the result in the PR.
- Two reds in one batch (checks and tests) are reported over two rounds; accepted, visible in the log.

## Code Quality
- `scripts/ci_checks_tools.py` - single responsibility: read pins and judge tool availability and version.
- `scripts/ci_checks_guards.py` - single responsibility: five repo-hygiene guards as pure functions.
- `scripts/ci_checks_registry.py` - single responsibility: the ordered check list as data.
- `scripts/ci-checks.py` - single responsibility: run a selection of checks and report.
- `src/claudekit/queue/runner_checks.py` - single responsibility: id split, argv, exit classification, budgeted pre-pass.
- New cases are added by: a registry row (script check) or a guard function plus a row; never an
  if/elif edit in the runner or the CLI.
- Limits: no new function over 50 lines, complexity 10, 5 params, nesting 4; injected `run`,
  `which`, clock, spawn; no module-level mutable state; ruff line length 100; source files under
  300 lines, test files under 200.
- Over-limit functions touched: `Worker._execute` (`runner_work.py:163`, about 21 lines now); the
  change moves branching into `_checks`, `_suite` and `_stop_outcome`, so it stays under 40.
