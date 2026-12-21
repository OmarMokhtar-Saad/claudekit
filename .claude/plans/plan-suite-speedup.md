# Plan: cut the claudekit full-suite wall time (about 58 min) without dropping coverage

Status: round-2 revision (2026-12-21) after the second review findings; ready for /review.
Next step: step 1 (measure on the Pro; heading `### Step 1`). Phase 1 = steps 1-5 and 7. There
is no conditional step: a result that does not fit ends phase 1 at a defined stop (see
`## Stop rules`), never in a replan of the file list.
Tier: 3 (it changes what the merge gate runs: `src/claudekit/queue/runner_work.py` is the
runner that decides red/green for every batch; not security code, but a gate).
Author context: read-only exploration; NO shell tool was available in this spawn, so no
`--durations` output exists yet. Every number below is cited to a file:line or marked
ESTIMATE / UNVERIFIED. Step 1 replaces the estimates with measurements.

Files:
- pyproject.toml
- src/claudekit/queue/runner_config.py
- src/claudekit/queue/runner_work.py
- src/claudekit/queue/runner_passes.py
- tests/queue_flow/test_runner_suite_passes.py
- tests/queue_flow/test_runner_suite_parse.py
- tests/queue_flow/test_suite_marker_partition.py
- tests/queue_flow/test_runner_config_suite_workers.py
- tests/queue_flow/helpers/runner_fakes.py
- tests/test_reflection_ledger.py
- docs/queue-flow/TIMINGS.md
- docs/queue-flow/INSTALL.md
- changelog.d/suite-speedup.md

(`runner_passes.py` and the four `tests/queue_flow/test_*` files are new. Nothing else is
written. A test that fails only under xdist and lives in a file not named here is NOT fixed by
this plan; see `## Stop rules`.)

## Phase 0 precheck

Ownership/data model: the suite is run by one runner process per batch on the Pro. The runner
spawns exactly one `python -m pytest <suite_paths> -q -rfE -p no:cacheprovider` and takes its exit
code (`src/claudekit/queue/runner_work.py:143-146`, `:157`, `:160-162`), then parses `FAILED|ERROR`
lines from the log (`runner_work.py:26`, `:99-112`). The value of this plan sits in that one
function plus the config that feeds it (`runner_config.py:15`, `:40`, `:126`), NOT in the tests.
CI already solved the same problem: it runs `-m "not serial" -n auto --dist loadfile`, then
`-m serial` (`.github/workflows/ci.yml:62-67`, `:97-101`, `:163-176`), and a test pins that shape
(`tests/test_ci_parallel_suite.py:48-73`). The queue gate never adopted it. So the files
that carry the value are the runner, not the tests; the model covers them.

Prior searches: the prior-rejection search (`review-record.py rejections search` and
`knowledge-ledger.py search`, keywords "suite xdist parallel runner") found no prior rejection or
ledger hit in `.claude/reviews`. A miss is unknown, not evidence of safety; the reviewer re-checks.

## Goals and non-goals

Goals: (1) the queue gate runs the same tests in about a quarter of today's wall time, by running
CI's two-pass xdist recipe behind the config key `suite_workers`; (2) no test is skipped or
dropped, proved by per-pass counts; (3) default off, so landing the code changes nothing until
the owner sets the key after the stability gate.
Non-goals: changing WHICH tests the gate runs (no fast tier); fixing the `tests` shadowing;
changing `seed_suite_s` or the batch cap; fixing xdist-only failures in files outside `Files:`
(stop rule 2); multi-machine sharding (see `## Alternatives`).

## Overview: where the time goes (evidence)

| Fact | Source |
|------|--------|
| Full suite median 3467 s; runs 3467 / 3566 / 2936 s, 15299-15300 passed, serial, one at a time on the Pro | `docs/queue-flow/TIMINGS.md:6-12` |
| Mean cost per test = 3467 / 15300 = 0.23 s. That is process-spawn cost, not computation: there are 4734 `def test_` and about 15300 cases, with 606 `parametrize` lines in 212 files | Grep counts (`def test_` 4734; parametrize 606) |
| 499 `subprocess.run/Popen/check_*` call sites in 213 test files; 139 `install.sh` mentions in 49 files (installer, hook, CLI runs) | Grep counts over `tests/test_*.py` |
| Biggest subprocess users (call sites): test_cli 13, test_install 12, test_worktree_manager 11, test_day_one_blockers 11, test_reflection_ledger 8, test_adapt 6, test_concurrency_guard 19 | Grep counts |
| NO wheel build: `test_packaging.py` states the real build is CI `package-smoke` (`tests/test_packaging.py:5`, `:91`) | file |
| Sleeps are tiny and mostly inside child processes (0.01-6 s; about 30 sites in 20 files); at most tens of seconds in total, not minutes | Grep `sleep\(` over tests |
| Session/module-scoped fixtures: only 13 across 9 files; install-style setup is per test | Grep `scope=` count |
| The serial (timing-bound) set is small: 17 `@pytest.mark.serial` sites / 5 module-level marks (hook_latency, install_signals, install_signals_window, install_lock_identity(_env), loop_detect_audit, memory_budget_audit, read_dedupe_audit_race, validator_linear_patterns, security_hardening, eval_cassettes_fresh) | Grep `mark.serial` |
| CI already runs the suite with xdist on macOS (`-n auto --dist loadfile`) split in 2 matrix parts, plus a serial pass. That is evidence, NOT proof, that the whole suite is xdist-safe: each CI part sees half the files (see Stability gate) | `ci.yml:57-67` |
| `pytest-xdist==3.8.0` and `execnet==2.1.2` are already hash-pinned for CI | `tests/requirements.txt:128,155` |
| `pyproject` dev extra lacks `pytest-xdist`; there is no `[tool.pytest.ini_options]` at all; the `serial` marker is registered in `tests/conftest.py:35-36` | `pyproject.toml:37`, Grep |
| No `pytest_collection_modifyitems` hook in any conftest, so `-m serial` and `-m "not serial"` partition the collected set (step 2 pins this in a test) | Grep over `conftest.py` files |
| Two known load-sensitive failures: nested pytest hits its 120 s `subprocess` timeout; `install.sh` runs past a 30 s limit | `TIMINGS.md:25-36`, `tests/test_reflection_ledger.py:568` |

Reading: the suite is a long tail of thousands of 0.1-1 s subprocess cases, executed on ONE core
(plain `pytest` is single process; the Pro has several idle cores). It is not dominated by a
few slow fixtures, so caching one fixture will not move the needle. The one lever that scales
with the shape of the problem is running the existing CI recipe in the queue runner. This
holds only if the per-file distribution is not dominated by one file (`--dist loadfile` makes the
largest file the floor). Step 1 measures that before anything else is claimed.

## Scope

In: queue runner runs the full suite as CI does (parallel pass + serial pass); measurement;
the one flake hardening named in step 4; docs and timing records.
Out (not decided here): fast-tier/full-tier split of what the gate runs (it skips tests, so it is
an owner decision and not planned); splitting a dominant test file (recorded as a finding at
the stop rule, follow-up plan); any new runtime dependency (none needed; xdist is a dev
dependency already in CI); the `tests` shadowing fix (decided below).

### Site-packages `tests` shadowing

`tests/` has no `__init__.py` (read: file does not exist) and the suite imports
`from tests.queue_flow.helpers...` (`tests/queue_flow/helpers/bisect_rig.py:11` and 14 more).
That only resolves when the repo root is on `sys.path` and no foreign `tests` package is found
first; a regular foreign package in site-packages beats our namespace-style `tests/` directory
(UNVERIFIED mechanism: I could not run python). The runner and CI both use `python -m pytest`
with cwd = repo root, which puts the root first, and that is why they work today.
Decision: NOT fixed in this plan. Adding `tests/__init__.py` changes pytest's module naming for
about 450 files and breaks `conftest.py:108` (`from _worktree_fixtures import ...`), which is a
separate Tier 3 change. This plan keeps `python -m pytest` and cwd = worktree (as
`runner_work.py:157` already does) and step 2 asserts it in a test. A follow-up plan is warranted.

## Prerequisites

- Pro runner python has `pytest-xdist` (and its pytest): owner action on the Pro,
  `! python3 -m pip install -r tests/requirements.txt` in the runner's environment (never
  `./install` on the Pro). Step 1 checks with `python3 -c "import xdist"`. FALLBACK: if that
  import fails, step 1 STOPS before any pytest run; the implementer reports "xdist missing on the
  Pro" and waits for the owner to install it (open question 3). The implementer never installs it.
- G-011: every run below executes on the Pro. G-035: full suites run ONE AT A TIME, never
  concurrent, never while the queue dispatcher runs a batch (pause landing: `land: 0` stays
  until step 7 ends). This revision plans SIX sequential full-suite runs: run 1 = step 1,
  runs 2-5 = step 7 hand runs, run 6 = step 7 through the queue with `land: 0`. Full suites stay
  strictly sequential even though six is many (G-035): `-n` workers are inside one suite, not a
  second suite, and nothing is run in parallel with another full suite to save time.

## Fixed values used by several steps

- Worker count: `W = max(2, P - 2)` where `P = sysctl -n hw.perflevel0.physicalcpu` (fallback
  `sysctl -n hw.physicalcpu` if the first key is absent), capped at 32 by the config range. Step 1
  computes it with `P=$(sysctl -n hw.perflevel0.physicalcpu || sysctl -n hw.physicalcpu); W=$(( P > 4 ? P - 2 : 2 ))`
  and writes the integer into `docs/queue-flow/TIMINGS.md` (step 5). Every command below that
  shows `$W` or `-n W` means: substitute the integer W (the shell variable in step 1, the recorded
  number afterwards). Step 7 and the owner's `suite_workers` config use that same recorded number.
  It is a formula, so the plan text needs no edit after step 1.
- Count method: `C_full`, `C_ns`, `C_s` are the integers parsed from the last line of
  `pytest tests/ -q -p no:cacheprovider --collect-only` (no `-m`), with `-m "not serial"` and
  with `-m serial`. The no-`-m` last line reads `Y tests collected in ..s`; the `-m` lines read
  `X/Y tests collected (Z deselected) in ..s`, and C = X for those. Required: `C_ns + C_s == C_full`.
- Run counts: for each pass, the last pytest line (`N passed, M failed, K skipped, ... in ..s`);
  `passed + failed + skipped + xfailed + xpassed + errors` of that pass must equal that pass's C
  (`deselected` excluded). Per-pass, not a range, and not a hard-coded 15300.

## Implementation steps

### Step 1. Measure on the Pro (no edits; run 1 of the stability gate)

Action: on the Pro, in a fresh worktree at the S13 tip, with the queue idle and `land: 0`:
```
python3 -c "import xdist,sys; print(xdist.__version__)"   # must print 3.8.0; failure = STOP (Prerequisites)
P=$(sysctl -n hw.perflevel0.physicalcpu || sysctl -n hw.physicalcpu); W=$(( P > 4 ? P - 2 : 2 )); echo "P=$P W=$W"
python3 -c "import json,os; p=os.path.expanduser('~/.claude/queue-runner/config.json'); print(json.load(open(p)).get('suite_timeout_s','default 1800'))"   # record the Pro's CURRENT suite_timeout_s (the rollback value)
python3 -m pytest tests/ -q -p no:cacheprovider --collect-only | tail -1
python3 -m pytest tests/ -q -p no:cacheprovider --collect-only -m "not serial" | tail -1
python3 -m pytest tests/ -q -p no:cacheprovider --collect-only -m serial | tail -1
python3 -m pytest tests/ -q -rfE -p no:cacheprovider -m "not serial" -n "$W" --dist loadfile --durations=60 2>&1 | tee <scratchpad>/pass1.log | tail -80
python3 -m pytest tests/ -q -rfE -p no:cacheprovider -m serial --durations=0 2>&1 | tee <scratchpad>/pass2.log | tail -40
```
(These are the runner's exact two passes with `--durations` added; `$W` is the integer computed
above. The step 1 logs are `pass1.log` and `pass2.log` in the scratchpad; the queue run in step 7
produces `suite.log`.) Step 1 also RECORDS the Pro's prior `suite_timeout_s` value (second
command; the config path is the one `runner_config.load(None)` reads) in `TIMINGS.md`; the
rollback restores that value.
Then the load-sensitivity audit (a narrow run, NOT a third full suite): take the test ids of the
60 slowest tests in pass1.log, run them once alone in one process
(`python3 -m pytest <ids> -q -p no:cacheprovider --durations=0`), and compare each id's
duration with its pass-1 (under 6-way load) duration. Report every id whose parallel duration is
more than 2x its alone duration AND at least 5 s longer. For each reported id: if it already sits
in `tests/test_reflection_ledger.py` it is handled by step 4; otherwise it is a finding for the
owner (stop rule 3), not an edit.
Record in `docs/queue-flow/TIMINGS.md` (step 5): W, `C_full`/`C_ns`/`C_s`, wall time of each
pass, the 60 slowest, the per-FILE total of the 10 heaviest files (the `loadfile` floor = the
largest file), and the load-sensitivity report.
Verify: both logs exist; `C_ns + C_s == C_full`; per-pass run counts equal the per-pass C
(Fixed values); 0 failed and 0 errors. Any mismatch in counts: STOP, coverage is not preserved
and the plan is void (stop rule 1). Any failed test: stop rule 2.
Expected saving: none (this is the evidence). If the largest file's pass-1 time is more than 40%
of pass-1 wall, record it in TIMINGS.md as a finding for a follow-up plan (stop rule 4); phase 1
continues.

### Step 2. Make the runner run the CI two-pass recipe (the big win)

Files: `src/claudekit/queue/runner_config.py`, `src/claudekit/queue/runner_work.py`,
`src/claudekit/queue/runner_passes.py` (new), `tests/queue_flow/helpers/runner_fakes.py`,
`tests/queue_flow/test_runner_suite_passes.py` (new), `tests/queue_flow/test_runner_suite_parse.py`
(new), `tests/queue_flow/test_suite_marker_partition.py` (new),
`tests/queue_flow/test_runner_config_suite_workers.py` (new). Every new file under 200 lines.

Change:
- `runner_config.py`: add int key `suite_workers`, range (0, 32), default 0, in `_INT_RANGES`
  (`:15`), the dataclass (`:40`) and the defaults dict (`:126`). 0 = today's single pass.
- NEW `runner_passes.py` (no import from `runner_work`, to avoid a cycle; no module-level
  mutable state; all deps passed in). Contents, exact:
  - `build_passes(python, targets, workers, single) -> List[List[str]]`. If `single` (the job kind
    is `failing`) or `workers == 0`: one argv, byte-identical to today's `_argv`
    (`[python,-m,pytest,*targets,-q,-rfE,-p,no:cacheprovider]`). Otherwise two argvs:
    pass 1 = that argv + `["-m","not serial","-n",str(workers),"--dist","loadfile"]`, pass 2 =
    that argv + `["-m","serial"]` (no `-n`, no `--dist`; the shape
    `tests/test_ci_parallel_suite.py:55-58` requires of CI's serial pass).
  - Constants (immutable): `PASS1_SHARE_PCT = 80`, `NO_TESTS = 5` (pytest exit "no tests collected").
  - `summary_count(text) -> Optional[int]`: from the last line of `text` that matches
    `\bin \d+(\.\d+)?s\b`, the sum of every `(\d+) (passed|failed|skipped|xfailed|xpassed|errors?)`
    on it; the line `no tests ran in 0.01s` gives 0; no such line gives `None`.
    `deselected` is not counted.
  - `read_segment_tail(path, start, end, limit) -> str`: the last `limit` bytes of bytes
    `[start, end)` of the file (`end=None` = EOF), decoded `utf-8`/`replace`; `""` on `OSError`.
  - `finalize_exit(codes, counts, fault_exit) -> int` (two-pass shape only; a single pass keeps
    today's raw exit, with no count parse at all). Per pass i, with `other` = the other pass:
    exit 5 -> 0 ONLY IF `counts[other]` is an int >= 1, else it stays 5; exit 0 or 1 with
    `counts[i]` of `None` or 0 -> `fault_exit` (the pass claims success or failure without having
    run a test, a corrupt gate); every other code is unchanged. The result is the first non-zero
    effective code in pass order. Hence (5,5) -> 5 (red), (5,0 with pass-2 count > 0) -> 0,
    (0,5 with pass-1 count > 0) -> 0, (1,5) -> 1, (5,1) -> 1.
  - `run_passes(argvs, env) -> PassResult` where `env` is a frozen dataclass
    `PassEnv(start, kill, renew, clock, sleep, cancelled, budget_s, renew_s, log_path, fault_exit,
    note)` (`start(argv)` spawns and returns the proc; `kill(proc)` is the worker's `_kill`;
    `renew()` returns the lease result; `log_path` is `suite.log`; `note(msg)` writes an alert line
    to the runner log) and `PassResult(exit, stop, offsets)` is a frozen dataclass with `stop` in
    `None | "cancel" | "timeout" | "lost"` and `offsets` = the byte offset of `suite.log` at each
    pass start (`os.stat` size, `0` if the file is absent).
- Loop shape of `run_passes` (the one deadline decision; one t0, one `last`, one per-pass cap):
  ```
  t0 = last = clock()                    # ONE t0 and ONE `last` for the whole run
  two = len(argvs) == 2
  cap1 = budget_s * PASS1_SHARE_PCT // 100   # pass 1 may use at most 80% of the budget (integer)
  codes, offsets, capped = [], [], False
  for i, argv in enumerate(argvs):
      stop = check(None)                 # gap / pre-run check: cancel, hard timeout, renew; no proc
      if stop: return PassResult(0, stop, offsets)    # pass 2 NOT spawned
      offsets.append(size_of(log_path))
      proc = start(argv)
      while True:
          code = proc.poll()
          if code is not None: break
          stop = check(proc)             # cancel, then hard timeout, then lease renew, as today
          if stop: return PassResult(0, stop, offsets)    # kill(proc) already called
          if two and i == 0 and (clock()-t0) >= cap1:     # pass 1 soft cap: xdist hang
              kill(proc); capped = True; code = -1; break  # pass 2 STILL runs, in the rest
          sleep(1)
      codes.append(code)
  ends = offsets[1:] + [None]            # segment i = bytes [offsets[i], ends[i]) of suite.log
  counts = [summary_count(read_segment_tail(log_path, offsets[i], ends[i], 65536))
            for i in range(len(codes))]
  if capped: codes[0], counts[0] = 1, 1  # the capped pass is red; its kill leaves no summary
  exit = finalize_exit(codes, counts, fault_exit) if two else codes[0]
  # when finalize_exit returns fault_exit: note("pass <i+1> exit <c> with <count> tests")
  return PassResult(exit, "timeout" if capped else None, offsets)
  ```
  (`stop = "timeout"` returned at the end wins over `exit` in the worker's mapping.)
  `check(proc)` is the body of today's loop (`runner_work.py:163-174`) in the same order:
  `cancelled()` -> kill -> "cancel"; `(clock()-t0) >= budget_s` -> kill -> "timeout"; then
  `(clock()-last) >= renew_s` -> `renew()`; a False renew -> kill -> "lost", else `last = now`.
  With `proc is None` nothing is killed. Consequences, all intended: pass 2 gets the REMAINING
  budget (`budget_s - (clock()-t0)`), not a fresh one; `last` carries over, so the lease is
  renewed on one cadence across both passes; a cancel, hard timeout or lost lease arriving during
  pass 1 or in the gap between the passes ends the run and pass 2 is never spawned; if pass 1
  exits red, pass 2 still runs (like `ci.yml:66` `!cancelled()`). PER-PASS CAP (decision): a hung
  pass 1 can use at most `0.8 x suite_timeout_s`; at the cap it is killed and recorded as a
  timeout (`stop = "timeout"` is returned at the end), but pass 2 is still spawned with the
  remaining 20% of the budget, so the serial pass is never starved and the report carries both
  passes. The cap is the fixed integer share `PASS1_SHARE_PCT = 80`, not a config key (one less
  knob); step 7's timeout formula guarantees 20% of the budget >= 1.5 x the measured pass-2 wall.
  If `start` raises `OSError` (e.g. spawning pass 2), it propagates to `Worker.run`'s fault
  handler (`runner_work.py:124-126`), exit 125, as today.
- `runner_work.py`: replace `_argv` (`:143-146`) with `_argvs(job)` that calls `build_passes`
  (`cfg.python`, targets = `job.tests` for `failing` else `cfg.suite_paths`, `cfg.suite_workers`,
  `single = job.kind == "failing"`). Rewrite `_execute` (`:154-175`) to keep `_keep_awake()`, call
  `run_passes` with a `PassEnv` built from `self.d` (`start` = `self.d.spawn(argv, job.worktree,
  self._env(), run_dir/"suite.log")` (the same `suite.log` file today's `_execute` passes); `kill = self._kill`; `renew` = `self.d.lock.renew(job.batch_id,
  job.nonce, cfg.lease_s)`; `budget_s = cfg.suite_timeout_s`; `renew_s = cfg.renew_s`), then map
  `stop` to today's outcomes: `"cancel"` -> `Outcome(EXIT_CANCEL, cancelled=True)`, `"timeout"`
  -> `Outcome(EXIT_TIMEOUT, timed_out=True)`, `"lost"` -> `Outcome(EXIT_LOST, lost=True)`, else
  `Outcome(result.exit)`; every `Outcome` also carries `offsets: Tuple[int, ...]` (new field,
  default `()`), and `PassEnv.note` = `lambda m: self.d.log.write("alert", "suite_pass",
  job.batch_id, m)`, `fault_exit = EXIT_FAULT`. `_kill` (`:177-188`) is unchanged;
  `_write_result` (`:190-201`) passes `out.offsets` to `failed_tests`. File stays about 225 lines
  (under the 300 shape limit); `runner_passes.py` about 140 lines.
- Log handling: no spawn change. VERIFIED: `real_spawn` opens the log with `open(logfile, "ab")`
  (`src/claudekit/cli/queue/runner.py:71`), so both passes append to the same `suite.log`. The
  TEST fake does not: `FakeSpawn.__call__` truncates with `logfile.write_text(self.suite_log)`
  (`tests/queue_flow/helpers/runner_fakes.py:102-103`). Change the fake to append
  (`with open(logfile, "a", encoding="utf-8") as fh: fh.write(text)`) and let `suite_log` also
  be a list consumed one entry per non-caffeinate spawn (a plain string keeps today's meaning for
  existing tests). Trap: the fake pops `self.queue` for EVERY spawn including `caffeinate`
  (`runner_fakes.py:97`), so a two-pass test enqueues `[caffeinate_proc, pass1_proc, pass2_proc]`.
- `failed_tests` (`runner_work.py:99-112`) changes signature to `failed_tests(log_path, offsets=())`.
  The line rule is unchanged: `_FAILED` is applied with `re.match` (line start), so xdist
  `[gw0] ... FAILED path::test` progress lines are ignored and the `-rfE` summary lines
  (`FAILED path::test - msg`, `ERROR path::test - msg`) are the source. DECISION (log tail): it
  currently reads only the last `TAIL_BYTES` = 2 MiB (`:23`) of one `suite.log`, so a big pass 2
  could push pass 1's summary out. Both passes append to the same `suite.log`, but `failed_tests`
  now parses PER PASS: with `offsets` non-empty it calls `read_segment_tail(path, offsets[i],
  offsets[i+1] or EOF, TAIL_BYTES)` for each pass i and concatenates the ids in pass order,
  de-duplicated, capped at `MAX_FAILED`. With `offsets == ()` (single pass, or old callers) it
  behaves exactly as today. Each pass keeps its own 2 MiB tail. The parse tests below pin this.

Tests. Fixtures: `rig.cfg` with `suite_workers = 6`, `suite_timeout_s = 60` (the config minimum),
`renew_s = 10`, `python = cfg.python`; clock advances 1 s per `sleep`. A `FakeProcess(pid, codes)`
returns `None` while codes remain then the code; `[None]*k + [c]` exits with `c` at the (k+1)-th
poll, i.e. at elapsed `k` seconds.

`test_runner_suite_passes.py` (every assertion value below is exact):
1. argv: with W = 6, the 2nd and 3rd spawn calls (1st is `caffeinate`) have argv
   `[py,-m,pytest,*suite_paths,-q,-rfE,-p,no:cacheprovider,-m,"not serial",-n,"6",--dist,loadfile]`
   and `[py,-m,pytest,*suite_paths,-q,-rfE,-p,no:cacheprovider,-m,serial]`; both `cwd == job.worktree`
   and `argv[:3] == [py,"-m","pytest"]` (the `tests` shadowing guard); total spawn calls == 3.
2. `suite_workers = 0`: spawn calls == 2 (caffeinate + one), argv == today's exact single argv
   (no `-m`).
3. `kind = "failing"` with workers 6: one pass, argv == `[py,-m,pytest,*job.tests,-q,-rfE,-p,no:cacheprovider]`, calls == 2.
4. Exit mapping (parametrized (p1, p2, count1, count2) -> result exit; the fake log, via
   `FakeSpawn.suite_log` as a list of two entries, ends each pass with a summary line such as
   `3 passed in 1.00s`, or `no tests ran in 0.01s` for count 0): (1,0)->1 and pass 2 IS spawned
   (calls == 3); (0,1)->1; (1,2)->1 (first non-zero); (3,0)->3; (0,0)->0; (5,0 with partner
   count > 0)->0; (0,5 with partner count > 0)->0; (5,5)->5 (both passes empty = red, never
   green); (5,0 with partner count 0, i.e. `no tests ran`)->125 (fault: a pass claims success
   without a test); (0,0 with count 0 in either pass)->125 with an alert line from `note`; (1,5)->1;
   (5,1)->1; and single pass (workers 0) exit 5 -> 5 (unchanged, no count parse).
5. Timeout in pass 1 (per-pass cap): pass 1 `[None]*200`, budget 60 s so cap1 = 48 s; the run
   kills pass 1 at elapsed 48, pass 2 STILL spawns (calls == 3) and exits `[0]`; result exit 124,
   `timed_out` True, `(pid, SIGTERM)` in `kill.calls`, and the pass-2 process was started after
   elapsed 48 (the serial pass is never starved).
6. Timeout in pass 2 gets the REMAINING budget: pass 1 `[None]*40 + [1]`, pass 2 `[None]*200`;
   exit 124 (timeout beats pass 1's 1), `timed_out` True, result `duration_s < 70` (a fresh
   60 s budget for pass 2 would give >= 100).
7. Timeout in the gap, a DIRECT `run_passes` unit test (no worker): `PassEnv` with a scripted
   `clock` returning `[0, 0, 61]` for t0, the pass-1 pre-run check, and the gap (pre-pass-2) check; `start`
   returns a process whose first `poll()` is 0; `budget_s = 60`; `PassResult.stop == "timeout"`,
   `start` called once (pass 2 never spawned), `kill` not called (there is no proc in the gap).
8. Cancel during pass 1: `cancelled = lambda: True`, pass 1 `[None]*5`; exit 143, `cancelled` True,
   calls == 2. Cancel in the gap: `cancelled = lambda: True`, pass 1 `[1]` (the poll returns the
   code before the cancel check); exit 143, `cancelled` True, calls == 2 (pass 1's red is
   superseded).
9. Lost lease: steal the lease before the run (as the existing lost-lease runner test does; grep
   `lost` in `tests/queue_flow/`) with pass 1 `[None]*15`: exit 126, `lost` True, lock not
   released, calls == 2. In the gap: pass 1 `[None]*10 + [0]` (exits at elapsed 10 == `renew_s`),
   lease stolen: exit 126, `lost` True, calls == 2.
10. Renew cadence carries over: wrap `lock.renew` with a counter; pass 1 `[None]*15 + [0]`, pass 2
    `[None]*10 + [0]`; `renew` called exactly 2 times (at elapsed 10 and 20). A restart at pass 2
    would give 1.

`test_runner_suite_parse.py` (`failed_tests`, exact fixture text written to a tmp log):
- Fixture A (xdist progress + summary + worker crash), lines in this order:
  `[gw0] [ 12%] FAILED tests/test_a.py::test_one`, `[gw1] [ 40%] PASSED tests/test_b.py::test_two`,
  `=========================== short test summary info ============================`,
  `FAILED tests/test_a.py::test_one - AssertionError: boom`,
  `ERROR tests/test_c.py::test_three - OSError: nope`,
  `FAILED tests/test_d.py::test_crash - worker 'gw2' crashed while running 'tests/test_d.py::test_crash'`.
  Expect `["tests/test_a.py::test_one", "tests/test_c.py::test_three", "tests/test_d.py::test_crash"]`
  (the `[gw0]` progress line contributes nothing; no duplicates).
- Fixture B (internal error): lines `INTERNALERROR> Traceback (most recent call last):` and
  `INTERNALERROR>   File "x.py", line 1, in y`. Expect `[]`, and the run-level exit still carries the
  failure (the pytest exit 3 maps to result exit 3 in test 4 above, so the gate is red with an
  empty `failed_tests`).
- Fixture C (two-pass log): pass-1 summary with `FAILED tests/test_a.py::test_one - x`, then pass-2
  output `FAILED tests/test_s.py::test_serial - y`. Expect both ids, in log order.
- Fixture D (big pass 2): pass-1 segment has `FAILED tests/test_a.py::test_one - x` in its summary;
  the pass-2 segment is more than `TAIL_BYTES` (2 MiB of filler lines, e.g. 40000 x 60-byte lines)
  and ends with its own summary `FAILED tests/test_s.py::test_serial - y`. With `offsets` =
  `(0, <byte offset where pass 2 starts>)`, `failed_tests(log, offsets)` returns BOTH ids; with
  `offsets == ()` (the old whole-file tail) it returns only the pass-2 id, which pins why the
  per-pass parse exists.
- If `runner_args.is_test_id` rejects any id above, change the fixture id to one it accepts
  (`runner_args.py:58`); the assertions stay "all ids listed, in order, no progress line".

`test_runner_config_suite_workers.py` (via `runner_config.load(<tmp json path>)`): no key ->
`suite_workers == 0`; values 0 and 32 accepted; -1 and 33 raise `ConfigError`; a non-integer
value (`"4"` or `true`) is rejected like the other `_INT_RANGES` keys; the parsed value reaches
`cfg.suite_workers`.

`test_suite_marker_partition.py` (static contract, no nested pytest): (a) `serial` is registered in
`tests/conftest.py` (`addinivalue_line("markers", "serial...")`); (b) no `conftest.py` under the
repo root or `tests/`, and no file in `pyproject.toml`, defines `pytest_collection_modifyitems`,
`pytest_deselected`, an `addopts` containing `-m`, or reads the marker via
`get_closest_marker("serial")`; so `-m serial` and `-m "not serial"` are exact complements by
pytest's own selection. The runtime equality `C_ns + C_s == C_full` is checked in steps 1 and 7
(Fixed values).

Verify: `python3 -m pytest tests/queue_flow -q` on the Pro (narrow; not the full suite), ruff,
mypy, `python3 scripts/gen-docs.py --check`, `python3 scripts/gen-plan-index.py --check`.
Expected saving: 58 min -> about 13-18 min wall (ESTIMATE: 4-5x on the parallelisable
~54-56 min of subprocess-bound work with W workers, plus an assumed 2-4 min serial pass; both
figures are replaced by step 1 numbers). About 40-45 min per batch.

### Step 3. Add `pytest-xdist` to the dev extra

File: `pyproject.toml:37` add `"pytest-xdist"`. Dev extra only; zero runtime dependency
stays (hard rule 8). It is already hash-pinned for CI (`tests/requirements.txt:155`).
Verify: `python3 -m pytest tests/test_packaging.py tests/test_ci_parallel_suite.py -q`.
Saving: none directly; it makes step 2 installable by `pip install -e .[dev]`.

### Step 4. Harden the known load-sensitive nested-pytest test (deterministic gate)

Why: parallel load is higher than today's single-process load; the two documented flakes are
exactly load-timeouts (`TIMINGS.md:25-36`). With batch cap B = 1 a flaky red costs a whole
suite rerun, and 2 of 3 G0 runs failed on it (`TIMINGS.md:8-10`), so the expected cost of the
flake is larger than any single sleep or fixture in the suite.
Change (file already in `Files:`):
- `tests/test_reflection_ledger.py:537` (`test_a_reflection_test_does_not_destroy_an_ambient_ledger_dir`,
  spawns a nested pytest, `:568` `timeout=120`): add `@pytest.mark.serial` and raise `timeout=120`
  to `timeout=300` (a ceiling, not an assertion: the test still asserts the same outcome). Pass 2
  runs it with no xdist workers alive from this suite, so it is not competing with 6 workers. It
  does NOT run on a quiet machine: the dispatcher and the owner's session still use CPU, which is
  why the ceiling is raised and not only the marker added. Coverage is unchanged (same pass shape,
  same assertion). Pre-check of the file (read at plan time): `grep -n serial
  tests/test_reflection_ledger.py` currently has NO match, so no `mark.serial` exists there yet,
  and `import pytest` is already present at line 23, so the decorator needs no new import.
  The implementer re-runs both greps before editing.
- `tests/test_install_signals_window.py` is already module-level serial (`:10`); no change.
- Serial-marker coverage: other load-sensitive tests that are unmarked are found by the step 1
  load-sensitivity report, not guessed. Any id it reports outside `test_reflection_ledger.py` is
  a stop-rule-3 finding.
Verify: `python3 -m pytest tests/test_reflection_ledger.py -q -m serial` runs exactly that 1 test;
`tests/test_ci_parallel_suite.py` still green.
Saving: removes the expected rerun (about S/(1-p) minus S). ESTIMATE only: with the G0 flake rate
(2/3 of runs) the expected rerun cost was 0.67 x 58 min per batch.

### Step 5. Record timings and the new config

Files: `docs/queue-flow/TIMINGS.md` (add the step 1 and step 7 measurements and per-pass rows, W,
the C counts, the load-sensitivity report), `docs/queue-flow/INSTALL.md` (document
`suite_workers`, the Pro `pytest-xdist` prerequisite, the stability gate, the new
`suite_timeout_s` rule), `changelog.d/suite-speedup.md` (one line, user-visible runner config).
Do NOT edit TIMINGS.md numbers by hand before steps 1 and 7 have output; paste the output.
Verify: `python3 scripts/gen-docs.py --check`; `ruff check` over touched paths.

## Stop rules (these replace the old conditional step 6)

Phase 1 ends in exactly one of two states, so the file list never has to grow after approval:
(A) all stability runs green with matching counts -> owner sets the config (step 7);
(B) a stop rule fires -> `suite_workers` stays 0 (landing the code changes nothing), the
implementer writes the finding into the final report, and the owner decides the follow-up plan.
1. Count mismatch (`C_ns + C_s != C_full`, or a pass's run count != its C): stop; coverage is not
   preserved.
2. A test fails in a parallel run: re-run only that test id alone, then run it in
   `-m serial` position. If it passes alone, it is an xdist-only isolation bug: the remedy is
   `@pytest.mark.serial` on that test (never lowering coverage, never skipping). If the test
   lives in `tests/test_reflection_ledger.py` it is covered by step 4; if it lives in ANY other
   file, that file is not in `Files:` and is out of scope: STOP, list the ids and files, and ask the
   owner to approve a plan amendment adding exactly those files. A test that also fails alone is a
   real regression, reported as such. EXPECTATION (stated so it is not a surprise): with an
   unproven 6-worker run over about 450 files, one or more xdist-only failures in files other than
   `tests/test_reflection_ledger.py` is a realistic outcome, not an edge case. Handling: phase 1
   ends in state B for that run, the code stays landed with `suite_workers = 0` (so the gate is
   unchanged and the landing is harmless), and the finding lists every failing id with its
   alone/serial result. The follow-up is an owner-approved amendment adding exactly those files
   (the fix is a `serial` mark each), after which the gate restarts from run 1 (open question 5).
3. A load-sensitivity finding (step 1 report) outside `tests/test_reflection_ledger.py`: reported,
   not edited, same stop.
4. One file above 40% of pass-1 wall: recorded in TIMINGS.md as a finding for a follow-up plan
   (split by job, `xdist_group`/`--dist loadgroup` only after proving no shared state; never
   `--dist load`). Not a step here; phase 1 continues.

### Step 7. Stability gate, then set the gate numbers

Stability gate (the condition for the owner to set `suite_workers > 0`): FIVE consecutive green
parallel runs on the Pro, sequentially (G-035), queue idle, each with matching counts (per-pass run
count == per-pass C, `C_ns + C_s == C_full`, and `C_full` identical across the five runs and equal
to step 1's `C_full` plus the tests this plan added, counted by `--collect-only` on the new files)
and 0 failed, 0 errors. WHY FIVE: a test that fails 20% of the time under xdist passes N runs in a
row with probability 0.8^N: 51% for N = 3 (a coin flip that a flaky gate gets switched on), 33% for
N = 5, still not zero but acceptable against a gate whose default is off and whose rollback is one
config key. Runs are sequential, so the cost is five suite walls (about 15-18 min each when it
works), not a parallel burst (G-035). Run 1 is step 1 (same two passes, same W). Runs 2-5 are hand
runs after steps 2-4 are merged, in a fresh worktree, one after the other, each parsed as above.
The commands are the exact argvs `build_passes` returns, printed by this one complete command (it
loads the Pro runner config, substitutes the integer W, and prints each argv shell-quoted):
```
python3 -c "import shlex,sys; from claudekit.queue import runner_config as rc, runner_passes as rp; c=rc.load(None); [print(shlex.join(a)) for a in rp.build_passes(c.python, list(c.suite_paths), int(sys.argv[1]), False)]" "$W"
```
(`rc.load(None)` reads `~/.claude/queue-runner/config.json`; `$W` is the integer from step 1; the
two printed lines are run one after the other, pass 1 then pass 2, each with `2>&1 | tee` to a
scratchpad log.) A red run resets the count: apply the stop rules, then restart from run 1 on the
fixed code (the plan allows at most two such restarts; a third is a stop and an owner question).
After five greens, the owner sets `suite_workers = $W` in the Pro runner config with `land: 0`
still set, and ONE batch is run through the queue (run 6) to prove the real runner path end to
end: `result.json` exit 0, `failed_tests` empty, `suite.log` holding both passes, counts as above.
Only then does the owner restore landing.
Then (owner action on the Pro config) set `suite_timeout_s`:
`suite_timeout_s = max(ceil(1.5 x slowest_of_the_five_green_total_walls / 60) * 60,
ceil(7.5 x slowest_pass2_wall / 60) * 60, 1800)` seconds, where a run's total wall is pass 1 +
pass 2 (one budget covers both passes). The first term is the general headroom: the floor 1800 is
the config default (`runner_config.py:126`); 1.5x covers the observed 21% run-to-run variance
(`TIMINGS.md:8-10`) plus a pass 2 that follows a red pass 1. The second term exists because of
the pass-1 cap in step 2 (`PASS1_SHARE_PCT = 80`): after a capped pass 1, pass 2 gets only 20% of
the budget, and 0.2 x `suite_timeout_s` must be at least 1.5 x the slowest measured pass-2 wall,
so `suite_timeout_s >= 7.5 x pass-2 wall`. Run `ck oracle` preflight after
(`oracle_preflight.py:53-61` checks `suite_timeout_s`).
`seed_suite_s` is NOT changed by this plan (open question 2): lowering it below 8 min changes the
batch cap B and the bisect rule (`TIMINGS.md:17-18`, `src/claudekit/queue/dispatch.py:228`, `:247`).

## Expected saving summary (all ESTIMATES until steps 1 and 7)

| Step | Win | Estimated minutes saved per batch | Evidence |
|------|-----|-----------------------------------|----------|
| 2 (+3) | Parallel pass + serial pass in the runner | about 40-45 (58 -> 13-18) | single process today (`runner_work.py:146`), CI already parallel (`ci.yml:64`) |
| 4 | Serial-mark the nested-pytest test, raise its ceiling | up to 0.67 x 58 expected reruns avoided (flake rate from 2 of 3 runs) | `TIMINGS.md:8-10, 25-31` |

Not a win, with evidence: sleeps (tens of seconds in total), wheel builds (none),
session-scoped fixture caching (13 `scope=` sites exist; the cost is spread across thousands of
subprocess cases). A fast-tier/full-tier split would also save time but changes what the gate
runs, so it is not planned here.

## Alternatives

| Option | Trade-off | Verdict |
|--------|-----------|---------|
| ONE pytest call with `-n W` for the whole suite, serial tests included (no second pass) | One exit code, one summary, no exit-5 or count logic. But xdist has no "run these tests alone, after all workers are done": timing-bound tests (`serial`) would run beside busy workers, which is exactly the load that makes them flake (`TIMINGS.md:25-36`). Pinning them to one worker with an `xdist_group` under `--dist loadgroup` still leaves the other workers running beside them | Rejected: cannot give serial tests a quiet machine; two passes is what CI does and what a test pins (`tests/test_ci_parallel_suite.py:48-73`) |
| `--dist loadgroup` (instead of `loadfile`) for the parallel pass | Finer balancing (groups chosen by `xdist_group` marks, not whole files) when one file dominates. But it needs marks across many files (all outside `Files:`) and proof of no shared state per group; `loadfile` is the shape CI already ran green | Rejected for now; stop rule 4 records the trigger (one file above 40% of pass-1 wall) and makes it a follow-up plan |
| Multi-machine sharding (split the suite across the Pro and the Air) | Could beat one machine's core count. But G-011 puts every run on the Pro, the Air is a different machine with its own drift (`~/IdeaProjects` is not synced), and the queue lease/lock model is single-runner | Rejected: a new distributed design, far outside this fix |
| Affected-tests-only (run only tests touched by the batch's diff) | Biggest possible saving, but it changes what the merge gate proves: a missed dependency edge is a silent hole in a gate whose job is to stop regressions. Owner decision, not a speed fix (see `## Scope`, fast/full split) | Rejected here; not planned |
| Two runner passes behind `suite_workers` (this plan) | Same tests, CI's recipe, default off, one config key to roll back; costs a small runner change, exit-5 and count logic, and a five-run stability gate | Chosen |

## Testing strategy

Narrow only for development (G-035): `python3 -m pytest tests/queue_flow -q` on the Pro for
step 2; `tests/test_ci_parallel_suite.py` and `tests/test_packaging.py` for step 3; the one
reflection test for step 4. Full suites are only the six sequential runs in steps 1 and 7 (run 1,
runs 2-5, run 6).
Behavioural: the runner tests drive the fake `spawn` and assert exact argv, exit combination
(including the count-based exit-5 rule and the fault case), the per-pass cap, and the timeout,
cancel and lost-lease paths during and between passes (cases 1-10 above; the gap timeout is a
direct `run_passes` unit test); the parse tests use literal xdist and INTERNALERROR lines plus a
pass-2 output larger than `TAIL_BYTES`; the config test pins the `suite_workers` default, bounds
and rejection.

## Validation commands

```
python3 -m pytest tests/queue_flow tests/test_ci_parallel_suite.py tests/test_packaging.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/gen-plan-index.py --check
```

## Rollback

`suite_workers` defaults to 0, so landing the code changes nothing until the Pro config sets it.
To roll back: set `suite_workers` to 0 in the Pro runner config (immediate, no code change),
restore the Pro's prior `suite_timeout_s` value recorded in step 1 (in `TIMINGS.md`) and leave
`seed_suite_s` as it is. Code rollback is `git revert` of
the step 2 commit. The step 4 change is independently revertable.

## Agreed rules checked

| Id | Touches? | How |
|----|----------|-----|
| G-011 (every hermes-next test runs on the Pro) | Applies in spirit (claudekit queue runs on the Pro) | all measurement and proof runs execute on the Pro |
| G-035 (full suites one at a time) | Applies | six full-suite runs (step 1, step 7 runs 2-5, queue run 6), strictly sequential, queue idle (`land: 0`); `-n` workers are inside one suite, not a second suite |
| G-036 (independent work runs in parallel) | Does not conflict | the suite runs are sequential by G-035; independent plan work may run in parallel |
| G-040 (shape rules: split over ~300/200 lines, lint enforces, no module-level mutable state) | Applies | `runner_work.py` about 225 lines, passes logic in `runner_passes.py` (about 140); all new test files under 200 lines, shared setup in `tests/queue_flow/helpers/runner_fakes.py`; no module-level mutable state (all deps via `PassEnv`) |
| G-034 (games tests in the Pro desktop app) | Does not apply (games rule; this is claudekit) | n/a |
| G-041, G-042 | Not touched (Allure / UI mock rules) | n/a |
| `ck decide match` | RUN by the main session for this plan: matched G-034, G-035, G-036, G-011. G-035 applies (rows above); G-034 does not; G-036 and G-011 as stated | prior-rejection search also run: no hits |

## Risk assessment

- Gate semantics change (Tier 3): the runner is the merge gate. Mitigation: default off, same
  tests (counts asserted in steps 1 and 7 per pass), same two-pass shape as CI which is already
  trusted, and pytest exit 5 is mapped to 0 only in the two-pass shape so an empty serial pass
  cannot turn the gate red while an empty parallel pass cannot hide a real failure in the other.
  Exit 5 becomes 0 only when the OTHER pass ran at least one test (parsed from its summary line);
  both passes empty stays red, and a pass that exits 0 or 1 with zero tests is a fault (125).
- Parallel flakiness: tests that share a fixed path, port, `HOME` or ledger could fail only under
  xdist. CI evidence is partial (2 matrix parts, each half the files). Mitigation: the 5-green
  stability gate (a 20% flake still slips five greens about 33% of the time; accepted because the
  default is off and rollback is one config key) plus the stop rules.
- xdist-only failures in files outside `Files:`: not fixed here (stop rule 2); phase 1 then ends in
  state B with the code landed and `suite_workers = 0`.
- Load: `-n W` raises load on the machine the owner uses. Mitigation: W leaves two cores free and is
  config, default off.
- `pytest-xdist` missing on the Pro runner env makes pass 1 exit with usage error 4 (a red, not a
  silent skip; pass 2 still runs; result exit 4). Step 1 checks the import first.
- Timeout: one shared `suite_timeout_s` budget covers both passes, set by the formula in step 7
  with a 1800 s floor and the pass-2 term (step 7). A hung pass 1 is killed at 80% of the budget
  (step 2 per-pass cap) so pass 2 still runs.
- UNVERIFIED: core count of the Pro, per-file time distribution, the mechanism of the `tests`
  shadowing. VERIFIED: `real_spawn` appends the log (`src/claudekit/cli/queue/runner.py:71`);
  the prior-rejection search found no hit (a miss is unknown, not safety).
- Variance: G0 runs span 2936-3566 s (`TIMINGS.md:8-10`), 21%; the stability gate's five runs
  and the timeout formula use the slowest of them.

## Code quality

Minimal diff, stdlib only, no new runtime dependency, one concern per commit (steps 2, 3, 4, 5
are four commits). Conventional commits.

## Open questions for the owner

1. Is it acceptable that the merge gate runs pass 1 (parallel, `-m "not serial"`) and pass 2
   (`-m serial`) instead of one serial pass? Same tests, CI's shape. Decision belongs to the owner.
2. Is a lower `seed_suite_s` (below 8 min, `TIMINGS.md:17`) wanted? It raises the batch cap B
   above 1 and turns bisecting on, which is a queue-behaviour change, not a speed fix. Default in
   this plan: leave `seed_suite_s` and B unchanged; decide B separately.
3. Install `pytest-xdist` into the Pro runner environment (owner action, dev dependency only)?
   Step 1 cannot start without it.
4. Fix the `tests` shadowing in a follow-up plan (`tests/__init__.py` plus conftest import change)?
5. What do you expect when the 6-worker run shows xdist-only failures in files other than
   `tests/test_reflection_ledger.py` (a realistic outcome, stop rule 2)? Default in this plan:
   phase 1 ends in state B (code landed, `suite_workers = 0`), the finding lists every id, and you
   approve a plan amendment adding exactly those files (one `serial` mark each) before the gate
   restarts from run 1. Alternative you may choose instead: approve now a standing amendment
   "add `serial` to any xdist-only failing test, in any file", at the cost of a wider Tier 3
   file list that the plan-gate would then bind.

## Amendment 1 (owner-approved 2026-12-21): load-safe signal test, gate restart

Finding: stability run 4 went RED in pass 2 (serial) on
`tests/test_install_signals_window.py::test_signal_after_success_releases_lock[HUP]`
(`proc.wait(timeout=30)` timeout). It passed 5/5 alone, even at load 139: load-sensitive, not xdist.
Cause: the BASH_ENV `echo` hook blocks with one `sleep 30`. A HUP that reaches the forked child
before exec can be lost there; bash then waits out the full 30 s before its `exit 129` trap runs,
which equals the test's 30 s wait.
Files: `tests/test_install_signals_window.py` (the hook sleeps in 0.1 s steps, so bash's trap runs
within one step). No other file changes; coverage unchanged (same ids, same assertions).
Verify: that file run 10 times under load, all green; then the stability gate restarts from run 1
(first of 2 allowed restarts, open question 5), five sequential runs, same parsing as step 7.
