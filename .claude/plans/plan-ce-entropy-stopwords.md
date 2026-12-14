# Plan: entropy advisory stopwords (kebab-case false positive), follow-up to plan-ce-entropy-secret.md

Status: revised after review round 1 (REVISE 84); ready for round 2
Tier: 3 (security-package source, `src/claudekit/security/`, vendored into installed hook trees)
Branch/worktree: `ce/entropy-secret` (PR #157), `/Users/omarmokhtar/IdeaProjects/claudekit-ce-entropy-secret`
Verdict: BUILD (advisory scanner only; never blocks, unchanged contract)

Files: `src/claudekit/security/entropy.py`, `src/claudekit/security/_entropy_stopwords.py` (new), `tests/test_entropy_stopwords.py` (new), `changelog.d/ce-entropy-secret.md`, `THIRD-PARTY-LICENSES.md`

Not on Files (named so merge order is clear): `.claude/hooks/pre-commit.sh` (byte-identical, see Q8 note), `src/claudekit/security/cli.py`, `tests/test_entropy_advisory.py` (left as is; it is 164 lines, and the new cases go in a new file to stay under the 200-line test limit), `tests/_entropy_hook_helpers.py`, `pyproject.toml`, `.claude/operations/scripts/vendor_security.py`, `settings.json`. No settings or hook-registration edits are needed.

Next step: Step 1 (write the failing test file first).

## Constraint on this document (self-scan)

`tests/test_day_one_blockers.py::TestSelfScanIsClean` scans committed files with the pre-commit secret patterns, and PR #157 went red from a plan holding a secret-looking name, then an assignment sign, then a quoted value. Nothing in this plan puts a secret keyword next to an assignment sign and a quote. Quotes are written `<q>`; test code builds a double quote with `chr(34)`. Implementers must follow the same rule in the test file and the changelog fragment. Validation runs that class (V3).

## Phase 0: design precheck

Ownership model: the entropy decision is pure logic owned by `src/claudekit/security/entropy.py` (function `_scan_line`, `entropy.py:102-113`). The word list is data owned by a new sibling module in the same directory, so it travels with the package: `vendor_security.py:67-68` copies every `*.py` in `security/` into the installed hook tree, while a `.json` or `.txt` data file would NOT be copied there (and `pyproject.toml:49-50` package-data lists only `instruction_conflicts.json`). The value of this change sits in `entropy.py` and the new module; the hook (`pre-commit.sh`, which calls `python3 -m claudekit.security scan-entropy`, `pre-commit.sh:266-273`) needs no edit because it only consumes findings. The model covers all value-carrying files. No design defect found.

Prior searches (run by the main session 2026-12-14): `review-record.py rejections search entropy` -> no match; `knowledge-ledger.py search entropy` -> no match. Silence is unknown, not evidence of safety; the in-repo prior is `plan-ce-entropy-secret.md`.

## Agreed rules checked

`ck decide match --text "vendor gitleaks stopword list into src/claudekit/security entropy scanner, new test file, third-party license" --path src/claudekit/security/entropy.py` (run 2026-12-14) returned G-040 and G-034. G-040 applies and is honored: new source module under 300 lines, new test file under 200 lines, no module-level mutable state (all module data are tuples or frozensets built once, never mutated), lint and types stay in the test command. G-034 does not apply (games only). No rule is contradicted.

## Evidence (every cite read this run unless marked)

- `entropy.py:87-99` `_is_benign` already drops values with no digit or no letter (stricter than the gitleaks allowlist for letters, dots, underscores and hyphens only), hex, UUID, paths, placeholders, base64 fixtures. `entropy.py:35-41` `_ASSIGN` is keyword-gated, bounded gaps, unquoted values allowed, value class `[A-Za-z0-9._~+/=-]{20,}`. `entropy.py:27-28` `MIN_ENTROPY_BITS = 3.5`, `MIN_ENTROPY_LENGTH = 20`. `entropy.py:106-112` is the call site: value, `_is_benign`, `shannon_entropy`, then `bits >= min_bits`.
- Upstream: gitleaks `generic-api-key` rule, copy `/private/tmp/claude-501/s/902394365875/scratchpad/gitleaks/gitleaks.toml:638-2111`: `entropy = 3.5` (line 641, same threshold as ours; keep it), allowlist regex for letters, dots, underscores and hyphens only (656), `stopwords = [` at 664, closes at 2111, entries from 665 to 2110 (about 1,446 lines; the briefing's "about 1036" was an estimate, the generator prints the true count). Entries include `account` (673), `service` (1773), `token`, `value`, `name`, and only two of 3 characters or fewer in this rule: `md5` (1401), `vpn` (2025). Entries are lowercase and carry punctuation fragments (`act-`, `act_`, `_ec2_`, `zip.`), which proves the upstream match is substring, not whole-word. Upstream pin (verified via `gh api` 2026-12-14): release `v8.30.1`, commit `83d9cd684c87d95d656c1458ef04895a7f1cbd8e`, file `config/gitleaks.toml`; that file is byte-identical (`cmp`) to the scratchpad copy. Measured from the parsed TOML: 1,446 stopwords, all unique, all lowercase, none with whitespace, minimum length 3 (`md5`, `vpn` only), 601 of length 4, 393 entries carry `-`, `_` or `.` (for example `act-`, `act.`, `act_`, `_ec2_`, `add-on`).
- Measured by the main session with the real gitleaks 8 binary: a service-account key line holding the value `my-service-account-v2-prod` is NOT flagged; a random 20-character alphanumeric value on an aws-secret-named line IS flagged; a line whose value is a call such as `get_password_from_vault(x1)` is NOT flagged. Our scanner: the first is flagged today at 3.90 bits (the bug); the third is already benign (value is cut at `(`, leaving no digit).
- Name caveat: the real upstream test name `service_account_key` is NOT matched by our `_ASSIGN` keyword list (no `account_key` entry), so the regression test must use a keyword name such as `secret_name` (the name the dodged fixture used, `tests/test_entropy_advisory.py:90`).
- License (verified via `gh api repos/gitleaks/gitleaks/contents/LICENSE?ref=v8.30.1`): MIT License, `Copyright (c) 2019 Zachary Rice`. Use this exact line in the module docstring and `THIRD-PARTY-LICENSES.md`.

## Design decisions

1. Vendor the full upstream list, not a curated subset. A curated subset invites hand-picking from this repo's own false positives (overfitting to one case, no upstream signal) and drops the research value of upstream's thousands of real-world triage hits. Parity with the measured binary is also testable. Cost: about 130 lines of data, attribution, and a provenance line. A subset is rejected.
2. Form: a Python module `_entropy_stopwords.py`, NOT a `.json`/`.txt`/toml data file. Reasons: (a) `vendor_security.py` copies only `*.py` (the installed copy must load alone), (b) no package-data or MANIFEST change, (c) py3.9 stdlib-only, no `tomllib`. Shape: one module docstring (attribution, source URL, upstream rule id, retrieval date, regeneration recipe), a wrapped triple-quoted string of space-separated words, and `STOPWORDS: Tuple[str, ...] = tuple(sorted(set(_TEXT.split())))`. No entry contains whitespace (verified, see Evidence; the generator still asserts it). Wrapping keeps it near 130 lines, well under the 300-line rule. Not one word per line (1,446 lines).
3. Matching: HYBRID, chosen by measurement, not by argument. Let `core = word.strip("-_.")`. A word whose core is 4 characters or fewer matches only when `core` equals a whole segment of `value.lower()` split on `[-_.]`; a longer word matches as a substring of `value.lower()` (the upstream mechanism). Measured by the main session (seeded `random.Random(1234)`, 3,000 keys per row, kept only keys at 3.5 bits or more): pure substring silences 0.47 / 0.73 / 1.17 percent of base62 keys of length 20 / 32 / 40 and 0.73 / 1.00 / 1.27 percent of base64url keys (fails a 99 percent gate at length 40); the hybrid silences at most 0.10 percent in every row (hex keys 0.00 percent both ways). The kebab value and its snake and dotted forms are dropped by both rules (they hit `account` and `service`, 7 characters). Why the core strip: 393 upstream entries carry punctuation such as `act-`; stripping lets their short cores (`act`) still match as a whole segment, which is the upstream intent (a word bounded by a separator). Divergence from the gitleaks binary, accepted and documented in the docstring: a short word glued inside a longer token (for example `md5` inside `xmd5y`) is not a stopword hit here. No further fallback is needed; if the recall test ever fails, STOP and report (do not loosen the threshold).
4. Order of checks: stopword check runs AFTER the entropy comparison and only on values that already scored (cheap: most lines never reach it; worst case about 1,446 substring tests per scored value). Placed in `_scan_line`, not in `_is_benign`, so `_is_benign` keeps its structural-only meaning.
5. Keep `MIN_ENTROPY_BITS = 3.5` and all existing benign rules. No runtime dependencies. Relative import (`from ._entropy_stopwords import STOPWORDS as _STOPWORDS`), the same style as `cli.py:24` and `command_validator.py:18`, so the vendored `claudekit_security` copy resolves it.
6. Q8 (PR #155, branch `ce/validator-ce-fixtures`) pins two strict xfails about pre-commit.sh and unquoted values. This change does not touch `pre-commit.sh`, `cli.py` or any bash pattern, so those pins keep their current meaning; the entropy scanner only ever DROPS findings here. Verified 2026-12-14: the #155 pins assert only `detected()` (`tests/test_hooks_ce_live_tasks.py:46-48`, the blocking pattern's DETECTED and FAILED markers), never entropy-advisory text, so a stopword cannot flip them. After #155 merges, rerun its tests once; if a pin starts to XPASS because a stopword now silences a fixture value, adjust the fixture value, not the stopword logic.

## Implementation steps

### Step 1: `tests/test_entropy_stopwords.py` (new, target at most 180 lines), written FIRST

Same preamble as `tests/test_entropy_advisory.py:1-21` (sys.path insert, `from claudekit.security import entropy`, `scan_text`, `scan_diff`, `shannon_entropy`). Local `_line(name, value, sep)` builds `name + sep + value`. Build quotes with `chr(34)`; never write a keyword, then an assignment sign, then a quote in a string literal. For the seeded random value reuse the generation used at `test_entropy_advisory.py:23-25` (seed 1234, 38 random characters after `A1`); do not paste a literal random string.

Cases:
- `test_kebab_service_account_not_flagged`: name `secret_name`, value `my-service-account-v2-prod`; assert `shannon_entropy(value) >= 3.5` first (proves the stopword path is what drops it, not low entropy), then `scan_text(...) == []`. Unquoted YAML form through `scan_diff` with a `.yaml` path too.
- `test_stopword_variants_not_flagged`: concrete values, entropies computed by the main session: `prod_service_account_v2_eu` (3.719 bits), `my.service.account.v2.prod` (3.902), `MY-SERVICE-ACCOUNT-V2-PROD` (3.902, checks lowercasing). For each, assert `shannon_entropy(v) >= 3.5` and then `scan_text(...) == []`.
- `test_short_word_inside_random_key_still_flagged`: value `Zq8vT2mR9kLpdataXwN7sB3` (4.437 bits; `data` is a 4-character upstream stopword glued inside, not a segment) on name `client_secret` yields exactly one finding. This pins the hybrid rule: a pure-substring regression makes it fail. The test first asserts `not any(w in v.lower() for w in entropy._LONG_STOPWORDS)` so the value stays valid if the list changes (checked against the v8.30.1 list this run: no long stopword is a substring).
- `test_parity_call_expression_not_flagged`: a call-expression value (`get_password_from_vault` followed by an open paren and `x1`) on a name containing the word password is not flagged (already benign today; it is a parity pin against the gitleaks measurement, not a stopword proof).
- `test_random_key_still_flagged`: the seeded random value on a name containing `api_key` and `client_secret` is flagged (positive control: the list never silences a plain random key).
- `test_mutant_stopword_check_binds` (red-green proof): (a) with the real list the kebab case yields no finding; (b) `monkeypatch.setattr(entropy, "_SHORT_STOPWORDS", frozenset())` plus `monkeypatch.setattr(entropy, "_LONG_STOPWORDS", ())` (both derived constants; patching `_STOPWORDS` alone has no effect because the two are built at import) makes the same line yield exactly one finding (this is the failing mutant; it proves the new check is what removes the finding); (c) `monkeypatch.setattr(entropy, "_has_stopword", lambda v: False)` yields one finding too, proving `_scan_line` actually calls the helper; (d) `monkeypatch.setattr(entropy, "_has_stopword", lambda v: True)` makes the random-key control return `[]`, proving the control binds the other way. (e) pure-substring mutant: `monkeypatch.setattr(entropy, "_has_stopword", lambda v: any(w in v.lower() for w in entropy._STOPWORDS))` makes the short-word-inside-random-key line yield `[]`, proving that test binds.
- `test_recall_over_random_keys`: seeded `random.Random(2024)`, 3000 keys: 1500 base62 of length 20, 1500 base64url of length 40, each forced to contain a letter and a digit. For each build a line on a name containing `api_key`. Count flagged with the real lists and with both `_SHORT_STOPWORDS` and `_LONG_STOPWORDS` patched to empty. Assert `with_list >= 0.995 * without` and `without > 1000` (not vacuous). Expected from the measurement: loss at most about 0.1 percent. If it fails, STOP and report.
- `test_stopword_data_integrity`: imports `_entropy_stopwords` INSIDE the test body (lazy, so the rest of the file still collects before Step 2 exists). Asserts: `len(STOPWORDS) == 1446` (measured from upstream v8.30.1, not from the generator), unique, sorted, lowercase, no whitespace, `min(map(len, STOPWORDS)) == 3`, anchors `account`, `service`, `md5`, `act-` present.
- `test_stopword_perf_budget`: 3000 lines each carrying one random-key assignment (about 25 characters), joined with newlines; `scan_text` under 2.0 seconds (same budget as `test_entropy_advisory.py:160-163`). Also keep the adversarial cases there unchanged.

Done-when: run `python3 -m pytest tests/test_entropy_stopwords.py -q` BEFORE the source change. The test file must not import `_entropy_stopwords` or `_has_stopword` at module level (before the change, `monkeypatch.setattr` on a missing attribute raises `AttributeError`; that failure counts as red). Red: kebab, variants, mutant, recall (patch target missing) and data-integrity. Green before the change: positive control, parity, short-word-inside-random-key, perf. Paste the red output into the evidence record.

### Step 2: `src/claudekit/security/_entropy_stopwords.py` (new)

Generate, do not hand-transcribe: a one-off script in the session scratchpad (NOT committed) fetches `config/gitleaks.toml` at tag `v8.30.1` (`gh api "repos/gitleaks/gitleaks/contents/config/gitleaks.toml?ref=v8.30.1" --jq .content | base64 -d`), parses it with `tomllib` (the generator runs on the maintainer's py3.11+, the generated module stays py3.9), takes rule `generic-api-key` allowlist `stopwords`, asserts count 1446, lowercase, no whitespace, sorts, wraps at 90 columns and writes the module. If the fetch fails, use the scratchpad copy `/private/tmp/claude-501/s/902394365875/scratchpad/gitleaks/gitleaks.toml` only after `cmp` shows it is identical to a fresh fetch; if neither is available, STOP and report. Docstring records: upstream URL `https://github.com/gitleaks/gitleaks`, tag `v8.30.1`, commit `83d9cd684c87d95d656c1458ef04895a7f1cbd8e`, rule id, retrieval date, `MIT License, Copyright (c) 2019 Zachary Rice`, the two-sentence regeneration recipe, and that the file is generated.

Contents: docstring; `from typing import Tuple`; `_TEXT = """..."""`; `STOPWORDS: Tuple[str, ...] = tuple(sorted(set(_TEXT.split())))`. No other code. Module has no secret-looking assignment lines (the self-scan applies to it too; entries such as `secret` or `token` are bare words inside a string, with no assignment sign next to a quote; V3 proves it).

Done-when: `python3 -c "import sys; sys.path.insert(0,'src'); from claudekit.security._entropy_stopwords import STOPWORDS as S; print(len(S))"` prints N; file is under 300 lines; `ruff check` and `mypy` clean.

### Step 3: `src/claudekit/security/entropy.py`

Four edits, quoted from the current file:
1. After the stdlib imports (`from typing import List, Sequence`, line 25) add `from ._entropy_stopwords import STOPWORDS as _STOPWORDS` (ruff isort order: first-party relative import goes in its own block after stdlib; run `ruff check --fix` only if it asks).
2. Below the import add two immutable module constants built once from `_STOPWORDS`: `_SHORT_STOPWORDS: FrozenSet[str] = frozenset(w.strip("-_.") for w in _STOPWORDS if len(w.strip("-_.")) <= 4)` and `_LONG_STOPWORDS: Tuple[str, ...] = tuple(w for w in _STOPWORDS if len(w.strip("-_.")) > 4)`, plus `_SEGMENT_SPLIT = re.compile(r"[-_.]")` (`re` is already imported). After `_is_benign` (ends line 99) add:

```python
def _has_stopword(value: str) -> bool:
    low = value.lower()
    if any(seg in _SHORT_STOPWORDS for seg in _SEGMENT_SPLIT.split(low)):
        return True
    return any(word in low for word in _LONG_STOPWORDS)
```

Docstring: gitleaks parity, the hybrid rule and its measured reason (Design decision 3), applied after the entropy gate. It reads `_SHORT_STOPWORDS` and `_LONG_STOPWORDS` as module globals at call time so the mutant tests can patch them. Typing import grows to `FrozenSet, List, Sequence, Tuple`.
3. In `_scan_line`, lines 110-112 currently read `bits = shannon_entropy(value)` / `if bits >= min_bits:` / `found.append(...)`. Change the condition so a finding is appended only when `bits >= min_bits and not _has_stopword(value)`. Do not change the earlier `len(value) < MIN_ENTROPY_LENGTH or _is_benign(value)` check at line 108.
4. Update the module docstring (lines 1-15): add one sentence, "a value containing a gitleaks stopword (identifier words such as account or service) is treated as an identifier, not a key", and the suppression paragraph stays. File stays well under 300 lines (188 now, about 205 after).

Done-when: `python3 -m pytest tests/test_entropy_stopwords.py tests/test_entropy_advisory.py tests/test_entropy_cli.py tests/test_entropy_precommit.py -q` all pass, including the recall test at 0.995.

### Step 4: docs and attribution

- `changelog.d/ce-entropy-secret.md`: append one sentence to the existing Security entry (it is a single entry for the same unreleased feature): the advisory also ignores identifier-like values that contain a word from gitleaks' generic-api-key stopword list (vendored, MIT). No keyword-assignment-quote text.
- `THIRD-PARTY-LICENSES.md`: add a row to the `## MIT` table (file `src/claudekit/security/_entropy_stopwords.py`, upstream `gitleaks/gitleaks` `generic-api-key` stopwords, MIT, copyright line confirmed in Step 2). The "Adding to this file" rule at the bottom requires the row and the attribution block in the file; the docstring is the block. Check the sentence under the table ("MIT-to-MIT, no additional obligation") still holds.

Done-when: `python3 scripts/gen-docs.py --check` clean (no component count changes; if it is not clean, STOP and report, do not regenerate).

## Testing strategy

Behavior over structure: every claim is a scan_text/scan_diff outcome. Red-green: Step 1 red before the change, green after; the mutant tests flip the outcome by patching the list or the helper, so a green run proves the stopword check, not luck. Recall guard keeps random keys flagged. Existing tests (advisory FP table incl. the low-entropy dodge case, CLI, pre-commit hook tests) stay unchanged and must stay green.

## Validation commands (run in order, from the worktree root)

- V1 `python3 -m pytest tests/test_entropy_stopwords.py tests/test_entropy_advisory.py tests/test_entropy_cli.py tests/test_entropy_precommit.py -q`
- V2 `ruff check src/ tests/ scripts/ .claude/operations/scripts/` and `mypy`
- V3 `python3 -m pytest tests/test_day_one_blockers.py -q -k TestSelfScanIsClean` (self-scan: proves this plan, the new module, the test file and the changelog hold no secret-looking assignment)
- V4 `python3 -m pytest tests/ -q` (full suite; zero failures; note PR #157 CI is red from other causes under separate investigation, do not try to fix them here and report any failure that is not in the entropy files)
- V5 `python3 scripts/gen-docs.py --check` and `python3 scripts/gen-plan-index.py --check` (if the plan index complains about this new plan, run the generator the check names; it is generator-owned)
- V6 Vendored copy loads alone. `vendor_security.py:58-73` (read 2026-12-14) copies every `*.py` from `src/claudekit/security` into `<dest_hooks>/vendor/claudekit_security/` (`PKG = "claudekit_security"`, line 29). Run: `D=$(mktemp -d) && python3 .claude/operations/scripts/vendor_security.py "$D" && test -f "$D/vendor/claudekit_security/_entropy_stopwords.py" && PYTHONPATH="$D/vendor" python3 -I -c "import sys; sys.path.insert(0, '$D/vendor'); from claudekit_security import entropy; assert entropy._has_stopword('my-service-account-v2-prod'); print('vendored ok')"`. Expected output `vendored ok`. If the import fails, the relative import is wrong: fix before anything else.
- V7 `ck doctor --strict` if an installed tree exists (UNVERIFIED applicability on this worktree).

## Rollback

Revert the commit (the new module and test file are additions; no deletion entries are needed in `Files:`). The scanner returns to the 3.90-bit false positive on kebab values, which is advisory-only noise, so rollback is safe at any point. Nothing outside the five listed files changes.

## Risk assessment

- Recall loss (a real key silenced): measured at most 0.10 percent with the hybrid rule (Design decision 3), guarded by the recall test at 0.995 and pinned by the short-word-inside-random-key test. Advisory-only, so a miss costs a missed warning, never a block.
- Vendoring: relative import is required and V6 proves the installed copy. This is the one place this plan could break the commit path (the hook wraps the call in `|| true`, `pre-commit.sh:266-273`, so even a broken import cannot block a commit, but the advisory would silently disappear; V6 catches that).
- Licensing: verified MIT, `Copyright (c) 2019 Zachary Rice`, tag v8.30.1 commit 83d9cd68 (Evidence). Step 2 copies these exact strings.
- Performance: per scored value, one split plus a frozenset lookup per segment, then about 840 substring tests for long words; only values that already passed the entropy gate reach it. Budget test at 2.0 seconds.
- Hub files: no project-graph query was run. `entropy.py` has two importers by grep (`cli.py:24` and the tests); blast radius is small.
- Staleness: the vendored list is a snapshot; regeneration is documented in the module docstring and is a manual maintainer action, not automatic.
- Q8: see Design decision 6; no overlap with the files of PR #155.
- Not in scope: other secret regexes, pre-commit.sh patterns, line-level suppression, promoting the advisory to blocking, the red CI on PR #157.

## Code quality

Single responsibility kept: list in its own module, matching in one small helper, call site changes one condition. No module-level mutable state (tuple constant). No new runtime dependency. New files under 300 lines (source) and 200 lines (tests). Python 3.9 syntax (`Tuple`, `List`, no `X | None`).

HANDOFF TO: reviewer. Check the Files list against Steps 1 to 4 (five paths), that no secret-looking assignment appears in this plan, and the pre-decided fallback in Design decision 3.
