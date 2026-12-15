# Plan: CE audit batch 2 - validator + guards fixes

Status: not started | Next step: 1 | Branch: fix/ce-validator-guards (from origin/main 510331b2)
Step map (one commit each): 1 B-F1 | 2 B-F2 (+B-F3 pins) | 3 B-E1 | 4 B-V1 | 5 B-F5 | 6 B-G1 | 7 B-F7 | 8 B-E2..E5 pins | 9 changelog

Tier: 3

Files: `.claude/hooks/git_state_victims.py`, `src/claudekit/security/entropy.py`, `src/claudekit/security/git_checks.py`, `src/claudekit/security/cli.py`, `src/claudekit/security/command_rules.py`, `.claude/hooks/retry-receipt-gate.py`, `scripts/check-validator-differential.py`, `tests/test_validator_restore_linear.py`, `tests/test_validator_credential_gaps.py`, `tests/test_entropy_cli.py`, `tests/test_entropy_limits.py`, `tests/test_validator_push_delete_main.py`, `tests/test_validator_linear_patterns.py`, `tests/test_retry_receipt_gate.py`, `tests/test_git_state_branch.py`, `tests/gate_red_proof.py`, `tests/gate_red_cases.py`, `tests/test_gate_proven_red.py`, `changelog.d/ce-validator-guards.md`, `.claude/plans/plan-ce-validator-guards.md`

## Agreed rules checked
`ck decide match` was not run (no Bash in the planning session). The prompt-level rules shown (G-041, G-042, G-034, G-024, G-019) concern Allure, UI mocks, games and phones; none touches this change. G-040 (src files <=300 lines, test files <=200) applies: every test step below keeps files within it, and new tests go in new files. UNVERIFIED: run `ck decide match` before step 1.

## Phase 0: design precheck
Model: the validator (`git_checks.py`, `command_rules.py`) is a denylist speed bump that works on one shell string split into segments. The guards are hooks that act on tool input or prompts. The value is in the segment loops and regexes, and those are the files listed. Every fix is local to one function or regex row. Tests carry the rest of the value, because each row's old behaviour is pinned by a test that flips. Prior searches (`review-record.py rejections search`, `knowledge-ledger.py search`) were not run: UNVERIFIED, run both before step 1 with keywords "validator restore credential entropy retry-gate".

## Scope
In: B-F1, B-F2, B-E1, B-V1, B-F5, B-G1, B-F7 (fixes), B-F3/E2/E3/E4/E5 (pinned as documented limits). Out: B-F4 (by design, no change), B-F6 (non-main remote deletes), stale "ships unwired" text in docs/HOOKS.md:148 and .ai/HOOKS.md:66.
Owner decisions: B-V1 block remote delete of main/master = YES; B-F5 apply = YES; B-F4 no change. Fixes for F3/E2-E5 would widen default blocking or advisory output, so they stay pinned.

## Prerequisites
Worktree is on fix/ce-validator-guards. Plan approved and recorded before editing any Tier 3 file. Scratch dir for red/green copies: /private/tmp/claude-501/s/480303831880/scratchpad. No bare `git stash`. To go red, write the tests first and run them before the fix. To prove a mutant, `cp <file> $S/<name>.bak`, mutate the copy in place, run the test, then `cp $S/<name>.bak <file>` and check `git diff --quiet -- <file>`.
No red/green command below has been run (the planning session had no Bash): all are UNVERIFIED until run.

## Steps

### 1. B-F1: restore checked in every segment (commit: fix(security))
- File: src/claudekit/security/git_checks.py:13-28 (`_git_restore_args` returns at :27 on the first segment containing restore); consumer `_git_restore_violation` :31-37.
- Root cause: only the first `git restore` segment is checked, so `git restore --staged x; git restore .` passes.
- Fix: add generator `_iter_restore_args(command)` yielding the args of each git-restore segment. Keep `_git_restore_args` (first or None), because it is re-exported at command_validator.py:22,34 and tests/test_validator_split.py:17. `_git_restore_violation` becomes `any(violates(a) for a in _iter_restore_args(command))`.
- Tests (tests/test_validator_restore_linear.py): change the `old_violation` oracle to per-segment `any()`. Flip line 65 `("git restore --staged x; git restore .", False)` to True. Add `git restore --staged f && git restore g` True and `echo x; git restore --staged a; git restore --staged b` False. Docstring: "Old behaviour: only the first git-restore segment was inspected, so a later destructive restore was allowed."
- Red: edit tests only, run `python3 -m pytest tests/test_validator_restore_linear.py -q` and expect failures (the flipped case and the oracle comparison). Green: apply the fix, rerun, then `python3 -m pytest tests/test_security.py -q -k git_restore_worktree_blocked`.
- Done when: both pass and the file is still <=200 lines.

### 2. B-F2 line continuation in credential URLs, plus B-F3 pins (commit: fix(security))
- File: git_checks.py:48 (`_CRED_SEPARATORS = [;&|\n]`), :66-68 (`credential_url_violation` splits the raw command).
- Root cause: `\<NL>` is a shell line continuation, but the splitter treats the newline as a separator. `git clone \<NL>https://user:pass@host/r.git` is split in two and each piece passes.
- Fix: add `_CRED_CONTINUATION = re.compile(r"\\\r?\n")` and do `command = _CRED_CONTINUATION.sub("", command)` before the split (linear). `\\<NL>` over-joins, which only over-blocks. Keep the module stdlib-only because the differential gate loads it standalone.
- Tests (new tests/test_validator_credential_gaps.py): refused after the fix (old: allowed): `git clone \<NL>https://user:pass@host/r.git`, `git\<NL> clone https://user:pass@host/r.git`, `git clone https://user:\<NL>pass@host/r.git`. Stays allowed, documented as not a bypass: `https://user:\<NL> pass@host` (the space splits the shell word). B-F3 pins (documented limits, all ALLOWED today): `git subtree add --remote` and `git archive --remote` with creds, a password containing `/`, empty password `oauth2:@`, `x=https://u:p@h/r; git clone $x`.
- B-F3 mutant: add `subtree|archive|bundle` to `_CRED_SUBCOMMAND`. It survives today and the pin test kills it. The fix is an owner decision.
- Red: `python3 -m pytest tests/test_validator_credential_gaps.py -q` before the fix (three refusal tests fail). Green: after the fix. Also run `python3 -m pytest tests/test_validator_remote_credentials.py -q`.

### 3. B-E1 entropy scan on non-UTF-8 diffs (commit: fix(security))
- File: src/claudekit/security/cli.py:90 `findings = scan_diff(sys.stdin.read(), ...)`, in the try :83-97 with `except Exception:` at :96.
- Root cause: text-mode stdin raises UnicodeDecodeError on a diff containing `\xe9`. The broad except swallows it, so the scan silently reports nothing.
- Fix: `buf = getattr(sys.stdin, "buffer", None)`; read `buf.read().decode("utf-8", "replace")`, else fall back to `sys.stdin.read()` (existing tests use StringIO). In the except path, print `entropy-advisory: scan aborted (<ExcType>)` to STDOUT, with no content, and return rc 0. This does not break tests/test_entropy_precommit.py:56: that case removes python3 from PATH, so the entropy CLI never runs and prints nothing. Reason: pre-commit.sh:261-273 runs the scan with `2>/dev/null` and greps stdout for `entropy-advisory:`, so a stderr note would be invisible.
- Tests (tests/test_entropy_cli.py, 78 lines): (a) stdin = `io.TextIOWrapper(io.BytesIO(b"+++ b/f\n+caf\xe9\n+api_key = ..."), encoding="utf-8", errors="strict")` and the finding line is printed. Docstring: "Old behaviour: UnicodeDecodeError was swallowed and nothing was printed." (b) monkeypatch `security_cli.scan_diff` to raise, expect stdout starts with `entropy-advisory: scan aborted` and rc 0.
- Mutant: revert to `.read()`. Test (a) kills it.
- Red: `python3 -m pytest tests/test_entropy_cli.py -q` before the fix. Green: after.

### 4. B-V1 block remote delete of main/master (commit: feat(security))
- File: src/claudekit/security/command_rules.py, new row after :110 (force-push row at :108-110; `_GIT` :65, `_MAIN` :66, `_first` :58; the local delete-branch row is at ~:137-142).
- Root cause: `git push origin --delete main` and `git push origin :main` are not matched by any row.
- Fix (row, label "delete main/master on a remote"):
```
(_GIT + _first(r'\bpush\b')
 + '(?:' + _first(r'\s(?:--delete(?![-\w])|-[a-zA-Z]*d[a-zA-Z]*(?=\s|$))') + r'[^;&|]*' + _MAIN
 + '|' + _first(r'\s:(?:refs/heads/)?(?:main|master)(?=$|[\s;&|])') + ')',
 "delete main/master on a remote"),
```
- Also edit scripts/check-validator-differential.py (PATTERN_PROBES ~:235-273) to add probes `git push origin --delete main` and `git push origin :main`; `test_validator_differential.py::test_every_dangerous_pattern_has_a_probe` fails without them.
- Tests: new tests/test_validator_push_delete_main.py. Blocked: `git push origin --delete main`, `git push origin :main`, `git push origin -d master`, `git push -d origin refs/heads/main`. Allowed: `git push origin main`, `--delete feat`, `:feat`, `--delete feature/main-fix`, `-d main-v2`, `git push --dry-run origin main`, `git push origin feat:main`. Docstring: "Old behaviour: all blocked cases were allowed." In tests/test_validator_linear_patterns.py add HARD adversarial entries (e.g. `git push ` + `-d `*N + `:`) for the new label (must not match, linear). That file is 190 lines, so add at most a few lines or split by job; keep <=200.
- Risk: same over-block as the existing rows (`echo "git push origin --delete main"` is blocked, since `git` is not segment-anchored).
- Red: `python3 -m pytest tests/test_validator_push_delete_main.py -q` before the fix. Green: after, plus `python3 -m pytest tests/test_validator_linear_patterns.py tests/test_validator_differential.py tests/test_security.py -q`.

### 5. B-F5 retry gate stems, read-only exemption, unicode (commit: fix(hooks))
- File: .claude/hooks/retry-receipt-gate.py:30 (`REDO = ... (redo|re-do|reopen|re-open|retry|re-try|restart|recreate|re-create)`), receipts :31-35, use :50. Update the module docstring (lines 11-12).
- Root cause: bare word forms only. `retrying`, `retried`, `rerun`, `try again`, `restarted`, `recreating` and unicode-hyphen or zero-width variants pass; and no read-only exemption exists (owner chose to apply the behaviour change, so exempt reviewing code).
- Fix: normalise the prompt for REDO detection only (strip U+200B U+200C U+200D U+2060 U+FEFF; map U+2010-2015 and U+2212 to "-"). New REDO: `(?i)\b(?:re-?do(?:ing|ne)?|re-?open(?:s|ed|ing)?|re-?try(?:ing)?|retried|re-?start(?:s|ed|ing)?|re-?creat(?:e|es|ed|ing)|re-?run(?:s|ning)?|reran|(?:try|tried|trying|run|ran|running)\s+(?:it\s+|this\s+|that\s+|them\s+)?again)\b`. READ_ONLY: strip spans `\b(?:review|explain|read|summari[sz]e|describe|audit|inspect|analy[sz]e|trace|understand|explore|walk through|look at|grep|search|find|list)\b(?:(?!REDO)[^.\n]){0,60}?REDO\s+(?:logic|code|loop|handler|policy|behaviou?r|mechanism|helper|decorator|wrapper|strategy|backoff|implementation|function|module|middleware|semantics|works|behaves)\b` before testing REDO. The noun list holds only descriptive nouns: nouns that are also natural redo objects (tests, config, settings, count, limits, delays, budget, flow, handling) are deliberately excluded, so "Find what broke, then rerun tests" and "List the jobs and restart config" still block. The tempered `(?!REDO)` keeps a real "retry the deploy" between verb and noun from being swallowed. Receipts are checked on the raw prompt.
- Tests (tests/test_retry_receipt_gate.py, 75 lines; may need a split to stay <=200): blocked, each with docstring "Old behaviour: rc 0": retrying, retried, rerun, re-run, "try again", restarted, recreating, redoing, `re‑run`, `re​try`. Allowed: "Review the retry logic in http.py", "Explain how restart works in systemd", a prompt with a receipt, "Document the retryable error class". Must still block: "Review the retry logic, then retry the deploy.", "Review the failures and retry the deploy", "Find what broke, then rerun tests" and "List the jobs and restart config" (docstring: "read-only verb before an imperative redo object must not exempt"). "Document the retryable error class" already passes before the fix (test_retry_receipt_gate.py:58), so it is a keep-green pin, not a red-first test. Existing tests (stderr contains "live-state receipt" and "Live state:", gate_red_cases REDO_BRIEF) must stay green.
- Mutants: drop the "try again" alternative; drop the READ_ONLY sub. Each is killed by a named test above.
- Red: `python3 -m pytest tests/test_retry_receipt_gate.py -q` before the fix. Green: after, plus `python3 -m pytest tests/test_gate_proven_red.py -q`.

### 6. B-G1 test gap: `git branch -D -r` (commit: test(git-state))
- File: tests/test_git_state_branch.py (fixture `repo` has an unpushed local `feat`; use `verdict(cmd, repo["main"], 0)`). Source at .claude/hooks/git_state_victims.py:58 `if "-r" in args or "--remotes" in longs or "r" in shorts: return []`. `_flags` (git_state_args.py:46-65) clusters shorts.
- Add allowed cases: `git branch -D -r feat`, `git branch --remotes -D feat`, `git branch -rD feat`, `git branch -dr origin/feat`. Docstring states that remote-tracking deletes never lose local commits.
- Mutant M17: change line 58 to `if False:`. The suite passed 67/3979 with that mutant, so no test killed it. The new cases kill it (a deletion is flagged and the verdict changes).
- Red: copy `git_state_victims.py` to the scratchpad, mutate line 58, run `python3 -m pytest tests/test_git_state_branch.py -q` (new cases fail), restore the copy and check `git diff --quiet`. Green: unmutated run passes.
- No source change in this step.

### 7. B-F7 blocking_hooks selects by registry tier (commit: test(gates))
- File: tests/gate_red_proof.py:19 `EXIT_2` regex, :34-37 `blocking_hooks`.
- Root cause: selection by regexing source for `exit 2` / `sys.exit(2)` includes hooks that are advisory by registry tier (delegate-nudge, dod-stop-gate, reflection-gate; dispatch-registry.json:76,115,84) even though they have real `return 2` paths (delegate-nudge.py:272, dod-stop-gate.py:173, reflection-gate.py:100), forcing them into ALLOWED; a deny()-only blocking hook would be missed.
- Fix: `blocking_hooks(registry=None, hooks_dir=None, settings=None)`: the registry rows with tier == "blocking" (a file counts if ANY row is blocking, for example context-budget-gate.py), unioned with settings-only files (not in the registry, such as dispatch.sh) that match EXIT_2. Registry: dispatch-registry.json, blocking files at lines ~57-81.
- Edit tests/gate_red_cases.py: remove delegate-nudge.py (:40), dod-stop-gate.py (:41), reflection-gate.py (:37) from ALLOWED. `test_allow_list_only_shrinks` requires that.
- Tests (tests/test_gate_proven_red.py, tmp registry): a deny()-only blocking hook is included; an advisory hook with `sys.exit(2)` and a "# exit 2" comment is excluded.
- Mutant: revert to source-regex selection. The two new tests kill it. M05/M06 stay killed.
- Red: new tests with the old `blocking_hooks` fail. Green: `python3 -m pytest tests/test_gate_proven_red.py -q`. If it shows other ALLOWED drift, adjust only that.

### 8. B-E2..E5 pin documented limits (commit: test(security))
- File: new tests/test_entropy_limits.py (uses `claudekit.security.entropy` `scan_text`, `scan_diff`, `load_allow_paths`; entropy.py:44,49-54,65-68,101-113,125,157-165,163,187-198). No source change. Fixes change default advisory output and are owner decisions.
- E2: a 2100-char line before `"apiKey":"Zk9x..."` gives no finding, a short line does. Mutant: drop the `len(line) > MAX_LINE_LENGTH` guard or set it to 10**9.
- E3: `.entropy-allow` entry `src/` does not suppress `src/a.py`; `*.py` does and crosses dirs; `.gitleaksignore` `<commit>:<path>:<rule>:<line>` is read as path=commit. Mutants: fnmatch to prefix match; change `split(":",1)[0]`.
- E4: `+++ "b/\303\251.png"` is scanned and the finding path is quoted; allow entry `é.py` does not suppress `"b/\303\251.py"`. Mutant: add unquote or `_SKIP_PATH` on the stripped quote.
- E5: a `password` assignment of the 23-char value `"Xk9$mQ2vB7!tL4pR8wY3nH1"` gives none, a 300-char value none, an alpha-only value none. Mutants: MAX_VALUE_LENGTH 256 to 1000; widen the `_ASSIGN` charset with `$!`; drop the alpha/digit check in `_is_benign`.
- Each docstring says "Documented limit, pinned; see audit B-Ex". Keep <=200 lines or split by job.
- Red/green: tests pass on current source (pins). Prove each mutant by copy-mutate-run-restore (`cp src/claudekit/security/entropy.py /tmp/ce-2-entropy.orig`, mutate, run, `cp` back, `git diff --exit-code -- src/claudekit/security/entropy.py` prints nothing); each must fail its named test. `entropy.py` and `.claude/hooks/git_state_victims.py` are in `Files:` as mutation-only files: no net diff is committed.

### 9. Changelog (commit: docs(changelog))
- File: changelog.d/ce-validator-guards.md, format `### Security` then `- Fixed:` / `- Added:` bullets: F1, F2, E1, F5 fixed; V1 added; G1, F7, pins as tests.
- Done when: `python3 scripts/build-changelog.py --check` passes.

## Testing strategy and validation
Per step: the red/green commands above. Before done: `python3 -m pytest tests/ -q`; `ruff check src/ tests/ scripts/ .claude/operations/scripts/`; `mypy`; `python3 scripts/gen-docs.py --check`; `python3 scripts/gen-registry.py --check`; `python3 scripts/gen-plan-index.py --check`; `python3 scripts/build-changelog.py --check`. No .sh edited, so shellcheck is not needed. No settings.json or hook registration edits.

## Rollback
One commit per step: `git revert <sha>` per step. No data or settings migration.

## Risk
- B-V1 over-blocks quoted mentions like existing rows; accepted. A new regex must stay linear (HARD entries guard that).
- B-F5 widens the default blocking for retry prompts (owner-approved); the READ_ONLY exemption can be abused ("review ... retry logic, then retry the deploy" is tested to block).
- B-F2 `\\<NL>` over-joins: harmless over-block.
- GOD-NODE blast radius: git_checks.py and command_rules.py feed the validator for every Bash command; the differential and linear-pattern gates cover them. UNVERIFIED: project-graph query not run.
- UNVERIFIED: no command in this plan has been run; line numbers were re-grepped in the worktree for B-F1, F2, E1, V1, F5, G1, F7 only.

## Open
B-F6 non-main remote deletes (out of scope). Owner decisions needed for fixes to B-F3 (subtree/archive/bundle), E2 (windowed scan), E3 (dir prefix, gitleaks 4-field), E4 (unquote paths), E5 (charset). Audit F2 probe 3 is not a bypass. The audit asked for a stderr note for E1; this plan uses stdout because pre-commit.sh drops stderr.

## Code quality
Stdlib only; src files <=300 lines; test files <=200; regression test for every fix with the old behaviour in the docstring.
