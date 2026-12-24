### Fixed
- Queue: `/queue` says when an approve, drop, pause or resume was not recorded, and `ck doctor` warns in
  merge-queue repos that lack the opt-in queue-events hook.
- The queue now test-merges a PR against trunk during the fast checks; a proven conflict fails it at once as "rebase needed" instead of waiting for a batch.
- The queue now marks held and conflicting PRs on GitHub with `needs-owner`, a "held" status and one bot comment, rewritten when the PR returns to the queue.
- Queue: a PR held for protected paths, diff size or secret scan now gets `needs-owner`, removed when it passes or is re-queued.
