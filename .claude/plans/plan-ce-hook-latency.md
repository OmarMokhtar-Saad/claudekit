# Plan: hook-path latency gate in CI (audit row B3, package Q2)

Status: ready for review (revision 2: review round 1 majors addressed)
Tier: 2 (tests plus a changelog fragment; no `src/claudekit/security/`, no hook, no registry, no settings, no workflow edit)
Files: tests/hook_latency_probe.py, tests/test_hook_latency.py, changelog.d/ce-hook-latency.md

Next step: Step 1 (confirm the pinned constants), then Step 2 and 3.

## Overview

Add a timing test that runs the real `.claude/hooks/dispatch.sh PreToolUse` on a noop payload, takes the
median of 7 runs (after 2 discarded warm-ups) and fails when it exceeds ONE pinned ceiling. The ceiling can
be overridden by an env var; the override is also how the test proves the gate can fail, in-process.

Source idea: ChaosEngine `scripts/ci/hook_latency.py` (per-event p50/p95 table, warm-ups, scrubbed env) and
`hook_latency_baselines.json` (per-OS baselines, +20%). Ours is smaller on purpose: one path, one statistic,
one ceiling, no baselines file.

## Phase 0: design precheck and evidence

Data model: stateless. The value sits in two existing places only: `dispatch.sh` (the thing timed) and the
CI serial pass (where it runs). The new files only measure. No design defect.

Gap still exists (worktree cut from origin/main):
- `latency|hook-profiling|hook_latency` over `tests/*.py`, `.github/workflows/*.yml`, `changelog.d/*` hits
  only `tests/test_run_evals_trajectory.py` and `tests/test_new_skills.py` (unrelated). No test times a hook.
- `tests/test_dispatch_payload.py:24-37` already drives the real dispatcher:
  `subprocess.run(['bash', DISPATCH, event], input=payload, env=dict(os.environ, ECC_HOOK_PROFILE=...))`.
  The probe reuses that shape and adds a clock.
- `tests/conftest.py:30` registers `serial` ("timing-bound; CI runs it outside the parallel pass").
  `.github/workflows/ci.yml:64` runs `-m "not serial" -n auto`; `ci.yml:65-67` runs `pytest tests/ -v -m serial`
  on macOS part 1; the coverage job has the same two passes. `tests/test_ci_parallel_suite.py:37-45` pins
  exactly one parallel and one serial pytest command per job, so a new workflow step would break it.
  A `@pytest.mark.serial` test is picked up with NO workflow edit; ci.yml is not on Files.

Prior searches (done by the coordinator on the Pro): `review-record.py rejections search latency` returned no
match; `knowledge-ledger.py search latency` returned no match. Silence is not evidence, but there is no prior
to differ from. `ck decide match` returned no hook rules.

## Agreed rules checked

`ck decide match`: no hook rules apply. G-040 (clean start: no module-level mutable state, files under
300/200 lines, one helper for repeated checks) is touched and satisfied. G-041, G-042, G-044, G-034 do not
apply to this repo.

## Measured numbers (Pro, `bash .claude/hooks/dispatch.sh PreToolUse`, ECC_HOOK_PROFILE=standard, median of 7 after 2 warm-ups)

| Payload | Median | Max |
|---|---|---|
| noop tool `NoSuchTool` (no registry row matches) | 291 ms | 306 ms |
| Bash `ls` (real handlers run) | 2359 ms | 2616 ms |

The noop figure is the dispatcher's own overhead (bash start, payload drain, resolver python start, merge).
It is NOT "tens of ms". The Bash path is 2.4 s: see Owner finding.

## Design decisions

1. Payload: noop `{"hook_event_name": "PreToolUse", "tool_name": "NoSuchTool", "tool_input": {}}`. Chosen
   over a Bash payload because it is stable (306 ms max over 9 runs) and isolates the dispatcher, which is the
   code this repo owns in one place. The Bash path is dominated by individual handlers (many python spawns) and
   changes whenever any handler is added; gating it would mean re-pinning on every hook PR.
2. ONE pinned constant: `DEFAULT_CEILING_MS = 1500.0`, about 5x the 291 ms median. Reasoning: shared macOS
   runners run 2-3x slower than the Pro (about 600-900 ms), so 1500 leaves headroom; median-of-7 removes
   single-run spikes. A lower value would flake on CI; a higher one would stop meaning anything.
3. Regression class caught: a gross dispatcher regression, meaning the noop path going from about 0.3 s to
   over 1.5 s. Examples: the resolver or `python3` spawned once per handler or per registry row instead of once,
   a quadratic registry scan, a noop tool name accidentally matching a slow handler, a blocking subprocess
   added to the shared prologue. It will NOT catch a 20-50% drift; that needs a relative baseline.
4. Gate, not advisory. The median-of-7 and 5x headroom make a noisy-runner false failure unlikely, and the
   existing serial pass already isolates timing tests. Fallback if CI flakes: raise the constant once
   (or set `CK_HOOK_LATENCY_CEILING_MS` on the runner). Do not delete the test.
5. Env knob: only `CK_HOOK_LATENCY_CEILING_MS` (float). Runs and warm-ups are pinned constants
   (`MEDIAN_RUNS = 7`, `WARMUPS = 2`), not env knobs; the red case passes smaller values as arguments.

Alternatives considered:
- p95 instead of median: more sensitive but 7 samples make p95 equal the max, which is exactly the noisy-runner
  outlier we want to ignore. Rejected.
- Advisory only (warn): never fails, so nothing is protected; kept only as the documented fallback.
- Relative baseline (CE style, per-OS file, +20%): catches small drift, but needs a committed baselines file,
  a first-green-run recording step per OS and re-recording on every hook change. Too much machinery for B3
  ("cheap"). A possible follow-up.
- Bash-matching payload: realistic, but 2.4 s and handler-dependent; see Owner finding.

## Steps

### Step 1 - confirm constants (no file written)
The coordinator's numbers above stand. If the implementer re-measures and the noop median is above 400 ms on
the Pro, stop and report; the ceiling must stay at least 3x the CI-expected median.
Done when: `DEFAULT_CEILING_MS = 1500.0` is confirmed or a revised value is justified in the PR description.

### Step 2 - File: tests/hook_latency_probe.py (new, about 70 lines)
Starts with `from __future__ import annotations` (CI runs 3.9 on schedule). Constants only at module level,
no mutable state:
- `REPO_ROOT = Path(__file__).resolve().parents[1]`
- `DEFAULT_DISPATCH = REPO_ROOT / ".claude" / "hooks" / "dispatch.sh"` (the default path resolution; when
  `hooks_dir` is given, the dispatcher is `<hooks_dir>/dispatch.sh`)
- `DEFAULT_CEILING_MS = 1500.0`, `MEDIAN_RUNS = 7`, `WARMUPS = 2`
Functions:
- `noop_payload() -> str`.
- `child_env() -> dict`: `dict(os.environ, ECC_HOOK_PROFILE="standard")` with `CK_PAYLOAD` popped (same as
  `tests/test_dispatch_payload.py:31-32`), so a host-set payload variable cannot change the timed path.
- `time_dispatch_once(hooks_dir: Path | None = None) -> float` (ms): `subprocess.run(["bash", dispatch,
  "PreToolUse"], input=noop_payload(), capture_output=True, text=True, cwd=REPO_ROOT, env=child_env(),
  timeout=60)` timed with `time.perf_counter`. Raises `RuntimeError` on nonzero returncode so a broken
  dispatcher cannot look fast.
- `median_dispatch_ms(runs: int = MEDIAN_RUNS, warmups: int = WARMUPS, hooks_dir: Path | None = None) -> float`
  using `statistics.median`.
- `ceiling_ms(env: Mapping[str, str] | None = None) -> float`: reads `CK_HOOK_LATENCY_CEILING_MS`
  (default `DEFAULT_CEILING_MS`); non-numeric or non-positive raises `ValueError`, never a silent default.
- `verdict(median_ms: float, ceiling: float) -> str | None`: `None` when `median_ms <= ceiling`, else
  `hook latency: dispatch.sh PreToolUse median 412.3 ms exceeds ceiling 250.0 ms`.
Done when: the module imports; `ruff check` and `mypy` are clean on it.

### Step 3 - File: tests/test_hook_latency.py (new, about 90 lines, under 200)
Import style: bare module import `from hook_latency_probe import (...)`, the same style as
`tests/test_gate_proven_red.py:4` (tests/ is on sys.path under pytest rootdir conftest; implementer verifies by
looking at that line first). Also `from __future__ import annotations`. Every test `@pytest.mark.serial` where
it times a dispatcher; pure tests need no marker.
1. `test_dispatch_median_is_under_the_ceiling` (the CI gate, serial): `median = median_dispatch_ms()`;
   `assert verdict(median, ceiling_ms()) is None, verdict(median, ceiling_ms())`.
2. Red case A, pure: `verdict(50.0, 10.0)` is a non-empty string containing `exceeds ceiling`;
   `verdict(5.0, 10.0)` is `None`; `verdict(10.0, 10.0)` is `None` (equal is within budget).
3. Red case B, in-process (replaces the nested-pytest idea): with `monkeypatch.setenv(
   "CK_HOOK_LATENCY_CEILING_MS", "0.001")`, `ceiling_ms()` returns `0.001`, and `verdict(<any real median
   from time_dispatch_once()>, ceiling_ms())` is a non-None failure message. This shows the override reaches
   the gate's comparison and that the real dispatcher cannot beat a 0.001 ms ceiling. No subprocess pytest.
4. Red case C, real slowdown is seen (serial): copy `.claude/hooks` to `tmp_path / "hooks"` with
   `shutil.copytree`; edit the copied `dispatch.sh` with an exact Python string edit that keeps the shebang
   first: `first, rest = text.split("\n", 1)`; `path.write_text(first + "\nsleep 0.3\n" + rest)`; assert
   `"sleep 0.3" in path.read_text()` so a failed edit cannot give a false green. Then
   `median_dispatch_ms(runs=3, warmups=1, hooks_dir=tmp_path / "hooks") >= 250.0`. Assert ONLY that floor
   (0.3 s sleep, so at least 300 ms real; 250 leaves slack); do not assert anything about the default ceiling.
5. `test_bad_ceiling_values_are_rejected`: `ceiling_ms({"CK_HOOK_LATENCY_CEILING_MS": "abc"})`, `"0"` and
   `"-5"` each raise `ValueError`.
6. `test_a_broken_dispatcher_does_not_pass_as_fast` (serial): a copied hooks dir whose `dispatch.sh` is
   `exit 7` makes `time_dispatch_once(hooks_dir=...)` raise `RuntimeError`.
Done when: `python3 -m pytest tests/test_hook_latency.py -q` is green; with
`CK_HOOK_LATENCY_CEILING_MS=0.001` test 1 is red (see Validation).

### Step 4 - File: changelog.d/ce-hook-latency.md (new)
One line: CI now fails when the median of `dispatch.sh PreToolUse` on a noop payload (7 runs, 2 warm-ups)
exceeds 1500 ms (measured about 290 ms locally); override with `CK_HOOK_LATENCY_CEILING_MS`. Read an existing
fragment in `changelog.d/` first and copy its format.
Done when: the file exists in the repo's fragment style.

### Step 5 - generated docs
No generated-doc change expected: the change adds test files and a changelog fragment, not hooks, agents or
commands, so hook/component counts in README/HOOKS/INDEX.md do not move. Run
`python3 scripts/gen-docs.py --check`; if it fails, STOP and report to the coordinator (do not regenerate and
do not edit the frozen Files: list).
Done when: gen-docs, gen-registry and gen-plan-index `--check` are clean.

## Testing strategy

- CI gate: test 1, in the existing serial pass on macOS part 1 and the coverage job.
- Can-fail proof: A (arithmetic), B (env override changes the verdict, in-process), C (a slowed dispatcher is
  measured), plus test 6 (a dead dispatcher is not "fast"). One manual mutation during implementation: add
  `sleep 2` to the real `dispatch.sh`, confirm test 1 goes red, then revert and do not commit it.
- `tests/gate_red_cases.py` is not touched: it lists blocking hooks needing a red proof; no hook is added.

## Validation commands

```
python3 -m pytest tests/test_hook_latency.py -q
CK_HOOK_LATENCY_CEILING_MS=0.001 python3 -m pytest tests/test_hook_latency.py::test_dispatch_median_is_under_the_ceiling -q   # must FAIL
python3 -m pytest tests/test_ci_parallel_suite.py tests/test_ci_job_layout.py -q
ruff check tests/hook_latency_probe.py tests/test_hook_latency.py
mypy tests/hook_latency_probe.py tests/test_hook_latency.py   # or plain `mypy` if the repo config scopes it
python3 scripts/gen-docs.py --check
```

## Rollback

Delete the three files. Nothing else references them.

## Done when

- `tests/test_hook_latency.py` green; test 1 red under the 0.001 ms override; red C passes; red B passes.
- `test_ci_parallel_suite` and `test_ci_job_layout` still green (no third pytest command in ci.yml).
- Probe under 300 lines, test under 200; ruff and mypy clean; gen-docs check clean; changelog fragment present.

## Risks

- Runner noise: 1500 ms is about 5x the Pro median; CI macOS expected 600-900 ms. If it flakes, raise the one
  constant once and record why; do not delete the test. UNVERIFIED: real CI-runner figure until the first run.
- Timing test in the parallel pass would flake: it is `serial`, so `-m "not serial" -n auto` skips it.
- Added serial time: the gate runs 9 dispatches (about 3 s); red C runs 4 slowed ones (about 2.5 s); acceptable.
- Red C needs the sibling `dispatch_resolve.py` and registry in the copy, hence copying the whole hooks dir.
- Python 3.9: `from __future__ import annotations` in both files; no `X | Y` at runtime.
- Dispatcher writes to `hooks.log` under the repo during runs; harmless, same as `test_dispatch_payload.py`.
- Collision files (dispatch-registry.json, gate_red_cases.py, UNWIRED, lint-baseline.json, README/HOOKS counts,
  INDEX.md): none touched.
- UNVERIFIED: the `tests/test_gate_proven_red.py:4` import style (stated by the coordinator, not re-read), and
  mypy scope for `tests/` in this repo.
- Out of scope: per-handler latency (CE's pre_bash/pre_edit rows).

## Owner finding (not a gate)

A real Bash PreToolUse (`ls`) costs about 2.4 s median (2.6 s max) through `dispatch.sh` on the Pro, 8x the
dispatcher floor. That is the real "hooks must be fast" exposure: every Bash call pays it. It is not gated here
(handler-dependent, would need re-pinning per hook PR). Suggested follow-up: profile it with the
`hook-profiling` skill and, if the owner wants, add a second ceiling for a Bash payload once it is reduced.

## Owner decisions

None required. Optional: schedule the Bash-path profiling follow-up.
