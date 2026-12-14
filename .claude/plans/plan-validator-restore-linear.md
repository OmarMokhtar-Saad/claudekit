# Plan: make the `git restore` check linear, with the same verdicts

Tier: 3 (security validator)
Files: src/claudekit/security/command_validator.py, tests/test_validator_restore_linear.py, CHANGELOG.md, .claude/plans/plan-validator-restore-linear.md, .claude/plans/INDEX.md

## Status / next step

- Status: revision 2 (round 1: 78, REJECTED; added Agreed rules, Testing, Rollback, bigger scaling n, full function text). Next step: Step 1.
- Step map: 1 tests, 2 function, 3 changelog + index.
- Open owner decisions: none.

## Agreed rules checked
`ck decide match` was run by the main session (2026-12-14, query: security validator regex performance tests): no active rule applies. Briefing rules G-040, G-041, G-042, G-034, G-036 do not touch this change (existing module, no UI, no game tests); G-036 is met because the split is a separate branch. Repo hard rules apply (stdlib-only, py3.9, behavioral tests, Tier 3 plan first).

## Overview

Goal: `CommandValidator().validate("git push " * n)` takes linear time, and no command changes verdict.

Measured 2026-12-14 on origin/main (9d30c833), process time: n=1000 0.16 s, n=2000 0.48 s, n=4000 1.61 s (about 3.4x per doubling).
cProfile of n=3000: 37 `re.Pattern.search` calls take 1.16 s of 1.22 s; everything else (shlex, `_strip_adjacent_fds`,
`_split_segments`) is under 0.05 s. Timing every module-level compiled regex on the same input isolates one:
`_GIT_RESTORE_RE = \bgit\b[^;&|]*\brestore\b([^;&|]*)` (`command_validator.py:176`) at 0.76 s. The input has no `restore`,
so the search starts a scan to the end of the segment at every copy of `git`: quadratic. The #128 rows did not include it
because it is not in `DANGEROUS_PATTERNS`.

Attribution of the rest: the 0.4 s beyond this regex is the sum of the other searches on 27 KB of input (each below 0.01 s when timed alone on the same input; the timing scan covered every module-level compiled regex and every `DANGEROUS_PATTERNS` row). Proof that nothing else is super-linear: a scratch copy with only Step 2 applied measured process time n=2000 0.159 s, 4000 0.305, 8000 0.621, 16000 1.241, 32000 2.482 (2.0x per doubling).

## Alternatives considered

- **Bound the gap with `{0,500}`.** Turns some deny into allow (`git ... restore` past 500 characters). Rejected.
- **Lookahead `\bgit\b(?=[^;&|]*\brestore\b)`.** Still scans per `git`. Rejected.
- **Tokenise.** Larger change to the module with the worst fail-open history. Rejected.

## Steps

### Step 1 - tests, written first
New `tests/test_validator_restore_linear.py` (under 200 lines):
- `OLD_RE`: the current regex string, copied verbatim, plus `old_violation(command)` copying today's function body as the reference.
- **Same verdict.** 5000 random commands with a fixed seed (`random.Random(0)`), built from pieces
  `git`, `restore`, `--staged`, `--worktree`, `-W`, `-SW`, `-S`, `.`, `src/a.py`, `digit`, `gitrestore`, `restore-x` and glue
  `" "`, `"\n"`, `;`, `|`, `&`, `-`, at most 14 pieces. `_git_restore_violation` must equal `old_violation`. Assert at least 200 strings
  are violations and at least 200 contain `restore` yet are not, so the check cannot pass by never matching.
- **Pinned cases**: `git restore .` True; `git restore --staged x` False; `git restore --staged --worktree x` True;
  `git restore -SW x` True; `git -C d restore x` True; `echo git; restore x` False; `git x; git restore .` True;
  `digit restore .` False; last-restore rule: `git restore --staged a restore b` is judged on the text after the last `restore` (True, no `--staged` there).
- **Scaling** (`test_restore_check_scales_linearly`, `test_validate_scales_linearly`). Helper `best_time(fn, arg)` = minimum of 5 `time.process_time()` runs. Function level: `_git_restore_violation("git push " * n)` at n=20000 and n=80000; assert `t(80000) < 8 * max(t(20000), 0.001)` (4x input: quadratic gives about 16x, linear about 4x). validate level: `CommandValidator().validate("git push " * n)` at n=4000 and n=16000 with the same assertion (old code: about 1.6 s and 25 s). If the ratio proves flaky on a loaded box, the fallback is an absolute bound at the function level (`t(80000) < 1.0 s`), recorded in the test docstring. Also the adversarial `"git " * n` and `"restore " * n` at n=80000, each under 1.0 s.
- Before Step 2 the two scaling tests fail (named explicitly) and the equivalence tests pass; after Step 2 all pass.

### Step 2 - the function
In `src/claudekit/security/command_validator.py` replace `_GIT_RESTORE_RE` and `_git_restore_violation` (lines 176-186; keep the comment at 174-175 above the new helpers) with:

```python
_GIT_WORD_RE = re.compile(r'\bgit\b')
_RESTORE_WORD_RE = re.compile(r'\brestore\b')
_SEGMENT_SPLIT_RE = re.compile(r'[;&|]')


def _git_restore_args(command: str) -> Optional[str]:
    """Text after the last `restore` word, for the first segment where `git` is followed by `restore`.

    Same match as the old `\\bgit\\b[^;&|]*\\brestore\\b([^;&|]*)`, but one pass per segment: the old
    pattern rescanned the rest of the segment at every `git`, quadratic on `git ` repeated. If the first
    `git` of a segment has no `restore` after it, no later `git` has either."""
    for segment in _SEGMENT_SPLIT_RE.split(command):
        git = _GIT_WORD_RE.search(segment)
        if not git:
            continue
        last: Optional["re.Match[str]"] = None
        for last in _RESTORE_WORD_RE.finditer(segment, git.end()):
            pass
        if last is not None:
            return segment[last.end():]
    return None


def _git_restore_violation(command: str) -> bool:
    args = _git_restore_args(command)
    if args is None:
        return False
    # Safe only when --staged is present and no worktree flag pulls the
    # restore back into the working tree.
    return "--staged" not in args or "--worktree" in args or re.search(r'\s-[a-zA-Z]*W', args) is not None
```

`Optional` is already imported (line 15). `_git_restore_violation` keeps its name, signature and tail logic.
`_GIT_RESTORE_RE` is referenced nowhere else (grep run 2026-12-14: only this file), so removing it breaks no test or loader.
Boundary note: `\bgit\b` matches only when `git` is followed by a non-word character or the end, so scanning from `git.end()` keeps `\b` semantics.

### Step 3 - changelog and index
CHANGELOG.md Unreleased: one Fixed line (the `git restore` check was quadratic on repeated `git`; verdicts unchanged).
`.claude/plans/INDEX.md` is generator-owned: regenerate it with `gen-plan-index.py`, never hand-edit.

## Testing
See Step 1: verbatim old-function differential over 5000 seeded strings, pinned cases (add newline glue inside the gap, and `git` appearing after `restore` in one segment), scaling tests at function and validate level. Counts of violations and non-violations (at least 200 each) are confirmed when the test is written; if unreachable, raise the piece count, do not lower the floor. Existing suites `tests/test_validator*.py`, `tests/test_command*.py`, `tests/test_concurrency_guard.py` must stay green.

## Verification
- `/usr/bin/python3 -m pytest tests/test_validator*.py tests/test_command*.py tests/test_concurrency_guard.py -q` (no full suite); ruff; mypy.
- Re-run the 3 timings: expect n=4000 well under 0.3 s and a ratio near 2 per doubling.
- `scripts/check-fileguard-differential.py --base origin/main` and the ceiling-raise script; `gen-docs.py --check`; `gen-plan-index.py --check`.
- Mutation: revert Step 2 and confirm the scaling test fails.

## Rollback
Revert the single commit (function, test file, CHANGELOG line, INDEX row). No data, config or migration is involved; the old regex returns verbatim. Nothing else depends on the new helper names.

## Risks
Behaviour drift on odd input: covered by the 5000-string differential against the verbatim old function. The functions stay in this file: the validator differential gates load it standalone by path. The vendored copy (`vendor_security.py`) copies the whole package, so it picks the change up on the next vendor run; no file of it is edited here.
