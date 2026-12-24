# Plan: a red result on an old head must not fail the new head (PR D of the drill fixes)

Tier: 2 (queue state transitions; no merge-safety control loosened: landing already refuses a changed head)
Files: src/claudekit/queue/batch.py, src/claudekit/queue/bisect.py, tests/queue_flow/test_batch_moved_head.py, tests/queue_flow/test_bisect_moved_head.py, changelog.d/queue-stale-head-red.md, .claude/plans/plan-queue-stale-head-red.md

## Status / next step
- Revision 2 (round-1 fixes mapped at the end). Owner chose a separate PR D on 2026-12-24 (choice buttons). Next: /review round 2.
- Base: a fresh worktree from origin/main (after PR A #281, merged). The main checkout /Users/omarmokhtar/IdeaProjects/claudekit is behind and lacks `has_gone_member`/`is_live`/`live_members`; every line anchor below is origin/main (`git show origin/main:<path>`). Never build in the main checkout. PR B (#282) edits `apply_red` lower down (the event note); this plan only adds a guard at the top of `apply_red`. If B lands first, merge origin/main in before shipping.
- Ship with `ck receipt` -> `ck ship`. Owner said "stop any full test, push direct": run only the Verify list below, no full suite.

## Problem
Seen on #281 (`ck queue show 281`, events 387-395):
1. 387: batch `b-20261224-96786f` started testing head 3232df2.
2. 388: the author pushed 33cdc8e. `handlers.enqueue` (handlers.py:60-63) set `entry.head_sha` to the new head and `recheck=True`, but left the entry in the running batch.
3. 390: the old head's suite went red. `batch.apply_red` (batch.py:134-151) has one member, so it set `failure_reason="suite_red"`, freed the entry and wrote `failed`, now at the NEW head that was never tested.
4. 395: the re-enqueue went through `_requeue` and charged attempt 1.

The red result was about code that will never land. Landing already knows this: `land_rules.recheck` returns `head_changed` and the batch goes stale (land_rules.py:45). Red and bisect do not.

## Design
A batch member is "moved" when it is still live in the batch (`is_live`) but its `entry.head_sha` differs from the `head_sha` recorded in `batch.members`.

1. `batch.py`: add `has_moved_member(queue, batch) -> bool` beside `has_gone_member`. It reads the recorded heads with `{m["pr"]: m["head_sha"] for m in batch.members}` and checks `live_members`.
2. `batch.apply_red`: after the gone-member guard, add
   `if has_moved_member(queue, batch): apply_stale(queue, batch, now, "batch red on an old head; re-queued at the new head"); return`.
   `apply_stale` cancels the batch and writes `ready` for every live member: no `failed`, no `failure_reason`, no attempt. The moved entry keeps `recheck=True`, so `_waiting` skips it until the fast checks pass on the new head, as for any head change.
   Multi-member batches take the same path instead of bisecting: the bisect would test the old head, so it cannot blame the moved PR fairly. The other members are rebuilt with no charge, as with a gone member.
3. `bisect.Bisector.step`: after the gone-member abort, add
   `if bt.has_moved_member(snap, parent): return self._abort(repo, parent, state, now, _Abort("head changed", charge=False))`.
   This covers a push that arrives after the batch went red but before a bisect step starts.
   The step's `snap` is read before Pro and git I/O, so a push during the step is not seen there. Close that window in `Bisector._finish` (bisect.py:219-227, the only writer, already inside `store.transaction`): after the `live.state != "bisecting"` check, if `bt.has_moved_member(queue, live)`, call `apply_abort(queue, live, self.clock(), "head changed", False)` instead of `apply(queue, live)`, and return `StepResult("aborted", parent.id, runs)`. The early guard in `step` stays to skip wasted runs.
5. Out of scope: a plain `git push` with no `ck ship`/enqueue does not change `entry.head_sha`, so it is not detected here; land's `head_changed` recheck still refuses to land it.
6. `changelog.d/queue-stale-head-red.md` (Create), in the existing changelog.d format (`### Fixed` heading, one bullet): "- Queue: a red suite result for an old head no longer fails a PR whose head changed during the run; the batch is rebuilt at the new head and no attempt is charged."
4. Not changed: `apply_green` and land. Landing already stales on `head_changed`; a green dry result writes only `ready` events.

## Alternatives
- Cancel the batch at enqueue time when the head changes: would need the dispatcher to stop the runner on the Pro from the inbox handler, which has no transport. Rejected for this PR.
- Treat moved as gone inside `has_gone_member`: changes land's `member_gone` note and the bisect abort reason for real gone members; a separate predicate keeps reasons honest.

## Tests (each file under 200 lines; reuse `tests/queue_flow/helpers`)
- `test_batch_moved_head.py` (Create), using a rig like `test_batch_terminal.rig`:
  - replay of #281: entry `testing` in the batch, then `handlers.enqueue` with the same PR and a new `head_sha` (the real path that moves the head), then `apply_red` -> as in the next case.
  - one member, entry head changed, `apply_red` -> entry `ready`, `attempts` 0, `failure_reason` None, `failed_tests` [], `batch_id` None, `recheck` still True, last event note contains "old head"; batch `cancelled`.
  - two members, member 2 moved, `apply_red` -> both `ready`, no charge, batch `cancelled` (not `bisecting`).
  - control: same heads, one member -> `failed` / `suite_red` (unchanged behaviour).
  - `has_moved_member`: false for same heads; false when the changed entry is gone (merged/removed); true when a live member's head differs.
- `test_bisect_moved_head.py` (Create), using `helpers.bisect_rig.red_rig(tmp_path, attempts=(0, 0))` (two members):
  - change the head of the entry with `pr=1` in a transaction, `step` -> `aborted`, both entries `ready`, `attempts` 0, note contains "head changed", `rig.pro.calls == []`, batch `cancelled`.
  - mid-step push: move `pr=1`'s head in the store, then call `rig.bisector._finish` with an `apply` that blames member 0 (`apply_culprit`) -> result `aborted`, no entry `failed`, `attempts` 0 for both, batch `cancelled`.
- Mutation proofs (restore, then `rm -rf` the touched `__pycache__`): delete the `apply_red` guard -> the one-member test goes red; delete the bisect `step` guard -> the first bisect test goes red; delete the `_finish` guard -> the mid-step test goes red; make `has_moved_member` return False -> the predicate test goes red.

## Verify
`env PYTHONPATH=src /usr/bin/python3 -m pytest tests/queue_flow/test_batch_moved_head.py tests/queue_flow/test_bisect_moved_head.py tests/queue_flow/test_batch_terminal.py tests/queue_flow/test_bisect_terminal.py tests/queue_flow/test_bisect.py tests/queue_flow/test_bisect_apply.py tests/queue_flow/test_bisect_abort.py tests/queue_flow/test_bisect_git.py tests/queue_flow/test_dispatch_follow.py tests/queue_flow/test_alerts.py tests/queue_flow/test_handlers.py -q` (`test_dispatch_follow.py` and `test_alerts.py` drive a red verdict through `dispatch_reconcile`, the production caller of `apply_red`), then ruff and mypy on the two src files. Judge by the summary line. Receipt: `ck receipt --scope affected --cmd "<that command>"`. Not a full suite (owner: "stop full test").

## Code quality
- `has_moved_member` is one small function beside `has_gone_member`; a separate predicate keeps land's `member_gone` reason honest.
- `apply_red` grows by 3 lines, `Bisector.step` by 2, `_finish` by 4; each stays under 30 lines with one added branch.
- `batch.py` (202 lines on origin/main) and `bisect.py` (245) stay under 300. Each new test file stays under 200 lines, shared setup from `tests/queue_flow/helpers`.

## Agreed rules checked
`ck decide match src/claudekit/queue/batch.py src/claudekit/queue/bisect.py` (2026-12-24) returned D-002 (PR reaches main in 20 min, alerts only) and D-003 (GitHub app is the queue screen). No conflict: the fix removes a false failure and adds no owner item. Global G-046 (gh pr view before extra pushes) applies at ship time.

## Rollback
Before landing: close the PR. After: revert through the queue; owner redeploys the Air. No schema change.

## Stop and ask
- A test outside Verify must change.
- `ck decide match` returns a conflicting rule.

## Rollout (owner step)
Deploy to the Air dispatcher, as for PRs B and C.

## Round-1 findings
- Reviewer MAJOR no Agreed rules section -> added with the `ck decide match` result.
- Reviewer MAJOR no Code quality section -> added.
- Reviewer MAJOR changelog in Files but no step -> Design step 6 with its text.
- Reviewer MINORs: four-member rig -> `attempts=(0, 0)`; no #281 replay -> enqueue replay test; Verify omits bisect_abort/bisect_git -> added; plain git push limit -> Design step 5; stale main checkout -> Base line.
- Design MAJOR anchors missing in this checkout -> they are on origin/main (PR A #281 merged); build from a fresh origin/main worktree.
- Design MAJOR bisect race between `snap` and `_finish` -> moved check inside `_finish`'s transaction + mid-step test.
- Design MAJOR `--scope none` fallback, no reconcile tests -> fallback dropped; dispatch_follow and alerts tests added.
- Design MAJOR agreed rules -> as above. Readiness nits -> covered above.
