# Plan: P4 Git safety guards - state-aware stash / rebase / branch-destroy

Status: revised after review (86 REVISE), awaiting re-review. Next step: Step 1.
Tier: 3 (security hook; edits `concurrency-guard.py`, a blocking enforcement hook)
Files: .claude/hooks/concurrency-guard.py, .claude/hooks/git_state.py, tests/test_concurrency_guard.py, tests/_git_state_fixtures.py, tests/test_git_state_stash.py, tests/test_git_state_rebase.py, tests/test_git_state_branch.py, tests/test_hook_delivery.py, tests/test_hook_count.py, .ai/CONCURRENCY.md, CHANGELOG.md, .ai/SESSION_STATE.md, .ai/CHANGELOG_AI.md, .claude/plans/plan-ce-p4-git-guards.md

## Overview

Goal: close the three work-loss gaps left after `plan-work-loss-protection.md` (A-D) and commit 982a8196
(concurrency-guard.py). Result: three new STATE-aware denial rules, no new hook, no registration change.

## Phase 0 design precheck

Ownership model: git has ONE `refs/stash` and ONE object store per repo, shared by every linked worktree; each
worktree owns exactly one checked-out branch (git forbids the same branch in two worktrees). So "whose work is
this?" is answerable from git state alone: a stash entry's subject is `WIP on <branch>:` or `On <branch>:`
(the owner), a branch's unpushed commits are those reachable from no remote and no other local branch, and a
rebase's blast radius is the other worktrees' HEADs. The value sits in `.claude/hooks/concurrency-guard.py`
(already dispatched as a blocking Bash hook: `dispatch-registry.json:64`) - the model covers the files. No
settings/registry edit is needed.

Prior searches (run by the main session 2026-12-13; output in
`/Users/omarmokhtar/IdeaProjects/claudekit/.claude/plans/phase0-chaosengine-2026-12-13.txt`, sections "=== git
stash rebase guard worktree" and "##### ck decide match"): 4 rejection hits, the one that matters is
`security-guard-hardening` round 2 (REVISE 86): its MAJOR was a test "that cannot fail" for new guard rows, and
its MINOR was a payload shape copied from a test file with no subprocess/`ECC_HOOK_PROFILE` use. This plan
answers both: every test below runs the real hook as a subprocess with `ECC_HOOK_PROFILE` forced and asserts
exit code + stderr against real git state (the payload shape is taken from `tests/test_concurrency_guard.py:
653-670`, which does spawn the hook), and the former "mutation-style" test is replaced by a behavioural one
(Step 5). Ledger hits were unrelated (CLI config/cwd reflection notes); no prior art for stash/rebase guards.

## Agreed rules checked

- G-003 (never delete files not merged into main): TOUCHED, SUPPORTED. R3 (`branch-unpushed-destroy`) and R1
  (`stash drop` of another branch's entry) refuse destroying unmerged work; no rule is relaxed.
- G-040 (new code starts clean: source > ~300 lines / test > 200 lines split by job, no module-level mutable
  state, one helper for repeated checks): TOUCHED, APPLIED. It is why the new logic lives in
  `git_state.py` and four small test files rather than another ~150 lines in the 1856-line guard.
- G-036 (independent work in parallel): not touched (planning-time rule; Steps 3-4 test files are independent).
- G-034, G-041, G-042: not touched (games tests, Allure, UI mocks).
No rule is contradicted; no supersede needed.

## Already built (evidence, do NOT re-plan)

Plan A (command guard) - `src/claudekit/security/command_validator.py`, wired by `.claude/hooks/command-guard.sh`
(Bash hook; profile `strict` + `standard` block, header lines 8-10):
- `rm`, `rmdir`, `shred` are in `BLOCKLIST` ("NEVER allowed, even in unsafe mode"), lines 40-50.
- `git reset --hard` :88, `git clean -f/--force` :89-90, `git checkout -- <p>` :91, `git checkout .` :92,
  `git stash drop|clear` :93, `git checkout|switch -f/--discard-changes` :121-123, `git rebase -x/--exec`
  :124-125, `git restore` except pure `--staged` (`_git_restore_violation`, :137-149, called :503).
- python/node `rmtree`/`unlink` bodies :110-112; `git push --force` to main/master :96; `branch -D main` :114.

Plans B/C/D are ops-engine / session-start work, outside this package.

Commit 982a8196 - `.claude/hooks/concurrency-guard.py` (dispatched blocking, `dispatch-registry.json:64`,
`profiles.py:65`, tests `tests/test_concurrency_guard.py`, 120 tests): tree-wide `add/commit -a`, `reset
--hard|--merge|--keep|bare`, `checkout|restore|switch` force or tree-wide, `clean -f/-i`, `rm` tree-wide,
`worktree remove --force` (rules at :1439-1450 and `decide_git` :1453-1661); stash is deny-by-default except
`STASH_RESTORATIVE` (:138-140) and scoped `stash push <path>` (:1628-1644); escape `CK_ALLOW_BROAD_GIT=1`
(:78, :1847); `minimal` profile = WOULD-BLOCK log only (`blocking_enabled` :244).

Verdict per requested item:
- (a) BUILT, and stricter than asked: `rm`, `reset --hard`, `clean -f`, `checkout --` are blocked
  UNCONDITIONALLY, not only when work is at risk. A work-aware version would be a relaxation, so no step.
  ONE real residual: destroying a BRANCH that holds unpushed commits (`git branch -D b`, `branch -f b`,
  `checkout -B b`, `switch -C b`) - only main/master `-D` is covered (:114). Planned as rule R3.
- (b) PARTLY built: unscoped/bare `stash`, `push`, `save`, `clear` already denied always. GAP: `stash
  pop|apply|drop` are in `STASH_RESTORATIVE` so they are allowed, but the stack is shared across worktrees:
  bare `git stash pop` in worktree B applies/removes worktree A's newest stash. Planned as rule R1.
- (c) NOT built: only `rebase -x` is denied. Planned as rule R2.

## Scope

In: R1 stash ownership, R2 rebase dependency, R3 unpushed-branch destroy; all only when `git worktree list`
shows more than one worktree (R3: always, since a lone checkout loses data too).
Out: relaxing the unconditional blocks in (a); `push --force` on non-main branches; `reflog expire` / `gc
--prune`; ops-engine B/C/D; making stash push require a tag (not needed: the branch name already in every
stash subject is the unique tag, so enforcement is on CONSUMPTION, which is where the cross-worktree loss
happens).

## Rules (definitions)

State helper (new `.claude/hooks/git_state.py`, stdlib only, Python 3.9 syntax, `git` via `subprocess.run`
list argv, `timeout=5`, env `GIT_OPTIONAL_LOCKS=0`, no shell). Exposes `worktrees(cwd)`, `stash_owner(cwd, ref)`,
`current_branch(cwd)`, `unpushed(cwd, rev)`, `other_heads(cwd)`. Any git failure other than "not a git
repository" raises `StateUnreadable`; `concurrency-guard.py` turns that into a deny (rule id `state-unreadable`)
- fail closed. "Not a git repository" -> allow (git itself will fail the command).

- R1 `stash-foreign` - `stash pop|apply|drop [<ref>]` with >1 worktree. Resolve target entry: no operand ->
  `stash@{0}`; `stash@{N}`/`N` -> N; any other revision -> `git rev-parse` it and match against
  `git stash list --format=%H%x09%gs`; unresolvable -> deny. Owner = regex `^(?:WIP on|On) ([^:]+): ` on the
  subject. Deny unless owner == current branch. Detached HEAD (`symbolic-ref -q HEAD` fails) -> deny with fix
  "check out a named branch first". Single worktree -> unchanged (allow). Fix text: `git stash list`, then
  `git stash pop stash@{N}` for YOUR branch's entry. DOCUMENTED OVER-BLOCKS (accepted, in the denial text and
  `.ai/CONCURRENCY.md`): (i) an entry owned by ANOTHER branch is denied even when the owner branch no longer
  exists or the user really means to move it ("stash on A, pop on B on purpose"); (ii) free-form subjects from
  `git stash store -m "<text>"` / `stash create` do not match the owner regex, so they are unattributable and
  denied. Both are escaped with `CK_ALLOW_BROAD_GIT=1` (logged WARN); the message must name that escape.
- R2 `rebase-dependent` - `git rebase ...` with >1 worktree, excluding control forms (`--abort`, `--continue`,
  `--skip`, `--quit`, `--edit-todo`, `--show-current-patch`, which can only finish/undo work). Target branch =
  last operand when 2+ operands (after option values `--onto/-s/-X/--exec`), else current branch. A = `git
  rev-list <target> --not --remotes` (unpushed commits it would rewrite; empty -> allow). For each OTHER
  worktree HEAD: B = `git rev-list <head> --not --remotes`; deny when A and B share any commit (cap 5000 lines
  each; over cap -> deny, fail closed). Fix: "land or merge the dependent branch first, or rebase a copy:
  `git switch -c b-rebased` ". This also covers "branch checked out in another worktree" for the case git
  does not refuse itself (a detached worktree at that tip).
- R3 `branch-unpushed-destroy` - `branch -D|--delete --force|-d -f <names>`, `branch -f <name> ...`,
  `checkout -B <name>`, `switch -C <name>`: for each named branch that exists, `git rev-list -1 refs/heads/<b>
  --not --exclude=refs/heads/<b> --branches --remotes`; non-empty -> deny (commits only this branch holds).
  Nonexistent branch -> allow (git errors). Fix: "push it first, or merge it, or `git branch -m b b-keep`".
- All three: escape `CK_ALLOW_BROAD_GIT=1` (reuse; logged WARN), `minimal` -> WOULD-BLOCK + exit 0, `exit 2` +
  stderr only, log only subcommand + rule id (never command text). `denial_message` currently says "tree-wide
  git"; add a STATE_RULES set so these three get an accurate reason (still without the word "blocked").
- `git -C <dir>` / `--git-dir` honoured: collect `-C` values (cumulative) from `argv[1:]` BEFORE
  `strip_git_globals` drops them; default cwd = `$CLAUDE_PROJECT_DIR` else `os.getcwd()` (the only getcwd use,
  `concurrency-guard.py:259`).
- `state-cwd-changed` (DECISION: deny, not a residual). The guard never tracks `cd`, so `cd <worktreeA> && git
  stash pop` would be evaluated against the hook's cwd (worktree B) and wrongly allowed - a bypass of R1/R2/R3
  by a one-token prefix. Rule: when an earlier segment of the same command (or an enclosing `bash -c` script)
  starts with `cd`, `pushd`, `popd` or `chdir`, any git command that would take a state check (R1 verbs `stash
  pop|apply|drop`, R2 `rebase`, R3 branch-destroy forms) is denied with rule `state-cwd-changed`, fix text "use
  `git -C <dir> <command>` instead of `cd` (the guard honours -C), or set CK_ALLOW_BROAD_GIT=1". Why deny rather
  than accept: this hook's doctrine is fail closed, tracking the post-`cd` directory would mean re-implementing
  shell path semantics (`cd -`, `$VAR`, `~`, `CDPATH`, subshell scope) inside a 26-round-hardened tokeniser, and the
  cost of denying is one rewrite to `git -C` for the rare agent that needs it. Non-state git (`git status`,
  `git log`) after `cd` stays allowed (no collateral). Remaining residual, named in `.ai/CONCURRENCY.md`: git
  directed by environment (`GIT_DIR=... git stash pop`, `GIT_WORK_TREE`) or by a script file the hook never reads.

## Implementation steps

Order by dependency. Phases: (1) helper, (2) guard wiring, (3) tests, (3b) distribution check, (4) docs.

### Phase 1 - helper (~15 min). Done when: `python3 -c "import sys; sys.path.insert(0,'.claude/hooks'); import git_state"` exits 0 in the worktree.
1. File: `.claude/hooks/git_state.py` (create). Action: implement the helper API above + `StateUnreadable`.
   Details: one private `_git(cwd, *args)` returning stdout, raising `StateUnreadable` on rc != 0 / timeout /
   OSError, and a `NotARepo` subclass when stderr contains "not a git repository". `worktrees()` parses
   `git worktree list --porcelain` (lines `worktree <path>`, `HEAD <sha>`, `branch <ref>`; skip `bare`, `prunable`)
   and returns a list of dicts. Pure functions taking `cwd`, no module-level state (G-040). Under 200 lines.

### Phase 2 - guard wiring (~25 min). Done when: manual run of the three example commands below gives exit 2 in a 2-worktree scratch repo and exit 0 in a 1-worktree one.
2. File: `.claude/hooks/concurrency-guard.py` (edit).
   a. Near the imports (after `from typing ...`, line ~74) add the `sys.path.insert(0, str(Path(__file__).resolve().parent))`
      + `import git_state` shim in a try/except ImportError setting `git_state = None` (precedent:
      `reflection-gate.py:66-68`). A line-initial `import git_state` also makes gen-docs classify it as a helper
      (`scripts/gen-docs.py:91-127`), so the hook count does not move.
   b. Add `STATE_RULES = frozenset({"stash-foreign", "rebase-dependent", "branch-unpushed-destroy",
      "state-unreadable", "state-cwd-changed"})` and five `FIXES` rows beside :1439-1450.
   b2. `state-cwd-changed` plumbing: `analyse` (segment loop at :1683) keeps a local `cwd_changed` flag, set once a
      segment's `os.path.basename(segment[0])` is in `{"cd","pushd","popd","chdir"}` (checked after
      `strip_prefixes`, before the `is_git` test at :1761); pass it into `decide_git(segment, fed,
      cwd_changed=cwd_changed)` (new keyword, default False so existing callers/tests are unchanged) and into
      the recursive `analyse(...)` calls for `eval` / `bash -c` inner scripts (new optional parameter), so
      `cd X && bash -c 'git stash pop'` is also caught. `_state_check` returns `(sub, "state-cwd-changed")` before
      doing any git call when `cwd_changed` is true. The flag is per-command-string, never persisted.
   c. In `decide_git` (:1453) change only the tail of three branches: `stash` (:1628) - when the verb is
      `pop|apply|drop`, call `_state_check("stash-foreign", ...)` instead of `return None` at :1636-1637;
      add `if sub == "rebase":` and `if sub == "branch":` blocks before `return None` at :1661; for
      `checkout -B` / `switch -C` add the branch-destroy call in the existing `checkout|restore|switch` block
      (:1605-1612) after the force/tree-wide tests. `_state_check` returns `(sub, rule)` or None and converts
      `StateUnreadable` into `(sub, "state-unreadable")`; if `git_state is None` it returns the same.
   d. Add `rebase` to `VALUE_SHORT_OPTS` (`"sX"`), `REQUIRED_VALUE_LONG_OPTS` (`--onto`, `--strategy`,
      `--strategy-option`, `--exec`) and `branch` (`"mM"` none needed; `-u`/`--set-upstream-to` value) per the
      tables at :173-234; verify each against the local git (the existing parity tests ask git, do not guess).
   e. `denial_message` (:1769): if `rule in STATE_RULES` use a state-specific sentence (no "tree-wide").
   Details: do NOT touch `preprocess`/`split_segments`/`split_args` (26 review rounds of tokeniser hardening).
   Example commands: `git stash pop` (cwd = worktree B whose stash@{0} was made on branch A); `git rebase main`
   (other worktree HEAD contains an unpushed commit of this branch); `git branch -D feat` (feat has a local-only
   commit).

### Phase 3 - tests (~40 min). Done when: `python3 -m pytest tests/test_git_state_*.py tests/test_concurrency_guard.py -q` is green.
3. File: `tests/_git_state_fixtures.py` (create, <200 lines): builds a real scratch repo with a bare origin and
   N linked worktrees (reuse `git`/`clean_env` from `tests/_worktree_fixtures.py:55-71` - import, don't copy), and
   `run_guard(command, cwd, profile="standard", extra_env=None)` that forces `ECC_HOOK_PROFILE` explicitly,
   sets `LOG_FILE=/dev/null`, pops `CK_ALLOW_BROAD_GIT`, runs `python3 .claude/hooks/concurrency-guard.py`
   with the JSON payload (same shape as `tests/test_concurrency_guard.py:653-670`) and the given `cwd`.
4. Files: `tests/test_git_state_stash.py`, `tests/test_git_state_rebase.py`, `tests/test_git_state_branch.py`
   (create, each <200 lines, behavioural: real git state, assert exit code + stderr). Cases:
   - stash: 2 worktrees, A stashes, B `stash pop` -> 2; B `stash pop stash@{1}` where entry 1 is B's -> 0; B
     `stash apply stash@{0}` (A's) -> 2; `stash drop` same matrix; `stash list`/`show` -> 0; detached HEAD -> 2;
     single worktree `stash pop` -> 0 (regression: existing allow); unresolvable ref -> 2; `git -C <wtA> stash
     pop` from cwd B resolves A's tree (owner==A -> 0); `cd <wtA> && git stash pop` run from cwd B -> 2 with
     rule `state-cwd-changed` (and `git -C <wtA> stash pop` of the same command -> 0, the sanctioned rewrite);
     `cd <wtA> && git status` -> 0 (no collateral); `cd <wtA> && bash -c 'git stash pop'` -> 2; a stash created
     with `git stash store -m "free text" <sha>` -> 2 and `CK_ALLOW_BROAD_GIT=1` -> 0 (documented over-block);
     an entry owned by a branch that no longer exists -> 2 (documented over-block).
   - rebase: other worktree built on this branch's unpushed commit -> 2; independent worktrees -> 0; all
     commits pushed -> 0; `--abort`/`--continue` -> 0; `rebase -x` still 2 via the validator path (not here);
     2-operand form `git rebase main feat` targets `feat`; over-cap -> 2.
   - branch: `-D` on branch with unpushed commit -> 2; after push -> 0; after merge into another local branch ->
     0; branch REACHABLE from another local branch without any merge (create `other` at the same tip as `feat`,
     no remote) `branch -D feat` -> 0, and the same with `other` one commit BEHIND `feat` -> 2 (proves the
     `--exclude`/`--branches` reachability, not just "has a remote"); `-d` (no force) -> 0 (git refuses itself); `branch -f feat HEAD~1` -> 2; `checkout -B feat` -> 2;
     `switch -C` -> 2; nonexistent -> 0.
   - all three: `CK_ALLOW_BROAD_GIT=1` -> 0 + WARN; `profile="minimal"` -> 0 + WOULD-BLOCK in a temp LOG_FILE;
     stderr never echoes the command text; fake `git` first on PATH that exits 1 -> 2 (fail closed,
     `state-unreadable`); `git_state.py` absent (copy hook alone into tmp dir) -> 2 for state commands, 0 for
     `git status` (no collateral); `cd <single-worktree> && git stash pop` -> 2 (`state-cwd-changed`).
5. File: `tests/test_concurrency_guard.py` (edit, `run_guard` :653-670): add `cwd=None` param; default to a
   module-scoped single-worktree scratch repo instead of `REPO`, so the 120 existing tests (notably the
   `stash pop|apply|drop` ALLOWED rows) cannot flip on a developer machine that has many worktrees of
   claudekit. Add one behavioural test, assertable as written: in a 2-worktree scratch repo where worktree A holds
   a stash on branch A, `run_guard("git stash pop", cwd=<worktree B>)` under `standard` exits 2 with the
   `stash-foreign` text on stderr, while `run_guard("git stash pop", cwd=<single-worktree scratch>)` exits 0 -
   i.e. the same command string flips on repository state alone, which fails if `_state_check` is not wired
   for `pop` and fails if the default `cwd` leaks back to `REPO`. Also assert that `run_guard` with no `cwd`
   argument never uses `REPO` (the default scratch path is not under `REPO`). No source mutation anywhere.
   INFO: `tests/test_concurrency_guard.py` was already over the 200-line test limit before this plan (G-040); the
   edit here is limited to the `run_guard` signature (+ the scratch-repo fixture import) and does not grow it
   meaningfully; splitting it is out of scope and not made worse.

### Phase 3b - distribution check (~10 min). Done when: the delivery tests below pass and `git_state.py` is proven to land beside `concurrency-guard.py` in an installed tree and a built wheel. A missing sibling is fatal: `python3 <hook>` that cannot import its helper fails closed (rule `state-unreadable`), i.e. every state-checked git command denied in every consumer project.
6. Files: `tests/test_hook_delivery.py` (edit :97), `tests/test_hook_count.py` (edit :33). Evidence gathered while
   planning (re-verify, do not trust): (a) `install.sh:354-378` `_copy_hook_assets` is a structural `cp` of every
   file in `.claude/hooks/` (comment :344-349: "NOT an extension allowlist"), skipping only `*.log|*.pyc|*.orig|
   *.rej|*.swp|*~`, `compact-counter.txt`, `settings.local.json` and git-ignored names, so `git_state.py` ships
   with no installer edit; (b) the wheel: `MANIFEST.in:15 recursive-include .claude *` and `setup.py:82
   data += _tree(".claude", ignored)`, `pyproject.toml` has no per-hook list - no edit; (c)
   `scripts/gen-registry.py` has no `.claude/hooks` reference, and `dispatch-registry.json` is keyed by hook
   `id`/`file`, so an unregistered helper is not a registry row (precedent: `reflection.py`, `dispatch_resolve.py`);
   (d) `scripts/gen-docs.py:86-127` `_hook_files`/`_is_helper_module` drop an imported sibling from the hook count -
   the line-initial `import git_state` in Step 2a is what makes that true; (e) no test enumerates "every
   `.claude/hooks/*.py` must be registered" (grep of `tests/` for `hooks/*.py` globs found only
   `test_command_guard_crash.py:253` (security/ vendoring, unrelated) and `test_shell_lint.py:23` (`*.sh`)).
   Implementer re-runs: `grep -rn "hooks.*glob\|glob.*hooks" tests scripts src` and `python3 scripts/gen-registry.py
   --check` + `python3 scripts/gen-docs.py --check` AFTER Step 2 and records the result in the commit message.
   Edits (behavioural, mirrors the reflection precedent): in `test_python_hooks_installed_and_executable` (:94-101)
   extend the loop tuple at :97 to `("reflection-gate.py", "reflection.py", "concurrency-guard.py",
   "git_state.py")` so the real `install.sh` run must produce `git_state.py`; in `test_hook_count.py`
   `test_sourced_and_imported_helpers_are_not_hooks` add `assert g._is_helper_module(by_name["git_state.py"],
   files)` so a refactor that stops importing it (hook count +1) fails.

### Phase 4 - docs (~10 min). Done when: `python3 scripts/gen-docs.py --check` and the DoD commands in CLAUDE.md pass.
7. File: `.ai/CONCURRENCY.md`: add three rows to the rule table (near :80, beside `stash` bare/push) plus
   `state-cwd-changed`, and Residuals bullets: stash subjects for detached HEAD are not attributable; R1
   over-blocks entries owned by other branches and free-form `stash store -m` subjects (escape
   `CK_ALLOW_BROAD_GIT=1`); `GIT_DIR`/`GIT_WORK_TREE`-directed git and script files are not seen; `--onto`/exec
   operand parsing is best effort; shell-constructed git is not seen (existing framing, hard rule 6 "speed bump").
8. Files: `CHANGELOG.md` (`[Unreleased]`, :13), `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`: one entry each.

## Registration / owner steps

None. No new hook, no `dispatch-registry.json` or `settings.json` change; `concurrency-guard` already dispatched
(`dispatch-registry.json:64`). Behaviour follows the row's existing `tier` (a fleet that ships it advisory stays
advisory). If a live `.claude/settings.json` in a consumer project needs a refresh, that is the usual
owner-only `! ck update` and is not required for this change. `.claude/.claudekit-history.json` is generated
tooling state - do not hand-edit.

## Testing strategy

Behavioural only: real git repos and real worktrees, the hook run as a subprocess, `ECC_HOOK_PROFILE` forced to
`standard` (blocking) and `minimal` (advisory) in every test, per CLAUDE.md. Regression: every pre-existing
ALLOWED/BLOCKED row still passes. Negative parity: each rule has an "allow" twin so over-blocking is measured.

## Validation commands

```bash
python3 -m pytest tests/test_git_state_*.py tests/test_concurrency_guard.py -q
python3 -m pytest tests/ -q                      # full suite, zero failures
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check              # helper must not change the hook count
python3 scripts/gen-registry.py --check
shellcheck install.sh .claude/hooks/*.sh
ck doctor --strict
```

## Rollback

Revert the commit. The change is additive: one new helper, three new branches in `decide_git`, doc rows. Live
kill-switch without a revert: `CK_ALLOW_BROAD_GIT=1` per session, or `ECC_HOOK_PROFILE=minimal` (WOULD-BLOCK
only).

## Risk assessment

- Over-blocking `stash pop` for a legitimate cross-branch workflow (stash on A, switch, pop on B on purpose):
  accepted, escape env + the message names the exact `stash@{N}`; single-worktree repos unchanged.
- `concurrency-guard.py` is already 1856 lines and has had 27 review rounds of tokeniser hardening: the edit is
  confined to `decide_git` tails + two tables, new logic is out-of-file (G-040). UNVERIFIED: table additions for
  `rebase`/`branch` may trip the pinned snapshot at `tests/test_concurrency_guard.py:~640-650` and the
  "ask git" parity tests; implementer updates pins only after confirming against git.
- Performance: R1-R3 spawn up to ~4 git processes (5 s timeout each) on matching commands only; the
  `"git" not in command` early exit (:1825) and non-matching verbs cost nothing.
- Git behaviour differs across versions (`--exclude` in rev-list, porcelain fields): UNVERIFIED on git < 2.30;
  fixtures skip with a clear reason, hook fails closed on unexpected output.
- Detached-HEAD stashes and `stash create/store` entries have no branch in the subject: R1 denies under
  multi-worktree (documented residual).
- `state-cwd-changed` fires BEFORE any git call, so it also denies `cd repo && git stash pop` / `cd repo && git
  rebase main` / `cd repo && git branch -D x` when the target repo is a single worktree (we cannot know the
  post-`cd` repo without tracking `cd`). This tightens one pre-existing ALLOWED behaviour (`cd x && git stash
  pop`); accepted, rewrite as `git -C x ...` or set `CK_ALLOW_BROAD_GIT=1`. Test: `cd <single-worktree> && git
  stash pop` -> 2. If too noisy in practice the owner may downgrade it to a named residual (open decision 4).
- Hooks run on every Bash call: a git-state bug must not deny non-git commands - covered by the
  "no collateral" test.

## Open decisions for the owner

1. R2 scope: deny only when ANOTHER worktree depends on the unpushed commits (planned), or ALSO when the
   commits are already pushed to a remote (rewrites published history, needs force-push later)? Planned: no.
2. Helper in a sibling module `git_state.py` (planned, G-040) vs inline in the guard (single-file, matches the
   hook's "no helper dependency" doctrine; fail-closed on missing helper is the mitigation).
3. R3 always-on (planned, even with one worktree) vs multi-worktree only.
4. `cd`-prefixed state commands: deny via `state-cwd-changed` (planned; fail closed, rewrite as `git -C`) vs
   accept as a named residual with a test that documents the bypass.

## Code quality

Pure functions, injected `cwd`, no module-level mutable state; helper < 200 lines; test files < 200 lines each
with shared setup in `tests/_git_state_fixtures.py`; one `_git` runner, no repeated subprocess boilerplate;
bash-3.2 not involved (Python 3.9 target, stdlib only, no walrus/match).
