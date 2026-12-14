# Plan: make every dangerous-pattern row linear, with the same verdicts

Tier: 3 (security validator)
Files: src/claudekit/security/command_validator.py, tests/test_validator_linear_patterns.py, tests/test_security_hardening.py, CHANGELOG.md, .claude/plans/plan-validator-linear-patterns.md, .claude/plans/INDEX.md

## Status / next step

- Status: awaiting review. Next step: Step 1.
- Step map: 1 tests, 2 patterns, 3 changelog + index.
- Open owner decisions: none.

## Overview

Goal: no row of `DANGEROUS_PATTERNS` (`src/claudekit/security/command_validator.py:64-135`) takes more than
linear time on repeated keywords, and no command changes verdict.

All 36 rows were timed on 2026-12-14 with repeated keywords. 15 grow faster than the input:

| Row (label) | Measured on the current code |
| --- | --- |
| find -delete, find -ok | about 16x time for 4x input |
| git reset, clean, checkout --, checkout ., stash, force push, delete main branch | about 16x for 4x |
| write to authorized_keys, kubectl delete namespace | about 16x for 4x |
| npm publish, write into ~/.ssh or ~/.aws | about 16x for 4x |
| python -c destructive body | `"python -c " * 2000` (20 KB) took 130 s |
| node -e destructive body | `"node -e " * 2000` (16 KB) took 82 s |

Cause: each row starts a new scan at every copy of its first keyword, and for the second keyword too. The
existing guard test (`tests/test_security_hardening.py:133-141`) times only the last 12 rows together, with a
24 s wall-clock limit, so it never saw this.

Non-goals: the rows bounded with `{0,500}` stay as they are. They are linear (about 4x for 4x), and removing
the bound would change verdicts; `test_find_exec_boundary_documented` pins it.

## Alternatives considered

- **Bound the gaps with `{0,500}` like the neighbours.** Turns some REJECT into ALLOW.
- **Cap the command length.** Changes the verdict for long, harmless commands.
- **Replace the rows with a tokenizer.** Much larger change to the module with the worst fail-open history.

## Steps

### Step 1 - tests, written first
New `tests/test_validator_linear_patterns.py` (under 200 lines):
- `OLD_ROWS`: the 15 current regex strings, copied verbatim and keyed by label, as a frozen reference.
- **Same verdict.** For each of the 15 labels, 3000 random strings with a fixed seed, built from that row's
  own keywords plus glue (space, newline, `;`, `|`, `&`, `.`, `-`, `/`, tab, `x`) and at most 14 pieces, some
  starting with the row's keyword pair (for example `git reset`). `re.search` must agree between the old and
  current row. Assert that at least 20 strings match the old row, so the check cannot pass by never matching;
  for `git checkout .` the pieces include ` .` so this holds.
- **Named edge cases**, each compared to the old row and to its expected verdict:
  - `git checkout x checkout . ` matches: the first `checkout` is not the one that counts.
  - `>a>  ~/.ssh/x` matches: the trigger that counts is the last one before the space.
  - `npm publish --dry-run; npm publish` matches; `npm publish publish --dry-run` does not.
  - `python3 -c -c\nrmtree` and `python3 -c x \n-c rmtree` match: `\s` can be the newline although `.` cannot.
- **Linear.** For all rows in `DANGEROUS_PATTERNS`, and units made of each row's keywords alone and in
  pairs, with and without a tail (`--dry-run`): time sizes n and 4n with `time.process_time()`, best of 3.
  Fail when the 4n time is over 20 ms and also over 9 times the n time (linear is 4x, quadratic 16x). Small
  times are ignored because their ratio is noise. n is 500 repeats. Marked `serial`.
  A quadratic row costs under a second at this size. Because the two cubic rows would take minutes, they
  use n = 100, where the old code fails within seconds.

`tests/test_security_hardening.py::test_no_super_linear_backtracking`: scan all of `DANGEROUS_PATTERNS`, not
`[-12:]`; use `time.process_time()`; limit 12 s in total for each text.

### Step 2 - `command_validator.py`
Add beside `_GIT_RISKY_KEY` a helper and constants, with a comment that explains the rule:

```python
# Linear rows. A row that says "keyword, gap, next keyword" restarts at every copy of the keyword, which
# is quadratic. These start only at a segment (or line) start and stop at the FIRST keyword. That finds
# the same matches, because what follows the first copy includes everything that follows a later one.
def _first(token: str, gap: str = r'[^;&|]') -> str:
    return rf'(?:(?!{token}){gap})*{token}'

_SEG = r'(?<![^;&|])'   # start of a segment
_LINE = r'(?<!.)'       # start of a line
_GIT = _SEG + _first(r'\bgit\b')
_MAIN = r'(?:^|[\s:+])(?:refs/heads/)?(?:main|master)(?=$|[\s;&|])'
_WRITE = r'(?:>|\btee\b)'
```

The 15 rows become the following; labels, order and all other rows stay:

- find -delete / -ok: `_SEG + _first(r'\bfind\b') + r'[^;&|]*\s-delete\b'` / `r'[^;&|]*\s-ok(?:dir)?\b'`
- git reset, clean, checkout --, stash: `_GIT + _first(r'\bWORD\b') +` the row's current tail from
  `[^;&|]*` on
- git checkout `.`: `_GIT + r'[^;&|]*\bcheckout\b\s+\.(?:\s|$)'` (not first-checkout: the dot must follow it)
- force push: `_GIT + _first(r'\bpush\b')` + the current lookahead + `r'[^;&|]*' + _MAIN`
- delete main/master: `_GIT + _first(r'\bbranch\b')`, then one of `_first(r'\s-[a-zA-Z]*D\b')`,
  `_first(r'\s--delete\b') + _first(r'--force\b')`, `_first(r'\s--force\b') + _first(r'--delete\b')`,
  then `r'[^;&|]*' + _MAIN`
- write into ~/.ssh or ~/.aws:
  `(?:(?<!\S)` + `_first(_WRITE, r'\S')` + `|` + `_WRITE` + `(?:\s+(?:-a\s+)?|-a\s+))\S*\.(?:ssh|aws)/`
- authorized_keys: `_SEG + _first(_WRITE) + r'[^;&|]*authorized_keys'`
- kubectl: `_SEG + _first(r'\bkubectl\b') + _first(r'\bdelete\b') + r'[^;&|]*\s(?:ns|namespaces?)(?:\s|/|$)'`
- npm publish: `(?:^|[;&|]\s*)npm\b(?=([^;&|]*\bpublish\b))\1(?![^;&|]*--dry-run)` (takes the last
  `publish` and never retries an earlier one)
- python -c: `_LINE + _first(r'\bpython(?=[0-9.]*\b)', '.')`, then
  `(?:` + `_first(r'\s-c[^\S\n]', '.')` + `|.*(?:\s-c\n|\n-c\s))`, then `.*` and the current body group
- node -e: the same shape with `\bnode\b`, `-e` and the current body group

### Step 3 - changelog and index
- `CHANGELOG.md` `## [Unreleased]`: new `### Command validator speed` heading, one bullet: 15 patterns took
  quadratic or cubic time on repeated keywords (a 20 KB command could hold the guard for two minutes); they
  are now linear, with unchanged verdicts.
- `python3 scripts/gen-plan-index.py`.

## Evidence so far

A prototype of these exact rows ran against the current ones on 27 million random strings (15 rows, 3 seeds,
600,000 each) with 0 differences. Two earlier drafts of the python and node rows did differ on newlines, and
the fuzz caught both; those strings are the named edge cases above. Every prototype row took under 10 ms at
the larger size.

## Validation commands

```bash
python -m pytest tests/test_validator_linear_patterns.py tests/test_security_hardening.py \
  tests/test_validator_differential.py tests/test_validator_segmentation.py tests/test_project_tools.py -q
python3 scripts/check-validator-differential.py --baseline auto --max-len 3 --require-baseline
ruff check src/ tests/ scripts/ .claude/operations/scripts/ && mypy
python3 scripts/gen-plan-index.py --check
```

Red proof: with Step 1 done and Step 2 not, the linear test fails for the 15 rows and the same-verdict test
passes. Mutation proof after Step 2, each reverted: drop the `|.*(?:\s-c\n|\n-c\s)` branch (a named case
fails); use `_first` for `checkout` in the `.` row (a named case fails); restore the old `find -delete` row
(the linear test fails). Then the full suite in two passes.

## Rollback

Revert the commit. No data or config changes.

## Risks

- **A rewritten row misses a command the old one caught.** This is the main risk. Covered by the old-versus-
  new fuzz in the suite and by CI's differential gate, which fails on any REJECT that becomes ALLOW.
- **The timing test is flaky on a busy runner.** It uses CPU time, best of 3, a ratio with more than 2x
  headroom, and ignores anything under 20 ms.
- **`\1` in the npm row.** It is the only capturing group in that row, and callers only use `re.search`.

## Agreed rules checked

- G-001 / G-004: a PR is opened for the owner to merge.
- G-016 / G-017: built after an APPROVED review.
- G-040: the new test file stays under 200 lines. `command_validator.py` is already over 300 lines; not split here.
