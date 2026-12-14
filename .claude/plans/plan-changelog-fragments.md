# Plan: one changelog file per pull request, combined into CHANGELOG.md at release

Tier: 3 (edits two CI workflows and CLAUDE.md; adds a release-process script)
Files: scripts/build-changelog.py, tests/changelog_tree.py, tests/test_changelog_check.py, tests/test_changelog_release.py, tests/test_ci_job_layout.py, .github/workflows/ci.yml, .github/workflows/release.yml, changelog.d/README.md, changelog.d/changelog-fragments.md, .github/pull_request_template.md, CLAUDE.md, AGENTS.md, .ai/CHECKLISTS.md, .ai/PLAYBOOK.md, .ai/DEVELOPMENT_GUIDE.md, .ai/REVIEW_GUIDE.md, .ai/WORKFLOW.md, .claude/plans/plan-changelog-fragments.md, .claude/plans/INDEX.md

## Status / next step

- Status: revised after review round 1 (REVISE 87, 10 majors). Next step: review round 2, then Step 1.
- Step map: 1 script, 2 tests, 3 CI step + tag check, 4 folder + this PR's entry, 5 instructions, 6 plan index.
- Owner request, 2026-12-14: "many conflicts" (every PR edits the same `[Unreleased]` lines of `CHANGELOG.md`), then
  "do in parallel" for this plan and its sibling.
- `.ai/SESSION_STATE.md:516-519` lists `changelog.d/` as owner-gated because it changes the release process. The PR
  description must say that the requests above are taken as the go-ahead, and name the new `release.yml` check next to it.
  The owner merges, so the owner has the last word. That history entry itself is not edited.

## Phase 0: design precheck

Model: a change is one file in `changelog.d/`, so two PRs never touch the same line. The release owner runs
`build-changelog.py --release` once; it moves the files into `CHANGELOG.md` and deletes them. Value sits in four
places: the script, the CI checks, the folder, and the text that tells people where to write. The test files that read
`CHANGELOG.md` read text that stays there, so none changes. Prior searches, run 2026-12-14:
`rejections search "changelog fragments"` gives 1 match (agent-memory-learning, only the word "changelog"),
`knowledge-ledger.py search changelog` gives 1 (a wontfix note about `.ai/CHANGELOG_AI`). Neither is about this change.
`.claude/reports/research/omniroute-adoption-proposal.md:42` proposed the same idea ("HIGH value");
`plan-omniroute-adoption.md:14` left it out as an owner-gated release-process change.

## Alternatives rejected

- `CHANGELOG.md merge=union` in `.gitattributes` (one line): it only acts in a merge that reads the attribute. GitHub
  community discussion 9288 asks for it in pull requests because GitHub still shows the conflict; that it is still
  unsupported is UNVERIFIED in GitHub's own docs. Two reasons hold without that claim: union keeps both sides' lines in
  any order, so a bullet can land under the wrong `###` heading with no warning, and at release (text moved from
  `[Unreleased]` to a dated section) it silently keeps both copies.
- Notes from PR titles: `release.yml` already sets `generate_release_notes: true` for the GitHub Release. A title cannot
  carry the migration notes and "why" that `CHANGELOG.md` bullets hold, and `CHANGELOG.md` would stop being the record.
- towncrier (new dependency); a `<!-- id -->` marker per entry (stays in the changelog forever); one file per section
  name such as `fixed.md` (the same conflict again).

## Design

### Fragment format: `changelog.d/<slug>.md`, slug = `[a-z0-9][a-z0-9-]*`, normally the branch name

```
### Section title
- Added: one bullet, may continue on indented lines
  like this.
```

- Line 1 is `### ` plus a non-empty title. Blank lines right after it and at the end of the file are dropped.
- The body is the rest: one or more lines starting `- `, each optionally followed by lines indented two or more spaces.
  Anything else is an error: a blank line inside the body, any other unindented text, a second heading.
- Code fences are allowed only inside indented lines and must be balanced (an even number of lines whose stripped text
  starts with three backticks).
- UTF-8 only. CRLF is accepted and read as LF.
- `README.md` is skipped by name. Every other entry that is not a well-formed fragment is an error naming the entry:
  wrong name (`Foo.md`), other extension, `.gitkeep`, `.DS_Store`, any dotfile, a subfolder, a symlink. No silent skips.

### `scripts/build-changelog.py [--root DIR] (--check | --release | --released)`

Stdlib, Python 3.9, no module-level mutable state, under 300 lines. `--root` defaults to the repo root (from `__file__`).
The three modes are one required, mutually exclusive argparse group: none or two of them is a usage error, exit 2.
Every other failure (bad fragment, missing file, `OSError`) is exit 1 with `ERROR: ...` lines on stderr. Success is 0.

- `--check`: all entries are valid. Reports every bad entry, not just the first. A missing `changelog.d/` passes. Prints
  `OK: N changelog files are well formed.`
- `--released`: passes when `changelog.d/` is missing or holds only `README.md`. Otherwise exit 1, listing each leftover
  and `run python3 scripts/build-changelog.py --release before tagging`. Used by `release.yml`.
- `--release`: the merge below. With no fragments it prints `Nothing to release.`, exit 0, and writes nothing.

### Merge rules for `--release`

1. Validate all fragments. If any is bad: exit 1, nothing touched.
2. Read `CHANGELOG.md` without newline translation. Exit 1, nothing touched, if it is missing, contains a carriage return,
   has no `## [Unreleased]` line, or has an unclosed code fence inside that section.
3. `[Unreleased]` runs from its heading to the next line starting `## ` outside a fence, or to the end of the file when it
   is the last section. Sections inside it start at `### ` lines outside a fence. Lines inside a fence are never headings.
4. Take fragments in file name order. For each:
   - **Already present**: the whole body occurs as consecutive lines inside some `[Unreleased]` section with the same
     title. Insert nothing; print `SKIP <file>: already in [Unreleased]`. Matching is on the whole body, never per bullet.
   - **Partial overlap** (some but not all bullet lines are there): insert the whole fragment and print
     `WARNING <file>: some lines already appear under "<title>"; check for repeats` on stderr. Nothing is dropped.
   - **Title exists**: insert the body right after the last non-blank line of the FIRST section with that title (existing
     text repeats headings: 25 headings, 24 unique on 2026-12-14).
   - **New title**: append blank line, heading, body after the last non-blank line of `[Unreleased]`. A later fragment
     with the same title then finds this section.
   - One blank line separates `[Unreleased]` from the next `## `. The file ends with exactly one newline.
     All other existing text stays byte-identical.
5. Write the result to `.CHANGELOG.md.tmp` in the same folder, then call `os.replace(tmp, target)` **through the `os`
   module** (no `from os import replace`). On `OSError` remove the temp file, print the error, exit 1; fragments stay.
6. Only then delete the fragments, `README.md` stays. A failed delete is exit 1, naming the file.

Re-run safety: stopped before the replace, nothing changed (a leftover temp file is overwritten next time). Stopped between
replace and delete, the next run finds each whole body present, inserts nothing, and deletes the files.
Accepted edge: a fragment whose whole body repeats an existing entry under the same title is skipped, with the SKIP line.

Not shipped: `MANIFEST.in` lists `CHANGELOG.md` and `recursive-include scripts *.py` but has no line for
`changelog.d/`, so fragments stay out of the sdist; the wheel packages `src/` only; `install.sh` copies `.claude/`
assets and never the repo root. The script itself rides in the sdist with the other `scripts/*.py`; harmless.

## Step 1: `scripts/build-changelog.py`

Functions: `parse(name, raw_bytes)` returns title and body or a list of errors; `load(folder)` returns fragments and errors;
`merge(text, fragments)` returns the new text and the messages (pure, no I/O); `write_atomic(path, text)`;
`main(argv=None)`. Done when: `python3 scripts/build-changelog.py --check` exits 0 in this worktree.

## Step 2: tests (three files, each under 200 lines, split by job)

`tests/changelog_tree.py` (helper, imported like `tests/gate_red_proof.py`): `load_script()` loads the hyphenated file with
`importlib.util.spec_from_file_location`; `make_tree(tmp_path, changelog, **fragments)` writes a tree and returns its root;
`run(root, mode)` calls `main(["--root", str(root), mode])` in process and returns the exit code.

`tests/test_changelog_check.py`:
- Parametrized bad fragments, each exit 1 and naming the file: empty; whitespace only; no `###` line; empty title; title only;
  text outside bullets; extra `##` heading; blank line inside the body; unbalanced fence; non-UTF-8.
- Parametrized bad entries: `Foo.md`, `notes.txt`, `.gitkeep`, a subfolder.
- Two bad files are both reported. `README.md` skipped; missing folder passes; CRLF accepted.
- `--released`: passes on a missing folder and on README only; exit 1 naming the leftover when a fragment exists.
- No mode, and two modes: `SystemExit` with code 2.
- Guard: `MANIFEST.in` has no `changelog.d` line.

`tests/test_changelog_release.py`:
- New title lands before the next `## `; existing title goes into the first of two repeated sections; two fragments with
  one new title share a section in file order; text outside the insertion is identical; fragments are gone, README stays.
- `[Unreleased]` last in the file, with and without a final newline: one newline at the end.
- A fenced `### Fixed` and a fenced `## [9.9.9]` inside `[Unreleased]` are not taken as headings.
- `os.replace` patched to raise `OSError`: exit 1, `CHANGELOG.md` unchanged, **every fragment still exists**, no temp file
  left. Patch removed, run again: each entry once.
- Files put back after a full release, run again: text unchanged, files deleted, SKIP printed.
- Partial overlap (one of two bullets present): both inserted, warning printed.
- One bad fragment among good ones; no `[Unreleased]`; unclosed fence; carriage return; missing `CHANGELOG.md`: each exit 1
  with everything unchanged. No fragments: exit 0, unchanged.
- Guard: the real `CHANGELOG.md` still has a `## [Unreleased]` line.

There is deliberately no test that runs `--check` on the real repo: CI does that, and one bad fragment should fail one check.

## Step 3: CI

`.github/workflows/ci.yml`, job `checks`: add as the LAST step, directly after the step named "MCP template carries no
floating versions":

```yaml
      - name: Changelog files are well formed
        if: ${{ !cancelled() }}
        run: python3 scripts/build-changelog.py --check
```

`tests/test_ci_job_layout.py`: add as the last row of `MOVED`, directly after the "MCP template carries no floating versions" row:
`("Changelog files are well formed", "run: python3 scripts/build-changelog.py --check"),`

`.github/workflows/release.yml`, job `release`: add directly after the `actions/setup-python` step and before the step named
"Install package + test deps" (so a forgotten release step stops the tag build in seconds, before anything is published):

```yaml
      - name: Every changelog file is in CHANGELOG.md
        run: python scripts/build-changelog.py --released
```

`tests/test_ci_job_layout.py`: add `test_leftover_changelog_files_stop_the_release`. It splits the `release` job into steps as
`test_a_red_suite_pass_stops_the_release` does, finds exactly one step containing `build-changelog.py --released`, asserts it
comes before the "Publish to PyPI (Trusted Publishing)" step, and has no `        if:` and no `continue-on-error`.

## Step 4: the folder

`changelog.d/README.md`, full text:

````markdown
# Changelog files

Every pull request with a user-visible change adds one file here. Do not edit `CHANGELOG.md` for it: a shared line
there conflicts with every other open pull request.

Name the file after your branch, in lower case with dashes: `changelog.d/my-change.md`.

```
### Section title
- Added: one bullet, may continue on indented lines
  like this.
```

- The first line is `### ` and a title. Use a title that is already in `[Unreleased]` to add to that section.
- Then one or more `- ` bullets, with no blank lines between them. Indent continuation lines by two spaces.
- Check it: `python3 scripts/build-changelog.py --check`

At release, before the tag: `python3 scripts/build-changelog.py --release` moves every file into `CHANGELOG.md` under
`[Unreleased]` and deletes it. The tag build fails while files are left here.
````

`changelog.d/changelog-fragments.md`, full text (the first entry, which proves the flow):

```
### Changelog files
- Added: a pull request now adds `changelog.d/<name>.md` instead of editing `CHANGELOG.md`, so open pull requests no
  longer conflict on it. `python3 scripts/build-changelog.py --check` runs in CI, `--release` moves the files into
  `CHANGELOG.md`, and a tag build fails while any file is left.
```

## Step 5: instructions (exact old -> new strings; each old string occurs once in its file)

| File | Old | New |
|---|---|---|
| `CLAUDE.md`, `AGENTS.md` | ``CHANGELOG `[Unreleased]` for user-visible`` | `` `changelog.d/` file for user-visible`` |
| `CLAUDE.md`, `AGENTS.md` | `CHANGELOG + docs updated` | `changelog.d + docs updated` |
| `.ai/CHECKLISTS.md` | ``CHANGELOG `[Unreleased]` entry (user-visible changes)`` | `` `changelog.d/` file (user-visible changes)`` |
| `.ai/CHECKLISTS.md` | `CHANGELOG dated` | `` `build-changelog.py --release` run, CHANGELOG dated`` |
| `.ai/CHECKLISTS.md` | `CHANGELOG Security section` | `` `changelog.d/` file titled `### Security` `` |
| `.ai/PLAYBOOK.md` | ``3. CHANGELOG: move `[Unreleased]` `` | ``3. CHANGELOG: run `python3 scripts/build-changelog.py --release`, then move `[Unreleased]` `` |
| `.ai/PLAYBOOK.md` | ``CHANGELOG `Fixed` `` | `` `changelog.d/` file (`Fixed`)`` |
| `.ai/PLAYBOOK.md` | ``CHANGELOG `Added` `` | `` `changelog.d/` file (`Added`)`` |
| `.ai/PLAYBOOK.md` | ``CHANGELOG `Changed` with`` | `` `changelog.d/` file (`Changed`) with`` |
| `.ai/PLAYBOOK.md` | `CHANGELOG if user-visible` | `` `changelog.d/` file if user-visible`` |
| `.ai/DEVELOPMENT_GUIDE.md` | ``move CHANGELOG `[Unreleased]` `` | ``run `python3 scripts/build-changelog.py --release`, then move CHANGELOG `[Unreleased]` `` |
| `.ai/REVIEW_GUIDE.md` | ``CHANGELOG `[Unreleased]` entry for`` | `` `changelog.d/` file for`` |
| `.ai/WORKFLOW.md` | ``update CHANGELOG `[Unreleased]` + affected docs`` | ``add a `changelog.d/` file + update affected docs`` |
| `.github/pull_request_template.md` | `CHANGELOG.md updated` | `` `changelog.d/` file added (user-visible change)`` |

Leading or trailing spaces inside the code spans above are table quoting, not part of the strings.
`CLAUDE.md` size: the first phrase is 5 characters shorter and the second 2 longer, so the file shrinks by 3. Measured
before: 28472 of 31000 (`check-context-floor.py --check`, 2026-12-14); expected after: 12 lower (the file counts four times).

Deliberately unchanged (searched `CHANGELOG`, leaving out `CHANGELOG_AI`): the three differential scripts' disclosure messages
(`check-fileguard-differential.py:338`, `check-protected-differential.py:57,235`, `check-validator-differential.py:52,393`) stay
true, because a fragment ends up in `CHANGELOG.md` and those scripts never read it. `PLAYBOOK.md:11` (release notes from
CHANGELOG) stays. The tests that read `CHANGELOG.md` (`test_domain_skills_contract.py:103`, `test_worktree_docs.py:17-25`,
`test_008_b3c4_docs_merge.py:40,75`, `test_structure.py:415`) read text that stays. Product assets for user projects
(`.claude/commands/deploy.md`, `docs.md`, `load.md`, `agents/docs.md`, `skills/context-keeper`) are not this repo's process.
`shared.py:36` keeps `CHANGELOG.md` protected. `pre-commit.sh:190` and `security-reminder.sh:58` already skip `.md`.
`README.md:337` (tree) and `dispatch-registry.json:51-52` (history) stay.

## Step 6: `.claude/plans/INDEX.md`

The main session does this, not the implementer. After committing Steps 1-5 and merging `origin/main`, run
`git ls-files --error-unmatch .claude/plans/INDEX.md`. If it fails, the sibling plan has landed and the file is no longer
tracked: skip this step. If it succeeds: `python3 scripts/gen-plan-index.py`, then commit the file.

## Testing Strategy and validation (exact commands)

After Step 2, then after each later step:

```bash
python3 -m pytest tests/test_changelog_check.py tests/test_changelog_release.py tests/test_ci_job_layout.py -q
python3 scripts/build-changelog.py --check
```

Before the commit:

```bash
python3 -m pytest tests/test_domain_skills_contract.py tests/test_worktree_docs.py tests/test_008_b3c4_docs_merge.py tests/test_structure.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/check-context-floor.py --check && python3 scripts/gen-docs.py --check
wc -l scripts/build-changelog.py tests/changelog_tree.py tests/test_changelog_*.py   # under 300 / under 200 each
python3 -m pytest tests/ -q   # once, at the end
```

End-to-end proof: copy the worktree's `CHANGELOG.md` and `changelog.d/` to a scratch folder, run `--released` (exit 1),
`--release` (exit 0), `--released` (exit 0), and confirm that `diff` against the original shows only the added section.

Mutation proofs (each must turn a named test red, then be reverted):
1. Accept an empty file in `parse` -> the empty case.
2. Delete fragments before `os.replace` -> the failed-replace test (its "every fragment still exists" assert).
3. Drop the already-present skip -> the put-back test.
4. Match per bullet instead of the whole body -> the partial-overlap test.
5. Always append a new section -> the first-of-two-sections test.
6. Ignore fences -> the fenced-heading test.
7. Delete the `ci.yml` step -> its `MOVED` row. Delete the `release.yml` step -> the leftover-files test.
8. Add `recursive-include changelog.d *` to `MANIFEST.in` -> the shipping guard.

## Agreed rules checked

`ck decide match --path scripts/build-changelog.py --text "changelog fragments release ci"` (2026-12-14) returns only G-040.
Followed: no module-level mutable state, script under 300 lines, each test file under 200 lines, shared setup in a helper,
wired into the existing lint, type check and CI. G-001 and G-004 (never merge or push main yourself) hold: this ends as a PR
the owner merges.

## Rollback

Revert the commit; that removes the tag check too. Fragments not yet released would have to be moved first: run `--release`
before the revert, or paste them into `[Unreleased]` by hand. No data lives anywhere else.

## Risks

- Open PRs that edit `CHANGELOG.md` (#137, #138, #141, #142 on 2026-12-14) still work: editing it stays possible, and this PR
  does not touch the file. They keep their usual conflict with each other until each moves its entry to a fragment.
- #137 edits `AGENTS.md` and #97 edits `release.yml`; a conflict is possible there, and whoever merges second resolves it.
- Sibling plan `index-untracked` edits `.ai/CHECKLISTS.md:10`; this plan edits the next line, so git reports a conflict.
  Both also edit `ci.yml` and `tests/test_ci_job_layout.py`, but in steps far apart. Whoever merges second merges
  `origin/main` into their branch, keeps BOTH new lines, and reruns `tests/test_ci_job_layout.py`.
- Entries sit outside `CHANGELOG.md` between releases, so a reader of `[Unreleased]` sees only older text. The folder's
  `README.md` explains it.
- A tag pushed with leftover files fails the release build by design. Fix: run `--release`, commit, move the tag. Nothing has
  been published at that point.
- `CLAUDE.md` and `AGENTS.md` are protected names; if a guard refuses the edit, stop and ask the owner to apply it.
- UNVERIFIED: the release owner's real flow beyond `PLAYBOOK.md`.

## Code Quality

One job per function, pure `merge`, I/O only in `load`, `write_atomic` and `main`. Python 3.9 typing (`Optional`, no `|`).
Tests build trees in `tmp_path` and never write to the real `CHANGELOG.md`.
