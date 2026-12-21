# Plan: load-aware hook latency ceiling

Tier: 2 (test-only, 3 files, no security/schema surface)

## Problem
tests/test_hook_latency.py::test_tool_dispatch_median_is_under_the_ceiling asserts the
median against a fixed ceiling (Bash 4550 ms, Edit 5700 ms). Under parallel suite load
(load avg ~200) it measured 5674 and 7908 ms and failed, though the hook is unchanged.

## Design
New pure helper `load_scaled_ceiling(base, load, cores)` returning `(ceiling, note)`:
- load <= cores (or cores < 1): factor 1.0, ceiling == base exactly (quiet machine, real slowdowns still fail).
- load > cores: factor = min(load / cores, LOAD_FACTOR_CAP) with cap 4.0; ceiling = base * factor.
- note is "" when unscaled, else "load-widened ceiling: base X ms x Y (load L on C cores, cap 4.0)".
No skip: the cap keeps a genuine regression (>4x) failing even under extreme load.
Only the load-aware test uses it; `ceiling_ms` and the env-override test are untouched.
The ceiling logic in tests/hook_latency_probe.py is not changed (shared module stays as is).

## Files:
- tests/hook_latency_load.py (new, helper; not a test module)
- tests/test_hook_latency_load.py (new, unit tests)
- tests/test_hook_latency.py (edit the per-tool test at :100-108 to use the helper; failure message includes the note)

## Steps
1. Add helper with a thin wrapper `current_ceiling(base)` reading os.getloadavg()[0] and os.cpu_count().
2. Unit tests: quiet (load<=cores) == base; load==cores == base; high load widened proportionally; extreme load capped at 4x; note names load, cores, factor; cores=0 safe.
3. Wire the per-tool test to the helper; the assert message includes the note.

## Test
/Users/omarmokhtar/.local/ck-queue/venv/bin/python -m pytest -q -p no:cacheprovider tests/test_hook_latency.py tests/test_hook_latency_load.py

Mutation: make the helper ignore the load check (always factor 1, or always scaled) and
confirm the quiet/high tests fail. Lint: ruff check + ruff format --check on the three files.

## Revisions after review
- base = ceiling_ms(tool=tool), so the CK_HOOK_LATENCY_CEILING_MS override still sets the base (and is widened under load like the default).
- Load is read before and after the median measurement; the larger value feeds current_ceiling(base, load).

## Agreed rules checked
G-040 (source files <300 lines, test files <200, helper split from tests): satisfied; helper in its own file, tests split by job. Other global rules (G-036, G-041, G-046, G-034) do not apply.

## Rollback
Delete tests/hook_latency_load.py and tests/test_hook_latency_load.py; `git checkout` tests/test_hook_latency.py.
