### Fixed
- Eval: the committed eval cassettes are re-recorded, and a pytest now fails whenever they go stale again.
- Eval: prereg specs reject NaN/Infinity thresholds and cost caps, and a `sample_size` above 1000; verify flags a NaN report value.
- Eval: `--k` above `--trials`, a trailing `--only`/`--inject`, and `--replay` with `--trials/--k/--json` now exit 2.
