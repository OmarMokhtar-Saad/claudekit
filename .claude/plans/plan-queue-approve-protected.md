# Plan: `/queue approve <pr>` releases a PR held for `protected_paths`

Tier: 3 (loosens a merge gate; adds two optional fields to the queue state)
Files: src/claudekit/queue/schema_types.py, src/claudekit/queue/schema.py, src/claudekit/queue/grants.py, src/claudekit/queue/handlers.py, src/claudekit/queue/comment_commands.py, src/claudekit/queue/eligibility.py, src/claudekit/queue/batch.py, src/claudekit/queue/dispatch.py, src/claudekit/cli/queue/dispatch.py, tests/queue_flow/test_approve_protected.py, tests/queue_flow/test_grants.py, tests/queue_flow/test_handlers.py, tests/queue_flow/test_schema.py, tests/queue_flow/test_comment_commands.py, docs/queue-flow/COMMAND.md, docs/queue-flow/DISPATCH.md, changelog.d/queue-approve-protected.md, .claude/plans/plan-queue-approve-protected.md

## Status / next step

- Status: revision 2 (round 1: REJECTED 74, all findings answered below), waiting for review. Next step: Step 1.
- Base: origin/main af3c18b4. Branch `fix/queue-approve-protected`.
- Open owner decisions: none. The owner asked for this fix ("you, fix both and open the PRs").

## Agreed rules checked

From `ck decide match`:
- **D-003** (owner steers with `/queue retry|drop|pause` comments): touched, not contradicted. `retry` stays accepted, logged and labelled. It does not release a `protected_paths` hold; that needs a typed `/queue approve`. D-003 does not say that a comment releases protected files, and no comment released one before (every grant was rejected). The `comment_commands` docstring and `COMMAND.md` say this.
- **G-016** (approved plan is built without asking): process only.
- **G-001 / G-004** (no self-merge): the PR ships through `ck ship`.

## Problem (checked in the code at the base)

The owner types `/queue approve 256`, the hook says "recorded", and nothing happens:
1. `cli/queue/dispatch.py` `_deps()` never sets `Deps.handlers`, so the default `HANDLERS` (enqueue only) is used and `Inbox._parse` rejects every grant file with "no handler for grant". `build_handlers` and `GrantLog` have no caller.
2. `grants.apply` only adds the label `owner-approved`. `Dispatcher._apply_judged` rebuilds `entry.labels` from GitHub every tick, so the label is lost.
3. `eligibility._heavy` returns `protected_paths` with no way to pass.

Related hole: `handlers.enqueue` changes `head_sha` on a live entry and keeps its state. `_judge` runs the diff checks only for `queued` entries, so a new commit on a `ready` PR is batched with no protected-path, size or secret check. Without closing it, "a new commit cancels the approval" would be false.

## Design

- `Entry.approved_sha: Optional[str] = None`: the commit the owner approved. Only `grants.apply` sets it, to the current `entry.head_sha`.
- `eligibility._heavy` skips `protected_paths` only when `entry.approved_sha == entry.head_sha`. `diff_too_large`, `secret_scan` and every cheap check still apply. A new commit changes `head_sha`, so the approval no longer matches.
- The `owner-approved` label stays as display only and is never read as authority: anyone who can label the PR on GitHub could add it.
- `grants.COMMENT_SESSION_PREFIX = "ghc-"`, used by `comment_commands._act` too (it already imports `grants`). A grant whose `session_id` starts with it does not set `approved_sha`; its event says a typed approve is needed for protected files. An agent that uses the owner's `gh` login can post a comment, so a comment is not proof that the owner typed it.
- `/queue drop` sets `approved_sha` to None, so a dropped PR needs a new approval. `_requeue` keeps it: after a failed suite the same commit is still the one the owner approved, and another commit does not match. A head that goes A, B, A is approved again for A: same bytes.
- `Entry.recheck: bool = False`; True means "this head has not passed the diff checks".
  - Set: in `enqueue`, when the head changes on any live entry (all non-terminal states, including `testing`, `bisecting` and `ready` with a `batch_id`).
  - Read: `eligibility.needs_diff(entry) -> bool` is `entry.state == "queued" or entry.recheck`; `_judge` uses it in place of `e.state == "queued"`. `batch._waiting` skips `recheck` entries, which covers `should_linger` and `select` at once.
  - Cleared: in one place only. `_judge` adds a seventh tuple element `diffed`, True only when the diff checks ran and passed on that head. `_apply_judged` does `if diffed: e.recheck = False`, after its existing "changed since the snapshot" guard.
  - The `batch_id` branch of `_judge` (a `would_land` member) runs no diff check, so it gives `diffed=False` and the flag survives until `apply_stale` frees the entry and a later tick checks it.
  - The dry-run `plan` also uses `select`, so it leaves such an entry out until the next real tick.
- `_deps()` passes `handlers=build_handlers(GrantLog(cfg.state_dir / "grants.log", _now))`. A grant whose log write fails is rejected (existing behaviour of `make_handler`).

### Trust boundary (stated honestly)

A grant file is as trusted as the inbox folder and the ssh key that reaches it. Today `block-no-verify.sh` refuses agent calls to the grant receiver; that is a denylist speed bump, not a sandbox. This plan does not change who can write a grant. It does make a forged one matter, which is why every grant is logged and why the event names the commit.

### Race

The inbox is drained in file-name order, and names start with the drop time. A commit enqueued after the owner's approve is applied after it and cancels it. What remains: a commit enqueued just before the owner typed, which the owner had not seen. Accepted: the event names the approved commit (`owner approved abc1234 (grant ...)`), and the size and secret checks still run on it.

### Compatibility

- Both fields are optional: `_fields` reads only known names and does not require them, so old state loads with defaults and an older reader ignores them.
- `approved_sha` is checked like the other hashes when it is not None (40 lowercase hex), so a corrupt value fails the load rather than approving anything.
- Side effect to name in the PR: typed `/queue drop`, `pause`, `resume` and allow-listed comment commands start to work too. A comment cannot resume: `_CMD` and `_GRANT_VERB` know only retry, drop and pause. Grants typed before this were rejected, not kept, so none replays.
- Rollback: revert the commit. Old code ignores the two fields.

## Steps (each test first, watched failing)

1. **State.** Add both fields to `Entry` and `_ENTRY`, plus the `approved_sha` check. Tests in `test_schema.py`: old state without the keys loads; round trip keeps both; a bad `approved_sha` raises `SchemaError`.
2. **Grant.** As designed. Tests in `test_grants.py`: typed approve sets `approved_sha` and the event names the short commit; a `ghc-` approve leaves it None with the other note; approve then drop clears it. In `test_comment_commands.py`: a `retry` comment run through `_act` and `grants.apply` leaves `approved_sha` None.
3. **Gate.** `_heavy(entry, heavy, rules)`. Tests in `test_approve_protected.py`: approved head passes; approval for another commit gives `protected_paths`; approved but too large gives `diff_too_large`; approved with a secret gives `secret_scan`; the GitHub label `owner-approved` alone gives `protected_paths`.
4. **Head change.** Tests in `test_handlers.py`: the flag is set for `ready`, `testing` and `would_land` entries, and not for the same head; approve, drop, re-enqueue the same commit gives `approved_sha` None. Tests in `test_approve_protected.py`, all through `tick`:
   - `ready`, new commit touches `.claude/hooks/`: back to `queued`, not batched.
   - `ready`, new commit is clean: stays `ready`, flag cleared, batched.
   - batch freed by a lost runner after the head changed: not batched in that same tick.
   - **`would_land` member, new protected commit, tick (flag still set), `apply_stale`, tick: not batched, back to `queued`.** The same with a secret in the commit.
5. **Wiring.** `_deps()` sets the handlers. Test through the real `_deps` and a real inbox file: approve, tick, the held entry becomes `ready`, and `grants.log` has one line. Then a new commit is enqueued and the entry is held again.
6. **Docs.** `COMMAND.md`: replace "Nothing consumes grants until the ingester ships" with what approve does and what cancels it. `DISPATCH.md`: note the exception beside `protected_paths`. Add the changelog file.

`dispatch.py` has 299 lines and must stay at or under 300. The tuple of diff reason codes in `_apply_judged` (3 lines) moves to `eligibility.HEAVY_REASONS` (1 line used), which pays for the added lines. `_build` does not change.

## Verify

- `/usr/bin/python3 -m pytest -q -p no:cacheprovider tests/queue_flow`
- `ruff check src/ tests/`, `mypy`, and the `--check` generators listed in CLAUDE.md.
- Mutations, each must turn a test red: drop the `== head_sha` comparison; read the label instead of `approved_sha`; drop the `ghc-` rule; drop the `recheck` test in `_waiting`; clear `recheck` whenever `reason is None`; keep `approved_sha` on drop; remove `handlers=` from `_deps()`.

## Risks

| Risk | Answer |
|---|---|
| Approval outlives the reviewed commit | Bound to the commit; `recheck` closes the `ready` and `would_land` paths; drop clears it |
| Agent approves through a GitHub comment or label | Neither sets `approved_sha`; tested |
| The live queue does not change after merge | The Air runs a fixed commit; the owner redeploys with `air-setup.sh`. Say so in the PR |

## Out of scope

The Air redeploy, `dispatch.land`, new grant verbs, and which paths count as protected.
