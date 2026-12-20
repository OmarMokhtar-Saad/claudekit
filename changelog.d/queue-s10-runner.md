### Added
- `ck queue runner`: the Pro-side forced command for the PR queue. It accepts only a closed grammar
  (`start`, `status`, `failing`, `cancel`), fetches the batch ref, runs the full suite in a detached
  worker behind a machine-wide lease lock, and answers with one JSON line. Setup steps are in
  `docs/queue-flow/INSTALL.md`.
