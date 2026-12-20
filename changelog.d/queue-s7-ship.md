### Added
- `ck receipt` runs a test command on a clean tree and records a receipt for the commit; `ck receipt --check` says whether HEAD has a passing one.
- `ck ship` checks the receipt, pushes the branch, opens or reuses its PR (merged or closed PRs refuse) and enqueues it for the merge queue, from the Air directly or from the Pro over ssh. `--dry-run` runs every check and changes nothing.
- `ck queue enqueue --json -` (dispatcher host only) validates one enqueue payload and drops it into the queue inbox.
- `block-no-verify.sh` now also blocks any Write/Edit or Bash command that names a receipts or queue-inbox path, in every hook profile; use `ck receipt` / `ck ship`.
