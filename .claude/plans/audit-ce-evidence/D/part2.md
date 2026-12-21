
## Mutation table, rows 2-5 (<root>/fresh, tool: <root>/mut.sh, tests via <root>/pt.sh; every run shows rootdir <root>/fresh and a non-zero count; each restored with `git checkout -- <file>` and __pycache__ removed)
Test runs need `PYTHONUSERBASE=/Users/omarmokhtar/Library/Python/3.9` (read only) because HOME=<root>/home hides the user-site pytest; claudekit.__file__ under pytest = <root>/fresh/src/claudekit/__init__.py (proven).
Baseline (unmutated): tests/test_install_lock_sweep.py + test_install_lock_stale.py = `10 passed in 43.90s`.
| Row | Mutation | Test files | Result |
|---|---|---|---|
| 2 sweep glob install.sh:260 | `.claude.install.lock.takeover*` -> `.claude.install.lock.NOPE*` | test_install_lock_sweep.py | RED: `1 failed` test_winner_installs_when_a_loser_refills_the_mutex_during_the_sweep (only 1 test guards it) |
| 3a `_old` install.sh:184 | `-mmin +1` -> `-mmin +0` | test_install_lock_stale.py | GREEN `9 passed`. EQUIVALENT MUTANT on macOS: BSD `find -mmin +0` on a 2 s old dir returns 0 matches (truncating minutes). Not a gap here; on GNU find `+0` matches any age > 0 and the suite might not catch it: suspected, not run. |
| 3b `_old` body install.sh:184 | whole test replaced by `true` | test_install_lock_stale.py | RED `2 failed`: test_fresh_empty_pid_lock_is_still_refused, test_pidless_lock_that_turns_fresh_under_the_mutex_is_not_stolen. Age floor IS guarded. |
| 4 `--k` row main.py:2340 | drop `("--k", "k")` | test_eval_cli_forwarding.py | RED `1 failed, 7 passed` test_forwards_k |
| 5 `_disambiguate` doctor_report.py:82 | `c["id"] = ...` -> `pass` | test_doctor_json_ids.py, test_doctor_json.py | GREEN `15 passed in 103.15s`: GAP (D11). |

### D11 [gap, medium] The id-collision suffix in `_disambiguate` is untested; the mutant that disables it survives
- File: src/claudekit/cli/doctor_report.py:74-82. Mutation (replay on fresh copy): replace line 82 `c["id"] = c["id"] + "-" + _short_hash(c["name"])` with `pass`, run `pytest tests/test_doctor_json_ids.py tests/test_doctor_json.py` -> `15 passed`.
- Why: no install in any of the 4 profiles produces a colliding id (doc-*.json: 23/28/28/28 checks, all ids unique, none suffixed), and test_doctor_json_ids.py:49 only asserts uniqueness on a collision-free fresh minimal install. The documented "ids are unique and stable" promise for colliding names has no test.
- Fix: unit test calling `_disambiguate` with two checks of the same slug and different names (asserts distinct, stable ids and that a name differing only in a count token keeps the same suffix).
