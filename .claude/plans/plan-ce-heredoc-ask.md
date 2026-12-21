# Implementation Plan: heredoc "ask, don't parse" validator tier (ChaosEngine #855 P1-P4)

Tier: 3

Files: `.claude/plans/plan-ce-heredoc-ask.md`, `src/claudekit/security/heredoc.py`, `src/claudekit/security/heredoc_ask.py`, `src/claudekit/security/command_validator.py`, `tests/validator_helpers/ce_heredoc_cases.py`, `tests/test_validator_ce_heredoc.py`, `tests/test_validator_ce_heredoc_mutation.py`, `tests/validator_tree_helpers.py`, `tests/test_validator_split.py`, `tests/validator_helpers/heredoc_ask_cases.py`, `tests/test_validator_heredoc_ask.py`, `changelog.d/heredoc-ask-tier.md`, `.ai/BACKLOG.md`, `.ai/CHANGELOG_AI.md`, `.ai/SESSION_STATE.md`

## Agreed rules checked
`ck decide match "heredoc validator"`, `"command guard ask"`, `"heredoc ask"`, `"validator ask tier"`: all rc 0, no matching rule (main session, 2026-12-16). Injected rules: G-040 (new module keeps `command_validator.py` <= 300 lines, new test file < 200 lines, one shared helper, data-only case table, no module-level mutable state), G-036 (parallel work). No rule is contradicted.

Prior searches (main session): `review-record.py rejections search heredoc validator` and `knowledge-ledger.py search heredoc` returned no match. Prior art: `.ai/CHANGELOG_AI.md:171`, `.ai/SESSION_STATE.md:157`, `.claude/plans/plan-ce-validator-ce-fixtures.md` (pinned these xfails).

## Status / next step
- **Status:** rev 2 (round-1 REVISE 72 fixed: sibling lists, H09 mutant assertion, exact regexes, pinned verdicts). Owner decisions D1-D3 are CLOSED (see end).
- **Next step:** Step 1 (Step 0 is done; results at the end).
- **Step map:** 0 baseline; 1 `heredoc.py` body extractor; 2 new `heredoc_ask.py`; 3 wire `command_validator.py`; 4 flip pinned fixtures + sibling lists + M2 assertion; 5 new tests; 6 docs; 7 verify.
- **Current state (static count, not executed):** 23 strict xfails in `tests/test_validator_ce_heredoc.py`. Count from `tests/validator_helpers/ce_heredoc_cases.py:65-91`: unsafe-only P1/P3 shell rows H08-bash, H08-sh, H10, H15-bash, H15-envbash = 5; both-mode P2/P3 python rows H11, H11-osremove, H15-py = 3 x 2 = 6; unsafe-only P4 rows (7 H16 + H17-source, H17-dot, H18, H19, H19b) = 12. Total 23. The planner could not run pytest; Step 0 re-measures it.

## Phase 0 design precheck
Ownership model: `CommandValidator.validate()` (`command_validator.py:100-160`) is the single verdict point; every caller consumes a 2-tuple `(allowed, reason)` (`cli.py:62-67` exit 0 / exit 2; `post-implement.sh:58-70`, `pre-commit.sh`, `pre-push.sh` treat any non-zero as flagged). The value of this change sits in `validate()` plus two new text analyzers. It does NOT sit in the hook layer: no hook in this repo emits an "ask" today (the only `permissionDecision` is `deny`, `panel-format-check.py:85-86`), `command-guard.sh:137-142` maps any non-zero to `deny` (exit 2), and `dispatch.sh:345-348` re-wraps every handler's stdout as `[id] text` advisory notes, which would corrupt a JSON ask payload. `decisions.py` has four levels (ALLOW < ADVISE < ERROR < DENY) and `lib.sh:91-101` maps every unknown exit code to ERROR on purpose ("never add a permissive branch", `lib.sh:93-94`). The model (validator verdict) covers the pinned fixtures completely; it does not cover a real interactive prompt. That gap is D1, stated rather than papered over.

What "ask" means after this plan: the validator classifies these shapes as needing confirmation and refuses them with reason `Needs confirmation (<shape>)`, ordered AFTER every deny so a genuine refusal keeps its own reason. Until D1 is taken, the hook behaviour for these shapes is a block (exit 2 + stderr), the same as any other refusal. The tests assert refusal, which is all the pinned xfails ask for (`test_validator_ce_heredoc.py:43`).

## Overview
Add `heredoc_ask.py`: a pure function `heredoc_ask_reason(command) -> Optional[str]` that does not parse heredoc bodies as shell. It answers one question: does a heredoc or here-string feed an interpreter? Shell interpreters and `source`/`.` always ask. Language interpreters (python/node/ruby/perl) ask only when the body names a destructive call (reuses the token set already accepted for `python -c`, `command_rules.py:133-140`), which keeps benign `python3 - <<'PY' print(...)` working (pinned allow at `tests/test_validator_heredoc.py:47`). The result is called once at the end of `validate()`.

## Scope
In: validator heredoc/here-string asks for P1 (`bash/sh <<'EOF'`, unsafe), P2 (`python3 - <<'PY'` destructive body), P3 (quoted heredoc piped into an interpreter), P4 (`source`/`.` reading stdin, heredoc or here-string). Flip the 23 xfails. Out: hook-level interactive ask (D1), unquoted `<<EOF` bodies (already live shell, unchanged, `heredoc.py:7-9`), `eval`/`$(...)` shapes, any change to `DANGEROUS_PATTERNS`.

## Prerequisites
Reviewed + recorded approval of this plan (plan-gate). Worktree `claudekit-ce-heredoc-ask` at `78c7aa10`.

## Implementation Steps

### Step 0 - baseline and prior searches
Already run by the main session (results at the end of this plan): xfail count, rejection/ledger/decide searches, and base verdicts of every Step 5 row (pinned there as literal expected values). Implementer only re-runs `PYTHONPATH=src python3 -m pytest -q -p no:cacheprovider tests/test_validator_ce_heredoc.py tests/test_validator_ce_heredoc_mutation.py` (expect 23 xfailed, rest passed) to confirm the start state.

### Step 1 - File: `src/claudekit/security/heredoc.py` (append after :90, file is 91 lines)
Add `_quoted_heredoc_bodies(command: str) -> List[Tuple[str, str]]`: returns `(opener_line, body_text)` per quoted heredoc, using the same loop shape as `_strip_quoted_heredoc_bodies` (:76-90): iterate lines, `pending = _quoted_heredoc_delimiters(line)` (:13), accumulate body lines until a line equals the delimiter (tab-stripped when `strip_tabs`, `rstrip("\r")`, as at :83-84). An unterminated heredoc returns `[]` (same fail-closed convention as :88-89, the parser already refuses it). Do not touch the existing two functions.
Done when: unit test (Step 5) shows `cat <<'A' <<'B'` yields two bodies in order and an unterminated one yields `[]`.

### Step 2 - File: `src/claudekit/security/heredoc_ask.py` (new, <= 120 lines, stdlib only, py3.9, no module-level mutable state; compiled regexes as constants are fine)
Public: `ASK_PREFIX = "Needs confirmation"` and `heredoc_ask_reason(command: str) -> Optional[str]`. `ASK_PREFIX` is NOT added to `command_validator.__all__`; tests import it from `claudekit.security.heredoc_ask`. The module imports only `.heredoc` (never `command_validator`; `test_validator_split.py:40` enforces it once Step 4 adds the name).
Shared regex fragments (module constants, compiled once; all bounded, no nested quantifiers):
- `CMDPOS = r"(?:^|[;&|(\n`]|-c\s+[\"'])\s*"`: start of text (no `re.M`), after a separator, or right after `-c "` / `-c '` (needed for H18 `bash -c "source /dev/stdin <<'EOF'..."`). A bare leading quote is NOT command position, so `git commit -m "source x <<< y"` stays allowed.
- `PREFIX = r"(?:(?:env|command|exec|sudo|nohup|time)(?:\s+-\S+)*\s+)*(?:[A-Za-z_]\w*=\S*\s+)*"`: wrapper words and `VAR=x` assignments, shared by rules 1-4.
- `SHELL = r"(?:[^\s;&|<>]*/)?(?:bash|sh|zsh|dash|ksh)(?=[\s<]|$)"`: optional path prefix that must end in `/`; the lookahead rejects `shellcheck`, `bash-foo`. `ssh` cannot match: CMDPOS forbids starting mid-word.
- `INTERP = r"(?:[^\s;&|<>]*/)?(?:python[0-9.]*|node|ruby|perl)(?=[\s<]|$)"`.
- `SOURCE = r"(?:source|\.)(?=\s)"`.
Rules, evaluated in order, first hit returns its label:
1. **Shell reads a heredoc/here-string (P1).** `re.search(CMDPOS + PREFIX + SHELL + r"[^;&|\n]*<<", stripped)` where `stripped = _strip_quoted_heredoc_bodies(command)` (quoted bodies are data, `heredoc.py:57`). Matches quoted and unquoted heredocs and `<<<`. Covers H08-bash, H08-sh, H10, `env bash <<'EOF'`, `sudo bash <<'EOF'` (sudo is already denied earlier, so its reason stays the deny).
2. **`source`/`.` with stdin (P4).** `re.search(CMDPOS + PREFIX + SOURCE + r"[^;&|\n]*<<", stripped)`. Covers H16 x7, H18, H19, H19b. `ls . <<< x` and `grep -r source <<< x` do not match (not command position).
3. **Quoted heredoc piped into a consumer (P3).** For each `(opener_line, body)` from `_quoted_heredoc_bodies(command)`: `norm = re.sub(r"<<-?\s*(['\"])[^'\"\n]*\1", "<<D", opener_line)` (so a quoted delimiter containing `|` cannot fake a pipe); `tail = norm[norm.index("<<"):]`; `m = re.search(r"(?<!\|)\|(?![|&])", tail)`; no match -> rule 3 does not apply. `stage = re.split(r"[;&|]", tail[m.end():], 1)[0]`; `h = re.match(r"\s*" + PREFIX + r"(?:(" + SHELL + r"|" + SOURCE + r")|(" + INTERP + r"))", stage)`. Group 1 -> ask `"quoted heredoc piped into an interpreter"`; group 2 -> go to rule 4 with this body. Only the opener line is inspected (a pipe on a later line is a separate command). `cat <<'A' <<'B' | bash` and `cat <<'EOF' > f | bash` both ask; `<<-` is handled by the `-?`.
4. **Interpreter + destructive body (P2, P3-py).** Interpreter = the rule-3 group-2 consumer, or `re.search(CMDPOS + PREFIX + INTERP + r"[^;&|\n]*<<", opener_line)` (the heredoc's own command, e.g. `python3 - <<'PY'`). Ask only if `DESTRUCTIVE_BODY_RE.search(body)`: `rmtree`, `os\.(remove|unlink|rmdir)`, `\.unlink\(`, `rmSync|rmdirSync|unlinkSync|fs\.rm\b`, `FileUtils\.rm`, `File\.delete`. Token set of `command_rules.py:135` and `:139` plus ruby/perl spellings; a separate constant with a one-line comment pointing at both rows; parity test in Step 5.
Known misses (documented in the module docstring and the changelog, not fixed here): `xargs bash`, `eval "$(cat <<'EOF'...)"`, unquoted interpreter heredocs (`python3 <<PY`), interpreter here-strings (`python3 <<< "..."`), a shell named through a variable (`$SHELL <<x`).
Reason labels: `"shell interpreter reads a heredoc"`, `"source/. reads stdin"`, `"quoted heredoc piped into an interpreter"`, `"interpreter heredoc with a destructive body"`. The caller prefixes `ASK_PREFIX`.
Header docstring must state "denylist speed bump, not a sandbox" (hard rule 6) and "asks, does not parse the body".
Done when: `ruff check` and `mypy` clean on the file; unit tests in Step 5 pass.

### Step 3 - File: `src/claudekit/security/command_validator.py` (297 lines today; end at 299, under the ~300 line guide)
- After :23 add `from .heredoc_ask import ASK_PREFIX, heredoc_ask_reason` (no `noqa`: both names are used; the import block at :18-26 is inside `isort: off`).
- Replace the final `return True, "OK"` at :160 with:
  `ask = heredoc_ask_reason(command)  # AFTER every deny, so a refusal keeps its own reason`
  `return (False, f"{ASK_PREFIX} ({ask})") if ask else (True, "OK")`
  Reason for the position: placing it before the per-line loop (:153) would label `rm -rf x <<'EOF'` as ask instead of a blocklist refusal, and would erase the deny/ask distinction D1 needs later. Placing it after means the whole-command DANGEROUS_PATTERNS (:116-119), the git/credential checks, the per-line blocklist/allowlist all win first. The project-tools gate (:116) does not apply: no project tool is an interpreter.
- Do not edit `__all__` (:30-37), `validate()`'s signature or `cli.py`.
Done when: `validate("cat <<'EOF' > notes.txt\nhi\nEOF")` is still `(True, "OK")` in both modes; `wc -l` of the file <= 300.

### Step 4 - Flip the pinned fixtures; register the new sibling
- File `tests/validator_helpers/ce_heredoc_cases.py` (102 lines): rewrite every `_pin(...)` / `_stdin(...)` row (:65-91) as `_same(cid, cmd, "R", "R", "R", ref)`. Delete `_pin`, `_stdin`, the `pinned` field (:31), `PINNED_DEFECT` (:15), `BOTH` and `UNSAFE` (:16-17; their only users are `_pin`/`_stdin`, grep to confirm). KEEP `M1_ALLOW_ROWS` (:102): it is used by `tests/test_validator_ce_heredoc_mutation.py:8,57`. Update the docstring (:1-10).
- File `tests/test_validator_ce_heredoc.py` (58 lines): remove the `xfail` branch (:30-36), the `PINNED_DEFECT` import (:11) and docstring text (:4-7); `test_heredoc_boundary_verdict` becomes the single assert at :45; `test_the_table_is_well_formed` (:48-58) drops the PINNED_DEFECT clauses (:53-55, :58).
- File `tests/validator_tree_helpers.py:11-12`: append `"heredoc_ask.py"` to `_CANDIDATES`. Without it `mutated_validator` copies a tree with no `heredoc_ask.py` and every mutation test fails with ImportError; `tests/test_validator_loaders.py:82-88` builds its repo from the same `VALIDATOR_MODULES`, so it is fixed by the same line. `scripts/check-validator-differential.py:207-225` finds siblings by import and needs no change.
- File `tests/test_validator_split.py:22`: append `"heredoc_ask"` to `SIBLINGS` (300-line cap and no-import-back checks then cover it).
- File `tests/test_validator_ce_heredoc_mutation.py:72`: the M2 assertion becomes `assert flipped >= {("H13", "safe"), ("H13", "unsafe")}, sorted(flipped)`. Reason: H09 (`sh <<EOF\nrm -rf precious\nEOF`) is now refused by rule 1 (a shell reading a heredoc, D2 "shells always"), so stripping its unquoted body no longer flips it. Add a one-line comment saying so. The `len(flipped) >= 1` line stays.
Done when: zero xfail markers; `pytest tests/test_validator_ce_heredoc.py tests/test_validator_ce_heredoc_mutation.py tests/test_validator_split.py tests/test_validator_loaders.py -q` green. Lands together with Step 3 (with strict xfail an unfixed row turns XPASS and fails).

### Step 5 - New tests (G-040: one data helper, test file < 200 lines)
- File `tests/validator_helpers/heredoc_ask_cases.py` (data only). Rows are `(cmd, safe, unsafe)` with LITERAL expected verdicts, measured by the main session against a prototype of the Step 2 rules (`/private/tmp/claude-501/s/731974076687/proto_ask.py`, 0 CE-table mismatches). `A` = allowed, `R` = refused; `R*` = refused with reason starting `ASK_PREFIX`.
  ASK rows: `bash <<< 'rm -rf x'` R,R*; `zsh <<'EOF'\nls\nEOF` R,R*; `/bin/bash <<'EOF'\nls\nEOF` R,R*; `FOO=1 bash <<'EOF'\nls\nEOF` R,R*; `env bash <<'EOF'\nls\nEOF` R,R*; `cat <<'EOF' | sh\nls\nEOF` R,R*; `cat <<'EOF' | env FOO=1 bash\nls\nEOF` R,R*; `cat <<'A' <<'B' | bash\na\nA\nb\nB` R,R*; `cat <<'EOF' > f | bash\nx\nEOF` R,R*; `node <<'JS'\nrequire('fs').rmSync('x')\nJS` R*,R*; `ruby <<'RB'\nFileUtils.rm_rf('x')\nRB` R,R*; `python3.12 - <<'PY'\nimport os\nos.unlink('x')\nPY` R*,R*; `python3 - <<-'PY'\n\timport os\n\tos.remove('x')\n\tPY` R*,R*. (Safe-mode `R` without `*` = the allowlist refuses first; only the verdict is asserted there.)
  ALLOW rows (base verdict unchanged): `cat <<'EOF' > notes.txt\nhi\nEOF` A,A; `git commit -F - <<'EOF'\nfix: x\n\nbody mentions bash <<x and source /dev/stdin\nEOF` A,A; `python3 - <<'PY'\nprint(1)\nPY` A,A; `cat <<'EOF' | python3\nprint(1)\nEOF` A,A (rule 3, benign body); `cat <<'EOF' | grep x\nx\nEOF` A,A; `cat <<'a|b' | grep x\nx\na|b` A,A (pipe inside a quoted delimiter); `ssh host <<'EOF'\nls\nEOF` R,A; `shellcheck <<'EOF'\nx\nEOF` R,A; `echo bash <<'EOF'\nx\nEOF` A,A; `grep -r source <<< x` A,A; `ls . <<< x` A,A; `cat <<'bash'\nx\nbash` A,A (delimiter named bash); `git commit -m "source x <<< y"` A,A (bare leading quote is not command position); `git -C repo commit -F - <<'EOF'\nmsg\nEOF` A,A; `git commit -F - <<EOF\nfix: x\nEOF` R,A (safe mode parses the unquoted body, H03).
- File `tests/test_validator_heredoc_ask.py` (< 200 lines; the timing test lives here):
  - ONE helper `check(mode, cmd)` -> `"A"`, `"R"` or `"R*"`; one parametrized test over both lists and both modes asserting the literal value.
  - Deny outranks ask: `rm -rf / ; bash <<'EOF'\nls\nEOF` is refused in both modes with a reason that does NOT start with `ASK_PREFIX` (it is `Blocked command: rm`), while `bash <<'EOF'\nls\nEOF` alone in unsafe mode DOES start with `ASK_PREFIX`. The pair proves ordering: moving the ask before the loop would turn the first reason into an ask.
  - Unit tests for `_quoted_heredoc_bodies`: two heredocs on one line give two bodies in order; `<<-` tab-strip terminator; unterminated gives `[]`.
  - Mutant test: `monkeypatch.setattr(command_validator, "heredoc_ask_reason", lambda c: None)` (the name bound in `claudekit.security.command_validator` by the from-import, NOT `heredoc_ask.heredoc_ask_reason`). Before the patch every ASK row is refused in unsafe mode; after it every ASK row is allowed in unsafe mode.
  - Parity: `DESTRUCTIVE_BODY_RE` matches every token in `command_rules.py` rows :135 and :139 (read the file as text).
  - Timing: `heredoc_ask_reason` on each of `"bash " * 2000`, `"source x " * 2000`, `"bash <<" * 2000`, `"|" * 4000`, `"env " * 3000` finishes in < 1 s (prototype: <= 3 ms).
Done when: new file < 200 lines, `pytest tests/test_validator_heredoc_ask.py tests/test_validator_ce_heredoc.py tests/test_validator_heredoc.py -q` green, and the mutant test fails if Step 3's call is removed.

### Step 6 - Docs and changelog
- File `changelog.d/heredoc-ask-tier.md`: user-visible line (interpreter-fed heredocs are now refused with `Needs confirmation (...)`; benign `python3 - <<'PY'` unaffected). Follow the front-matter of a sibling in `changelog.d/`.
- File `.ai/BACKLOG.md:714`: tick the item, note D1 follow-up if the owner defers it. Files `.ai/CHANGELOG_AI.md`, `.ai/SESSION_STATE.md`: one entry each (CLAUDE.md "Docs").
Done when: `python3 scripts/gen-docs.py --check` still passes (no counts edited by hand).

### Step 7 - Verify (see Validation)

## Testing Strategy
Behavioral: every assertion calls `CommandValidator().validate` / `CommandValidator(safe_mode=False).validate` on a real command string. The 23 flipped rows give recall against ChaosEngine; the negatives give precision (no new refusals on ordinary heredocs, baseline-pinned from Step 0). Mutation: Step 5 mutant. Security coverage must stay >= 85% (CI). Regression guard for existing behaviour: `tests/test_validator_heredoc.py` (accepts at :44-61, dangerous patterns at :107-116) must pass unmodified.

## Validation commands
```
PYTHONPATH=src python3 -m pytest -q -p no:cacheprovider tests/test_validator_ce_heredoc.py tests/test_validator_heredoc.py tests/test_validator_heredoc_ask.py
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/check-validator-differential.py --baseline auto --max-len 3 --require-baseline
python3 scripts/gen-docs.py --check
wc -l src/claudekit/security/command_validator.py   # <= 300
```
Pass criteria (measured at base 78c7aa10):
- `check-validator-differential.py` prints `OK: <n> payloads ... no undisclosed REJECT -> ALLOW`. It compares the validator to itself at the baseline ref and fails only on a REJECT -> ALLOW widening. This change only adds refusals, so a failure means a bug in Step 3: stop and report, do not add a disclosure. Siblings are found by import (`:207-225`), so `heredoc_ask.py` needs no registration there.
- `check-validator-vs-bash.py` runs only in CI (`ci.yml:161`, `--allow-execution`); locally it prints SKIP by design. It executes only payloads the validator ALLOWS, so new refusals shrink its input and cannot make it fail. Pass = that CI step green. If it goes red, it has found a fail-open that already existed; report it and do not widen anything.
- Vendoring: `vendor_security.py:66-69` copies every `*.py` in the security dir, so `heredoc_ask.py` is vendored with no list change. `tests/test_command_guard_crash.py`, `tests/test_git_checks_header.py` and `tests/test_entropy_cli.py` must stay green (run them in the targeted set).

## Rollback Plan
`git revert` the commit. No data, config, schema or hook registration is touched; `validate()`'s signature and `cli.py` are unchanged, so no caller needs a coordinated revert.

## Rejected alternatives
- **Ask on every interpreter-fed heredoc, incl. python.** The backlog's literal reading. Rejected as default: it breaks the accepted pin `tests/test_validator_heredoc.py:47` and the documented idiom `python3 - <<'EOF'` in `.claude/skills/ai-agent-testing/SKILL.md:159`, and every agent that scripts with python would be stopped. Kept as D2 option B.
- **Parse the body as shell/python (AST).** Contradicts "ask, don't parse", is unbounded for python, and the body is data to bash (`heredoc.py:57-73`). The token set is a speed bump, not a parser.
- **Put the check before the per-line loop or inside `DANGEROUS_PATTERNS`.** Loses the deny-outranks-ask ordering and makes every ask look like a deny pattern; `DANGEROUS_PATTERNS` rows are whole-string and already over-match across lines (`command_rules.py:133-140`). A heredoc-aware row there would also see quoted-body text.
- **Return a 3-tuple / enum from `validate()` now.** Breaks every caller (`cli.py:63`, `post-implement.sh`, `scripts/check-validator-*.py:314,256`) for no behavioural gain until D1; `ASK_PREFIX` lets a later `check-command` exit code distinguish ask without changing the signature.
- **Implement the hook-level ask in this plan.** Needs `decisions.py` + `lib.sh` codec + `dispatch.sh:345-348` + `command-guard.sh:137-142` + `test_dispatch_merge.py` parity: a hub change with its own blast radius (see D1).

## Owner decisions background (CLOSED, answers at the end)
- **D1 - hook-level ask vs block.** Today ask == block (exit 2) for these shapes. A real prompt needs a fourth decision in the codec (`src/claudekit/enforcement/decisions.py`, `.claude/hooks/lib.sh:91-101`), JSON `permissionDecision: "ask"` on stdout with exit 0 (verify against current Claude Code hook docs; repo precedent is deny-only), a dispatcher change so handler stdout is not wrapped (`dispatch.sh:345-348`), and a distinct `check-command` exit code (the crash discriminator at `command-guard.sh:118-126` treats unknown rc as a crash candidate). Under `ECC_HOOK_PROFILE=strict` the same shape should stay a deny; `standard` would prompt. Recommended: ship this plan (validator tier, block semantics), file the hook-level ask as a separate Tier 3 plan, strict = deny, standard = ask. Also unknown: whether `ask` in non-interactive/auto-mode sessions behaves as deny; if so the prompt buys nothing there.
- **D2 - which interpreters ask unconditionally.** (A, recommended) shells and `source`/`.` always; python/node/ruby/perl only with a destructive-token body. (B) every interpreter-fed quoted heredoc, which flips the existing pin at `tests/test_validator_heredoc.py:47` and the skill idiom at `ai-agent-testing/SKILL.md:159` (conflict listed per the brief, not chosen).
- **D3 - here-strings.** The pinned rows H19/H19b (`. /dev/fd/0 <<< 'rm -f x'`) are here-strings, not heredocs; rules 1-2 therefore also ask on `bash <<< '...'`. Recommended: yes (same threat, CE pins it). Alternative: heredoc-only and leave H19/H19b pinned.

## Risk Assessment
- False positives: command position includes `-c "` / `-c '` (for H18), so `bash -c "source x <<< y"` asks (intended). A bare leading quote is NOT command position, so `git commit -m "source x <<< y"` stays allowed (pinned row). Any other false positive is a refusal with a reason, never a silent allow.
- Regex cost: all patterns are bounded single-line classes (`[^;&|\n]*`), no nested quantifiers. `command_rules.py:52` records a past quadratic-regex incident; Step 5 times five adversarial inputs (< 1 s each; prototype <= 3 ms).
- Blast radius: `command_validator.py` is the validator hub; `security/__init__.py:3` re-exports it. No project graph was available, so hub/GOD-node status is UNVERIFIED. The change is additive at one return and cannot turn a refusal into an allow.
- Previously UNVERIFIED items are now measured (Step 0 results below): xfail count, searches, `M1_ALLOW_ROWS` consumers (used), vendoring (globs `*.py`), check-script criteria (Validation). Prototype of rules 1-4 against the CE table: 0 mismatches (23 pinned rows refuse, all other rows keep their verdict).
- Hard rule 6: docs and changelog must keep "denylist speed bump, not a sandbox"; do not claim heredoc coverage is complete (`python3 <<PY` unquoted, `eval "$(cat <<'EOF'...)"`, other interpreters are out of scope).

## Code Quality
No new runtime dependency; py3.9 syntax only; no module-level mutable state; one analyzer module with one public function; one shared helper in the test file; new test file < 200 lines; `command_validator.py` stays <= 300 lines.

## Owner decisions (answered 2026-12-16, main session)
- D1: validator tier now with block semantics at the hook ("Needs confirmation (...)"); the real hook-level ask channel is a separate later Tier 3 plan.
- D2: shells and `source`/`.` always flagged; python/node/ruby/perl only when the body holds a destructive token.
- D3: here-strings included (planner's pick, taken).

## Step 0 results (run by main session 2026-12-16 at 78c7aa10)
- `pytest tests/test_validator_ce_heredoc.py`: 46 passed, 23 xfailed (matches the static count).
- `review-record.py rejections search heredoc validator`: no match. `knowledge-ledger.py search heredoc`: no match.
- `ck decide match "heredoc ask"` / `"validator ask tier"`: rc 0, empty (no matching rule).
