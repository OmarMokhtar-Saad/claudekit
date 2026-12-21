
---
# ROUND 3 (finishing tester)
Isolation proof: tools/env.sh (mutation, src) and tools/envf.sh (fresh replays); `claudekit.__file__` = <root>/src/src/claudekit/__init__.py (mutation runs) and <root>/fresh/src/claudekit/__init__.py (replays); `command -v claudekit` = <root>/bin/claudekit. /usr/bin/python3 3.9, PYTHONDONTWRITEBYTECODE=1, -p no:cacheprovider. Every mutation row below shows rootdir under <root>/src and the import path under <root>/src (checked mechanically from logs/mutbatch3.log). After the batch `git -C src status --porcelain | wc -l` = 0.
Fresh copy: <root>/fresh = `git archive 510331b2` re-extracted + `git init` (base commit 31486aa). A full install for dispatch repros: <root>/proj-fresh (install.sh from fresh, default profile set; `--minimal` installs no hooks).

## Mutation table (tools/mutbatch3.sh via tools/mut.sh; log logs/mutbatch3.log; pytest -x, first failure shown)
| id | guard | mutation | tests run | result |
|---|---|---|---|---|
| C01 CANARY | retry-receipt-gate.py decide(): block return | `return 2, ADVICE` -> `return 0, ADVICE` | test_retry_receipt_gate.py | RED: test_blind_retry_is_blocked[Redo] (1 failed) - harness works |
| M02 | GATED set | `{"Agent","Task"}` -> `{"Agent"}` | same | RED: test_malformed_payload_fails_closed[Task...] |
| M04b | non-prompt fail-closed | `return 2, "...no prompt string` -> `return 0` | same | RED: test_malformed_payload_fails_closed[Task,"x"] (round-2 M04 only changed message text: invalid mutant, replaced) |
| M04c | unreadable payload fail-closed | `return 2, "...unreadable` -> `return 0` | same | RED: test_malformed_payload_fails_closed[not...] |
| M05 | gate-proven-red known-bad fixture | hook never blocks | test_gate_proven_red.py | RED: test_gate_fails_on_known_bad_fixture[retry-receipt-gate.py] |
| M06 | gate_red_proof.EXIT_2 | regex made to never match | test_gate_proven_red.py | RED: test_allow_list_only_shrinks |
| M07 | command_validator.py:120 restore guard | `if False and _git_restore_violation(...)` | test_validator_restore_linear.py ONLY | GREEN (17 passed): that file tests the function, not the wiring |
| M07b | same mutant | same | test_security.py, test_validator_segmentation.py, test_concurrency_guard.py | RED: test_security.py::TestCommandValidatorBypassCorpus::test_git_restore_worktree_blocked (wiring is covered elsewhere) |
| M08 | git_checks `--staged` allowance | always-ok | test_validator_restore_linear.py | RED: test_same_verdict_as_old_function |
| M09 | command_validator credential call | `reason = None` | test_validator_remote_credentials.py | RED |
| M10 | `_CRED_SUBCOMMAND` drop clone | | same | RED |
| M11 | token prefix alternation | drop `gh[oprsu]_` | same | RED |
| M12 | `_CRED_USER_PASS` off | | same | RED |
| M13 | command_rules reset --hard row | `--hard` -> `--hardx` | test_validator_linear_patterns.py | RED |
| M14 | entropy MIN_ENTROPY_BITS | 3.5 -> 9.9 | 4 entropy files | RED test_entropy_cli::test_one_finding |
| M14b | same | 3.5 -> 0.0 | same | RED test_entropy_advisory::test_mutation_entropy_is_load_bearing |
| M15 | `ck-allow-entropy` marker | removed | 3 entropy files | RED test_inline_marker |
| M16 | git_state_victims `D` flag | off | test_git_state_branch.py | RED |
| M17 | git_state_victims `-r/--remotes` skip | `if False:` | test_git_state_branch/residuals/refs (67 passed, 62 s) | GREEN = GAP, see G1 |
| M18 | git_state stash foreign-owner | `return False` | test_git_state_stash.py | RED |
Canary red. 18 of 20 mutants red; the 2 green analysed: M07 is killed by a wider file (not a gap); M17 is a real gap (G1). Replay for the main session (M17): `sed -i '' 's/if "-r" in args or "--remotes" in longs or "r" in shorts:/if False:/' .claude/hooks/git_state_victims.py`, run the three git_state test files: 67 passed. (-x stops at first failure, so "RED" shows one killer, not all.)

## Coverage table (final)
| PR | Method steps done | Mutation |
|---|---|---|
| #137/#150 retry-receipt-gate | wiring 4 profiles (proj-fresh minimal/standard/strict re-run), matrix, fail-closed | C01, M02, M04b, M04c killed |
| #146/#148/#155 validator split, perf, CE fixtures | tests val1/val2, 50-shape perf probe, CPU-time scaling re-run | wiring M07 killed only by test_security |
| #128 linear rows | linear/restore_linear tests, probes | M13 killed |
| #141 credential refusal | test + 45-case probe | M09-M12 killed |
| #157 entropy | 4 test files + 25 CLI/hook probes (tools/ent_probe.sh) | M14, M14b, M15 killed; allow-file and long-line paths unmutated |
| #109/#118/#126 git state | 168 tests, 60-command black-box matrix, replay from fresh | M16, M18 killed; M17 GAP |
| #140 gate-proven-red | tests + registry comparison | M05, M06 killed |
Not covered: command-guard.sh `claudekit` PATH branch mutation (env artefact), concurrent matrix (two hooks racing on git state), `ck-allow-entropy`/`.gitleaksignore` in a real `git commit` (pre-commit.sh run directly only), Windows paths, advisory-timeout behaviour.

## Replay from fresh (all re-run from <root>/fresh; logs r3-val-fresh.log r3-cg-fresh.log r3-ent.log)
- F1 CONFIRMED medium. `. tools/envf.sh; python3 tools/val_probe.py $R/fresh lin | grep "restore --staged f &&"` -> `A 'git restore --staged f && git restore g'` (allowed). `git restore g` alone -> B.
- F2 CONFIRMED medium. val_probe cred: `git clone \<NL>https://user:pass@host/r.git`, `git\<NL> clone https://user:pass@host/r.git`, `git clone https://user:\<NL> pass@host/r.git` -> A; same one-liners -> B. Fix: strip `\\\n` before splitting.
- F3 CONFIRMED low. `git subtree add ... https://u:p@h/r.git`, `git archive --remote=https://u:p@h/..`, `git bundle create x https://u:p@h/..`, password containing `/`, empty password (`oauth2:@`) -> A. `x='https://user:pass@h/r.git'; git clone $x` -> A (variable indirection, inherent).
- F4 CONFIRMED low-medium. `git commit -m 'docs: git remote add origin https://user:pass@host/r.git'`, `echo 'git clone https://...' > README.md`, quoted heredoc body -> B (fixed reason text).
- F5 CONFIRMED low-medium, re-run through dispatch from proj-fresh: minimal/standard `Review the retry logic in http.py` -> rc=2; `Explain how restart works in systemd` -> rc=2; with `Live state: -` -> rc=0; `retrying the deploy` -> rc=0. retry_probe from fresh: retrying/retried/restarted/recreated/redoing/rerun/re-run/"try again"/unicode hyphen/zero-width all 0; negated receipt ("redo. never run git status") 0.
- F6 CONFIRMED medium (tag known for update-ref residual). cg_cases from fresh: rc=0 for `git update-ref refs/heads/feat main`, `git push origin :feat`, `git push origin --delete feat`, `git push -f origin HEAD:feat`, `git reflog expire --expire=now --all`, `git gc --prune=now`, `git filter-branch --force`, `git remote remove origin`, `git symbolic-ref HEAD refs/heads/feat`; `git update-ref -d refs/heads/feat`, `git branch -f feat main` rc=2.
- F7 CONFIRMED low, refined. EXIT_2 over-selects (dod-stop-gate, reflection-gate, delegate-nudge, dispatch.sh match though registry tier is not blocking) and under-selects by construction (`deny "x"`-only hook not matched; comment "exit 2" matches: shown by running gate_red_proof.EXIT_2 on those strings). Today registry-tier=blocking minus blocking_hooks() is empty (no missing hook): latent.
- F8 DROPPED. Round-1 super-linear claim came from wall-clock under load. CPU-time re-run from fresh (process_time, n 500 -> 2000): git config 0.75 -> 3.17 s (x4.2), git checkout x4.2, git reset x4.3, git restore x4.2, git clone x4.1: linear. Absolute 0.75 s CPU for 4 KB `git config ` x500 stays as suspected only (above the 1500-char payload gate).
- F9 CONFIRMED low (INFO, pre-existing): concurrency-guard.py 2001 lines. F10 CONFIRMED low: git_checks.py:46-47 "load this file on its own" vs changelog.d/ce-validator-split.md "gates now load" siblings.

## NEW this round
[G1] gap (test), medium: `git branch -D -r feat` skip is untested and behaviour differs without it.
 - .claude/hooks/git_state_victims.py:58. Mutant M17 -> 67 passed. Non-equivalent: with the mutant `git branch -D -r feat` rc=2 (false block branch-unpushed-destroy), unmutated rc=0 (tools/cg.sh on tools/mkrepo.sh repo; `git branch -dr origin/feat` rc=0 both). Fix: add `git branch -D -r feat` and `git branch --remotes -D feat` as allowed cases in test_git_state_branch.py.
[E1] bug (silent failure), medium: ONE non-UTF-8 byte anywhere in the staged diff makes the entropy advisory print nothing for the whole commit.
 - src/claudekit/security/cli.py scan_entropy (`sys.stdin.read()` inside `except Exception: pass`, lines ~86-97); pre-commit.sh:257-283 feeds raw `git diff --cached`.
 - Repro (fresh, LC_ALL=en_US.UTF-8): diff with file latin.txt containing `caf\xe9` plus b.py `api_key = "Zk9xQ2mV7bT4pL8wR3nY6dH1sJ5c"`, piped to `python3 -m claudekit.security scan-entropy` -> no output rc=0 (either file order); same diff without the latin1 file -> `entropy-advisory: b.py:1 name=api_key bits=4.8 len=28`. Under LC_ALL=C it works (surrogateescape). Hook level (pre-commit.sh copy in a temp repo under ent/repo): staged latin1 file + secret -> no entropy line; secret only -> line printed. tools/ent_probe.sh labels latin1-byte-then-secret / secret-then-latin1-byte.
 - Fix: `sys.stdin.buffer.read().decode("utf-8", "replace")` and print a stderr note when the scan aborts instead of swallowing.
[E2] gap, low-medium: lines over 2000 chars skipped silently (entropy.py MAX_LINE_LENGTH, `_scan_line`): minified JSON with a 2100-char field before `"apiKey":"Zk9x..."` -> no finding; same JSON short -> finding. Comment-only documentation. Fix: scan a window around each keyword instead.
[E3] gap/enhancement, low: `.entropy-allow` is exact fnmatch: `src/` does not suppress `src/a.py`; `*.py` does (and crosses dirs). `.gitleaksignore` gitleaks commit-form `<commit>:<path>:<rule>:<line>` is read as path=<commit sha>, silently ignored. Labels entropy-allow-dir-prefix-semantics, gitleaksignore-commit-form-fingerprint in logs/r3-ent.log. Fix: trailing `/` -> `dir/*`; handle or document the 4-field form.
[E4] gap, low: git C-quoted (non-ASCII) paths are reported quoted (`"b/\303\251.py"`) and can match neither `.entropy-allow` nor `_SKIP_PATH` (`"b/\303\251.png"` ends in a quote so .png is scanned). Label quoted-unicode-path. Fix: unquote, or `-c core.quotePath=false`.
[E5] gap, low (heuristic limits, undocumented): value charset truncates at the first symbol (`password = "Xk9$mQ2vB7!tL4pR8wY3nH1"` -> none), values >256 chars and alpha-only values skipped (labels password-with-specials, value-300-chars, alpha-only-key).
[V1] gap, low: `git push origin --delete main`, `git push origin :main`, `git push origin -d master` allowed by the validator (row is "force push to main/master", needs a force flag); `git push -f origin main` blocked. CommandValidator(safe_mode=False).validate() from fresh: True/True/True/False. Server protection normally stops it; enhancement.

## Entropy probes OK
Never echoes the secret (count 0); inline marker suppresses; `.entropy-allow` exact and `*.py` globs suppress; unicode line ok; control chars in path replaced with `?`; empty/garbage stdin and `--root` without value exit 0; 50000-line diff -> 20 lines + "49980 more not shown", 7 s wall (loaded, record only); 300x `token=` on one line 1 s; pre-commit exit code comes only from check_secrets/build (advisory never changes it).

## Latency (dispatch.sh PreToolUse, 5 runs, ms, WALL CLOCK; load average 330-470 during runs: RECORD ONLY, NOT JUDGED; CI ceiling 1500 ms) - source logs/r3-lat.log
minimal read 3889 3653 4710 4146 4790 | minimal bash(git status) 11594 10494 23853 17349 9805
standard read 6575 10200 12388 12085 8217 | standard bash 11723 15123 20269 18650 20173
python read 5562 5069 4463 4206 3544 | python bash 9175 9989 8976 16690 17310
strict read 6421 6046 4884 5583 10369 | strict bash 17870 12705 12309 9532 12901
All figures are 3-10x the ceiling but the box was at load 300+; SUSPECTED, not findings. Re-measure on an idle machine; bash payload costs ~2-3x the Read payload in every profile (command-guard + validator + concurrency-guard python start-ups).

## Dropped
F8 (super-linear validator rows): not reproduced, CPU ratios linear. Round-2 M04 (invalid mutant, message text only). Round-1 "command-guard under strict reaches real checkout": env artefact, not a finding.

## Known / Suspected (final)
Known: update-ref plain-move residual (F6), heredoc/pipe-fed-to-shell xfails (23). Suspected: cumulative PreToolUse latency (above); advisory timeout behaviour (not measured); hook log written to `<cwd>/.claude/hooks/hooks.log` when cwd != project (unsettled).
