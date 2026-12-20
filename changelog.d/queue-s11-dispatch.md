### Queue
- Air dispatcher (`ck queue dispatch`, dry-landing only): ticks the queue, builds `queue/batch-*` staging branches, runs the suite on the Pro and reports would-land. `--dry-run` prints the next batch plan.
- `ck queue mirror-serve`, `mirror-key` and `mirror-pull`: a forced-command wrapper, key-line tooling and a guarded `--delete` pull for the state mirror.
- launchd templates (`templates/launchd/`) and `docs/queue-flow/DISPATCH.md`.
