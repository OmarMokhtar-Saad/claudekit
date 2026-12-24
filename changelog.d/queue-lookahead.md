### Added
- CI look-ahead in the merge queue: when a batch is built, a ready PR whose required GitHub CI check (`required_checks`, e.g. `ci-ok`, `security-scan`) already failed is tested alone instead of joining the batch, so one bad PR no longer turns a whole batch red. Off with `"lookahead": 0`; see `docs/queue-flow/DISPATCH.md`.
