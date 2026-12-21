# Area B audit - COMPLETE after ROUND 3 (final tables: mutation table, coverage table, replay, new findings are in ROUND 3 at the end; the sections below are rounds 1-2 and their STATUS/coverage lines are SUPERSEDED). Revision 510331b2, copy at <root>/src (pristine archive + `git init`, no mutation applied yet)

<root> = /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B
Tools I wrote (reusable): <root>/tools/{pre.sh,runpy.sh,base.sh,retry_probe.py,perf_probe.py,val_probe.py,mkrepo.sh,cg.sh,cg_cases.sh}. Baseline logs: <root>/logs/base-*.log
Environment traps: (1) `python3` on PATH is 3.14 without pytest; pytest runs use /usr/bin/python3 (3.9.6, pytest 8.4.2). (2) `claudekit` console script + editable install on this machine point at the REAL checkout, so command-guard.sh (`command -v claudekit` branch) validates with the real repo's code, not the copy; any mutation of src/claudekit/security is invisible to hook-level tests unless PATH/PYTHONPATH is controlled. (3) bash-payload-gate in this session blocks Bash commands over 1500 chars: write scripts with the Write tool.

## STATUS (round 1, SUPERSEDED by ROUND 3: mutation run, canary red, fresh replay done, entropy probed, latency recorded)
- Mutation target table, canary, mutants: NOT RUN (canary not yet executed, so no mutation claim is made).
- Fresh-archive re-run of each finding: NOT DONE separately; every repro below ran against `<root>/src`, which is an unmodified `git archive 510331b2` copy (only `git init`/commit added), so it is equivalent, but the main session should re-run once.
- Not tested at all: entropy secret scan probes (#157) beyond running its 4 test files; gate-proven-red mutation; cumulative PreToolUse latency; advisory-timeout behaviour; empty/huge/unicode/concurrent matrix for most features; remaining baseline group `misc` (test_security*, hook_count/inventory/delivery/behavioral_coverage, hooks_ce_live_tasks, concurrency_guard) was still running when context ended (log: logs/base-misc.log, rootdir confirmed under <root>/src).

## Coverage table (round 1, SUPERSEDED by the ROUND 3 coverage table)
| PR | Status |
|---|---|
| #137/#150 retry-receipt-gate | tested: step1 wiring (4 profiles, dispatch.sh, rc=2 + reason, fails closed on malformed/no-prompt payload, binds under minimal), step2 matrix (35 regex cases), tests run 21 passed. Mutation: not run |
| #146/#148/#155 validator split, perf, CE fixtures | tested: tests val1 260 passed + 23 xfailed; val2 48 passed (rootdir under <root>/src); perf probe over 50 keyword-repeat shapes; semantic probes. Mutation: not run; vendored copy contains all 11 sibling files (install check ok) |
| #128 linear dangerous-pattern rows | tested: test_validator_linear_patterns/restore_linear in the 339-pass run; probe set `lin`, `lin_ok`. Mutation: not run |
| #141 remote-credential refusal | tested: test_validator_remote_credentials passes; 45-case probe `cred`. Mutation: not run |
| #157 entropy scan | partial: 4 test files pass in the 339 run. No behaviour probes, no mutation |
| #109/#118/#126 git state guards | tested: git group 168 passed (rootdir ok); black-box matrix of 60 commands against a real repo+worktree via concurrency-guard.py. Mutation: not run |
| #140 gate-proven-red | tested: test_gate_proven_red passes (in 339 run); read gate_red_proof.py/cases; registry-vs-blocking_hooks comparison. Mutation: not run |

Baseline pass lines: 339 passed in 64s (retry, gate_proven_red, linear, restore_linear, remote_credentials, 4 entropy files); git 168 passed in 118s; val1 260 passed, 23 xfailed; val2 48 passed in 94s.

## Findings (each repro from <root>/src; commands in tools/)

[F1] bug, medium: `git restore` guard checks only the FIRST segment containing `git ... restore`
 - src/claudekit/security/git_checks.py:_git_restore_args (loop returns at first segment with a restore word).
 - Repro: `python3 tools/val_probe.py $PWD/src lin` row: `git restore --staged f && git restore g` -> ALLOWED (A). `git restore g` alone is blocked. Harmless staged restore as prefix hides a worktree restore that discards uncommitted work. (Pre-existing semantics, carried into the #146 rewrite whose docstring claims same match as the old regex; old regex also took the first match.) concurrency-guard.py also let `git restore --staged f && git restore f` through (rc=0, cg_cases).
 - Fix: loop over every segment and flag if any restore segment violates.

[F2] bug, medium: credential-URL refusal bypassed by line continuation
 - git_checks.py:credential_url_violation splits on `\n` of the raw string, so `\<newline>` (which bash deletes) splits the word `git` / subcommand / URL into different pieces.
 - Repro: val_probe `cred`: `git clone \<NL>https://user:pass@host/r.git` -> A; `git\<NL> clone https://user:pass@host/r.git` -> A; `git clone https://user:\<NL> pass@host/r.git` -> A. Same one-line forms are blocked.
 - Fix: remove backslash-newline before splitting.

[F3] gap, low: remote-credential subcommand list misses remote-capable verbs
 - git_checks.py `_CRED_SUBCOMMAND` (remote|push|pull|fetch|clone|ls-remote|config|submodule). Allowed in probe: `git subtree add --prefix=x https://u:p@host/r.git main`, `git archive --remote=https://u:p@host/r.git HEAD`, `git bundle create x https://u:p@host/r.git`. Also allowed: password containing `/` (`https://user:pa/ss@host/...`) and empty password. Fix: add subtree/archive/bundle (or drop the subcommand requirement when the piece has `git` plus a credential URL).

[F4] gap (false positive), low-medium: credential refusal fires on prose
 - Probe: `git commit -m 'docs: git remote add origin https://user:pass@host/r.git'`, `echo 'git clone https://user:pass@host/r.git' > README.md`, and a QUOTED heredoc body with the same text are all BLOCKED (reason text is fixed, no echo). Header comment says quotes are not parsed, so by design, but a commit message or doc example cannot contain a URL placeholder like `https://user:pass@host`. Fix: scan the quoted-heredoc-stripped text; document the placeholder escape (e.g. `https://USER:PASSWORD@`).

[F5] bug (false positive) , low-medium: retry-receipt-gate keyword hits prose and inflections bypass it
 - .claude/hooks/retry-receipt-gate.py:30 REDO regex (`\b(redo|retry|restart|...)\b`).
 - Blocked (exit 2) for: "Do NOT retry; read the retry logic in client.py", "Review the retry logic in http.py", "Explain how restart works in systemd" - a read-only research/review brief about retry code needs a fake `Live state:` line. `Live state: -` satisfies the receipt (RECEIPT_LINE needs one non-space char).
 - Not caught (exit 0): retrying, retried, restarted, recreated, redoing, rerun, re-run, "try again", "re-opening", Unicode non-breaking hyphen `re‑do`, zero-width split `re​try`. Receipt words satisfied by negation: "redo. never run git status" -> 0. Header admits keyword speed bump; docs list only the base verbs, so inflections are a gap, not a doc lie.
 - Repro: `python3 tools/retry_probe.py $PWD/src` (prints decide() code per phrase). Through dispatch: `tools/pre.sh proj-standard standard '<json>'` with subagent_type explore.

[F6] gap, medium: `update-ref` plain move and `push origin :feat` not covered
 - .claude/hooks/git_state_victims.py:_update_ref_victims (comment: "Plain moves stay a documented residual" - KNOWN residual). Repro: tools/cg_cases.sh: `git update-ref refs/heads/feat main` rc=0 while `git update-ref -d refs/heads/feat` and `git branch -f feat main` rc=2; the branch `feat` holds an unpushed commit in another worktree, so the move orphans it. Sibling asymmetry (branch -f blocked, update-ref move allowed). Tag `known` for the residual note, still open.
 - Also rc=0 in the same matrix: `git reflog expire --expire=now --all`, `git gc --prune=now`, `git filter-branch --force`, `git remote remove origin`, `git symbolic-ref HEAD refs/heads/feat`, `git branch -D $(git branch --list feat)` (runtime construction, documented residual).

[F7] gap, low: gate-proven-red detection is a source-text regex
 - tests/gate_red_proof.py:23 `EXIT_2 = re.compile(r"\bexit 2\b|sys\.exit\(2\)|SystemExit\(2\)|return 2\b")`. A new blocking hook that blocks only through lib.sh `deny()` (no literal `exit 2` in its file) is not listed by blocking_hooks(), so it never needs a proof or ALLOWED entry; a comment containing "exit 2" makes an advisory hook count. Today every registry row with tier=blocking is found (checked: none missing), so latent. `run_gate` also runs the hook directly, not via dispatch.sh, and `ECC_HOOK_PROFILE` passes through; command-guard's proof depends on whichever `claudekit` is on PATH (see env trap 2). `shell-write-gate.py` proof has expected-reason None (reason text not checked). Fix: derive blocking set from registry `tier == "blocking"` plus settings.json; require a reason substring for every proof. Not mutation-proved yet.

[F8] gap (perf), low: residual super-linear validator rows
 - perf_probe over keyword repeats (n=500 -> 2000): `git config ` 1.35s -> 6.4s, `git checkout ` 0.71 -> 3.97s, `git rebase ` 0.41 -> 3.04s, `git switch ` 0.50 -> 2.58s, `git submodule ` 0.39 -> 1.70s (ratio 4-7x for 4x input). Rows use `[^;&|]{0,500}` bounds in command_rules.py (hardening round 2 block) so it is bounded, but the #128/#146 "linear" claim covers only the rewritten rows. Reachable only over bash-payload-gate's 1500-char ceiling (CK_RAW_INPUT=1) - and dispatch still runs command-guard after the payload gate blocks. Fix: apply _first/_SEG anchoring to those rows.

[F9] enhancement, low: concurrency-guard.py is 2001 lines (hooks/); git_state split (#126) moved only helpers. Over the 500-line new-file limit if counted as changed code; pre-existing, INFO.

[F10] enhancement, low: git_checks.py header comment says the validator file is "kept in this file, not a sibling module, because the differential gate and the vendored copy load this file on its own", but changelog ce-validator-split says the gates now load siblings too. Stale comment.

## Wiring / behaviour confirmed OK
- retry-receipt-gate: registered PreToolUse Agent|Task blocking right after brief-contract-gate; exit 2 under minimal/standard/python/strict; under strict brief-contract-gate also fires first; malformed/empty payload fails closed (exit 2, reason). Interplay: dispatch prints all block reasons.
- install.sh into 4 profiles rc=0; hooks + vendored validator (11 files) + git_state_* all installed; git_state imports on py3.9.
- concurrency-guard state rules work: branch -D/-f/--delete --force, checkout -B, switch -C, update-ref -d, fetch . +x:feat, rebase main feat, stash drop/pop/apply of foreign stash all rc=2; tree-wide add/commit -a/reset --hard/clean/checkout --/restore . rc=2.

## Known items matched (tag known)
- update-ref plain move residual (F6) is documented in git_state_victims.py comment.
- Heredoc/pipe-fed-to-shell validator holes: pinned as 23 strict xfails (val1 log), listed in ce-validator-ce-fixtures changelog; BACKLOG.md:704.

## Suspected (not settled)
- Cumulative PreToolUse latency and advisory timeout behaviour: not measured.
- command-guard under strict reaching the real checkout via editable `claudekit`: env artefact, not a finding.
- Hook log path: running dispatch.sh with cwd outside the project writes `<cwd>/.claude/hooks/hooks.log` -> "No such file" warning on stdout (lib.sh:54 area); pre-existing, only seen when cwd != project; not settled.

## Remaining to do
1. Canary + mutation table (first test naming the guard: e.g. REDO regex in retry-receipt-gate.py -> tests/test_retry_receipt_gate.py; `_CRED_SUBCOMMAND` -> test_validator_remote_credentials.py; `_git_restore_violation` -> test_validator_restore_linear.py; EXIT_2/blocking_hooks -> test_gate_proven_red.py; git_state_victims `_branch_victims` -> test_git_state_branch.py). Remember `git -C src checkout -- <file>` restore, and PATH/PYTHONPATH issue for hook-level tests.
2. Entropy probes (python3 -m claudekit.security scan-entropy, `ck-allow-entropy`, `.entropy-allow`, unicode/huge input, pre-commit advisory never blocks).
3. Latency: time `dispatch.sh PreToolUse` on noop and Bash payload per profile; CI ceiling 1500 ms.
4. Re-run each finding from a fresh `git archive` copy.

---
# ROUND 2 (continuation tester)
## Import-isolation proof (every run below is under this env: tools/env.sh)
PYTHONPATH=<root>/src/src, PATH=<root>/bin:/usr/bin:..., <root>/bin/claudekit is a shim running claudekit.cli.main:main with that PYTHONPATH (the real console script is shadowed).
Proof line: `python3 -c "import claudekit;print(claudekit.__file__)"` -> /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B/src/src/claudekit/__init__.py
Hook-level proof: `command -v claudekit` -> <root>/bin/claudekit; `claudekit check-command 'git reset --hard'` -> rc=2 (copy). tools/mut.sh prints claudekit.__file__ before each mutant run.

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

# ROUND 4 (main session)
M17 wide run (logs/m17w.log): 3979 passed, 73 skipped with the mutant applied; src restored clean. G1 STANDS: nothing in the test tree pins the git_state_victims.py:58 `-r` skip.
