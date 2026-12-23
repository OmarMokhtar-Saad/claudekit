### Added
- Queue: the PR comment lists the tests the quarantine list waived.
- Queue: `ck queue status` says when a repo is paused by the owner, and can show a runner outage or a
  held CI check once the dispatcher records one.
- Queue: optional outage breaker (`dispatch.repos.<name>.canary_tests`,
  `dispatch.canary_interval_s`). A runner fault requeues the batch free and stops new batches and
  oracle runs until a canary run is judged; PRs are charged only when the canary passes.
- Queue: CI hold. While GitHub Actions is down (githubstatus.com), a pending CI check is not
  turned into a final `unknown` after 6 h; the wait restarts from the last sighting.
