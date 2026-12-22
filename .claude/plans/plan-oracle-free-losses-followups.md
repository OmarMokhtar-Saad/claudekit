# Plan: show oracle free losses in `ck queue oracle`; share the oracle test helpers

Status: APPROVED

Date: 2026-12-22 | Requested by: owner ("finish all now in parallel"), the two follow-ups deferred by
`plan-oracle-suspended-free` (commit 4fdef186).

Tier: 3 (src change in the queue report)

Files: `src/claudekit/queue/oracle_report.py`, `tests/queue_flow/test_oracle_report.py`, `tests/queue_flow/helpers/oracle_rig.py`, `tests/queue_flow/test_oracle_suspended.py`, `tests/queue_flow/test_oracle_run.py`, `tests/queue_flow/test_oracle_idle.py`, `changelog.d/oracle-free-losses-report.md`

## Problem

1. 4fdef186 added `OracleEntry.free_losses` (runs re-run free because the Pro slept or was
   unreachable), but `ck queue oracle` never shows it. An owner reading the counter cannot tell that a
   pending entry has been re-run three times, nor why an entry ended `unresolved` beyond the note.
2. `finish` (test_oracle_run.py:8-10, test_oracle_suspended.py:9-11), `add_ready` and
   `running_status` (test_oracle_idle.py:10-23, test_oracle_suspended.py:14-23) are copied between
   test modules (G-040: one helper for repeated checks; shared test setup in a helpers folder).

## Goals

1. `Report` gains `free_losses: int` = sum of `free_losses` over the counted window's entries
   (`mine` in `summarize`, oracle_report.py:81). `render` prints `free re-runs <n>` on the `ci` line's
   next line only when n > 0 (no change to output when nothing slept).
2. Each `unresolved_rows` row gains `"free_losses": e.free_losses`; `render` appends
   ` (free re-runs <n>)` to the `unresolved <parent>: <reason>` line when n > 0.
3. JSON (`--json`, `as_dict`) gains the two keys; additive only. Consumers checked: only
   `cli/queue/oracle.py:66` prints it, and `cli/queue/oracle_write.py:59-61` passes `as_dict` on,
   where oracle_store.py:117-120 picks only named keys, so the extra keys are ignored. No other code
   parses it.

## Agreed rules checked

`ck decide match "oracle report display test helpers refactor"` returned G-041 (Allure stories, Java
API tests: not applicable) and G-034 (games tests: not applicable). Also checked: G-040 (one helper
for repeated checks, shared test setup in a helpers folder) is what Goal 4 does; G-035 (full suites
one at a time) holds because this plan runs targeted tests only; G-001/G-004 (no merging or pushing
main) hold because it ships only through `ck ship`.
4. `finish`, `add_ready`, `running_status`, `suspend`, `lose` live once in
   `tests/queue_flow/helpers/oracle_rig.py`; the three test modules import them. Behaviour of every
   test unchanged. `test_oracle_confirm.py`'s `finish` is NOT moved: it finishes the `running` entry,
   not `entry(rig)`, so it is a different helper.

## Steps

### Step 1: tests first
- `test_oracle_report.py`: add `test_free_losses_are_reported`: a journal built with that module's
  own local `ent` (test_oracle_report.py:17-20, dated inside its `since` window; NOT the rig's `ent`,
  whose 2020 date oracle_report.py:81 filters out) with one `pending` entry `free_losses=2`, one
  `unresolved` entry `free_losses=3, note="free_loss_cap", tries=["lost"]*3`, and one entry dated
  before `since` with `free_losses=4`; assert `summarize(...).free_losses == 5` (proves the sum uses
  the window `mine`, not `journal.entries`), `as_dict` carries both keys, `render` contains
  `free re-runs 5` and `unresolved <parent>: free_loss_cap (free re-runs 3)`. This test must fail on
  4fdef186.
- Add `test_no_free_losses_no_line`: a journal with one `unresolved` entry `free_losses=0`
  (local `ent`, in window); assert `render` contains no `free re-runs` text at all (guards the
  n > 0 rule on both lines). It passes on 4fdef186 too; it is a regression guard, not a red test.
- Move the helpers into oracle_rig.py (append after `ent`; it needs `make_entry` already imported);
  delete the local copies and import from the rig. oracle_rig.py stays under 200 lines (153 + ~25).

### Step 2: code (oracle_report.py)
- `Report`: add `free_losses: int = 0` as the last field; `summarize` passes
  `free_losses=sum(e.free_losses for e in mine)` by keyword.
- `_rows(..., "unresolved")`: add `"free_losses": e.free_losses`.
- `render`: after the `ci failed` line, `if r.free_losses: lines.append(f"free re-runs {r.free_losses}")`;
  the unresolved line becomes `f"unresolved {x['parent']}: {x['reason']}" + (f" (free re-runs {n})" if n else "")`.

### Step 3: changelog
`changelog.d/oracle-free-losses-report.md`:
```
### Changed
- `ck queue oracle` shows how many oracle runs were re-run free because the Pro slept or was
  unreachable (`free re-runs`, and per unresolved entry); `--json` gains `free_losses` keys.
```

## Testing Strategy
Targeted only (no full suite here; the main session's receipt runs it):
`/Users/omarmokhtar/Library/Python/3.9/bin/pytest -q -p no:cacheprovider tests/queue_flow/test_oracle*.py tests/queue_flow/test_dispatch_cli_oracle.py tests/queue_flow/test_dispatch_oracle.py`
plus `ruff check` and `mypy src/claudekit/queue/oracle_report.py`.

## Rollback Plan
Revert the commit. No journal or config format change (the report is computed, not stored).

## Risk Assessment
Low. Additive report field with a default; the helper move is mechanical and proved by the same tests
passing. Risk: a test module shadowing a moved name — caught by ruff (F811) and pytest.

## Done-when
Step 1 tests fail first then pass; all targeted tests green; ruff + mypy clean; one conventional
commit.
