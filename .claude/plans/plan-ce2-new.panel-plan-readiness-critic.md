Permission deny rule (../../.claude-acct-personal2/settings.json): Bash(git push * main:*) mixes * with the trailing :* prefix syntax, so it is matched as a literal prefix (the * is not expanded) and will likely never match. Use Bash(git push * main*) for wildcard matching.
**Verdict:** two test defects to fix before implementing. The other code claims I spot-checked match the files.

[Major] Step 2, `test_end_to_end_config_json_has_no_replacement_character`: the assertion passes on the unfixed code. `config.json` is written with `json.dumps(config, indent=2)` (`src/claudekit/adapt/ownership.py:106`), and the default `ensure_ascii=True` writes U+FFFD as the ASCII text `\ufffd`. The bytes `\xef\xbf\xbd` never appear, so the end-to-end path has no real guard. Fix: `json.loads` the file and assert that no `project` value contains `"\ufffd"`. Also assert that `test_cmd` is not the corrupted `pytest … -q`, and spell out the exact `ck("adapt", …)` argv.

[Major] Step 2, same test: it says to import only `project` and `ck` from `tests/test_adapt.py`. `project` depends on the session fixture `pristine_kit` (`test_adapt.py:495-507`), which pytest will not find in the new module. The test errors with "fixture 'pristine_kit' not found". Fix: import `pristine_kit` too, or move both fixtures and `ck` into a helper module or conftest and add that file to `Files:`.

[Nit] Steps 3 and 5 cite `w/race.sh`, `w/wf_mut.sh` and `/private/tmp/.../p6/REPORT.md`. `w/wf_mut.sh` is not in the worktree, so a fresh session may be unable to open these. Put the 11 `(file, old, new, check id)` rows in the plan, including which file the persist-credentials, timeout, checkout, schedule and branches mutants target.

[Nit] Step 5, check 2: say that `uses:` is matched only as a YAML key (`^\s*(- )?uses:`). `ci.yml:290` and `:298` contain `uses:` inside shell strings, so a naive match fails the real-file test.

PANEL: 0 blocker, 2 major
