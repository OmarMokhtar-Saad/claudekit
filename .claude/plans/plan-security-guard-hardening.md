# Plan: harden the security guards (command validator and PathGuard)

Tier: 3
Domain skills: none matched

## Status / next step

- Status: revision 3 (round 1 scored 85 REVISE, round 2 scored 86 REVISE; this one makes every new row linear-time, defines `rel_path`, and fixes the tests). Nothing edited yet.
- Next step: `/review`, then `/implement` (the user already asked for plan, review, implement and one PR).
- Step map: Step 1 command_validator.py + its tests · Step 2 path_guard.py + its tests · Step 3 CHANGELOG and `.ai` notes.
- Verified by running (`/tmp/ck-scratch/probe_*.py`, throwaway): each item is allowed today through `command-guard.sh` or `PathGuard.validate_path`; controls `echo x > /etc/passwd` and `rm -rf /` block, so the probes engage. The new regexes below were run against 24 blocked and 28 allowed commands plus three 100k-char adversarial inputs each (0 misses, 0 over-blocks); round 2 showed rows slow on input repeating their own keyword (16-43 s at 20000 repeats), so every gap, including the leading one after `git`/`find`/`docker`, is now bounded to `{0,500}` (the docker gap after `run` stops at the next `run`) and re-measured with leading- and inner-keyword-repeating inputs: all rows finish in about 0.5 s or less at 20000 repeats. The implementer re-derives those as the tests in Step 1.
- Dropped after checking, NOT changed:
  - `git push --force-with-lease origin main` stays allowed: `tests/test_security.py:205` pins it as a deliberate sibling. Open owner decision, not decided here. Force pushes to non-main branches stay allowed by design.
  - The suspected `plan-gate` hole for `.github/workflows/*` is false: an approved plan lists `ci.yml`, and a new workflow path blocks.
  - `npx`/`npm run` stay allowed: they run project-defined code, which a denylist cannot judge (hard rule 6).
  - Environment-variable routes to code execution (`GIT_SSH_COMMAND`, `GIT_EXTERNAL_DIFF`, `GIT_CONFIG_COUNT`) are out of scope: they are set before the `git` word, outside what these rows see. Stated in the CHANGELOG.
- Out of scope: wiring `PathGuard` into a blocking hook (hook registration is owner-only), a `ck doctor` guard self-test, Agent Skills spec conformance, `eventlog.py`, unifying `config-protection.sh`'s own pattern list (follow-up).

Files:
    `src/claudekit/security/command_validator.py`, `src/claudekit/security/path_guard.py`,
    `tests/test_security_hardening.py`, `tests/test_path_guard_hardening.py`,
    `CHANGELOG.md`, `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`

(`tests/test_security_hardening.py` and `tests/test_path_guard_hardening.py` are new files.)

## Overview

Goal: close the guard gaps reproduced by running them. Approach: add rows to the existing `DANGEROUS_PATTERNS` table and entries to `PROTECTED_PATTERNS`, in the style already used, each with a regression test. Riskiest step: Step 1's git rows, which could block legitimate git use; each is narrow and has allowed-sibling tests.

## Alternatives considered

- Block `git -c` and `git config` wholesale: rejected, it breaks `git -c user.name=x commit` and `git config user.name`, both common and harmless. A per-key list blocks only the code-running keys.
- Replace the regex table with a tokenizing parser: rejected, a rewrite of a security module with a large differential test suite (`tests/test_validator_*.py`) is far beyond this fix, and changes behaviour in ways this plan cannot prove safe.
- Block every `docker run -v` of an absolute path: rejected, `-v /home/u/proj:/w` is the normal use. Only system directories are listed.
- Substring `fnmatch` for PathGuard: rejected, that was the old bug (`my.envelope.txt`). Component matching stays.

## Implementation steps

### Step 1: `command_validator.py` and `tests/test_security_hardening.py`

No helper function. Append these rows to `DANGEROUS_PATTERNS` (label shown after each pattern). Case-insensitivity uses a scoped `(?i:...)` group, because `check()` calls `re.search(pattern, command)` with no flags (command_validator.py:469) and a leading global flag group is version-sensitive.

Define a module constant above the table so the two git rows share it:

```
_GIT_RISKY_KEY = (r'(?:alias\.|core\.(?:hookspath|sshcommand|fsmonitor|pager|editor|askpass)|'
                  r'credential\.[\w.-]*helper|gpg\.(?:[\w-]+\.)?program|diff\.external|'
                  r'diff\.[\w.-]+\.(?:textconv|command)|filter\.[\w.-]+\.(?:clean|smudge|process)|'
                  r'merge\.[\w.-]+\.driver|sequence\.editor|pager\.[\w-]+)')
```

Rows:
1. `r'>\|\s*/(?:etc|usr|sys|proc)/'` "clobber redirect into a system dir" and `r'>\|\s*/dev/(?!null\b|stdout\b|stderr\b)'` "clobber redirect to a device file".
2. Replace the existing `r'\bfind\b[^;&|]*\s-exec\b'` with `r'\bfind\b[^;&|]{0,500}\s-exec(?:dir)?\b'` ("find -exec/-execdir"); add `r'\bfind\b[^;&|]{0,500}\s-f(?:print0?|printf|ls)\b'` ("find -fprint writes a file").
3. `r'\bgit\b[^;&|]{0,500}\b(?:checkout|switch)\b[^;&|]{0,500}\s(?:-[a-zA-Z]*f[a-zA-Z]*|--force|--discard-changes)(?=\s|$)'` "git checkout/switch -f discards uncommitted work".
4. `r'\bgit\b[^;&|]{0,500}\brebase\b[^;&|]{0,500}\s(?:-[a-zA-Z]*x[a-zA-Z]*|--exec)(?=[\s=]|$)'` "git rebase -x runs commands"; `r'\bgit\b[^;&|]{0,500}\bsubmodule\b[^;&|]{0,500}\bforeach\b'` "git submodule foreach runs commands"; `r'\bgit\b[^;&|]{0,500}\s--ext-diff\b'` "git --ext-diff runs a program". (Capital `-X theirs` is a merge strategy and stays allowed.)
5. git `-c` with a risky key: `r'(?i:\bgit\b[^;&|]{0,500}\s(?:-c|--config-env)[=\s]*["\']?' + _GIT_RISKY_KEY + ')'` "git -c sets a code-running config key". `git -c core.editor=vi commit` is blocked on purpose.
6. git config write of a risky key: `r'(?i:\bgit\b[^;&|]{0,500}\sconfig\b(?![^;&|]{0,500}\s(?:--get(?:-all|-regexp|-urlmatch)?|--list|-l|--unset(?:-all)?|--show-origin|--show-scope)(?=\s|$))[^;&|]{0,500}\s["\']?' + _GIT_RISKY_KEY + ')'` "git config sets a code-running key". The negative lookahead exempts read and unset forms before the key is tested.
7. Replace the docker row with this full regex (the old one plus the three new alternatives): `r'\bdocker\b[^;&|]{0,500}\brun\b(?:(?!\brun\b)[^;&|]){0,500}(?:--privileged\b|(?:\s-v|\s--volume)[=\s]*/:|docker\.sock|(?:\s-v|\s--volume)[=\s]*/(?:etc|usr|bin|sbin|lib|lib64|boot|sys|proc|root)(?=[/:\s]|$)|--mount[^;&|]{0,500}(?:source|src)=/(?:etc|usr|bin|sbin|lib|lib64|boot|sys|proc|root)(?=[/,\s]|$)|--pid[=\s]host\b)'`. Label unchanged ("docker run privileged/host mount"). `-v /etcetera:/x` and `-v /home/...` stay allowed.

Tests in `tests/test_security_hardening.py`, run through `CommandValidator().validate(...)`:
- Blocked (each asserts `ok is False` and the expected label substring, so an existing rule cannot satisfy it): `echo x >| /etc/passwd`, `echo x >| /dev/sda`, `find . -execdir rm {} +`, `find . -fprint /tmp/x`, `git checkout -f main`, `git switch --discard-changes x`, `git switch -f x`, `git rebase -x "sh" main`, `git rebase --exec=ls main`, `git rebase -ix ls`, `git submodule foreach "rm -rf x"`, `git diff --ext-diff`, `git -c core.pager=sh log`, `git -c alias.x=!sh x`, `git -c Core.Editor=vi commit`, `git config alias.x "!sh"`, `git config --global core.hooksPath /tmp/h`, `git config core.sshCommand x`, `git config "core.hooksPath" /tmp/h`, `git -c filter.lfs.clean=x add .`, `docker run -v /etc:/e alpine`, `docker run -v=/usr:/u alpine`, `docker run --volume /root:/r alpine`, `docker run --mount type=bind,source=/etc,target=/e alpine`, `docker run --pid=host alpine`.
- Allowed siblings (assert `ok is True`): `echo x > /dev/null`, `echo x >| out.txt`, `find . -name x`, `git checkout -b feature`, `git switch -c fix-f`, `git checkout feat-f`, `git -c user.name=x commit -m m`, `git -c core.quotepath=false status`, `git config user.name x`, `git config --get alias.x`, `git config --get core.editor`, `git config --get-regexp pager`, `git config --list`, `git config -l`, `git config --unset alias.x`, `git rebase main`, `git rebase -X theirs main`, `git rebase --continue`, `git submodule update --init`, `git diff --stat`, `docker run -v $(pwd):/w alpine`, `docker run -v /home/u/p:/w alpine`, `docker run --mount type=bind,source=/home/u/p,target=/w alpine`, `docker run -v /etcetera:/x alpine`, `git push --force-with-lease origin main` (unchanged).
- Backtracking: for each new row, `re.search` over keyword-repeating inputs (`"git " + "checkout " * 20000`, the same with `rebase`, `submodule`, `config`, `"git config " + "a " * 50000`, `"git " * 20000 + "checkout -f"`, `"git " * 20000 + "config "`, `"git " * 20000 + "rebase "`, `"git " * 20000 + "submodule "`, `"find " * 20000`, `"docker " * 20000 + "run"`, `"docker run " * 20000`, `"git " + "-c a " * 20000`, `"docker run " + "--mount " * 20000`, `"docker run " + "-v /home " * 20000`, `"find . " + "-x " * 30000`) must finish under 2 seconds. Calibration: one near-match input per row (keyword present, flag absent) is timed the same way, so a row that passes only because it never reaches its keyword is caught.
- End to end: pipe `{"tool_name":"Bash","tool_input":{"command":"git submodule foreach 'echo x'"}}` into `.claude/hooks/command-guard.sh` with `ECC_HOOK_PROFILE=standard` set explicitly; assert exit code 2 and `git submodule foreach runs commands` in stderr (the hook prints the label: it prints `Dangerous pattern (<label>)`), plus exit 0 for `git submodule update --init`. Use `tests/test_command_guard_crash.py` (lines 26, 80-83) as the template for invoking the hook with stdin and env.
- Accepted false positives, named in the test ids: a risky key appearing as a value (`git config user.name core.pager`) is blocked by row 6; `git log -c core.pager` is blocked by row 5. The old `find -exec` label becomes "find -exec/-execdir"; nothing in the repo pins the old label.

Commit 1: `fix(security): block more code-running git, find and docker forms` containing `command_validator.py` and `tests/test_security_hardening.py`.

### Step 2: `path_guard.py` and `tests/test_path_guard_hardening.py`

- `PROTECTED_PATTERNS` add: `.env.*`, `.envrc`, `.npmrc`, `.pypirc`, `.netrc`, `id_rsa`, `id_ed25519`, `id_ecdsa`, `id_dsa`, `.kube/`, `.aws/config`, `.git/hooks/`, `.github/workflows/`, `.claude/settings.json`, `.claude/settings.local.json`. (`.aws/credentials`, `.ssh/` and `.gnupg/` are already present.)
- `rel_path` is what `validate_path` already passes: the resolved path made relative to the project root, so components of a tmp or parent directory above the root never take part (a test uses a root whose parent directory is named `.kube` and expects a normal file allowed). A path outside the root is rejected earlier by `validate_path` ("Path escapes project root", path_guard.py:67-69) and never reaches this function. `..` and symlinks are resolved by `validate_path` before this call.
- Rewrite `_matches_protected(pattern, rel_path)` (stays under 30 lines):
  1. `parts = [p.lower() for p in PurePath(rel_path).parts]`, `pat_parts = [p.lower() for p in PurePath(pattern).parts]` (a trailing slash does not appear in `PurePath` parts).
  2. If `pat_parts` has more than one part, slide a window over `parts` and require each pair to satisfy `fnmatch.fnmatchcase(part, pat_part)`; matching starts at any component, so `.git/hooks/` matches `.git/hooks/pre-commit` and `.github/workflows/` matches `/x/.github/workflows/ci.yml`. For a trailing-slash pattern the window must be followed by at least one more component (the directory's contents); a pattern without a trailing slash (`.git/config`) matches that exact sequence at a component boundary, as today; the window need not reach the last component, so `.aws/config/x` is also matched, and a test pins this. This is the branch-order fix: the multi-part check runs before the single-part trailing-slash check.
  3. If the pattern is a single part with a trailing slash (`.ssh/`, `.kube/`), match when the component appears anywhere in `parts` except as the last part (a file called `.kube` is not that directory).
  4. Otherwise (single bare name) `fnmatch.fnmatchcase` against every component.
  5. Exemption: when the pattern is `.env.*` and the final component, lowercased, is one of `.env.example`, `.env.sample`, `.env.template`, `.env.dist`, that component is skipped. The exemption applies only to the final component, so `.env.example/secret` is still caught.
- Effect on existing behaviour: matching becomes case-insensitive for every pattern including `extra_protected`, which is the intent (`.ENV`, `.Git/config`). `tests/test_security.py` lines 292-296 (`.env`, `.env.local` blocked, `my.envelope.txt` allowed) stay true and run in Validation; any other existing test that pins a case-sensitive result is updated in the same commit and named in the report.
- `.env.*` also matches a directory component such as `.env.d`; accepted (conservative), documented in the test.

Tests in `tests/test_path_guard_hardening.py`, using names only the new patterns catch: `.env.staging`, `.envrc`, `.npmrc`, `id_ed25519`, `.kube/config`, `.aws/config`, `a/b/.Git/config` blocked under a `tmp_path` project root; a root whose parent directory is named `.kube` with a normal file allowed; `extra_protected` is case-insensitive (pattern `Secrets.TXT` blocks `secrets.txt`); `.ENV`, `sub/.KUBE/config`, `.git/hooks/pre-commit`, `x/.github/workflows/ci.yml`, `.claude/settings.json` blocked; allowed: `.env.example`, `.env.sample`, `my.envelope.txt`, `.environment`, `src/app.py`, `docs/kube.md`; `.env.example/secret` blocked; `extra_protected` still honoured.

Commit 2: `fix(security): widen PathGuard protected-file coverage` containing `path_guard.py` and its test file.

### Step 3: docs

`CHANGELOG.md` `[Unreleased]`: one entry listing the newly blocked forms, what stays allowed on purpose (force pushes to non-main, `--force-with-lease`, `npx`, `npm run`, environment-variable routes), and that `extra_protected` patterns now match case-insensitively; `PathGuard` is library plus `check-path` CLI only, not hook-wired (wiring must not block `ck` commands that legitimately write `.claude/settings.json`). Update `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md` (CLAUDE.md work-period rule). Component counts are untouched, so `gen-docs --check` and `check-context-floor --check` are expected unchanged; both run in Validation.

Commit 3: `docs(security): changelog and session notes for guard hardening`.

## Code quality

Each new command row follows the table's existing `(regex, label)` shape; no new function and no new module. Longest new pattern is under 400 characters. `_matches_protected` stays one function under 30 lines with cyclomatic complexity under 10 (checked by `ruff check`).

## Validation commands

```bash
python3 -m pytest tests/test_security_hardening.py tests/test_path_guard_hardening.py tests/test_security.py tests/test_validator_differential.py tests/test_validator_heredoc.py tests/test_validator_segmentation.py tests/test_validator_vs_bash.py tests/test_security_hooks.py tests/test_command_guard_crash.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/check-context-floor.py --check
```

## Rollback

Three separate commits; `git revert` of commit 1 or 2 restores the old denylist or protected list. No data, schema or settings changes.

## Risk assessment

- Over-blocking legitimate git: mitigated by per-key regexes and the allowed-sibling tests. `git -c core.editor=...`, `git config core.editor x` and `git config alias.x y` are blocked on purpose; read and unset forms are not.
- Regression in segmentation: `tests/test_validator_vs_bash.py` and `tests/test_validator_differential.py` compare the validator with real bash and run in Validation.
- Backtracking: new rows bound every gap, leading one included, to `{0,500}`, so work grows linearly with input length (measured at 20000 repeats of each keyword). Cost: a command with more than 500 characters between keyword and flag is not caught, which fits the speed-bump framing. Existing rows use unbounded `[^;&|]*` chains and may be super-linear on keyword-repeating input; pre-existing, listed as a follow-up, not changed here.
- PathGuard case-insensitivity could flip an existing test: Validation runs `tests/test_security.py`.
- Security framing is unchanged: still "denylist speed bump, not a sandbox".

## Agreed rules checked

Ran the ledger match through the module entry point (`ck` itself is not installed here): `PYTHONPATH=src python3 -m claudekit.cli.main decide match --path src/claudekit/security/command_validator.py --text "harden security guards git docker path"` and the same for `path_guard.py` exited 0 with no output, i.e. no active rule matched. Hard rules 1, 2, 4, 6 and 8 apply and none is contradicted: no hook exit-code change, no protected-file deletion, no new runtime dependency, counts untouched.
