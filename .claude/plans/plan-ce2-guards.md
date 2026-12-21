# Plan: ce2-guards (batch G: B-F10 comment fix, B-F6 branch-ref and history-erase guards)

## Status / next step
- **Status:** ready for review (all owner answers folded in, 2026-12-16)
- **Next step:** Step 1 (B-F10), then Step 2 (B-F6), then Step 3 (changelog)
- **Steps:** Step 1 B-F10 stale header comment; Step 2 B-F6 (2a plain `update-ref` move, 2b remote delete, 2c history erasure, 2d `filter-branch`, 2e flipped tests and docs); Step 3 changelog fragment
- **Moved to write-up (PR body, no step, no file):** B-F9 split deferred by the owner; `index.lock` not reproduced by gate 4a
- **Open owner decisions:** none

Tier: 3 (guard hooks and the security validator are Tier 3 source)
Plan-Id: ce2-guards
Branch: fix/ce2-guards (worktree claudekit-ce2-guards, from origin/main 755b0cd5)

Files:
  `src/claudekit/security/git_checks.py`
  `tests/test_git_checks_header.py`
  `.claude/hooks/git_state_victims.py`
  `.claude/hooks/git_state_refs.py`
  `.claude/hooks/git_state.py`
  `.claude/hooks/concurrency-guard.py`
  `tests/test_git_state_update_ref_move.py`
  `tests/test_git_state_remote_delete.py`
  `tests/test_concurrency_guard_history_erase.py`
  `tests/test_git_state_refs.py`
  `tests/test_git_state_refs_bypass.py`
  `.ai/CONCURRENCY.md`
  `changelog.d/fix-ce2-guards.md`

Step files (which step writes what; the list above is the union):

| Step | Files written |
|---|---|
| 1 B-F10 | `src/claudekit/security/git_checks.py`, `tests/test_git_checks_header.py` |
| 2 B-F6 | `.claude/hooks/git_state_victims.py`, `git_state_refs.py`, `git_state.py`, `concurrency-guard.py`, `tests/test_git_state_update_ref_move.py`, `tests/test_git_state_remote_delete.py`, `tests/test_concurrency_guard_history_erase.py`, `tests/test_git_state_refs.py` (flips lines 82-84), `tests/test_git_state_refs_bypass.py` (moves line 70), `.ai/CONCURRENCY.md` |
| 3 | `changelog.d/fix-ce2-guards.md` |

No settings or hook-registration file is written. No new hook module is added (all logic goes into existing files), so the hook-inventory, hook-count and hook-delivery tests need no edit.

## Agreed rules checked
`ck decide match --text` was run by the main session for each batch topic ("git guard update-ref", "install lock", others): no project rule matched; only G-027 (general goal flow) on one unrelated query. No contradiction. B-F4 (credential refusal on prose) is settled and not reopened. G-040 applies to every new file (new tests under 200 lines; the hook helper modules stay under 300 lines). `concurrency-guard.py` is already far over 300 lines (pre-existing debt; its split, B-F9, is deferred by the owner), so Step 2 keeps its additions to the minimum and puts logic in the `git_state_*` modules.

Phase 0 priors (run by the main session, output in the scratchpad `priors.txt`): `update-ref` has no rejection and 8 ledger entries, `concurrency-guard` has no rejection and 2 ledger entries, `git_state_victims` has no match, `install lock` has 4 rejections and 2 ledger entries. Every hit matched on one generic word (score 3, "ref" or "guard") and none concerns branch-ref writers; I did not find a validated match, and the misses are treated as unknown, not as clearance.

## Phase 0: design precheck
Ownership model: the command validator is the package `src/claudekit/security/` (`command_validator.py` plus siblings). The fail-open gates load it together with its siblings (`changelog.d/ce-validator-split.md:2`) and `.claude/operations/scripts/vendor_security.py:66-68` copies every `.py` of the package into `<dest>/vendor/claudekit_security/`. Git verdicts live in `.claude/hooks/concurrency-guard.py`; its read-only repo-state probes live in `git_state.py`, which re-exports `git_state_args.py`, `git_state_refs.py`, `git_state_victims.py` (`git_state.py:12-48`). The value of B-F10 sits in `git_checks.py`. The value of B-F6 sits in `git_state_victims.py` (which refs a command writes), `git_state_refs.py` (the probes that count lost commits), `git_state.py` (re-exports and the any-of helpers), and `concurrency-guard.py` (`_destroy_check`, `_maybe_destructive`, the rule tables, `denial_message`). Every one of them is in `Files:`. Path correction: the audit names `.claude/hooks/git_checks.py:46-47`; that file does not exist, the file is `src/claudekit/security/git_checks.py`.

## Overview

| Row | Verdict | Plan |
|---|---|---|
| B-F10 stale comment | Confirmed by reading (`git_checks.py:51-52`) | Step 1 |
| B-F6 branch-ref writers not blocked | Confirmed: `git_state_victims.py:24-25` returns no victim without `-d`; `concurrency-guard.py:1792-1795` sends only `branch`, `update-ref`, `push`, `fetch` to `_destroy_check` and returns None for `reflog`, `gc`, `prune`, `filter-branch` | Step 2, owner approved all of C1-C4 |
| B-F9 split of concurrency-guard.py | Owner: deferred | Write-up line below |
| Stale `.git/index.lock` | Gate 4a run by the main session: NOT REPRODUCED | Write-up line below |

Write-up lines (go into the PR body, not into any file):
- B-F9: "concurrency-guard.py stays one file (2001 lines). Deferred by the owner; the mutation suite `tests/test_concurrency_guard.py` MUTANTS (anchor text replaced in the guard source) must be reworked first, so the split needs its own plan."
- index.lock: "checkpoint-gate cannot leave `.git/index.lock`: with a clean filter that sleeps 8 s and a stat-dirty file, `perl -e 'alarm 2; exec @ARGV' git stash create x` returned rc=142 and left no `.git/index.lock`; `git update-index --refresh` under the same alarm left none either (gate 4a, main session, Pro, git 2.x)."

## Scope
In: B-F10 and B-F6 (C1-C4). Out: B-F4; B-F9 and index.lock (write-up only); read-dedupe, dod-stop-gate, loop-detect (batch H); `install.sh` (batch I); session-start.sh, review-risk (batch R); build-changelog and decide scripts (batch S); settings and hook registration (owner-only). No rule is added to the dispatch registry; `history-erase` is a rule id inside the existing `concurrency-guard` hook.

## Prerequisites
Worktree on fix/ce2-guards. Plan reviewed >= 90 and recorded before any Tier 3 edit (plan-gate). Tests run on the Pro through `ck-bg` (targeted); the full suite runs once in the main session. No reviewer or panel log was supplied for this batch, so no panel Major is addressed here; the reviewer's findings come through the normal revision loop.

## Implementation steps

### Step 1 - B-F10: correct the stale header comment
File: `src/claudekit/security/git_checks.py`.
Root cause: lines 45-52 are the comment block over `_CRED_SEPARATORS` (line 53). Its last sentence, lines 51-52, reads "Kept in this file, not a sibling module, because the differential gate and the vendored copy load this file on its own." That has been false since `changelog.d/ce-validator-split.md:2` (the gates load the module together with its siblings), and the vendored copy ships every `.py` of the package (`vendor_security.py:66-68`). A later plan (`plan-ce-entropy-secret.md:42`) rejected a change on the strength of this sentence, so it misleads decisions.
Change: replace only that sentence with: "It lives in this module because it is a git-command check about command text, not file content. Nothing requires one file: the fail-open gates load the module with its siblings and the vendored copy ships the whole package (tests/test_validator_loaders.py)." No code line changes. Leave `plan-ce-entropy-secret.md` alone (a record of its time).
Red-first test: new `tests/test_git_checks_header.py` (about 40 lines):
- `test_header_does_not_claim_the_file_loads_alone`: read the file text, assert `"load this file on its own"` is absent. Old text: present, so red.
- `test_vendored_copy_ships_the_sibling_modules`: run `vendor_security.py <tmp-dest>` (usage at `vendor_security.py:16`) and assert `<tmp-dest>/vendor/claudekit_security/git_checks.py` and `.../command_rules.py` both exist. It states the fact the new sentence relies on. Green before and after (a guard, not a red case).
Done when: both tests green, `python3 -m pytest tests/test_validator_loaders.py -q` green, `ruff check src/ tests/` clean.

### Step 2 - B-F6: the ref and history writers the guard does not judge
Judging model today (read in the worktree): a command is judged by the commits it would lose. `branch -D`, `update-ref -d` and the forced/delete `push .`/`fetch .` forms name local branches (`git_state_victims.py:18-91`); the probe `any_only_on_branch` (`git_state.py:83-84`) denies only when a named branch holds commits reachable from no other branch and no remote-tracking ref (`only_on_branch`, `git_state_refs.py:128-132`). So a fully merged or pushed branch is deleted without a denial today. Every new decision below keeps that shape: victims are commits that would be lost, and a branch whose commits live elsewhere is never newly blocked. The rule id for C1 and C2 stays `branch-unpushed-destroy`; C3 and C4 add `history-erase`. Escape for both is the existing `CK_ALLOW_BROAD_GIT=1`; the `minimal` profile stays WOULD-BLOCK only (handled by the existing escape and profile code).

Exact decision per command:

| Command | Decision |
|---|---|
| C1 `update-ref refs/heads/X <new> [<old>]` (also `-m why`, `--no-deref`), `update-ref HEAD <new>` with HEAD attached | Deny `branch-unpushed-destroy` when X has commits reachable from no other branch and no remote AND not reachable from `<new>` (they would be lost). Allow: fast-forward, X fully pushed or merged elsewhere, X does not exist (create), `refs/tags/*` and other non-branch refs, `update-ref --no-deref HEAD <new>` (only HEAD detaches; the branch keeps its commits). If X holds such commits and `<new>` cannot be resolved by the hook: `state-unreadable` (deny), because a `$VAR` or `$(...)` value may be a real revision at run time |
| C2 `push <remote> --delete\|-d X`, `push <remote> :X` (empty source) | Deny `branch-unpushed-destroy` when `<remote>` is a configured remote AND `refs/remotes/<remote>/X` exists AND holds commits reachable from no local branch and no other remote-tracking ref. Allow: X still exists locally or its commits are in another branch or on `<remote>/main` (merged), no tracking ref for X, `<remote>` not a configured remote (a URL; the local repo holds no record to judge), tags, `-n`/`--dry-run` |
| C3 `reflog expire` with `--expire` or `--expire-unreachable` set to `now`, `all` or `0` (fused or separate value) | Deny `history-erase` |
| C3 `gc --prune=now\|all\|0` (fused only; a bare `--prune` means 2 weeks) | Deny `history-erase` |
| C3 `prune` without `--expire`, or with `--expire` now/all/0, and without `-n`/`--dry-run` | Deny `history-erase` (git prune with no `--expire` removes every unreachable object at once) |
| C4 `filter-branch -f\|--force` (flags before `--`) | Deny `history-erase` |
| Allowed, unchanged | `gc`, `gc --auto`, `gc --prune` or `--prune=<age>`, `reflog`, `reflog show`, `reflog delete <entry>` (one named entry), `reflog expire` with default or aged values, `prune -n`, `prune --expire=<age>`, `filter-branch` without `-f` (git writes `refs/original/*` backups of every rewritten ref and refuses to start over an existing backup, so no commit is lost), `worktree prune`, `remote prune`, `fetch --prune` |

Why C3 and C4 are text-only: there is no per-branch victim set to count (unreachable objects and reflog entries are repo-wide), so, as for `reset --hard`, the explicit immediate-expiry spellings are denied by command text and the default-age forms stay allowed (git keeps 14 and 90 days). Residuals, written into `.ai/CONCURRENCY.md`: a short non-zero age such as `--expire=1.second.ago`, `-c gc.pruneExpire=now` and other config-driven expiry, `maintenance run --task=gc`, a remote force-push overwrite (`push origin +main:feat`), and a `refs/remotes` tracking ref that is stale against the real remote.

Why the full form of C1 (not the lite form): lite would reuse `any_only_on_branch` unchanged and deny every `update-ref` move of an unpushed branch, including the plumbing flow `update-ref refs/heads/feat $(git commit-tree ... -p feat)`, which loses nothing. The full form is one `rev-list` call that counts exactly the victims (commits only on X and not in `<new>`), so it is a strict subset of what lite denies and matches the "commits that would be lost" model used for `branch -D`. Existing `branch -f` and `push . +x:feat` stay as they are (they deny a fast-forward too); that is not changed here.

#### 2a. Plain `update-ref` move (C1)
`.claude/hooks/git_state_victims.py`: replace the line-19 comment ("Plain moves ... stay a documented residual") with a pointer to the new function, and add `moved_branches(sub, args) -> List[Tuple[str, str]]`. It returns `[]` unless `sub == "update-ref"`, no `-d`/`--delete`, no `--stdin` (stdin already returns `["*"]` at lines 21-23), and `operands` has at least 2 items with `operands[0]` equal to `HEAD` or starting with `refs/heads/`. A `--no-deref` flag with `HEAD` returns `[]`. Otherwise `[(_head_name(operands[0]), operands[1])]`. `_update_ref_victims` (delete path, line 18-28) is not changed.
`.claude/hooks/git_state_refs.py`: add `branch_move_loses(cwd, name, newrev) -> bool`: raise `StateUnreadable` when `newrev` is empty or starts with `-`; return `bool(_git(cwd, "rev-list", "-1", "refs/heads/" + name, "--not", newrev, "--exclude=" + name, "--branches", "--remotes").strip())` (the same `--exclude ... --branches --remotes` shape as `only_on_branch`, lines 128-132). A bad `newrev` makes git exit non-zero, which `_git` turns into `StateUnreadable` (fail closed).
`.claude/hooks/git_state.py`: import `moved_branches` and `branch_move_loses` into the re-export blocks (lines 20-48) and add `any_move_loses(cwd, moves)`: for each `(name, newrev)`, expand `HEAD` to the current branch via `_expand` (detached HEAD yields nothing); true when `branch_exists(cwd, n)` and `branch_move_loses(cwd, n, newrev)`.

#### 2b. Remote branch delete (C2)
`git_state_victims.py`: add `remote_deleted_branches(sub, args) -> List[Tuple[str, str]]`. Only `sub == "push"`. Use `_flags(args, "push")`; return `[]` on dry-run (same test as `_refspec_victims`, lines 35-36), when there are no operands, or when `operands[0] == "."` (local targets are the existing `_refspec_victims` job). `delete` is `d` in shorts or `--delete` in longs. For each `spec` in `operands[1:]`: with delete, the name is `spec`; otherwise only a spec whose source is empty (`:X`, optionally `+:X`) counts and the name is the part after the colon. Map names through `_head_name` and drop `None` (tags and other `refs/...`). Return `(operands[0], name)` pairs.
`git_state_refs.py`: add `remote_names(cwd)` (`_git(cwd, "remote").split()`) and `only_on_remote_branch(cwd, remote, name)`: true when `refs/remotes/<remote>/<name>` exists (`rev-parse --verify --quiet`, ok codes 0 and 1) and `rev-list -1 refs/remotes/<remote>/<name> --not --branches --exclude=<remote>/<name> --remotes` is non-empty. `--exclude` patterns for `--remotes` are relative to `refs/remotes/` (CHANGELOG_AI note on the P4 fix: they are relative to the namespace, so the full-ref spelling matched nothing). If the red test shows `--exclude` after `--branches` does not behave, build the `--not` list from `for-each-ref --format=%(refname) refs/heads refs/remotes`, dropping the target ref.
`git_state.py`: re-export both and add `any_remote_delete_loses(cwd, deletes)`: true when any `(remote, name)` has `remote in remote_names(cwd)` and `only_on_remote_branch(cwd, remote, name)`.

#### 2c/2d. The guard wiring and history erase (C3, C4)
`.claude/hooks/concurrency-guard.py` (read in windows; edits are small and sit at 1447-1474, 1537-1564, 1792-1795 and 1907-1929; none of these regions holds a `MUTANTS` anchor of `tests/test_concurrency_guard.py` — grep for `_destroy_check`, `_maybe_destructive`, `STATE_RULES`, `denial_message` and `update-ref` in that file found none):
- `FIXES` (line 1447): add `"history-erase"` with the text "omit the immediate expiry (plain `git gc` and `git reflog expire --all` keep recent history), or confirm and re-run with CK_ALLOW_BROAD_GIT=1". Do NOT add it to `STATE_RULES` (1471-1474): it is decided from command text.
- `_branch_probe` (1537): becomes `_ref_write_probe(names, moves, deletes)` returning `lambda cwd: (names and git_state.any_only_on_branch(cwd, names)) or git_state.any_move_loses(cwd, moves) or git_state.any_remote_delete_loses(cwd, deletes)`, each part skipped when its list is empty so a harmless command makes no git call beyond today's.
- `_destroy_check` (1556): `names`, `moves = git_state.moved_branches(sub, args)`, `deletes = git_state.remote_deleted_branches(sub, args)`; return None when all three are empty, else `_state_check("branch-unpushed-destroy", ...)` with the combined probe (so the existing `state-cwd-changed`, `-C` and `state-unreadable` handling applies unchanged).
- `_maybe_destructive` (1541, used only when `git_state` is missing): `update-ref` becomes always destructive (any form can move a branch); `push` also when `--delete` or a short cluster containing `d` is present, or any token starts with `:`. `git push origin main` stays allowed (existing test `tests/test_git_state_refs.py:78`).
- New `_history_erase(sub, rest) -> bool` placed after `_destroy_check` (about 30 lines, stdlib, no module state), implementing the C3/C4 rows of the table on the raw tokens after the subcommand: `IMMEDIATE = ("now", "all", "0")`, values lower-cased; `--name=value` and `--name value` forms for `--expire`/`--expire-unreachable`; `gc` only the fused `--prune=`; `prune` allowed when `-n`/`--dry-run` is present or `--expire` carries a non-immediate value; `filter-branch` only the literal tokens `-f`/`--force` before `--`. Dispatch before the final `return None` at line 1795: `if sub in ("reflog", "gc", "prune", "filter-branch") and _history_erase(sub, args[1:]): return sub, "history-erase"`. It does not depend on `git_state`, so it works when the helper is missing.
- `denial_message` (1907): add a branch before the `STATE_RULES` one: `if rule == "history-erase": return "%s: `git %s` refused (history-erase) - it erases the recovery history (reflog entries, unreachable objects or the filter-branch backup) that lets lost work be restored. Instead: %s. Deliberate? re-run with %s=1 (logged)." % (HOOK_NAME, subcommand, FIXES[rule], ESCAPE_ENV)`. The generic message ("tree-wide git ...") would be wrong for this rule.

#### 2e. Tests that flip, new tests, docs
Flips (verified by reading the current text):
- `tests/test_git_state_refs.py:82-84` `test_residual_update_ref_move_is_not_guarded` (`git update-ref refs/heads/feat HEAD`, rc 0 while `feat` is unpushed and HEAD=main is not a descendant) becomes `test_update_ref_move_that_loses_unpushed_commits_is_denied`: `verdict(..., 2, RULE)`, docstring rewritten. Keep `test_residual_pull_rebase_is_not_guarded` as is. Also update the module docstring (line 1) and the harmless list: line 47 `git push origin :feat` stays rc 0 (feat has no `origin/feat` tracking ref in this fixture, so C2 does not apply) and line 48 `git push origin feat` stays rc 0.
- `tests/test_git_state_refs_bypass.py:70` `git update-ref -m why refs/heads/feat HEAD` sits in `test_everyday_forms_stay_allowed`. It has the same facts (feat unpushed, HEAD=main) so it becomes rc 2: move it to the denied list `test_bypass_forms_are_denied` (lines 22-43). Lines 66-69 of that file (`push origin feat`, `push origin +main:feat`, `push origin :feat`, `push -o x origin feat`) stay rc 0 for the same reason as above.
- The brief's earlier probe said these five forms were rc 0; the new tests below carry the red-first proof.

New `tests/test_git_state_update_ref_move.py` (about 110 lines; fixtures from `tests/_git_state_fixtures.py`: `make_repo`, `branch_at_new_commit`, `g`, `verdict`, `escape_and_minimal`, as at `test_git_state_refs.py:7-24`). Each docstring states the old behaviour (rc 0):
1. Denied rc 2 `branch-unpushed-destroy`: `update-ref refs/heads/feat main`, `-m why refs/heads/feat main`, `refs/heads/feat main <feat's old sha>`, `--no-deref refs/heads/feat main`, `update-ref HEAD main` with `feat` checked out.
2. Allowed rc 0 (guards, green before and after except where noted): fast-forward to a descendant made with `git commit-tree -p feat`; move after `git push origin feat` (pushed); create `refs/heads/newbranch`; `refs/tags/t`; `update-ref --no-deref HEAD main` with feat checked out; a fully merged branch (feat's commit already in `origin/main`) moved to `main`; `update-ref -d refs/heads/feat` still rc 2.
3. Unresolvable value with a unique-commit branch: `update-ref refs/heads/feat doesnotexist` rc 2 `state-unreadable`; the same with `$NEW`.
4. `escape_and_minimal("git update-ref refs/heads/feat main", ...)`; missing helper (copy the hook alone, as at `test_git_state_refs.py:72-79`): `update-ref refs/heads/x main` rc 2 `state-unreadable`, `push origin main` rc 0.

New `tests/test_git_state_remote_delete.py` (about 100 lines):
1. Denied rc 2: `branch_at_new_commit` feat, `g push origin feat`, `g branch -D feat` (allowed: pushed), then `push origin --delete feat`, `push -d origin feat`, `push origin :feat`, `push origin --delete refs/heads/feat`. Old: rc 0.
2. Allowed rc 0: feat still local after pushing (`push origin :feat`); feat's commit merged (`g push origin feat:main`, `g branch -D feat`, then `push origin --delete feat`); no tracking ref (`push origin :nope`); URL remote (`push <origin path> --delete feat`); `push -n origin :feat`; `push origin :refs/tags/t`.
3. `escape_and_minimal` on a denied form; `cd <dir> && git push origin :feat` gives `state-cwd-changed`.

New `tests/test_concurrency_guard_history_erase.py` (about 90 lines; the hook only reads the command, nothing is executed): rc 2 `history-erase` for `git reflog expire --expire=now --all`, `--expire=all --all`, `--expire-unreachable=now --all`, `reflog expire --expire now --all`, `--expire=0 --all`, `git gc --prune=now`, `git gc --aggressive --prune=all`, `git prune`, `git prune -v`, `git prune --expire=now`, `git prune --expire now`, `git -C <repo> gc --prune=now`, `git filter-branch -f --tree-filter true HEAD`, `git filter-branch --force --msg-filter cat`; old: rc 0. Rc 0 for `git gc`, `git gc --auto`, `git gc --prune`, `git gc --prune=2.weeks.ago`, `git reflog`, `git reflog show`, `git reflog delete HEAD@{1}`, `git reflog expire --all`, `git reflog expire --expire=90.days.ago --all`, `git prune -n`, `git prune --dry-run`, `git prune --expire=2.weeks.ago`, `git prune --expire 2.weeks.ago`, `git filter-branch --tree-filter true HEAD`, `git worktree prune --expire now`, `git remote prune origin`, `git fetch --prune`. Message check: stderr holds `history-erase` and not `tree-wide`. `escape_and_minimal` on `git gc --prune=now`. Missing helper: the copied-alone hook still denies `git gc --prune=now` with `history-erase`.

Docs: `.ai/CONCURRENCY.md:83` (the rule-table row for `branch-unpushed-destroy`) gains "plain `update-ref <branch> <new>` and `push <remote> --delete`/`:branch` that would lose commits held nowhere else"; add a row for `history-erase`; at line 575 (P4 residuals) remove "`update-ref <ref> <sha>` (move)" and add the residuals listed above. Both lines are very long; the implementer edits them with exact quoted fragments (Grep `-o` to copy the fragment).

Done when: the three new test files green, plus `tests/test_git_state_*.py` and `tests/test_concurrency_guard.py` (it holds the MUTANTS suite: run the whole file, because a changed anchor fails there) green via `ck-bg`; `ruff check`, `mypy`, `python3 scripts/gen-docs.py --check`.
Not verified in this planning session (no shell was available): the exact `rev-list --exclude` behaviour for `--remotes` and `prune` default expiry; Step 2's red tests are what prove both, and the fallback for the first is written in 2b.

### Step 3 - changelog fragment
File: `changelog.d/fix-ce2-guards.md`, written last, in the style of `changelog.d/ce-validator-split.md` (a `###` heading, one bullet per item): `### Fixed` for the B-F10 comment and `### Changed` for B-F6 (the guard now denies a plain `update-ref` move, `push <remote> --delete`, `reflog expire`/`gc --prune`/`prune` with immediate expiry, and `filter-branch -f`, each only where commits would be lost or history erased; escape `CK_ALLOW_BROAD_GIT=1`).
Done when: `python3 scripts/gen-docs.py --check` and the changelog tests stay green.

## Owner decisions (answered 2026-12-16)
- B-F6: build now; owner approved closing C1, C2, C3 and C4 (plain `update-ref` move, `push --delete` / `push origin :feat`, `reflog expire` / `gc --prune=now` / `prune`, `filter-branch`). Picks inside it: C1 full form, C2 judged by remote-tracking refs, C3 under the new rule `history-erase`, C4 only with `-f`.
- B-F9: deferred (write-up line, no step).
- index.lock: not reproduced by gate 4a (write-up line, no step).
- B-F4: settled, not reopened.

## Owner-only commands
None: no settings or registration change. `concurrency-guard.py` is already registered.

## Testing Strategy
Red first for every behaviour change (each docstring states the old rc 0). Targeted: Step 1 `python3 -m pytest tests/test_git_checks_header.py tests/test_validator_loaders.py -q`; Step 2 `python3 -m pytest tests/test_git_state_*.py tests/test_concurrency_guard_history_erase.py tests/test_concurrency_guard.py -q`. Full suite once at the end in the main session.

## Validation commands
```
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
shellcheck install.sh .claude/hooks/*.sh
ck doctor --strict
```

## Rollback Plan
One commit per step; `git revert <sha>` restores it. Step 1 is a comment. Step 2 touches only the hook files and tests named; reverting it returns the old residuals.

## Risk Assessment
- New false denies: C1 denies moving an unpushed branch to a revision that drops its commits; C2 denies deleting a remote branch whose commits sit nowhere else locally, which includes a squash-merged branch whose local copy was already deleted (the same case `branch -D` denies today; the FIXES text for the rule already tells the user to confirm on the remote and use the escape); C3/C4 deny scripts that run `gc --prune=now`, `prune` or `filter-branch -f`. Mitigation: `CK_ALLOW_BROAD_GIT=1`, and deletes of fully merged or pushed branches stay allowed.
- Fail direction: an unresolvable `update-ref` value on a branch with unique commits becomes `state-unreadable` (deny); this also denies plumbing that passes `$(git commit-tree ...)` for an unpushed branch, because the hook cannot expand it. Accepted, with the escape.
- Stale tracking refs: C2 judges the local `refs/remotes/<remote>/X`, which can lag the real remote (residual, documented).
- Blast radius: `concurrency-guard.py` is pinned by `tests/test_concurrency_guard.py` (MUTANTS anchors) and named by the hook-inventory tests; edits sit outside every anchor and the whole file is run. `project-graph.py` was not run (no shell); treat the guard as a god node.
- Wrap-up: `.ai/CHANGELOG_AI.md` and `.ai/SESSION_STATE.md` updates are the main session's end-of-work step and are not in `Files:`; if plan-gate binds them, stop and report.

## Code Quality
Stdlib only, Python 3.9 syntax, bash-3.2 not touched. New test files under 200 lines; `git_state_victims.py` (92 lines), `git_state_refs.py` (173) and `git_state.py` (85) stay under 300 after the additions. No module-level mutable state added. One helper per repeated check (`any_move_loses`, `any_remote_delete_loses`, `_history_erase`).

HANDOFF TO: reviewer
---
Plan File: .claude/plans/plan-ce2-guards.md
Complexity: Complex
Files Affected: 13
Steps: 3
Risk Level: Medium
