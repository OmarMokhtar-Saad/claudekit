### Added
- Dispatcher: optional `dispatch.batch_linger_s` (default 0 = off) holds a batch until the oldest ready PR has waited that many seconds, so PRs enqueued minutes apart share one batch. Hotfix PRs and a full batch build at once.
