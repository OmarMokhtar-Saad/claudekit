Permission deny rule (../../.claude-acct-personal2/settings.json): Bash(git push * main:*) mixes * with the trailing :* prefix syntax, so it is matched as a literal prefix (the * is not expanded) and will likely never match. Use Bash(git push * main*) for wildcard matching.
[Major] Step 5 (`dod_cmd.py`, `dod-stop-gate.py` `_scan`): a write can count as its own verification.
- `_strip_heredocs` applies only to `shell_written_paths`. `_receipt_kind` still reads the raw command: `_SPLIT` splits on newlines, and `LINT_RUN.search` matches anywhere.
- So `cat > ci.sh <<EOF\npytest\nEOF`, or `sed -i 's/ruff check/x/' a.py`, records the edit at `seq` and a "test" or "lint" receipt at `seq+0.5`. The gate then allows with nothing run.
- Fix: specify that receipt detection ignores heredoc bodies and, for write commands, that lint is matched only at a segment's command word. Add both cases as exit-2 tests.

[Major] Step 5 forms 3-4: redirections are not removed from command operands.
- Segments split on `;`, `&&`, `||`, `|` and `&`, not on `>`. In `mv x.tmp a.py 2>/dev/null` or `cp a.py b.py > log`, the "last operand" is `/dev/null` or `log`, so the code write is missed.
- How to find the command word after `VAR=x`, `sudo` or `env` is also unstated.
- Fix: remove redirect operators, their targets and the fd digit before picking operands. Say whether `command_word_rest`-style prefix stripping applies, and add a test.

[Major] Tests, `test_missing_file_never_clears` (read-dedupe item 9): it passes on the old code, and would pass if a stat error did clear rows. It only asserts that no signature is stored and nothing crashes.
- Fix: read an existing file so rows and `sig` are stored, delete it, Read again, and assert the earlier rows and `reads` are kept.

[Major] Tests, `test_bash_write_then_later_pytest_passes` (dod item 6): exit 0 is also what the old code gives, because it never sees the Bash write. The test passes with the feature missing.
- Fix: in the same test, first assert that the transcript without the pytest run exits 2.

PANEL: 0 blocker, 4 major
