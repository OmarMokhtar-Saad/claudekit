### Added
- `scripts/ci-checks.py` runs the CI `checks` job locally (`--only <id>`, `--preflight`); tool versions live in `scripts/ci-tool-pins.txt`.
- The queue runner's `checks_script` key (default empty = off) runs that script before the suite; a red check fails the batch, infra faults requeue and are not bisected.
