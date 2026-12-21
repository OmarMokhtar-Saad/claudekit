
## ROUND 3 addendum (advisor-driven corrections)
Baseline proof: `diff -rq fresh src -x .git -x __pycache__` after all mutants restored -> only `src/.claude/hooks/hooks.log` and `src/.claude/runtime` differ (run artefacts), so the mutation tree equals the archive (the earlier retry-receipt-gate.py difference was canary C01 in flight).
F8 drop re-checked on the rows round 1 relied on (fresh, process_time, n 500 -> 2000): git rebase 0.24 -> 1.01 s (x4.2), git switch 0.24 -> 1.00 (x4.1), git submodule 0.20 -> 0.88 (x4.3), git config x4.1, git checkout x4.3: linear. F8 stays DROPPED.
E4 probes actually run: ASCII `x.png` -> no finding (skipped); C-quoted `"b/\303\251.png"` -> finding printed (skip bypassed); `.entropy-allow` containing the raw name `é.py` does not suppress `"b/\303\251.py"`.
Latency note: each sample includes one harness `python3` start-up (the clock call) plus a subshell; the Read-vs-Bash difference is NOT attributed to any hook (unmeasured).

## file:line index (fresh tree, rev 510331b2)
- F1: src/claudekit/security/git_checks.py:13-28 (`_git_restore_args` returns at :27 for the first segment with a restore word); consumer :31 `_git_restore_violation`.
- F2: git_checks.py:48 `_CRED_SEPARATORS = [;&|\n]` and :68 `for piece in _CRED_SEPARATORS.split(command)`.
- F3: git_checks.py:50 `_CRED_SUBCOMMAND`, :52 `_CRED_USER_PASS` (no `/` in password class; `:@` empty password excluded by `+`).
- F4: git_checks.py:66-68 (scans raw command text, no quote/heredoc stripping); wired at command_validator.py:124-126.
- F5: .claude/hooks/retry-receipt-gate.py:30 (REDO), :31-35 (receipt regexes), :29 GATED.
- F6: .claude/hooks/git_state_victims.py:18-19 `_update_ref_victims` ("Plain moves ... residual").
- F7: tests/gate_red_proof.py:19 (EXIT_2; round-1 text said :23) and :33-36 blocking_hooks.
- G1: .claude/hooks/git_state_victims.py:58.
- E1: src/claudekit/security/cli.py:90 (`sys.stdin.read()`) inside the try ending `except Exception: pass` at :96-97; hook side .claude/hooks/pre-commit.sh:261-283.
- E2: src/claudekit/security/entropy.py:44 (MAX_LINE_LENGTH) and :125.
- E3: entropy.py:163 (fnmatch on exact path) and :187-198 (`entry.split(":", 1)[0]`).
- E4: entropy.py:162 (`_SKIP_PATH.search(path)` on the quoted path), :163, path taken at :158-159.
- E5: entropy.py:49-54 (`_ASSIGN` value class), :42-43, :101-112 (`_is_benign` digit+alpha and length rules).
- V1: src/claudekit/security/command_rules.py:108-110 (push row requires a force flag/`+`).
- M07 wiring: command_validator.py:120.
