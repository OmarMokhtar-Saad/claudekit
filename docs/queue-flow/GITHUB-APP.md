# The queue in the GitHub app

The queue dispatcher shows where each PR stands on GitHub, so you can follow it from GitHub
Mobile without opening a terminal. It uses the bot token and `gh api` only.

## What you see

- **Status `ck-queue`** on the PR head commit: pending ("waiting · position N" or "testing in
  batch ..."), success ("green in batch ..."), or failure ("failed: <first failing test>").
- **Label `needs-owner`** while the PR waits for you. It is removed when you release or drop the
  item, or when the PR merges, is cancelled or fails.
- **One bot comment** per PR (starts with `<!-- ck-queue -->`). It lists the batch, its members,
  the result, the first failing test and the minutes from READY. It is edited in place for each
  new batch, never posted again. If you delete it, the next dispatch posts a new one.
  When the quarantine list waived tests in a green batch, the comment also lists each waived test
  id, and it is still posted if GitHub only answers after the PR has landed.
  When a batch passed on retry, the comment has the line `Flaky (failed once, passed on retry):`
  with the test ids (also posted after the PR has landed), and the success status ends with the
  count, for example "green in batch ..., 1 flaky".

**CI hold.** While GitHub Actions is down (per githubstatus.com), a PR's CI check that is still
pending is not given up after 6 h: it waits, and the 6 h start again from the last time Actions was
seen down. `ck queue status` shows `CI held` meanwhile. A failed check is not held; re-run it.

A GitHub error (for example a 502) is logged and retried on the next dispatch. It never blocks
a batch. `ck queue dispatch --dry-run` prints the planned calls as `DRY gh ...` and sends none.

## Filter by needs-owner

In the GitHub app open the repo, then Pull requests, Filters, Labels, and pick `needs-owner`.
Everything the queue is waiting on you for is in that list.

## GitHub Mobile alerts

Alerts come from GitHub's own notification settings, not from the queue.

- On: GitHub Mobile, Settings, Notifications, turn on push notifications; on the repo choose
  Watch, Custom, and tick Pull requests and Comments (or keep "Participating").
- Off: the same screen, turn push off, or set the repo to Ignore or "Participating and
  @mentions". Status, label and comment changes still happen; you just are not pinged.

## Comment commands

Comment on the PR with one of these on the first line:

| Comment | Grant |
| --- | --- |
| `/queue drop` (or `/queue drop #N`) | `drop` |
| `/queue pause` | `pause` |
| `/queue retry` (or `/queue retry #N`) | `approve` |

`#N` must be the PR you comment on. `/queue retry` maps to the `approve` grant because there is
no retry verb in the grant set (S8). It releases an owner item.

Only logins in `dispatch.github_owner_logins` in the dispatcher config count:

```json
{"dispatch": {"github_owner_logins": ["your-login"]}}
```

The default is an empty list, and then comments are never read. A comment from any other login,
or with a verb it does not know, does nothing except one log line. Each comment is acted on once.
The grant is the same record the typed `/queue` prompt writes, so the dispatcher checks it the
same way. This is a speed bump, not a security boundary.
