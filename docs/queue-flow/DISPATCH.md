# Queue flow: the Air dispatcher (S11, dry-landing)

`ck queue dispatch --config <file>` runs one tick per configured repo (launchd starts it every 60 s).
S11 never merges: a green batch only becomes "would land". **G0 must run before S13**: the dry-landing
period has to prove the suite times, the red rate and the heartbeat before any real landing exists.

## Tick order

1. Non-blocking `flock` on `<state>/.dispatch.lock`; a second tick exits 0 silently.
2. Ingest the inbox (enqueue/dequeue requests).
3. One `gh pr list --state open --limit 200` per repo. A result of exactly 200 is "truncated": that
   repo does nothing except record `last_tick_at`.
4. Judge each entry (cheap checks always; fetch, diff and secret scan only when promoting queued to
   ready), then apply changes in one short store transaction.
5. Reconcile the active batch with the Pro (`status` over ssh).
6. Build a new batch when idle, green, red or lost: fetch trunk, merge the ready PRs in order into a
   temp worktree, push `queue/batch-<id>`, `start` the suite on the Pro.
7. Refresh positions, ETAs and stats; render the board.

A `paused` queue builds nothing but still reconciles an active batch.

## Reason codes

`not_open`, `draft`, `fork`, `base_not_trunk`, `author_not_owner`, `head_changed`, `red_batch`,
`already_would_land`, then the heavy checks `protected_paths`, `diff_too_large` and `secret_scan`
(the reason carries a count, never the matched value). Batch failures: `conflict` (rebase needed),
`suite_red`, `runner_lost`. Logins compare case-insensitively.

## Dry-run

`ck queue dispatch --dry-run --root <state-dir> [--repo R]` changes nothing (no store write, no push,
no ssh) and prints one JSON object:

```json
{"repo": "r", "trunk": "main", "base_sha": "<sha>", "cap": 4,
 "batch": {"id": "b-...", "base_sha": "<sha>", "staging_sha": "<sha>",
           "members": [{"pr": 1, "head_sha": "<sha>"}]},
 "excluded": [{"pr": 2, "reason": "draft"}], "conflicts": [{"pr": 3}]}
```

`batch` is `null` when nothing qualifies. If `<state-dir>/.facts.json` exists it replaces the forge.

## Heartbeat

The Pro runner has no heartbeat field, so each `status` reply that parses and carries the batch nonce
sets `pro_reachable_at`. A batch is lost when the suite reports `lost`, the lock lease ran out by more
than 60 s, nothing was heard for `heartbeat_s` (600 s) since the later of start and last contact,
the nonce or sha does not match, or it sits in `building` longer than `heartbeat_s`. A `status` with
no suite yet right after `start` is "starting", not lost. Lost: best-effort `cancel`, members go back
to `ready` (front of the line) with label `needs-owner`; the third loss of one PR fails it with
`runner_lost`. ssh exit 255 only means unreachable: nothing changes but the clock.

## Dry-landing

A green batch (exit 0, sha and nonce match) becomes `would_land`: members return to `ready`, keep
their `batch_id`, and are not batched again. Nothing is merged. A red multi-PR batch is held with
`red_batch` until the owner acts (bisect comes in S12).

## Troubleshooting

- Nothing happens: `ck queue dispatch --dry-run --root <state>`; check `last_tick_at` in the board.
- `forge_error:pr_list_truncated`: more than 200 open PRs; close or label some.
- ssh `Host key verification failed`: seed the Pro host key into `known_hosts` (INSTALL.md A2).
- Mirror pull refuses: the dest is not the dedicated directory, see INSTALL.md A5.
- Mirror shows `denied` in the Air auth log: the rsync client sent an option the wrapper does not
  allow; compare with the allowlist in `queue/mirror_serve.py`.
