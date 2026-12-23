### Added
- `ck queue dry-run <pr>` runs the full suite on one PR merged onto trunk, without landing it, and posts the result as a PR comment. It runs only when the queue is idle; drafts are allowed, and protected-path PRs need the owner's approval of the pinned sha. See `docs/queue-flow/DISPATCH.md`.
