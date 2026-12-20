### Queue
- A red multi-PR batch now bisects: failed tests are rerun on the batch (flaky = back to ready), then on growing member prefixes until the culprit PR is found; the others are rebatched. Aborts charge every member one attempt.
- Branch reaper: finished dispatcher batches lose their `queue/batch-*` and probe branches and worktrees after a grace period; foreign branches and moved tips are never touched.
