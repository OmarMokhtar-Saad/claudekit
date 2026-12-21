## Objective
Fix every bug and test gap in `.claude/plans/audit-ce-additions-2026-12-15.md`, a 2026-12-15 audit of the ChaosEngine additions (PRs #101-#170, commit 510331b2). Work in the claudekit repo at `/Users/omarmokhtar/IdeaProjects/claudekit`.
- **Scope:** sections 1 (bugs) and 2 (test gaps), plus section 8 (E-F4, E-F5). Section 3 (enhancements) only where a fix is one or two lines in a file you are already changing.
- **Reproductions:** each row names a repro in `.claude/plans/audit-ce-evidence/<X>/audit-<X>.md:<line>` and a probe script in the same folder. The main session re-ran the top rows on an untouched copy; see `audit-ce-evidence/main/replay.md` and its `probes/`.
- **Line numbers:** they are for 510331b2. Re-check each one with `grep -n` on current main before editing.

## Done when
- Every row in sections 1, 2 and 8 is either:
  - **fixed:** a regression test fails before the fix and passes after, and it states the old behaviour in its name or docstring; or
  - **written up:** listed in a final table with a one-line reason (already fixed on main, by design, needs an owner decision).
- **Test gaps (surviving mutants):** each has a test that kills its mutant. Prove it by applying the mutant from the audit's mutation tables, showing the test fail, then restoring the code.
- **Work is grouped into PRs by area**, one concern per commit, each PR with the changelog entry that CLAUDE.md on `origin/main` asks for (a `changelog.d/` fragment at 510331b2). Suggested batches:
  1. install `.gitignore` entries plus doctor D1/D2/D3;
  2. validator and guards: B-F1, F2, E1, V1 if the owner agrees, G1;
  3. dod-stop-gate, brief-contract-gate, read-dedupe, loop-detect and memory-budget (A rows);
  4. task-checkpoint, handoff_receipt, quarantine, review-risk `-z`, fleet-sync per-project try, fleet_sync_config validation (C rows plus D-D19/D-D12);
  5. eval: re-record the cassettes, add a fingerprint test, NaN handling, replay flags;
  6. test hygiene and CI: E-N1, the index.lock fix via `--no-optional-locks`, E-G1, E-L1, E-F3, E-F4, E-F5, E-F6, and the docs fixes E-D1 to E-D5.
- **Every PR is open and green on CI.**

## Scope
- **Follow the repo's CLAUDE.md:**
  - Tier 3 files (security, hooks, `install.sh`) need a plan file naming them under `Files:`, reviewed and recorded before you edit them.
  - Write each plan under `.claude/plans/`.
  - Run batches that don't depend on each other in parallel, each in its own worktree and branch.
- **Branches:** cut each one from `origin/main`.
- **Rules:** stdlib-only Python, bash 3.2-safe shell, and never hand-edit component counts.
- **Never:**
  - merge a PR, push to main, or bypass a hook;
  - edit settings or hook-registration files; those changes are owner-only, so hand them over as `! <command>` lines;
  - touch `~/.claude`;
  - run against the real fleet in `~/IdeaProjects`; test fleet-sync on a fake fleet under a temporary HOME, as `audit-ce-evidence/main/probes` does.
- **The owner's checkout:** it is on `fix/c1-glob-deny` with uncommitted files. Do not commit, stash or delete them; work only in your own worktrees.

## Verify
- Run the targeted test files for each change, then one full suite on the top of each PR branch. Full suites run one at a time on the Pro.
- Also run `ruff check src/ tests/ scripts/ .claude/operations/scripts/`, `mypy`, `python3 scripts/gen-docs.py --check`, `python3 scripts/gen-registry.py --check` and `shellcheck install.sh .claude/hooks/*.sh`.
- For each bug, re-run its probe from the evidence folder against the fixed branch and record the new output in the PR body.

## Stop and ask
Stop and ask before any of these:
- **B-V1:** blocking `git push origin --delete main` / `:main`. It is outside the guard's current documented scope.
- **B-F4:** the credential refusal firing on prose; the header says this is by design.
- Anything that changes default hook behaviour for users (profiles, blocking vs advisory).
- Re-recording eval cassettes if that needs paid API calls; give the cost first.
- Any settings.json or registration edit.
- A finding that no longer reproduces on main and whose cause is unclear.

## Report
At most 300 words:
- the PR list (number, batch, rows fixed);
- rows deferred, with reasons;
- `! <command>` lines the owner must run;
- the questions from Stop and ask.

Put the full row-by-row table in `.claude/plans/audit-ce-fixes-status.md` and give its path.

## Original request
i need to test all what we add to find bugs gaps enhances

give me prompt another agent will do them all
