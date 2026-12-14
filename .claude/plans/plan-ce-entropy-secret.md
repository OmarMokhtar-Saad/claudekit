# Plan: entropy secret advisory (ChaosEngine audit row B7, package Q4)

Status: ready for review
Tier: 3 (new module and CLI subcommand under `src/claudekit/security/`, plus an edit to a blocking-path hook)
Branch/worktree: `ce/entropy-secret`, `/Users/omarmokhtar/IdeaProjects/claudekit-ce-entropy-secret`
Verdict: BUILD (advisory only, never blocks)

Files: `src/claudekit/security/entropy.py` (new), `src/claudekit/security/cli.py`, `.claude/hooks/pre-commit.sh`, `tests/test_entropy_advisory.py` (new), `tests/test_entropy_cli.py` (new), `tests/test_entropy_precommit.py` (new), `tests/_entropy_hook_helpers.py` (new), `changelog.d/ce-entropy-secret.md` (new)

Not on Files: (no change expected, named so merge order can be planned): `dispatch-registry.json` (pre-commit is already registered, `dispatch-registry.json:74`), UNWIRED list, `settings.json`, `tests/gate_red_cases.py`, `lint-baseline.json` (MEASURED: `.claude/lint-baseline.json` has no `pre-commit` entry, so no ceiling applies and the file is not touched), README/HOOKS counts and INDEX.md. gen-docs DECISION: `pre-commit.sh` is an existing hook and no hook, agent or skill file is added, so no generated count changes; the implementer runs `python3 scripts/gen-docs.py --check` after the build and expects it clean. If it is NOT clean, STOP and report to the owner; do not regenerate and do not edit generated docs inside this package.

## Phase 0: design precheck

Ownership model assumed: the Shannon-entropy test is pure logic that belongs in `src/claudekit/security/` (testable, vendored with the rest of the package by `.claude/operations/scripts/vendor_security.py`, which copies every `.py` in that directory), and the commit-time surface is `.claude/hooks/pre-commit.sh`, which already runs a secret check and already has an advisory function (`check_review_record`, pre-commit.sh:224-251: WARN only, never changes the exit code, fail-open without python3).

DESIGN DEFECT IN THE AUDIT ROW, stated before any step: row 7 says "add entropy fallback to the existing secret patterns in src/claudekit/security". There are no secret patterns there. The secret patterns are bash ERE strings in `.claude/hooks/pre-commit.sh:98-116` (`api_key`, `apikey`, `api_secret`, `password`, `passwd`, `secret_key`, `access_token`, `private_key`, five PEM headers). `src/claudekit/security/` holds only the command validator, PathGuard and `git_checks.py:48-71` (credential-bearing git remote URLs, which is a command check, not a content scan). So the value of this change sits in two places the audit text does not cover together: a new module in `security/` and the pre-commit hook. The plan covers both. Two smaller secret regexes also exist (`reflection.py:603` and `learn-verify.py:45`); they redact or screen learning text, not commits, and are out of scope.

Gap re-check on the worktree (origin/main equivalent):
- MEASURED: `src/claudekit/memory.py:78` (`_MIN_ENTROPY_BITS = 3.5`), `:87-92` (`_SECRET_KEYWORDS`, `_SECRET_ASSIGN`) and `:191` (a Shannon helper) are a memory-text redactor that already uses the same keyword-then-entropy idea; `enforcement/spill.py:96` only mentions a secret in a comment. Neither scans commits. `memory.py` cannot be imported by `security/` (the vendored copy of `security/` must load alone, stdlib only), so `entropy.py` carries its own ~6-line `shannon_entropy`; the duplication is deliberate and named in the module docstring. `src/claudekit/security/` contains no `entropy` and no content-scan code (grep of the directory for `entropy|secret` hits only comments at `git_checks.py:44` and `path_guard.py:40`). Gap confirmed.
- `pre-commit.sh:145` runs one combined `grep -qiE` over each staged blob. Every pattern needs a quoted value of fixed shape; an unquoted or long random value (`api_key: AbC9...` in YAML, `.env` style `SECRET_TOKEN=...`) is not seen, and no pattern measures randomness.
- `tests/test_day_one_blockers.py:329-377` extracts the pattern block of `pre-commit.sh` by the text between `local q="${ERE_QUOTE_CLASS` and `\n    )\n`. The new code must not sit inside that region (Step 3 places a new function after `check_review_record`).
- `.claude/hooks/command-guard.sh:57-70` and `pre-commit.sh:46-60` show how a hook reaches the security package: `PYTHONPATH=<root>/src python3 -m claudekit.security ...`, else an installed `claudekit.security`, else the vendored `claudekit_security` (command-guard only). `src/claudekit/security/cli.py:73-84` is the subcommand dispatcher (`check-command`, `check-path`).

Prior searches (mandatory Phase 0), MEASURED by the main session: the `review-record.py rejections search` and `knowledge-ledger.py search` runs for this topic returned nothing (exit 3). A miss is unknown, not proof; the only in-repo prior is the `memory.py` entropy code named above.

Agreed rules checked (MEASURED by the main session with `ck decide match`): no project rules match. Global G-040 applies (size limits, no module-level mutable state, lint/type in the test command: all honored). G-041 (Allure story per test class) does NOT apply: this repo has no Allure. G-044 (API test classes) does not apply.

## Overview

Goal: flag, at commit time, a high-entropy value assigned to a secret-looking name that none of the five regex classes catch, without ever blocking and without printing the value.

Approach, borrowed from CE `ce-src/harness/runtime/secret_guard.py:66-84,200-262` (read-only reference) and narrowed:
- Keyword context first, entropy second. A value is only scored when it is assigned (`:` or `=`, optional quotes) to a name containing `api_key`, `access_key`, `secret_key`, `auth_token`, `access_token`, `api_token`, `bearer_token`, `client_secret`, `private_key`, `secret`, `token`, `password`, `credential`. This is why a plain hash or UUID in source is not scored at all.
- Scoring: value length >= 20, Shannon entropy >= `MIN_ENTROPY_BITS = 3.5` bits per character (the CE constants `MIN_ENTROPY_BITS`/`MIN_ENTROPY_LENGTH`), at least one digit and one letter.
- Advisory: findings print as `entropy-advisory: <path>:<line> name=<key-name> bits=<x.x> len=<n>`. The value is never in the output, the hook log or the test failure messages.
- Only lines ADDED by the commit are scanned (`git diff --cached -U0`), so old content does not nag on every commit.

Riskiest step: Step 3 (editing a hook that sits on the commit path under `set -e`). It is one new function, called after the existing checks, with every command guarded by `|| true`.

## Alternatives considered

- Edit `git_checks.py`: rejected. Its header (`git_checks.py:46-47`) says it stays one file because the differential gate and the vendored copy load it alone, and it is about command text, not file content. A sibling `entropy.py` has one job.
- Scan whole blobs like the existing check: rejected, an advisory on untouched old lines teaches users to ignore it. Added lines only.
- Bare-token scanning (any 40-char random string, no keyword): rejected for the first release. Hashes, lockfile integrity strings, IDs and base64 fixtures make it noisy; CE itself gates on keyword context. Revisit only after advisory hit-rate data exists.
- Block on a hit: rejected by the audit row ("advisory first"). A later promotion to blocking is an owner decision (see Owner decisions).
- Parse `.gitleaks.toml` allowlists like CE: rejected. CE uses `tomllib`, which is Python 3.11+; this repo targets py3.9 with zero runtime dependencies. Replaced by `.gitleaksignore` path entries plus an inline marker (Step 1).

## Implementation steps

### Step 1: `src/claudekit/security/entropy.py` (new, target <= 180 lines)

Pure stdlib. Imports, exactly: `base64`, `binascii`, `fnmatch`, `math`, `re`, `from collections import Counter`, `from dataclasses import dataclass`, `from pathlib import Path`, `from typing import List, Sequence` (py3.9; no `X | None`, no `list[...]`). Keep `entropy.py` self-contained (no import from `claudekit.memory` or anything outside `security/`; see Phase 0). No module-level mutable state: constants are tuples, `re.Pattern` objects and numbers only.

Contents:
- `MIN_ENTROPY_BITS = 3.5`, `MIN_ENTROPY_LENGTH = 20`, `MAX_VALUE_LENGTH = 256` (a longer value is a blob such as a base64 image, not a key), `MAX_LINE_LENGTH = 2000` (a longer line is skipped, so the regex cost is bounded).
- `shannon_entropy(value: str) -> float`: `-sum(p * log2(p))` over character counts (CE `_shannon_entropy`, secret_guard.py:200-206).
- `_ASSIGN`: one compiled regex, case-insensitive, with BOUNDED gaps so it stays linear on adversarial input (the lesson recorded in `plan-security-guard-hardening.md` Step 1: unbounded `[A-Za-z0-9_.-]*` around a keyword went quadratic). Shape: `([A-Za-z0-9_.-]{0,40}(?:api_?key|access_?key|secret_?key|auth_?token|access_?token|api_?token|bearer_?token|client_?secret|private_?key|secret|token|password|credential)[A-Za-z0-9_.-]{0,40})["']?\s{0,8}[:=]\s{0,8}["']?([A-Za-z0-9._~+/=-]{20,})`. Group 1 is the name, group 2 the value.
- `_is_benign(value: str) -> bool`, the false-positive filter (every rule has a row in the Testing table):
  1. pure hex of 32 or more characters (md5, sha1, sha256, sha512, git object ids) or an RFC 4122 UUID. CE skips only 32-40 hex (secret_guard.py:76-78); a 64-char sha256 has entropy near 3.9 and would pass 3.5, so this plan widens it to all hex runs >= 32.
  2. no digit or no letter.
  3. starts with `/`, `./`, `../`, `http://`, `https://`, `file:`, `s3:` (paths and URLs; a URL credential is the job of `git_checks.credential_url_violation`).
  4. placeholder: one character repeated, or contains (case-insensitive) `example`, `changeme`, `placeholder`, `your_`, `your-`, `xxxx`, `dummy`, `redacted`. (`<` and `>` are NOT listed: they are outside the value class `[A-Za-z0-9._~+/=-]`, so `<your-key-here>` never reaches this filter; a value is cut at the first such character.)
  5. base64 FIXTURE: matches `^[A-Za-z0-9+/=]+$`, length % 4 == 0 after padding, and decodes (`base64.b64decode(..., validate=True)`) to bytes that are >= 90 percent printable ASCII. A test fixture that is base64 of readable text is skipped; base64 of random bytes (a real key) still scores. Decode errors mean "not a fixture".
  6. longer than `MAX_VALUE_LENGTH`.
- `Finding` as a frozen dataclass: `path, line, name, bits, length` (no value field, by design: the type cannot leak what it does not hold).
- `scan_text(text: str, path: str, *, min_bits: float = MIN_ENTROPY_BITS) -> list[Finding]`: iterate lines; skip lines over `MAX_LINE_LENGTH`; skip a line carrying the inline marker `ck-allow-entropy`; for each `_ASSIGN` match run `_is_benign`, then compare `shannon_entropy` to `min_bits`. Annotate as `List[Finding]` from `typing` (py3.9).
- `scan_diff(diff_text: str, allow_paths: Sequence[str] = ()) -> List[Finding]`: parse a `-U0` unified diff (`+++ b/<path>` sets the path, `@@ -a,b +c,d @@` sets the new-file line counter, `+` lines are scanned, `-` and `\` lines ignored). Skip paths matching `_SKIP_PATH` (lock files and images, the same extension list as `pre-commit.sh:125`: `lock|png|jpg|jpeg|gif|ico|woff|woff2|ttf|eot|pdf`, plus `package-lock.json`, `*.min.js`, `*.svg`) and paths matching `fnmatch` against `allow_paths`.
- `load_allow_paths(root: Path) -> List[str]`: reads `<root>/.gitleaksignore` and takes the PATH part of each non-comment entry (`path:rule-id:line` form, split on the first `:`; a bare path entry is taken whole), and `<root>/.entropy-allow` (one glob per line, `#` comments). Unreadable or missing file means no entries. This is the "gitleaks ignore" half of the CE feature, path level only (documented in the module docstring and the changelog fragment: line level suppression is the inline marker).
- `format_finding(f: Finding) -> str`: `entropy-advisory: {path}:{line} name={name} bits={bits:.1f} len={length}`. The path comes from a diff header and can hold control characters (a filename may contain an escape sequence or CR), and the line goes to stderr and `hooks.log`. So `format_finding` passes `path` through `_clean(s) = re.sub(r"[^\x20-\x7e]", "?", s)` (every byte outside printable ASCII becomes `?`); `name` needs no cleaning (its class is `[A-Za-z0-9_.-]`). Unit test: a path containing `\x1b[31m` and `\r` yields a line with no `\x1b` and no `\r`.

Docstring states plainly: heuristic, advisory, never blocks, never prints the value ("denylist speed bump, not a sandbox", hard rule 6).

### Step 2: `src/claudekit/security/cli.py` (edit, currently 85 lines)

Add `scan_entropy(argv: Sequence[str]) -> int` and a dispatcher branch `if sub == "scan-entropy": return scan_entropy(rest)` next to `cli.py:79-82`; extend the usage string at `cli.py:76`.
- With no arguments: read a unified diff from stdin and call `scan_diff`.
- With `--root <dir>`: where `.gitleaksignore` and `.entropy-allow` are read (default: `CLAUDE_PROJECT_DIR`, else cwd).
- Print one `format_finding` line per finding to STDOUT, capped at 20 lines; if there are more, one last literal line `entropy-advisory: N more not shown` (N = findings minus 20).
- Exit code is ALWAYS 0 (advisory). A crash inside the scan is caught (`Exception`), nothing printed, exit 0: the subcommand must never turn a commit red. This differs on purpose from `check-command` (exit 2 = blocked, `cli.py:10`); the docstring is updated to say `scan-entropy` never exits 2.
- Update the module docstring header (`cli.py:1-11`) to list the new subcommand.
- Do not touch `claudekit/cli/main.py` (the console-script path): the hook uses `python3 -m claudekit.security`. Wiring `claudekit scan-entropy` is a follow-up, listed in Out of scope.

### Step 3: `.claude/hooks/pre-commit.sh` (edit; the surface)

Add one function `check_entropy_advisory` directly after `check_review_record` (ends at pre-commit.sh:251) and one call in `main()` right after `check_review_record` (pre-commit.sh:267). Do NOT touch `check_secrets` or its pattern block (the test at `tests/test_day_one_blockers.py:332-344` slices that text).

Function contract (bash 3.2, `set -e` safe, fail-open):
- `command -v python3 &>/dev/null || return 0`.
- Resolve the module with a three-rung ladder, in this order (DECIDED, the vendored rung IS included, mirroring `command-guard.sh:55-71`):
  1. `[ -d "$CK_ROOT/src/claudekit" ]` -> `PYTHONPATH="$CK_ROOT/src${PYTHONPATH:+:$PYTHONPATH}" python3 -m claudekit.security scan-entropy --root "$CK_ROOT"`.
  2. else `python3 -c 'import claudekit.security' 2>/dev/null` succeeds -> `python3 -m claudekit.security scan-entropy --root "$CK_ROOT"`.
  3. else `[ -f "$SCRIPT_DIR/vendor/claudekit_security/cli.py" ]` -> `PYTHONPATH="$SCRIPT_DIR/vendor${PYTHONPATH:+:$PYTHONPATH}" python3 -m claudekit_security scan-entropy --root "$CK_ROOT"` (`claudekit_security/__main__.py` is a byte copy of `security/__main__.py:5-8`, so `-m` works; `entropy.py` is vendored automatically because `vendor_security.py` copies every `.py`).
  4. else `return 0`.
  Not `claudekit scan-entropy` (the console script does not carry the subcommand, see Step 2 last bullet).
- Why the root is `CK_ROOT` (pre-commit.sh:6: `CLAUDE_PROJECT_DIR`, else `git rev-parse --show-toplevel`, else `pwd`) and NOT the `SCRIPT_DIR/../..` of `validate_configured_cmd` (pre-commit.sh:48): `SCRIPT_DIR` is where the hook file is installed, which for an installed kit is the kit, not the repo being committed. `.gitleaksignore`, `.entropy-allow` and `src/` belong to the project being committed, and `check_review_record` already uses `CK_ROOT` for the same reason (pre-commit.sh:246). Add a one-line comment saying so.
- The diff is taken from the repo top level, not the cwd: `top="$(git rev-parse --show-toplevel 2>/dev/null)" || return 0` then `git -C "$top" diff --cached -U0 --no-color --diff-filter=ACM 2>/dev/null` (a commit from a subdirectory still yields repo-root-relative `+++ b/<path>` names, which the `.gitleaksignore` and `.entropy-allow` globs are written against). Pipe it into the ladder command with `2>/dev/null || true`, capture stdout into a variable, and for each output line (`while IFS= read -r line`) call `log "WARN" "$line (advisory only; add ck-allow-entropy to the line or the path to .entropy-allow if this is a false positive)"`. PINNED stderr/`hooks.log` text, for example: `[pre-commit] entropy-advisory: app.yaml:1 name=client_secret bits=4.8 len=40 (advisory only; add ck-allow-entropy to the line or the path to .entropy-allow if this is a false positive)`. `log "WARN"` prints to stderr (pre-commit.sh:23-25), which is the surface: the user sees it in the git-commit output, and it lands in `hooks.log`. The cap line `entropy-advisory: N more not shown` goes through the same loop.
- Always `return 0`. `exit_code` in `main()` is never touched by this function.
- The only text logged is what the CLI printed (path, line, key name, bits, length). No value, no `-o`/match echo (pre-commit.sh:139-144 documents why).

SETTINGS DECISION (the brief's stop-and-ask): none needed. `pre-commit.sh` is already registered (`dispatch-registry.json:74`, tier advisory, `^\s*git\s+commit`; and `.claude/hooks/config.json:5`). No `settings.json` edit and no UNWIRED entry. What is NOT covered by this surface: CE's "output" half (scanning tool output or assistant text for secrets). That needs a PostToolUse hook registration, which is owner-only. Listed as an owner decision, not planned.

### Step 4: tests (three test files plus one helper, each <= 200 lines, `ECC_HOOK_PROFILE` set explicitly wherever a hook runs)

Split by job (DECIDED now, so Files: is final): `tests/test_entropy_advisory.py` (unit tests of `entropy.py`), `tests/test_entropy_cli.py` (the `scan-entropy` subcommand: in-process `security_cli.main`, cap line, control-character path, vendored-name `python3 -m claudekit_security` run), `tests/test_entropy_precommit.py` (the three hook-level tests: positive control + red control, fail-open, old stub package) and `tests/_entropy_hook_helpers.py` (the shared temp-repo harness: `make_hook_repo`, `plant_yaml_secret`, `run_hook`, `make_bin_without_python`, imported as `from _entropy_hook_helpers import ...`, the same convention as `tests/_project_map_helpers.py`). In the Testing strategy below, the CLI bullets belong to `test_entropy_cli.py` and the hook bullets to `test_entropy_precommit.py`. See Testing strategy for the cases. Secret-looking test values are generated at runtime (`random.Random(1234)`, 40 characters drawn from letters and digits) and assembled so that neither the repo's own pre-commit patterns nor CI secret scanning sees a literal secret in the test source. No value appears in any assertion message (assert on booleans and on `value not in output`).

### Step 5: `changelog.d/ce-entropy-secret.md`

One fragment: "Added: advisory entropy-based secret warning on `git commit` (`claudekit.security.entropy`, `python3 -m claudekit.security scan-entropy`). Never blocks, never prints the value. Suppress with `ck-allow-entropy` on the line, `.entropy-allow` globs, or path entries in `.gitleaksignore`." Follow the layout of an existing fragment in `changelog.d/` (implementer: read one).

## Testing strategy

`tests/test_entropy_advisory.py` (unit, <= 200 lines):

Red cases (the check must be able to FAIL):
1. Planted secret flagged: `api_key = <q><40 random chars><q>` (`<q>` = a double quote, written via `chr(34)`) as an added line yields exactly one finding with `name` containing `api_key`, `bits >= 3.5`, `length == 40`.
2. Unquoted YAML and env forms flagged: `SECRET_TOKEN=<value>` and `client_secret: <value>`. These are the shapes the existing quoted-value regexes (pre-commit.sh:99-106) miss, which is the actual gap.
3. Mutation, proves the entropy test is load-bearing: `monkeypatch.setattr(entropy, "shannon_entropy", lambda v: 0.0)` makes case 1 return no findings; and `scan_text(..., min_bits=99.0)` returns none. Together with case 1 this shows the same input flips on the threshold.
4. Boundary, fixed 20-character fixtures (letters and digits, no placeholder word, not hex): `LOW = "aabbccddeeffgghhii1j"` (nine letters twice plus two singles: H = 3.4219) and `HIGH = "aabbccddeeffgg1h2i3j"` (seven letters twice plus six singles: H = 3.6219). The test first asserts `3.4 <= shannon_entropy(LOW) < 3.5` and `3.6 <= shannon_entropy(HIGH)` (so the fixtures cannot silently drift), then asserts the line `<name> = <LOW>` yields no finding and `<name> = <HIGH>` yields exactly one. Build the lines from separate variables (`f"{name} = {value}"`), never a literal `api_key = "..."` in the test source (Self-trigger risk).
5. Never prints the value: `format_finding` output and the `Finding` repr do not contain the value; `dataclasses.fields(Finding)` has no value-like field.

False-positive table (parametrized, each must produce ZERO findings; ids name the case):
- UUID v4 on a `session_token = ` line.
- md5 (32 hex), sha1 (40 hex), sha256 (64 hex) on `api_token =` / `checksum_token =` lines (the 64-hex row proves the widening over CE).
- git object id on `secret_ref =` line.
- base64 pair, both asserted on COMPUTED bits so the entropy gate is not what skips the fixture: `FIXTURE = base64.b64encode(b"this is a test fixture value 123").decode()` (44 chars with one `=`): the test asserts `shannon_entropy(FIXTURE) >= 3.5` (so only the fixture rule can skip it) and the line yields ZERO findings. `PLANTED = base64.b64encode(random.Random(5).randbytes(30)).decode()` (exactly 40 chars, no padding; `randbytes` exists on py3.9): the test asserts `len(PLANTED) == 40`, `bits = shannon_entropy(PLANTED)` is `>= 3.5` and that `bits < math.log2(40) + 1e-9` (sanity ceiling), then the line yields exactly ONE finding with `finding.length == 40` and `finding.bits == pytest.approx(bits, abs=0.05)` (the reported bits equal the computed ones at the printed one-decimal precision). This pair guards against the fixture rule swallowing real keys.
- long base64 blob over 256 chars on a `token =` line (an inline image).
- path or URL: `secret_path = "/etc/app/secret-config-2024.json"`, `token_url = https://example.com/...`.
- placeholder: `password = <q>changeme-changeme-123<q>`, `api_key = <q>your_api_key_here_0000<q>`, `token = <q>xxxxxxxxxxxxxxxxxxxx1<q>` (`<q>` = a double quote).
- low entropy with digit: `secret_name = "my-service-account-v2-prod"` (assert its computed entropy is under 3.5 inside the test).
- identifier without a digit: `tokenizer_class = "AutoTokenizerForSequenceClassification"`.
- env reference: `api_key = <q>${API_KEY_FROM_ENV_STORE}<q>` (the `$`, `{`, `}` are outside the value class, so nothing matches).
- inline marker: the planted secret line plus `# ck-allow-entropy` yields none; same line without it yields one.
- allowlist: a path in `.entropy-allow` and a `path:rule:line` entry in `.gitleaksignore` each suppress the planted secret in `tmp_path`; a non-matching path does not.
- Lockfile and image paths (`package-lock.json`, `logo.png`) are skipped even with a planted secret.
- Removed lines (`-`) and context are not scanned; line numbers come from the `@@` header (assert the reported line number on a two-hunk diff).

Performance budget 2 seconds PER CALL (matches the lesson in plan-security-guard-hardening.md), measured with `time.perf_counter()` around each call: `scan_text` over `"token=" * 20000`, `"a" * 100000`, `"secret" + "a" * 100000`, `("api_key = " + "A1" * 5000 + "\n") * 200` finishes under 2 seconds, and a near-miss input (keyword present, no separator) is timed the same way so a fast result cannot come from never reaching the regex.

`tests/test_entropy_cli.py`, `tests/test_entropy_precommit.py` and `tests/_entropy_hook_helpers.py` (CLI first, then hook; each file <= 200 lines):
- CLI: `security_cli.main(["scan-entropy"])` with a diff on a patched `sys.stdin` prints one line, returns 0; with an empty diff prints nothing and returns 0; with garbage stdin returns 0 (fail-open); never returns 2 even when findings exist. Unknown-subcommand behavior (`cli.py:83`) is unchanged.
  Add a cap test: 25 planted findings in one diff -> stdout is exactly 20 `entropy-advisory: <path>:<n> ...` lines plus the literal last line `entropy-advisory: 5 more not shown`. Add a test that a path holding `\x1b` and `\r` is printed with `?` (Step 1 `_clean`).
- Shared hook harness (one helper in `tests/test_entropy_precommit.py`, used by the three hook tests below). `tmp_repo = tmp_path/"repo"`; `git init -q`, `git config user.email t@t`, `git config user.name t`. Copy `.claude/hooks/pre-commit.sh` from the worktree to `tmp_repo/.claude/hooks/pre-commit.sh` (so `SCRIPT_DIR` and `hooks.log` are inside the temp repo: pre-commit.sh:2,16; the worktree's own `hooks.log` is never touched). Do NOT copy `config.json` and `lib.sh`: with no `config.json`, `get_project_config` prints nothing (pre-commit.sh:38), so `run_build` logs `No build_cmd configured, skipping build step` and returns 0 (pre-commit.sh:181-184). This is what keeps `python3 -m compileall -q src/claudekit` (`config.json:48`, run by `run_build` at pre-commit.sh:177-222 when any staged file is not `.md/.txt/.json/.yaml/.yml/.toml/.cfg/.ini/.env/.log` (pre-commit.sh:189) or under `.github|.claude|docs|...` (:190)) from failing in a temp repo. As a second guard the planted secret is staged in `app.yaml`, an extension `run_build` skips. CK_ROOT derivation (pre-commit.sh:6): `CLAUDE_PROJECT_DIR`, else `git rev-parse --show-toplevel`, else `pwd`. The harness sets `CLAUDE_PROJECT_DIR=str(tmp_repo)` explicitly, and makes the module reachable by rung 1 of the ladder with `os.symlink(<worktree>/src, tmp_repo/src)` (so `[ -d "$CK_ROOT/src/claudekit" ]` is true and `.gitleaksignore`/`.entropy-allow` are read from `tmp_repo`, not from the worktree). Environment: `ECC_HOOK_PROFILE=standard`, cwd = `tmp_repo`, run as `["bash", str(tmp_repo/".claude/hooks/pre-commit.sh")]` with `subprocess.run(..., capture_output=True, text=True, timeout=60)`. The planted line is `client_secret: <40 random chars from random.Random(1234)>` (unquoted, so the existing quoted-value patterns at pre-commit.sh:99-106 cannot match it), assembled from separate variables, staged with `git add app.yaml`. The value is read back into the test only to assert `value not in ...`.
- Hook end to end (positive control FIRST): with the harness above, assert `returncode == 0`; `stderr` contains the substring `[pre-commit] entropy-advisory: app.yaml:1 name=client_secret` (so the advisory path really ran; the test fails if CK_ROOT or the ladder is wrong, it cannot pass vacuously) and `(advisory only; add ck-allow-entropy`; `hooks.log` in `tmp_repo/.claude/hooks/` contains the same `entropy-advisory: app.yaml:1` text and `No secrets detected in staged files` and `Pre-commit hook passed`; and the secret value appears in none of stdout, stderr, `hooks.log`. Red control in the same class: a second temp repo (same harness) stages `settings.py` holding a quoted `api_key = <q><12 random chars><q>` (`<q>` = a double quote); the pre-existing pattern `api_key\s*[:=]\s*["'][^"']{8}` (pre-commit.sh:99) certainly matches a quoted 12-character value; assert `returncode == 1` and `SECRETS CHECK FAILED` in stdout. Source rule: the line is built as `name + " = " + chr(34) + value + chr(34)`, so the test file itself holds no `api_key = "..."` literal. No `settings.py` hits `run_build`, because no `config.json` was copied. This proves the hook's blocking behavior is unchanged by the advisory.
- Fail-open, ONE mechanism: PATH without python3. In the harness, build `tmp_path/"bin"` containing symlinks to the real `bash`, `git`, `dirname`, `date`, `grep`, `head`, `cat`, `sed`, `tr`, `env`, `mktemp`, `rm` (each resolved with `shutil.which`, the test asserts every one resolves) and NO `python3`; run the hook with `PATH=str(bindir)` and `bash` invoked by absolute path. Precondition asserts (so a broken harness fails loudly instead of passing vacuously): `subprocess.run(["git","--version"], env={"PATH": str(bindir)})` returns 0 and `shutil.which("python3", path=str(bindir))` is `None`. Assertions: `returncode == 0`; `entropy-advisory` is in neither stdout nor stderr; `Traceback` is in neither; `hooks.log` contains `No secrets detected in staged files`, `No build_cmd configured, skipping build step` and `Pre-commit hook passed` (the checks AFTER `check_entropy_advisory` ran). The positive-control test above is the same repo with the normal PATH, so the only difference is python3.
- Old vendored/installed package (the Vendoring risk): harness variant where `tmp_repo/src` is NOT the worktree symlink but a stub package that mimics a pre-entropy build: `tmp_repo/src/claudekit/__init__.py` (empty), `tmp_repo/src/claudekit/security/__init__.py` (empty) and `tmp_repo/src/claudekit/security/__main__.py` containing `import sys; sys.stderr.write("unknown subcommand: scan-entropy\n"); sys.exit(2)` (the exact behavior of `cli.py:83-84`). The hook reaches it through rung 1. Assertions: `returncode == 0`; stdout and stderr contain neither `entropy-advisory` nor `unknown subcommand` nor `Traceback`; `hooks.log` has `Pre-commit hook passed` and `No secrets detected in staged files`. Positive control for the harness itself: the same stub with a `__main__.py` that prints `entropy-advisory: app.yaml:1 name=x bits=4.0 len=40` and exits 0 makes the hook's stderr contain `[pre-commit] entropy-advisory: app.yaml:1 name=x`, which proves the stub is the code being run (so the silent result above cannot come from the call never happening).
- Vendored rung: with `tmp_repo/src` absent, copy `<worktree>/src/claudekit/security` to `tmp_repo/.claude/hooks/vendor/claudekit_security` and call `python3 -m claudekit_security scan-entropy --root <tmp_repo>` with `PYTHONPATH=tmp_repo/.claude/hooks/vendor` on a planted diff: stdout has the advisory line, rc 0. (The hook-level rung-3 branch cannot be isolated in a developer environment where `claudekit` is pip-installed editable, because rung 2 wins first; its text is covered by `shellcheck`/`bash -n` and by a text assertion that `pre-commit.sh` contains `claudekit_security` and `vendor/claudekit_security/cli.py`.)
- Regression for the extraction test: run `tests/test_day_one_blockers.py` unchanged.

## Validation commands

```bash
python3 -m pytest tests/test_entropy_advisory.py tests/test_entropy_cli.py tests/test_entropy_precommit.py tests/test_day_one_blockers.py tests/test_security.py tests/test_command_guard_crash.py -q
ruff check src/ tests/ .claude/operations/scripts/
mypy
shellcheck .claude/hooks/pre-commit.sh
bash -n .claude/hooks/pre-commit.sh
python3 scripts/gen-docs.py --check
python3 scripts/gen-registry.py --check
python3 scripts/check-context-floor.py --check
python3 -m pytest tests/ -q   # full suite once at the end, on the Pro (G-035), not on the Air
```

Also check the vendored security copy tests (anything referencing `vendor_security.py` or `PROVENANCE.json`, found with `grep -rl vendor_security tests/`): a new `.py` in `security/` changes the vendored file set.

## Done when

- `python3 -m claudekit.security scan-entropy` flags the planted unquoted and quoted secrets, prints no value, always exits 0.
- Every row of the false-positive table yields zero findings, and the mutation test shows the detector fails when its entropy function is neutered.
- `git commit` through `pre-commit.sh` prints an `entropy-advisory` line for a planted secret, exits 0, and still exits 1 for the existing regex classes.
- Targeted tests, ruff, mypy, shellcheck, `gen-docs --check` green; `changelog.d/ce-entropy-secret.md` present; source files <= 300 lines, test files <= 200.

## Rollback

Revert the commit. `entropy.py`, the two test files and the changelog fragment are new; `cli.py` and `pre-commit.sh` changes are additive (one subcommand branch, one function and one call). Emergency disable without a revert: delete the `check_entropy_advisory` call in `main()`.

## Risks

- Hot path: `pre-commit.sh` runs on every `git commit`. One extra `python3` start (about 50-100 ms) plus one `git diff`. Bounded by the line cap and bounded-gap regex. Measured in the perf test, not assumed.
- False positives are the main product risk, and this is why the plan is advisory. Known residual FPs, not fixed: kebab or camelCase names with a digit and mixed case (`secret_name = "ProjectAlphaServiceKey2024X"`), non-base64 random-looking IDs under a `token` name (opaque pagination cursors, `next_page_token`), license keys. The inline marker and path allowlist are the escape hatch, named in the warning text. Promotion to blocking must wait for real advisory hit-rate data.
- False negatives: no keyword means no scan; values under 20 chars; values with characters outside `[A-Za-z0-9._~+/=-]` (a password with `!@#`). A "denylist speed bump, not a sandbox" (hard rule 6); the docs must not oversell.
- Self-trigger: test and docs files that mention secrets. Test values are generated at runtime; the existing quoted-regex check (`pre-commit.sh:99-106`) would otherwise block the PR's own commit. Note the red-control hook test deliberately stages a real-looking `api_key = "..."` only inside a temp repo, never in the worktree index.
- `tests/test_day_one_blockers.py:338-339` slices `pre-commit.sh` by literal text; any reflow of the pattern block breaks it. Step 3 does not edit that region.
- Vendoring: `vendor_security.py` copies every `.py` in `security/`; an installed tree that was vendored earlier will not have `entropy.py` until reinstall, so the hook's resolve ladder must return 0 (silently) when the subcommand is unknown. The CLI exits 2 for an unknown subcommand (`cli.py:83-84`); the hook ignores the exit code (`|| true`), so an old vendored package yields no advisory and no failure. This is covered by the "Old vendored/installed package" hook test in Testing strategy (stub `claudekit.security` that exits 2 on `scan-entropy`, asserting exit 0, no output, no traceback, later checks ran).
- MEASURED, lint baseline: `.claude/lint-baseline.json` has no `pre-commit` entry, so no ceiling applies to `pre-commit.sh` (it is ~284 lines; the addition is ~30) and `lint-baseline.json` is not on Files. Shell files are not under the 300-line Python size rule, but the implementer keeps `check_entropy_advisory` under 40 lines.
- Known false negative: skipping every pure-hex run of 32+ characters (Step 1 rule 1) also skips a real hex-encoded API key or secret (many vendors issue 32/40/64-hex tokens). Accepted for the advisory: hashes under `token`/`secret` names are the common case and the check is meant to be quiet. Not fixed here; a later refinement could flag hex only when the name is `api_key`/`secret_key` and the length is not 32/40/64.
- UNVERIFIED (cannot be measured before the build; handled by "report, do not work around"): whether plan-gate or config-protection treats `.claude/hooks/pre-commit.sh` as a protected file needing an owner step beyond Files:. If the Edit is denied, the implementer reports it instead of working around it.
- UNVERIFIED: how PreToolUse advisory-tier hook stderr is shown to the user in the Claude Code UI for the `git commit` matcher path; in a plain terminal `git commit` (git hook path via `config.json`) stderr is shown directly.
- Phase 0 prior searches: done by the main session, no hits (see Phase 0).

## Owner decisions

1. Surface: commit-time stderr/`hooks.log` through the already-registered `pre-commit.sh`. No `settings.json` change. Accept, or ask for more.
2. CE's output-time scan (secrets in tool output or transcripts) needs a PostToolUse hook registration in `settings.json` (owner-only) and a new hook; NOT in this plan. Owner may request it as a follow-up package.
3. Promotion from advisory to blocking after a measured period: not decided here.
4. `.gitleaksignore` is honored at path level only (py3.9 has no `tomllib`; `.gitleaks.toml` allowlists are not parsed). Accept, or approve a minimal TOML subset reader as a follow-up.

## Out of scope

`claudekit scan-entropy` console-script wiring in `src/claudekit/cli/main.py`; scanning `pre-push.sh`/CI (the diff-based CLI could be reused there later); bare-token scanning; changing `reflection.py` or `learn-verify.py` secret regexes; `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md` updates (shared across all round-2 packages, left to the docs package Q10 so merge order is not disturbed); installed-tree `.claude/.claudekit-history.json` (installer-generated).
