# Plan: an oracle run lost to a sleeping or unreachable Pro is re-run free (bounded)

Status: APPROVED

Date: 2026-12-22 | Requested by: owner (12-22 question tool: "Oracle fix: YES"), follow-up to #245.

Tier: 3 (src change in the queue dispatcher)

Files: `src/claudekit/queue/oracle_types.py`, `src/claudekit/queue/oracle_hold.py`, `src/claudekit/queue/oracle_store.py`, `tests/queue_flow/test_oracle_suspended.py`, `tests/queue_flow/test_oracle_unreachable.py`, `tests/queue_flow/test_oracle_types.py`, `docs/queue-flow/DISPATCH.md`, `changelog.d/oracle-suspended-free.md`, `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`

## Round 1 fixes

- Same-tick restart (Blocker, all three): `Oracle._step` runs `poll` then `start_one` in one tick
  (oracle.py:43-45), and `_adopt` sets `running` and clears `note` (oracle_start.py:36). Production
  keeps that restart (a woken Pro should re-run at once, as after a charged loss today). Tests that
  assert the `pending` state right after the loss judge with `step(rig, allow_start=False)`, as
  test_oracle_confirm.py:16 does; the re-run is started by a separate plain `step(rig)`.
- The note does not last (Major): the durable record is the `free_losses` counter in the journal plus
  the `oracle_free_loss:<parent_id>` report line. `note = why` is kept only until the next start. When
  the bound is spent, the charged loss sets `note = "free_loss_cap"`; if that charge ends the entry
  `unresolved`, `oracle_report.py:62` shows `free_loss_cap` as the reason (no restart follows, so it
  stays). Goal 1, Scope and the DISPATCH text are corrected.
- Minors: typed `_lost`, one fixed `_free_loss` helper, `match=` on the type test, test 6 uses
  `OracleStore` directly (test_oracle_store.py:60-71), test 5 says how to reach `yielding`
  (test_oracle_idle.py:82-91), Validation names all three src files, and the changelog text and
  receipt command are written out.

## Problem

Since #242/#245 the dispatcher's `judge` (src/claudekit/queue/dispatch_reconcile.py:25-30) returns
`Verdict("lost", charge=False, why=...)` for losses that are not the run's fault:

- :53 no reply past `unreachable_cap_s` (Pro unreachable),
- :71 suite `done` with `result.suspended` ("Pro slept during the run"),
- :88 building batch that never started (not reached by the oracle: it calls `judge`, not `judge_building`).

Real batches honour `charge` (`_apply_lost`, dispatch_reconcile.py:108-115). The oracle does not:
`_apply` (oracle_hold.py:130-139) calls `_lost(deps, entry, ctx)` without the verdict, and `_lost`
(:122-127) always cancels and `_charge(entry, "lost", ...)`. So a Pro that sleeps during an oracle run
costs a try, and three sleeps end the entry `unresolved`, which blocks the G1 counter's PASS for a
reason that says nothing about the code. `tests/queue_flow/test_oracle_unreachable.py:21` pins the
charged behaviour at the cap today.

## Goals

1. An uncharged `lost` verdict puts a `running` oracle entry back to `pending` with no `tries` entry,
   `free_losses += 1`, and a `ctx.notes` line `oracle_free_loss:<parent_id>`. `entry.note = verdict.why
   or "Pro unreachable"` until the next start clears it (`_adopt`); the durable record is `free_losses`.
2. Free losses are bounded: after `MAX_FREE_LOSSES = 3` free losses on one entry, the next uncharged
   loss sets `note = "free_loss_cap"` and is charged as `"lost"` (normal `_charge` path, so `MAX_TRIES`
   still ends it `unresolved`, and the report shows `free_loss_cap` as its reason).
   This stops an always-sleeping or always-unreachable Pro from looping one entry forever.
3. Charged losses (`suite.state == "lost"`, nonce mismatch, lease expired, `infra_fault`) behave
   exactly as today.
4. `yielding` entries keep today's path (pending, free) whatever the verdict says.

## Overview (design precheck)

Decision: Option 1 (honour `verdict.charge` for every uncharged loss), not Option 2 (suspended only).
Reason: the unreachable-cap loss is the same class (the Pro, not the code) and dispatch already treats
it free; treating the oracle differently would keep two rules for one fact. The bound in Goal 2 is the
price of Option 1: dispatch is bounded by a human watching real PRs; the oracle runs unattended at idle.

Counter: a new `free_losses: int = 0` field on `OracleEntry`. Not `yields` (that counts real-work
yields, shown in `ck queue oracle`, a different fact) and not `stuck` (reset on every adopt by
`oracle_start._consume`, so it would never reach the bound across runs). `free_losses` is reset only by
`OracleStore.retry` (oracle_store.py:99-113), which reuses the entry and already clears `tries`/`note`
for an `unresolved` entry: it must also set `free_losses = 0`, or a retried entry would get no free
re-runs. `restart` (:91-97) only appends a row and moves `since`; entries are untouched, no change.

The cancel stays: on a free loss we still call `_cancel(deps, entry.run_id)` (best effort, swallows
`ProUnreachable`), same as a charged loss, so a Pro that wakes does not keep running a dead run id.

## Scope

In: oracle hold stage only. Out: dispatch, bisect, runner (done in #242/#245); `ck queue oracle`
display of `free_losses` (it is in the journal JSON and the report line; a column is a later
choice); the 10 s hook residual (owner accepted).

## Agreed rules checked

- G-001/G-004: merge only through `ck ship` (claudekit trunk queue); nobody pushes main.
- G-011/G-035: receipt suite runs on the Pro, one at a time (`ck-bg`).
- G-016/G-017: approved plan is built by plan-implementer, at most 3 steps / 5 files per brief.
- G-040: no module-level mutable state (new constant is an int); files stay under 300 lines
  (oracle_hold.py is 149, oracle_types.py 151); test files under 200.

## Step 1: tests first (must fail on a3fdcf20)

New `tests/queue_flow/test_oracle_suspended.py` (rig: `tests/queue_flow/helpers/oracle_rig.py`
`make`/`step`/`entry`; fake: `rig.pro.finish(run_id, nonce, sha, exit_code, **flags)` in
`helpers/oracle_fakes.py:102-108`):

Rule for every test below: the tick that judges a loss and then asserts `pending` or `note` is
`step(rig, allow_start=False)` (as test_oracle_confirm.py:16); a re-run is started by a following
plain `step(rig)`. "Suspended finish" = `finish(rig, 1, suspended=True)`. The new file defines its
own `finish`, `add_ready` and `running_status`, copied from test_oracle_run.py:8-10 and
test_oracle_idle.py:10-23 (module-local helpers today; moving every copy into helpers/oracle_rig.py
is a follow-up, not this plan). Notes: `report = step(...)`, then `... in report.notes`
(oracle_rig.py:98-102, as test_oracle_confirm.py:44).

1. `test_suspended_run_requeues_free`: `step(rig)` → running; suspended finish;
   `step(rig, allow_start=False)` → `state == "pending"`, `tries == []`, `free_losses == 1`,
   `note == "Pro slept during the run"`, `("cancel", (run_id,))` in `rig.pro.inner.calls`, and
   `f"oracle_free_loss:{PARENT}"` in `report.notes`.
2. `test_suspended_rerun_then_match`: as test 1, then `step(rig)` → `running`, `note == ""`,
   `len(rig.pro.started) == 2`, `free_losses == 1` (counter outlives the restart); `finish(rig, 0)`;
   `step(rig)` → `state == "match"`, `tries == []`.
3. `test_free_losses_are_bounded`: 3 rounds of (`step(rig)`, suspended finish,
   `step(rig, allow_start=False)`) → `free_losses == 3`, `tries == []`; a 4th round →
   `tries == ["lost"]`, `free_losses == 3`, `state == "pending"`, `note == "free_loss_cap"`.
   Then 2 more charged losses (suite `state: "lost"` via `rig.pro.set_status`, as
   test_oracle_run.py:60-68) end it `unresolved` with `len(tries) == 3`.
4. `test_charged_loss_unchanged`: suite `state: "lost"` with `step(rig, allow_start=False)` →
   `tries == ["lost"]`, `free_losses == 0` (Goal 3).
5. `test_yielding_entry_ignores_charge`: reach `yielding` with the sequence in
   test_oracle_idle.py:82-87 (`step`, `running_status(rig)`, `add_ready(rig)`, `step`); then suspended
   finish and `step(rig, allow_start=False)` → `state == "pending"`, `tries == []`, `free_losses == 0`.
6. `test_retry_resets_free_losses` (store only, no rig): `OracleStore(tmp_path / "oracle")`,
   `ensure`, append `ent(1, state="unresolved", tries=["lost"] * 3, free_losses=3)` (helper in
   helpers/oracle_rig.py:124), `save`; `retry(repo, parent_id, now, "owner")` is True; reloaded entry
   has `state == "pending"`, `tries == []`, `free_losses == 0`. Setup copied from
   test_oracle_store.py:58-71.

Edit `tests/queue_flow/test_oracle_unreachable.py`: line 20 becomes `step(rig, allow_start=False)`;
line 21 asserts `(entry(rig).state, entry(rig).tries, entry(rig).free_losses) == ("pending", [], 1)`
and `entry(rig).note == "Pro unreachable"`.

Edit `tests/queue_flow/test_oracle_types.py`: round-trip of an entry with `free_losses=2`; a journal
dict without `free_losses` loads with 0 (old journals); `free_losses="x"` raises
`pytest.raises(ValueError, match="bad type for free_losses")` (`_check`, oracle_types.py:128-130;
before Step 2 it raises "unknown field free_losses", so the test fails first).

Run: `/Users/omarmokhtar/Library/Python/3.9/bin/pytest tests/queue_flow/test_oracle_suspended.py tests/queue_flow/test_oracle_unreachable.py tests/queue_flow/test_oracle_types.py -q`
→ expect failures (AttributeError `free_losses`, charged tries).

## Step 2: code

`src/claudekit/queue/oracle_types.py`:
- add `MAX_FREE_LOSSES = 3` beside `MAX_TRIES`;
- add `free_losses: int = 0` to `OracleEntry` (after `stuck`);
- add `"free_losses"` to `_INT`.

`src/claudekit/queue/oracle_hold.py`:
- `_lost(deps, entry, verdict, ctx)`:
  ```python
  def _free_loss(entry: OracleEntry, verdict: Verdict, ctx: Ctx) -> bool:
      """An uncharged loss requeues free while the bound lasts; True when it did."""
      if verdict.charge:
          return False
      if entry.free_losses >= MAX_FREE_LOSSES:
          entry.note = "free_loss_cap"
          return False
      entry.free_losses += 1
      entry.state, entry.cancel_sent_at = "pending", None
      entry.note = verdict.why or "Pro unreachable"
      ctx.notes.append(f"oracle_free_loss:{entry.parent_id}")
      return True


  def _lost(deps: OracleDeps, entry: OracleEntry, verdict: Verdict, ctx: Ctx) -> None:
      if entry.state == "yielding":
          entry.state, entry.cancel_sent_at = "pending", None
          return
      _cancel(deps, entry.run_id)
      if not _free_loss(entry, verdict, ctx):
          _charge(entry, "lost", ctx.now, {})
  ```
  `_charge` sets `note` only for `suite_timeout`, so `free_loss_cap` survives into `unresolved`
  (and `_adopt` clears it if the entry restarts).
- `_apply`: pass `verdict` to `_lost`; import `MAX_FREE_LOSSES`.

`src/claudekit/queue/oracle_store.py:106`:
`entry.state, entry.tries, entry.note, entry.free_losses = "pending", [], "", 0`.

Re-run Step 1 command → all pass; then the 18 `tests/queue_flow/test_oracle*.py` files.

## Step 3: docs (main session)

- `docs/queue-flow/DISPATCH.md` G1 oracle "Verdicts" bullet: add "A run lost because the Pro slept or
  stayed unreachable past the cap is re-run free (no try; counted in the entry's `free_losses` and
  reported as `oracle_free_loss:<parent>`), up to 3 times per entry; after that such a loss is charged
  like any other, and an entry that ends `unresolved` this way shows the reason `free_loss_cap`."
- `changelog.d/oracle-suspended-free.md`:
  ```
  ### Fixed
  - The G1 oracle no longer charges a try when the Pro slept during a run or stayed unreachable past
    the cap: the run is re-run free, up to 3 times per entry (`free_losses`), then charged as before.
    Rollback note: reverted code rejects journals that carry `free_losses`; with the dispatcher
    stopped, drop that key from each entry in `<state_dir>/oracle/<repo>.json` first.
  ```
- `.ai/SESSION_STATE.md`: replace the "Known gap: the oracle `_lost` path..." sentence; add plan entry.
- `.ai/CHANGELOG_AI.md`: one entry.

## Testing Strategy

Fakes and fake clock only (oracle_rig). Step 1 tests fail first, pass after Step 2. Receipt:
on the Pro, in the background:
`ck-bg run oracle-receipt -- env CK_QUEUE_REMOTE_CK=/Users/omarmokhtar/.local/ck-queue/venv/bin/ck /Users/omarmokhtar/.local/ck-queue/venv/bin/ck receipt --scope affected --timeout 5400 --cmd '/usr/bin/python3 -m pytest tests/queue_flow -q -p no:cacheprovider --ignore=tests/queue_flow/test_board_cli.py'`
(test_board_cli.py is skipped because of a broken setuptools in the Pro's py3.9, not this change).

## Validation

- Targeted pytest (Step 1 command) green; `tests/queue_flow/test_oracle*.py` green.
- ruff + mypy on the three src files (oracle_types.py, oracle_hold.py, oracle_store.py) (mypy's known error at `cli/queue/mirror.py:83` is outside scope;
  confirm it on a3fdcf20 by running mypy before Step 2's edits).
- Receipt green, CI green on the PR.

## Rollout

Ships via `ck ship`. Takes effect on the Air dispatcher only after the owner's A8 upgrade (sudo, real
Terminal). No config change.

## Rollback Plan

Revert the PR. Caveat: journals written by the new code carry `free_losses`; the old `from_dict`
rejects unknown fields ("unknown field free_losses"), and `restart` does not rewrite entries. Before
running reverted code (dispatcher stopped, as the queue user on the Air), drop the key from each entry
in `<state_dir>/oracle/<repo>.json` with a short stdlib `json` load / `pop("free_losses", None)` /
dump. The changelog's rollback note says so.

## Risk Assessment

| Risk | Mitigation |
|---|---|
| Endless free re-runs on a Pro that always sleeps | `MAX_FREE_LOSSES = 3`, then charged → `MAX_TRIES` ends it |
| Old journal without the field | dataclass default 0; test in Step 1 |
| Rollback can't read new journal | documented key drop (restart does not rewrite entries) |
| `retry` leaves the bound spent | `retry` resets `free_losses`; test 6 |
| A real fault misread as free | only `charge=False` verdicts (3 call sites, all Pro-side) are free; test 4 pins charged path |
| Free loss hides a mismatch | free loss never sets `confirming`/`first_fail`; a later real red still confirms |

## Code Quality

One counter, one constant, one branch; no new module; functions stay small; no mutable globals.

## Done-when

Step 1 tests fail on a3fdcf20 and pass after Step 2; oracle tests green; docs updated; receipt
green; PR merged through `ck ship` with CI green; SESSION_STATE known-gap line removed.
