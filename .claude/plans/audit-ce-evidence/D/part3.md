
## New findings, round 2
### D12 [bug, medium] #156 src-no-test misses source files whose name git quotes (non-ASCII, quote, backslash)
- File: .claude/operations/scripts/review-risk.py:60-63 (`git diff --name-status`, line.split("\t"), no `-z`, no `core.quotepath=false`); consumer src-no-test.py:63-67 / :46-47 (`name.endswith(CODE_SUFFIXES)`).
- Repro (fresh copy; script <root>/t156b.sh): repo with `src/café.py` committed on a branch off main; `python3 .claude/operations/scripts/src-no-test.py --range main..u` -> silent, rc=0. `git diff --name-only` prints `"src/caf\303\251.py"` (quoted, ends in `.py"`). With `git config core.quotepath false` the same command prints `ADVISORY src-without-test: 1 source file(s) ...`. Spaces are fine (`src/my mod.py` advised).
- Impact: advisory-only, so a false negative (and, for `tests/test_é.py`, a false positive). Same read_range feeds every review-risk consumer.
- Fix: use `git diff --name-status -z` and parse NUL-separated records (also fixes renames with tabs in names), or pass `-c core.quotepath=false` and unquote.

### D13 [bug, low] `.claude/plans/INDEX.md` is tracked at 510331b2 although .gitignore:25 ignores it and its header says "gitignored, never commit it"
- Evidence: `git ls-tree 510331b2 .claude/plans/INDEX.md` -> blob 0d6966ff (added in #138 ab46db26); `.gitignore:25: /.claude/plans/INDEX.md`. Repro: `git clone --no-checkout <repo> c && cd c && git checkout --detach 510331b2 && python3 scripts/gen-plan-index.py` -> `Updated .claude/plans/INDEX.md (239 plans)`; `git diff --stat` -> 1 file changed (committed index says 236 plans / open 193, the tree has 239 / open 196). `--check` rc=0 does not compare it.
- Impact: anyone running the generator dirties a tracked file; the committed index is stale and, by its own rules, must never outrank current files. Fix: `git rm --cached .claude/plans/INDEX.md` (keep the ignore line), or drop the ignore and make `--check` compare.
- Also observed: every merged ChaosEngine plan (ce-*) is `open` (193 open vs 38 executed) because merges carry no `Plan-Id:` trailer: the index cannot answer "what shipped". Enhancement, low.

### #144 changelog fragments: behaviour matrix (build-changelog.py --root <root>/cl, script <root>/t144.sh), all as designed
- --check: CRLF fragments normalised (ok); blank line in body, extra heading, unbalanced fence, non-UTF-8, hidden file `.hidden.md`, symlink fragment -> rc=1 with ERROR lines. --release into [Unreleased], `Nothing to release` on re-run (rc=0), `--released` rc=0 when empty. Two fragments with identical bullets: `SKIP b.md: already in [Unreleased]` and b.md is still deleted, count says "Released 2". CRLF CHANGELOG.md and missing `## [Unreleased]` -> rc=1, fragment kept, nothing written.
- (Test artefact dropped: `A.md` passed --check because macOS is case-insensitive and my write replaced `a.md`.)
- D14 [enhancement, low] `--release` on a read-only (chmod 444) CHANGELOG.md succeeds: write_atomic (build-changelog.py:~196) replaces the file via os.replace, so the mode (and a symlink or hardlink) is silently replaced by a default-mode regular file. Repro: `chmod 444 CHANGELOG.md; build-changelog.py --root R --release` -> rc=0. Not important.
- Blank line inside an indented code fence is rejected ("blank line inside the body"); a fragment cannot contain a code block with a blank line (enhancement, low).

### #143 plan index: `gen-plan-index.py --check` rc=0 "239 plans derive cleanly" on fresh copy; see D13 for the drift.
### #156 src-no-test behaviour matrix (<root>/t156.sh; own git repo <root>/s156; all rc=0 as documented, fails open)
- src only -> ADVISORY; src+test, test only, docs only, `.ts`+`.spec.ts`, `.go`+`_test.go`, non-code suffix (.swift/.php/.c) -> silent; helper-only tests (tests/helpers/util.py, conftest.py, __init__.py) + src -> ADVISORY (correct per classifier); vendor/tests test file does not count -> ADVISORY; deleted source -> silent; renamed source -> advised; 5 files -> "+2 more"; no main/no upstream -> silent rc=0; not a repo -> silent rc=0; bad range -> `src-no-test: skipped (git diff failed: ...)` rc=0.
- By design/enhancement (low): `.swift/.php/.c/.cpp/.m/.kt(Test.kt only for tests)` change types are not in CODE_SUFFIXES, so Swift/PHP/C changes are never advised. A production file under a directory literally named `Tests`/`test` (e.g. src/Tests/real_prod.py) is classified as a test and is silent.
