### Fixed
- `/queue approve <pr>` now releases a PR held for `protected_paths`, for the approved commit only. Before, the dispatcher rejected every grant file, so typed `/queue drop`, `pause` and `resume` and allow-listed PR comment commands start to work too. A `/queue retry` comment or the `owner-approved` label does not release protected files.
- A new commit on a PR that was already `ready` goes through the protected-path, size and secret checks again before it can be batched.
