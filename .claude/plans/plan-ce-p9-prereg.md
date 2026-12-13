# Implementation Plan: P9 Eval pre-registration (lock before the run, flag moved goalposts after)

## Status / next step
- **Status:** revised after review round 1 (84 REVISE); nothing edited yet in code
- **Next step:** Step 1 (find steps by their `### Step N` headings; line ranges drift after edits)
- **Step map:** Step 1 module; Step 2 runner glue; Step 3 `ck eval` forwarding; Step 4 module tests; Step 5 live-path tests (two files + helpers); Step 6 CLI forwarding test; Steps 7-10 docs and skill test; Step 11 CHANGELOG; Step 12 full gate. Record format reference: "Record format" section. Order: 1 -> 2 -> 3, then 4-5-6 and 7-8-9-10 are independent, 11-12 last.
- **Open owner decisions:** see "Open decisions" at the end (`--k` forwarding gap, amend flow, module location). The exit-code policy is DECIDED (see "Exit codes").

Tier: 3
(Kept as the safe choice. Verified: `.claude/plan-gate.globs` does not exist in this repo, so per `.claude/hooks/plan-lib.sh:10,40-45` (`pg_is_t3`) every path that is not under `.claude/` and not `*.md|*.txt|*.rst|*.adoc|*.log|*.tmp` is Tier 3 by default. That makes `scripts/*.py`, `src/claudekit/cli/main.py` and `tests/*.py` all Tier 3, so the `Files:` list below binds. The `.claude/**` and `*.md` paths are not gated but are listed anyway.)

Files: `scripts/evalprereg.py`, `scripts/run-evals.py`, `src/claudekit/cli/main.py`, `tests/prereg_helpers.py`, `tests/test_eval_prereg.py`, `tests/test_eval_prereg_run.py`, `tests/test_eval_prereg_flags.py`, `tests/test_eval_cli_forwarding.py`, `tests/test_eval_harness_skill.py`, `.claude/commands/eval.md`, `.claude/skills/eval-harness/SKILL.md`, `.agents/skills/eval-harness/SKILL.md`, `evals/prereg/README.md`, `CHANGELOG.md`, `.ai/CHANGELOG_AI.md`, .claude/lint-baseline.json

## Phase 0: Design precheck

**Model.** A pre-registration is a JSON record `evals/prereg/<id>.json` (dir overridable with `CK_EVAL_PREREG`, like `CK_EVAL_DEFS` at `scripts/run-evals.py:47`). It holds the author's spec (hypothesis, primary metric, direction, threshold, sample size, stop rule), a UTC `locked_at`, a per-eval digest of everything that scores that eval, and a `spec_hash` over all of it. The value is carried by three places, all inside the Files list: (a) `main()` in `scripts/run-evals.py:700-852`, which owns the per-eval `stats` (built by `eval_stats`, `:540`) and the report/JSON print (`:838-851`); (b) the new `scripts/evalprereg.py` that holds all logic; (c) the report JSON, which must embed a copy of the spec so a later `--prereg-verify` can detect an edit of the record after the run. The ownership model covers the files that carry the value. Stats only exist on the live path (`stats.append` at `:788`), so `--prereg` is refused with `--replay`/`--inject`/`--dry-run`/`--list`/`--validate-oracle`, which have no stats.

**Prior searches (mandatory).** Run in the Phase 0 batch recorded at `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`, section `=== eval preregistration ab`. `REJECTIONS`: 2 matches, one relevant by the word "eval" only (`e2e-pipeline-test-task`, CONDITIONAL 86: lane-count arithmetic, mutation-proof coverage, revision-cycle gap; none concern pre-registration), the other has no transcript. `LEDGER`: 5 matches, scored on the token `ab` (e.g. `research-cache-citations-unverified`), none on pre-registration. These are priors only. This plan differs by asserting every number and flag code against a real run (tests assert exit codes and file bytes), not prose. A repo grep for `prereg|pre-regist` across the tree (excluding `.git`) found no existing implementation, so this is new work. Prior art in-repo: `scripts/heldout-check.py --verify` (hash integrity of held-out fixtures) and the cassette fingerprint (`fingerprint`, `scripts/run-evals.py:166`).

**Reuse, not rebuild.** The per-eval digest reuses `fingerprint(definition)` (`:166`). It covers agent prompt, skills, fixture, prompt text, tools and model. It deliberately omits the checks and the cost budget (`prompt_surface` docstring, `:127-134`). A pre-registration must also lock the checks (otherwise loosening a regex after a bad run goes unnoticed), so the digest is `sha256(canonical{fingerprint, checks, max_cost_usd})`.

## Overview
Add an opt-in pre-registration protocol to the eval harness. `--prereg-lock SPEC` writes a hashed, timestamped, refuse-to-overwrite record before any run. `--prereg RECORD` on a live run checks the record's integrity before spending money, then appends a report section comparing results to the record (per model verdict on the primary metric, secondary metrics labelled, everything else labelled exploratory) and flags deviations: sample size, model, missing eval, stop-rule cost (exit 3), and warns when definitions or checks changed since lock (no exit change; see "Exit codes"). `--prereg-verify REPORT.json` re-reads the record later and flags metrics or fields added, changed or removed after the run. Stdlib only; no behaviour change without the flags.

## Scope
- **In Scope:** `evalprereg.py` module; flag glue in `run-evals.py`; `ck eval` forwarding of the three new flags; docs (`/eval` command, `eval-harness` skill in both trees, `evals/prereg/README.md`); behavioral tests; CHANGELOG.
- **Out of Scope:** amending a record (an amend flow with `supersedes`); statistical power calculation or multiple-comparison correction; cross-run A/B delta tests (an A/B is two runs, each compared to the same record; a paired comparison command is a later package); enforcing the stop rule mid-run (it is checked after the run); committing or signing the record (see Risk); CI wiring; the `ck eval --k` forwarding gap (open decision 2).

## Prerequisites
- Branch `ce/p9-prereg` in `/Users/omarmokhtar/IdeaProjects/claudekit-ce-p9-prereg`. Plan reviewed and recorded before any edit (plan-gate).
- Baseline: `python3 -m pytest tests/test_run_evals_trials.py tests/test_eval_replay.py tests/test_evals.py tests/test_run_evals_trajectory.py tests/test_eval_cli_forwarding.py -q` green before step 1.

## Record format (reference for the steps)
Spec file the author writes (JSON):
```json
{"id": "planner-opus-vs-sonnet", "hypothesis": "...",
 "primary_metric": "pass_pow_k", "direction": "gte", "threshold": 0.8,
 "sample_size": 4, "stop_rule": "stop at 4 trials per eval; abort if cost > $5",
 "secondary_metrics": ["pass_at_k"], "eval_ids": ["..."],
 "models": ["..."], "max_total_cost_usd": 5.0}
```
Required: `id` (`[a-z0-9][a-z0-9._-]*`), `hypothesis`, `primary_metric`, `direction`, `threshold` (number), `sample_size` (int >= 1, trials per eval), `stop_rule` (non-empty text). Optional: `secondary_metrics`, `eval_ids` (default: every eval at lock time, written out explicitly), `models`, `max_total_cost_usd`.

Record written by lock: `{"schema": 1, "spec": {...}, "locked_at": "<UTC ISO>", "definition_digests": {"<eval id>": "sha256:..."}, "spec_hash": "sha256:..."}`. `spec_hash` = sha256 of the canonical JSON (`sort_keys`, compact separators) of `{spec, locked_at, definition_digests}`.

Metrics (a table, not an if/elif chain): `pass_at_k`, `pass_pow_k`, `pass_rate` (passes/trials), each the mean over in-scope evals for a model; `flaky_fraction`; `mean_duration_s`; `total_cost_usd`. Directions: `gte`, `gt`, `lte`, `lt`.

Integrity flag codes (stable strings, tests assert on them; any of these makes the block's `flags` non-empty and drives exit 3): `RECORD_TAMPERED`, `LOCKED_AFTER_RUN`, `SAMPLE_SIZE_DEVIATION`, `MODEL_NOT_REGISTERED`, `EVAL_MISSING`, `STOP_RULE_VIOLATED`, `METRIC_ADDED`, `METRIC_REMOVED`, `SPEC_CHANGED`, `VERDICT_MISMATCH`.

Warning code (reported under the block's separate `warnings` list; NEVER changes the exit code): `DEFINITIONS_CHANGED <eval id>`. Decision and why: the per-eval digest embeds `fingerprint(d)`, which folds in `.claude/operations/scripts` and the whole fixture tree (`scripts/run-evals.py:154-161`), so an unrelated commit would fail a run whose hypothesis is untouched. Narrowing the digest to "the eval's own definition" would need a second fingerprint function that must track `prompt_surface` forever and could silently miss a real change; a warning keeps the exact digest, never produces a false failure, and still shows the author the eval id so they can judge. Cost accepted: a real goalpost move in a check regex is surfaced as a warning, not a failure; the README and skill say to read warnings.

## Exit codes (decided; not an open decision)
| Code | Meaning |
|---|---|
| 0 | Run completed, all evals passed, no integrity flag. `NOT_CONFIRMED` stays 0: a disconfirmed hypothesis is a valid result. Warnings (`DEFINITIONS_CHANGED`) stay 0. |
| 1 | An eval failed (existing meaning, unchanged). Wins over 3 when both apply; the flags are still printed. |
| 2 | Refusal or usage error: bad spec, record exists, `--prereg` with an unsupported mode, tampered or future-dated record found in preflight (before any spend), `--prereg-verify` path outside `PREREG_DIR`, `--only` with `--prereg-lock`. |
| 3 | Pre-registration integrity flag present (all evals passed, but a goalpost moved). From `--prereg` runs and from `--prereg-verify`. |
Without any `--prereg*` flag, exit codes are exactly today's (0/1/2).

## Implementation Steps

### Step 1: Create the pre-registration module
- **File:** `scripts/evalprereg.py`
- **Action:** Create
- **Description:** Pure, stdlib-only functions; no I/O except `write_record`/`read_record`. Python 3.9 syntax (no `X | Y`, no `match`). Target <= 300 lines, every function <= 50 lines.
- **Details:**
  - Tables: `METRICS = {name: fn(stats_for_model, total_cost) -> float}` and `DIRECTIONS = {"gte": operator.ge, "gt": ..., "lte": ..., "lt": ...}`. A new metric or direction is a table row.
  - `validate_spec(spec, known_eval_ids) -> list[str]`: required keys, types, id regex, metric/direction names, `sample_size >= 1`, `secondary_metrics` subset of `METRICS` and not containing the primary, unknown `eval_ids`. Returns every problem, not the first.
  - `canonical_hash(obj) -> "sha256:<hex>"`.
  - `eval_digest(fingerprint, definition) -> str` (the `{fingerprint, checks, max_cost_usd}` digest above; the caller passes `fingerprint(d)` so the module does not import the runner).
  - `build_record(spec, digests, now) -> dict` (`now` is injected for tests; format `%Y-%m-%dT%H:%M:%SZ`).
  - `check_record(record, now) -> list[str]`: recompute hash (`RECORD_TAMPERED`), reject `locked_at` later than `now`.
  - `evaluate_run(record, run) -> dict` where `run = {digests_now, stats, total_cost, trials, started_at}` (keeps params <= 5): returns the report block `{id, spec_hash, locked_at, run_started_at, spec, models: {model: {metric: {value, role, direction, threshold, verdict}}}, exploratory: [...], flags: [...], warnings: [...]}` (`warnings` holds only `DEFINITIONS_CHANGED`). Verdict only for registered metrics (`primary`/`secondary`); `CONFIRMED` / `NOT_CONFIRMED` for the primary (a secondary has no threshold: value only). Everything the runner prints that is not registered is listed under `exploratory`. Deviation flags per the code list above (`sample_size` vs `trials`; `models` vs the stats' models; registered evals absent from `stats`; `total_cost` vs `max_total_cost_usd`); per-eval digest vs record goes to `warnings` as `DEFINITIONS_CHANGED <eval id>`. Also export `definition_warnings(record, digests_now) -> list[str]` so the runner can call the same check in preflight before any spend.
  - `diff_spec(embedded, current) -> list[str]`: per field `SPEC_CHANGED`; metric-list additions `METRIC_ADDED <name>`, removals `METRIC_REMOVED <name>`; a changed `primary_metric` is reported as both `SPEC_CHANGED primary_metric` and `METRIC_ADDED`.
  - `verify_report(report, record, now) -> list[str]` (integrity flags only; never returns `DEFINITIONS_CHANGED`): `check_record`, `diff_spec(report["prereg"]["spec"], record["spec"])`, `spec_hash` differs from the embedded one without a spec diff = `RECORD_TAMPERED`, `report.run_started_at < record.locked_at` = `LOCKED_AFTER_RUN`, recompute the primary verdicts from `report["evals"]` and compare to the embedded block (`VERDICT_MISMATCH`).
  - `format_block(block) -> str` (plain text table + flag lines).
  - `read_record(path)` / `write_record(path, record)`: `write_record` opens with `"x"` mode so an existing file is never overwritten (raises `FileExistsError`).
- **Done when:** `python3 -c "import sys; sys.path.insert(0,'scripts'); import evalprereg"` imports clean; `ruff check scripts/evalprereg.py` clean; `wc -l` <= 300 (~15 min).

### Step 2: Wire the flags into the runner
- **File:** `scripts/run-evals.py`
- **Action:** Modify
- **Description:** Small glue only. `main()` (`:700-852`) is already far over the 50-line limit and is grandfathered; add calls, not logic, and put any new branch in module-level helpers (`_prereg_standalone`, `_prereg_preflight`) so `main()` grows by <= ~15 lines.
- **Details:**
  - Near the imports (`:32-44`), add `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` then `import evalprereg`. Needed because tests load this file with `importlib.util.spec_from_file_location` (see `tests/test_eval_replay.py:27`, `tests/test_run_evals_trials.py:21-25`), where the script dir is not on `sys.path`.
  - Add `PREREG_DIR = os.environ.get("CK_EVAL_PREREG") or os.path.join(ROOT, "evals", "prereg")` next to `DEFS_DIR` (`:47`).
  - Update the module docstring (`:2-31`) with the three flags and one example each.
  - In `main()` immediately after the `--list` block (`:709-712`) and BEFORE the `--only` filter (`:713`, which would narrow `defs` and corrupt a lock): if `--prereg-lock` or `--prereg-verify` is in `argv`, `return _prereg_standalone(argv, defs)`. Lock: if `--only` is also in `argv`, exit 2 with "--only cannot be combined with --prereg-lock (a record locks the full eval set; list a subset in the spec's `eval_ids`)". Else read the spec JSON, `validate_spec`, compute `eval_digest(fingerprint(d), d)` for the in-scope evals, `build_record`, `write_record` to `PREREG_DIR/<id>.json`; exit 0, or exit 2 with the problems on stderr (including "already exists"). Verify: load the report JSON (`--json` output saved to a file) and the record (path from `report["prereg"]["record_path"]`, or `--prereg RECORD`). Require `os.path.realpath(record_path)` to be inside `os.path.realpath(PREREG_DIR)` (a path component check, not a string-prefix check, so `PREREG_DIR-evil/` fails); otherwise exit 2 "record_path outside PREREG_DIR" (a report is untrusted input and must not point the verifier at an arbitrary file). Then `verify_report`, print flags, exit 3 if any else 0 (see "Exit codes").
  - After the trials/`--k` validation (`:723-735`): if `--prereg` is given, refuse with exit 2 when combined with `--replay`, `--inject`, `--dry-run`, `--list` or `--validate-oracle` (none produce stats); `--record` is allowed (it is a live run with stats); `--only` is allowed (evals left out then show as `EVAL_MISSING`, exit 3). Then `_prereg_preflight(argv, defs)` loads the record and runs `check_record`; it exits 2 on `RECORD_TAMPERED` or a future `locked_at` BEFORE any trial runs (no spend on a bad record). The same preflight computes the current per-eval digests and calls `evalprereg.definition_warnings(record, digests_now)`; any `DEFINITIONS_CHANGED <eval id>` is printed to stderr as `warning:` before the first trial so the author can abort before spending (no exit, no prompt). Capture `started_at` (UTC) before the eval loop (`:770`).
  - Before the report print (`:838`): if a record is loaded, `block = evalprereg.evaluate_run(...)`, print `format_block(block)` to `out` (flags, then warnings), and make the final exit `1 if failed else (3 if block["flags"] else 0)` (`:852`; the eval-failure code wins, see "Exit codes"). In `--json` mode add `"prereg": {**block, "record_path": <path>}` to the dict at `:851` and put the full `report["evals"]` as today (the verify step recomputes from it). Without `--prereg` the output and exit code are byte-identical to today.
- **Done when:** `python3 scripts/run-evals.py --help` mentions the three flags; the five baseline test files from Prerequisites still pass; `ruff check scripts/run-evals.py` clean (~20 min).

### Step 3: Forward the new flags from `ck eval`
- **File:** `src/claudekit/cli/main.py`
- **Action:** Modify
- **Description:** `cmd_eval` (`:2268-2292`) builds the child argv from explicit flags; the parser is at `:3082-3100`. Add three value flags to the existing value-flag loop (`:2287-2291`) and the parser: `--prereg PATH`, `--prereg-lock SPEC`, `--prereg-verify REPORT` (argparse dests `prereg`, `prereg_lock`, `prereg_verify`; forwarded as `--prereg`, `--prereg-lock`, `--prereg-verify`). Help text one line each. No other change to `main.py`.
- **Done when:** `python3 -m claudekit.cli.main eval --help` lists them (or `ck eval --help`); `ruff check src/` and `mypy` clean (~10 min).

### Step 4: Tests for the module (pure + lock/verify CLI)
- **File:** `tests/test_eval_prereg.py`
- **Action:** Create
- **Description:** <= 200 lines. `os.environ["ECC_HOOK_PROFILE"] = "minimal"` at top like `tests/test_run_evals_trials.py:15`. Load `evalprereg` by `importlib.util.spec_from_file_location` (no sys.path pollution). Use `tmp_path` plus `CK_EVAL_DEFS`/`CK_EVAL_PREREG`; one definition built like `_setup` in `tests/test_run_evals_trials.py:50-66` (fixture `calc` exists there). Run the CLI through `subprocess` and assert exit codes, stderr and files.
- **Details (each is a behavior, with a failing-first expectation):**
  1. `--prereg-lock` writes `<id>.json` whose `spec_hash` recomputes; a second lock of the same id exits 2 and the file bytes are unchanged.
  2. Lock rejects, naming the field: unknown metric, missing `stop_rule`, `sample_size` 0, unknown `eval_ids` entry, secondary equal to primary. All problems listed in one run.
  3. Hand-edit the threshold in the record: `--prereg` run exits 2 with `RECORD_TAMPERED` and a stub-binary marker file proves no agent ran.
  4. `evaluate_run` verdict math on synthetic stats: `pass_pow_k` mean 0.25 vs `gte 0.8` = `NOT_CONFIRMED`; vs `gte 0.25` = `CONFIRMED` (boundary); `lt 0.25` = `NOT_CONFIRMED`; two models give two independent verdicts.
  5. `diff_spec`/`verify_report`: adding a secondary metric to the record after the run gives `METRIC_ADDED <name>`; changing the threshold gives `SPEC_CHANGED threshold`; changing the threshold AND recomputing `spec_hash` by hand is still caught via the embedded spec; untouched record gives no flags.
  6. `LOCKED_AFTER_RUN` when the report's `run_started_at` precedes the record's `locked_at`.
  7. `VERDICT_MISMATCH` when the embedded verdict is edited to say `CONFIRMED` against stats that do not meet the threshold.
  8. `--prereg-lock spec.json --only <id>` exits 2 with the "--only cannot be combined" message and writes no record file.
  9. `--prereg-verify` on a report whose `prereg.record_path` points outside `CK_EVAL_PREREG` (a valid record copied to `tmp_path/elsewhere.json`, and a sibling dir `<PREREG_DIR>-evil/`) exits 2 "outside PREREG_DIR"; the same report with the path inside `PREREG_DIR` exits 0.
  10. `definition_warnings` returns `DEFINITIONS_CHANGED <id>` for a changed digest and `[]` for an unchanged one; `verify_report` never returns it.
- **Done when:** `python3 -m pytest tests/test_eval_prereg.py -q` green, and temporarily breaking `canonical_hash` (e.g. dropping `sort_keys`) turns tests 1/3/5 red (~25 min).

### Step 5: Tests for the live path with a stub model
- **File:** `tests/prereg_helpers.py`
- **Action:** Create
- **Description:** Shared test setup (G-040: shared setup lives in a helper module, one helper for repeated checks), <= 100 lines, no tests in it. Pattern from `tests/test_run_evals_trials.py:28-66` (`CK_CLAUDE_BIN`, `_setup`). `tests/` is on `sys.path` (existing precedent: `from conftest import scoped_env`, `tests/test_reflection_ledger.py:24`), so test files `from prereg_helpers import ...`. Provides: `make_stub(tmp_path, mode)` with `mode` in `{"allpass", "alternate"}` (allpass: every trial passes; alternate: 2 of 4 trials pass; both append a line to a marker file per invocation and print a fixed cost of 0.01); `setup_defs(tmp_path)`; `lock_spec(tmp_path, **spec_overrides) -> record_path`; `run_evals(args, env) -> CompletedProcess`; `assert_no_real_claude(marker)`; `codes(proc)` returning the flag codes found in the JSON `prereg.flags`/`warnings`.
- **File:** `tests/test_eval_prereg_run.py`
- **Action:** Create
- **Description:** <= 200 lines; exit-code and deviation tests on the live path. Every test calls `assert_no_real_claude`. Tests that assert exit 3 or exit 0 use the ALL-PASS stub: with the alternating stub the eval itself fails and exit 1 masks every flag.
- **Details:**
  1. Exit-code discrimination (the test that proves `--prereg` changes behaviour): lock a spec with `sample_size 4`, then run `--trials 2 --json` with the all-pass stub. WITHOUT `--prereg`: exit 0. WITH `--prereg REC`: exit 3 and `prereg.flags` contains `SAMPLE_SIZE_DEVIATION`. Identical stub, identical trials, only the flag differs.
  2. Confirmed, no flags: lock (`sample_size 2`, `pass_pow_k gte 0.9`), all-pass stub `--trials 2 --k 2 --json --prereg REC`: exit 0, `prereg.models.<m>.pass_pow_k.verdict == "CONFIRMED"`, `prereg.flags == []`, `record_path` set.
  3. `NOT_CONFIRMED` stays 0: lock `pass_pow_k lt 0.5` (a hypothesis the data will contradict) and run the all-pass stub (`pass_pow_k` = 1.0, `--trials 2 --k 2`): assert exit 0 and verdict `NOT_CONFIRMED`.
  4. Eval failure beats flag: alternating stub, `--trials 4 --k 2`, spec `sample_size 2` (deviation present AND the eval fails): exit 1 equals the exit of the same run without `--prereg`, and the flag is still printed.
  5. Definitions changed is a warning, not a failure: after locking, edit the eval's regex check in the defs dir; the all-pass run exits 0 (not 3), `prereg.warnings` has `DEFINITIONS_CHANGED <eval id>`, `prereg.flags == []`. Pre-spend: stderr contains `warning: DEFINITIONS_CHANGED <eval id>` and that text appears before the `===== EVAL REPORT =====` header in the same stream. Control: editing a non-scored field (the description) gives no warning (a comment in the test lists the digest's fields: fingerprint inputs, `checks`, `max_cost_usd`).
  6. Preflight refusal: hand-edit the record threshold, run `--prereg`: exit 2, `RECORD_TAMPERED` on stderr, the stub marker file is empty or absent (no trial ran).
- **Done when:** `python3 -m pytest tests/test_eval_prereg_run.py -q` green and each test is < 200 file lines total (~25 min).
- **File:** `tests/test_eval_prereg_flags.py`
- **Action:** Create
- **Description:** <= 200 lines; the remaining flag codes, refusals and the verify round trip. Imports `tests/prereg_helpers.py`. Every test calls `assert_no_real_claude`.
- **Details:**
  1. Stop rule: `max_total_cost_usd 0.01`, stub cost 0.01 x 4 trials (all-pass) gives `STOP_RULE_VIOLATED` and exit 3.
  2. Model not registered: `models: ["a"]`, run with `--model b` gives `MODEL_NOT_REGISTERED` and exit 3.
  3. `EVAL_MISSING`: spec registers two evals, run with `--only <one>`: exit 3 with `EVAL_MISSING <other>`.
  4. Unregistered metrics show as exploratory: the printed block lists `pass_at_k` under exploratory when it is not registered, and gives it no verdict.
  5. `--prereg` with `--replay`, `--inject refusal`, `--dry-run`, `--list`, `--validate-oracle` each exit 2 with no marker written.
  6. Round trip: save the `--json` output of an all-pass run, add a secondary metric to the record, `--prereg-verify report.json` exits 3 with `METRIC_ADDED`; an untouched record exits 0.
  7. No-regression: a run WITHOUT `--prereg` prints no "pre-registration" text, its JSON has no `prereg` key, and exit codes for pass/fail are 0/1 as before.
- **Done when:** `python3 -m pytest tests/test_eval_prereg_flags.py -q` green; `wc -l tests/prereg_helpers.py tests/test_eval_prereg_run.py tests/test_eval_prereg_flags.py` each <= 200 (~25 min).

### Step 6: CLI forwarding test
- **File:** `tests/test_eval_cli_forwarding.py`
- **Action:** Modify
- **Description:** Add one test after `test_forwards_validate_oracle` (`:56-58`) using the existing `captured` fixture and `_run` helper: `_run(["--prereg", "p.json", "--prereg-lock", "s.json", "--prereg-verify", "r.json"])` forwards each flag followed by its value, in argv. Keep `test_existing_flags_unchanged` (`:61-66`) green (argv exact match, so the new flags must not appear when unset).
- **Done when:** `python3 -m pytest tests/test_eval_cli_forwarding.py -q` green (~5 min).

### Step 7: Docs, the `/eval` command
- **File:** `.claude/commands/eval.md`
- **Action:** Modify
- **Description:** Add a `### Pre-register an A/B or comparison run` workflow after `### Evaluate an Agent` (`:49-55`) with the three-command sequence (`ck eval --prereg-lock spec.json`, commit the record, `ck eval --prereg REC --trials N --model M --json > report.json`, `ck eval --prereg-verify report.json`), and one Notes bullet (`:127-133`): "Pre-register before any comparison run; the report flags changes made after the fact." Do not touch the frontmatter or the numbers.
- **Done when:** `grep -n "prereg" .claude/commands/eval.md` shows the three flags; `python3 scripts/gen-docs.py --check` still passes (~5 min).

### Step 8: Docs, the `eval-harness` skill (both trees)
- **File:** `.claude/skills/eval-harness/SKILL.md`
- **Action:** Modify
- **Description:** Insert `## Pre-registration` between `### Formulas`/pass^k use list (ends `:164`) and `## Four-Phase EDD Workflow` (`:166`). Content: why (stops moving thresholds, adding metrics, loosening checks after seeing results), the spec fields, the three commands, the exit codes (0/1/2/3), the flag codes and what each means (and that `DEFINITIONS_CHANGED` is a warning only), and the honest limit ("the hash and timestamp are tamper-evident, not tamper-proof: commit the record before the run; git history is the real clock"). Do NOT edit the frontmatter (`gen-registry.py --check` derives the registry from it).
- **File:** `.agents/skills/eval-harness/SKILL.md`
- **Action:** Modify
- **Description:** Same section, inserted before `## Four-Phase EDD Workflow` (`:147`). The mirror has no Formulas or Structural-lint sections (it has already diverged; membership parity is the only gated property, `tests/test_fleet_skill_phase_a.py:586-617`), so insert the Pre-registration section only and do not backfill the rest.
- **Done when:** both files contain the heading before the Four-Phase heading; `python3 scripts/gen-registry.py --check` and `python3 scripts/gen-agents-mirror.py --check` pass (~10 min).

### Step 9: Skill content test
- **File:** `tests/test_eval_harness_skill.py`
- **Action:** Modify
- **Description:** Append two tests in the style of `:10-21`: (a) `.claude/skills/eval-harness/SKILL.md` has `## Pre-registration`, positioned before `## Four-Phase EDD Workflow`, and names `--prereg-lock`, `--prereg`, `--prereg-verify` and the codes `METRIC_ADDED` and `SPEC_CHANGED`; (b) `.agents/skills/eval-harness/SKILL.md` has the heading too. These assert that documented flags exist in the runner (`--prereg-lock` in `scripts/run-evals.py` text) so docs cannot drift from code.
- **Done when:** `python3 -m pytest tests/test_eval_harness_skill.py -q` green (~5 min).

### Step 10: Format README
- **File:** `evals/prereg/README.md`
- **Action:** Create
- **Description:** Mirror the structure of `evals/cassettes/README.md`: what a record is, the spec fields (copy of "Record format" above), the workflow, flag-code table, "what this does not prove" (self-asserted clock, delete-and-relock is possible, commit the record), where `CK_EVAL_PREREG` points. Keep it under ~80 lines. The lock command only ever writes `*.json` here, so the README does not collide.
- **Done when:** file exists; a test-free check, but Step 9's honest-limit text and this README must agree (reviewer reads both) (~10 min).

### Step 11: CHANGELOG and maintainer log
- **File:** `CHANGELOG.md`
- **Action:** Modify
- **Description:** Under `## [Unreleased]` (`:13`), as the new first subsection, add `### Eval pre-registration` with 3 bullets: the three flags and what each does; the exit codes (0 ok, 1 eval failed, 2 refusal/usage, 3 integrity flag; `NOT_CONFIRMED` and the `DEFINITIONS_CHANGED` warning stay 0) and the flag codes; the limit (tamper-evident, commit the record first). Do not hand-edit counts.
- **File:** `.ai/CHANGELOG_AI.md`
- **Action:** Modify
- **Description:** Prepend a dated entry in the format of the existing ones (`:4`, `:7`): `## 2026-12-13 -- eval pre-registration (branch ce/p9-prereg)` with 3-4 lines: files added, the design choice (record is hash-locked, report embeds a spec copy so later edits are caught), and the open decisions.
- **Done when:** `git diff --stat` shows both files; `python3 scripts/gen-docs.py --check` passes (~10 min).

### Step 12: Full gate
- **File:** none (verification only; no file is written)
- **Action:** Run
- **Description:** Run every command in the Validation section and paste the tails into the handoff. Final commit: conventional, `feat(evals): pre-register eval hypotheses, flag post-run changes`, with the `Co-Authored-By:` line; one commit per concern is acceptable (module+runner+CLI+tests; docs+CHANGELOG).
- **Done when:** all green (~15 min).

## Testing Strategy
- Behavioral, black-box: every flag is exercised through the real `scripts/run-evals.py` as a subprocess with a stub `claude` binary (`CK_CLAUDE_BIN`), asserting exit codes, stdout JSON, stderr codes and file bytes; marker files prove no paid call happened. Pure functions are tested for the numeric edge (threshold equality, direction, per-model independence).
- Tamper tests are the point: each flag code has one test that produces it from a real file edit and one control that does not.
- Regression: the five existing eval test files are re-run; a test asserts output without `--prereg` carries no new text or key.
- Force `ECC_HOOK_PROFILE=minimal` in the new files.

## Validation commands
```bash
python3 -m pytest tests/test_eval_prereg.py tests/test_eval_prereg_run.py tests/test_eval_prereg_flags.py tests/test_eval_cli_forwarding.py tests/test_eval_harness_skill.py tests/test_run_evals_trials.py tests/test_eval_replay.py tests/test_evals.py tests/test_run_evals_trajectory.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/gen-agents-mirror.py --check
python3 scripts/check-context-floor.py --check
python3 scripts/run-evals.py --dry-run
python3 scripts/run-evals.py --inject refusal
```
The last two are the CI `evals` job steps (`.github/workflows/ci.yml:250-255`) and prove the runner still loads and the checks still bind.

## Rollback Plan
`/rollback` to the `ck-checkpoint/<epoch>` tag taken before the first edit, or `git revert` the feature commit(s) on `ce/p9-prereg`. Nothing is migrated: the only runtime artifacts are `evals/prereg/*.json` records, which no existing code reads, so removing the feature leaves them inert. No config, hook or settings change.

## Risk Assessment
- **Low Risk:** docs/CHANGELOG edits; new tests; the module is new and opt-in; with no `--prereg*` flag the runner's output and exit code are unchanged (asserted).
- **Medium Risk:**
  - **Tamper-evident, not tamper-proof.** `locked_at` is the local clock and the author can delete a record and re-lock under the same id. Mitigations: the lock refuses to overwrite; the report embeds a spec copy and hash so edits after a run are caught even if the hash is recomputed by hand; docs tell the author to commit the record before the run. Docs must say this plainly (rule 6 framing).
  - **`run-evals.py` is already 856 lines** with a ~150-line `main()` (grandfathered). Mitigated by keeping all logic in `evalprereg.py` and adding <= ~45 lines of glue; a split of `main()` is deliberately not bundled here.
  - **`sys.path.insert` in a script that tests load via `spec_from_file_location`.** If forgotten, every existing eval test fails at import. Step 2's Done-when re-runs all five baseline files.
  - **`.agents/skills/eval-harness/SKILL.md` has diverged from the `.claude` copy** (no Formulas or Structural-lint sections). The plan inserts only the new section and does not reconcile the mirror.
  - **Digest instability.** `fingerprint(d)` folds in `.claude/operations/scripts` and the whole fixture tree (`:154-161`), so any unrelated edit to those changes the digest between lock and run. Mitigated by decision: `DEFINITIONS_CHANGED` is a warning that never changes the exit code (see "Exit codes"), printed in preflight before any spend and in the report, naming the eval. Residual: a real regex loosening is a warning, not a failure; documented in the README and skill.
- **High Risk:** none identified.
- **Blast radius.** No GOD-NODE touched as far as known: `project-graph.py` was not run (no Bash). UNVERIFIED. `src/claudekit/cli/main.py` is a large file but the edit is 3 parser lines and 1 tuple row.
- **UNVERIFIED:** no test enumerates `scripts/*.py` (one grep over `tests/` for glob/listdir of scripts found nothing), so adding `scripts/evalprereg.py` should not trip a docs or manifest test; confirm in the full-suite run at Step 12. Wheel/packaging: `ck eval` already requires the source tree (`cmd_eval`, `:2270-2274`), so the new script need not ship in the wheel.

## Agreed rules checked
`ck decide match` was run for "eval preregistration run-evals"; result recorded in `/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`, entry `=== eval preregistration run-evals` (no rule matched; the entry is empty). The rules injected in the spawn brief were also read:
- **G-040** (new projects start clean; split files > ~300 lines, tests > 200; lint enforces): applies in spirit. New module <= 300 lines, new test files <= 200 each, logic kept out of the 856-line runner. The repo is not new, so lint enforcement is not added here.
- **G-036** (independent work in parallel): touches the plan only as an execution hint. Steps 4-5 (tests), 7-8 (docs) and 10-11 are independent once Steps 1-3 land and can be split across subagents.
- **G-034, G-041, G-042:** not touched (no games tests, no Allure, no UI).
No active rule is contradicted. G-040 is honoured by the helpers module and the <= 200-line test files.

## Code Quality
- `scripts/evalprereg.py` — single responsibility: define, validate, hash, evaluate and diff pre-registration records. No runner or CLI logic.
- `scripts/run-evals.py` glue — single responsibility: parse the three flags and call the module; no verdict logic.
- New cases are added by: a row in `METRICS` or `DIRECTIONS`, or a flag-code string constant plus one check function in the evaluate list; never an if/elif edit in `main()`.
- Limits: new code stays within <= 50-line functions, complexity <= 10, <= 5 params (`evaluate_run` takes one `run` dict), nesting <= 4.
- Over-limit functions touched: `main()` in `run-evals.py` (grandfathered; grows by <= ~15 lines of delegating calls; justified in Step 2; not split here).

## Open decisions
1. (Resolved, moved out: exit-code policy is in "Exit codes". The owner may still veto it at review.)
2. **`ck eval --k` is not forwarded** (`cmd_eval` `:2287-2291` and the parser lack it, although `run-evals.py:725` supports it and the CHANGELOG says every flag is forwarded). Plan leaves it out; it is a one-row fix that A/B users will want. Say yes to add it to Step 3.
3. **Amend flow.** A legitimate mid-study change currently means a new id. A `--prereg-amend` with `supersedes: <hash>` would let a report show "amended" instead of forcing a silent re-lock. Deferred.
4. **Module location.** `scripts/evalprereg.py` (chosen; keeps the runner from growing) vs inline in `run-evals.py`.
5. (Resolved: Tier 3 confirmed from `.claude/hooks/plan-lib.sh` default rule; see the Tier line.)
