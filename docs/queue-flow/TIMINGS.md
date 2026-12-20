# Queue flow timings (G0)

The full claudekit suite (`pytest tests/`), run 3 times on the MacBook Pro, one at a time,
in a fresh worktree at 9e2231a, on 2026-12-20.

| Run | Wall time | Result |
|-----|-----------|--------|
| 1 | 3467 s (57.8 min) | 1 failed, 15299 passed |
| 2 | 3566 s (59.4 min) | 15300 passed |
| 3 | 2936 s (48.9 min) | 1 failed, 15299 passed |

- **Suite median S = 3467 s (about 58 min).**
- **Setup U = 0 s.** Importing the package from a warm checkout takes under a second.

## What this sets

- S > 8 min, so the batch cap is **B = 1** and red batches are **not bisected**. A single-PR
  batch that goes red is already the culprit.
- The Pro runner's `suite_timeout_s` is **5200** (about 1.5 × S).
- The dispatcher's `seed_suite_s` is **3467**, until the store has its own median.
- D-002 sets a 20-minute target. With S at about 58 min, every batch goes over it, so D-002
  alerts on every batch. It only alerts and blocks nothing. Meeting the target needs a
  faster or split suite.

## Known flaky tests

Runs 1 and 3 failed the same test:
`tests/test_reflection_ledger.py::TestIsolation::test_a_reflection_test_does_not_destroy_an_ambient_ledger_dir`.
A nested pytest process, running 3 small tests, hit its 120 s `subprocess` timeout while the
full suite loaded the machine. A red batch caused by this test alone is a flake: rerun it
before you blame the batch.

The full-suite run on the G1 oracle branch (2839 s) hit a second load-related timeout:
`tests/test_install_signals_window.py::test_signal_after_success_releases_lock[QUIT]`.
`install.sh` ran past the test's 30 s `subprocess` limit. Run on its own, the same test file
passed 3 out of 3 times. Treat it like the test above.
