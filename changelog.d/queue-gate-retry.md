### Queue
- Added: a red batch suite reruns only the failed tests once; if they pass, the batch lands
  and the PR comment lists them as flaky. Turn off with `retry_failed_once` in the runner config.
