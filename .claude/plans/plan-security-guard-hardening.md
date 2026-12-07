# Plan: harden the security guards (command validator and PathGuard)

Tier: 3
Domain skills: none matched

## Status / next step

- Status: revision 1. Nothing edited yet.
- Next step: `/review`, then owner approval, then `/implement`.
- Step map: Step 1 command_validator.py · Step 2 path_guard.py · Step 3 tests · Step 4 CHANGELOG.
- Verified by running (probe scripts in `/tmp/ck-scratch/`): every item below is allowed today through `command-guard.sh` (commands) or `PathGuard.validate_path` (paths). Controls `echo x > /etc/passwd` and `rm -rf /` block, so the probes engage.
- Dropped after checking, NOT changed:
  - `git push --force-with-lease origin main` stays allowed: `tests/test_security.py:205` pins it as a deliberate "benign sibling". Force pushes to non-main branches stay allowed by design.
  - The suspected `plan-gate` hole for `.github/workflows/*` is false: an existing approved plan lists `ci.yml`, and a new workflow path blocks.
  - `npx`/`npm run` stay allowed: they run project-defined code, which a denylist cannot judge ("speed bump, not a sandbox", hard rule 6). Stated in the CHANGELOG.
- Out of scope: wiring `PathGuard` into a blocking hook (settings and hook registration are owner-only), a `ck doctor` guard self-test, Agent Skills spec conformance, `eventlog.py`.

Files:
    `src/claudekit/security/command_validator.py`, `src/claudekit/security/path_guard.py`,
    `tests/test_security_hardening.py`, `CHANGELOG.md`

(`tests/test_security_hardening.py` is a new file.)

## Overview

Goal: close the guard gaps reproduced by running them. Approach: extend the existing `DANGEROUS_PATTERNS` rows and `PROTECTED_PATTERNS`, in the style already used, with a regression test per row. Riskiest step: Step 1's git rules, which could block legitimate git use; each rule is therefore narrow and has an "allowed sibling" test.

## Implementation steps

1. **`command_validator.py`** (edit `DANGEROUS_PATTERNS`, add one helper):
   - Clobber redirect: `>\s*/dev/`, `>\s*/etc/`, `>\s*/usr/`, `>\s*/sys/`, `>\s*/proc/` become `>\|?\s*...` so `>|` is caught.
   - `find`: `-exec\b` becomes `-exec(?:dir)?\b`; add `\bfind\b[^;&|]*\s-f(?:print0?|printf|ls)\b` ("find -fprint writes a file").
   - `git checkout|switch` with `-f`, `--force` or `--discard-changes` (`\s-[a-zA-Z]*f[a-zA-Z]*(?=\s|$)`): discards uncommitted work, same class as the existing `checkout --` rule. `-b`, `-c` and branch names containing `f` must not match.
   - Git commands that run arbitrary code: `git rebase -x/--exec`, `git submodule foreach`, `git ... --ext-diff`.
   - `git -c KEY=...` and `git config KEY` (also `--config-env`) where KEY contains `alias.`, `hookspath`, `sshcommand`, `fsmonitor`, `pager`, `editor`, `askpass`, `credential.helper`, `gpg.program`, `textconv`, `diff.external`, `.command`, `.clean`, `.smudge`, `.process` or `.driver`, case-insensitive. Harmless keys (`user.name`, `core.quotepath`) stay allowed; `git config --get/--list/-l` stay allowed.
   - `docker run` bind mount (`-v`, `--volume`, `--mount source=/src=`) of `/`-rooted system directories `etc usr bin sbin lib lib64 boot sys proc root dev`; project-path mounts (`$(pwd)`, `/home/...`, `/workspace`) stay allowed.
2. **`path_guard.py`**:
   - `PROTECTED_PATTERNS` add: `.env.*`, `.envrc`, `.npmrc`, `.pypirc`, `.netrc`, `id_rsa`, `id_ed25519`, `id_ecdsa`, `id_dsa`, `.kube/`, `.aws/config`, `.git/hooks/`, `.github/workflows/`, `.claude/settings.json`, `.claude/settings.local.json`.
   - `_matches_protected`: lowercase both sides and use `fnmatch.fnmatchcase`; multi-component patterns compare each component with fnmatch, so `.git/hooks/` matches `.git/hooks/pre-commit` (today a trailing-slash multi-component pattern can never match).
   - Exempt committed templates: a path whose final component is `.env.example`, `.env.sample`, `.env.template` or `.env.dist` is not matched by `.env.*`.
3. **`tests/test_security_hardening.py`** (new): behavioural, in the style of `tests/test_security.py`. Blocked cases for every row above; allowed siblings (`git checkout -b feature`, `git switch -c fix-f`, `git -c user.name=x commit`, `git config --get alias.x`, `git config user.name x`, `find . -name x`, `docker run -v $(pwd):/w alpine`, `git push --force-with-lease origin main` unchanged); PathGuard: each new name blocked, `.ENV` and `.Git/config` blocked, `.env.example` and `my.envelope.txt` still allowed. One end-to-end case through `.claude/hooks/command-guard.sh` with `ECC_HOOK_PROFILE` forced, asserting exit 2 and stderr.
4. **`CHANGELOG.md`** `[Unreleased]`: one entry listing what is newly blocked, what stays allowed on purpose (force pushes to non-main, `--force-with-lease`, `npx`, `npm run`) and that `PathGuard` is a library and `check-path` CLI only, not yet hook-wired.

## Validation commands

```bash
python3 -m pytest tests/test_security_hardening.py tests/test_security.py tests/test_validator_differential.py tests/test_validator_heredoc.py tests/test_validator_segmentation.py tests/test_validator_vs_bash.py tests/test_security_hooks.py tests/test_command_guard_crash.py -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check
python3 scripts/check-context-floor.py --check
```

## Rollback

Each step is a separate commit; `git revert` of Step 1 or 2 restores the old denylist. No data, schema or settings changes.

## Risk assessment

- Over-blocking legitimate git, mitigated by narrow regexes and the allowed-sibling tests. `git -c` is blocked only for code-running keys, not wholesale.
- `tests/test_validator_vs_bash.py` and `tests/test_validator_differential.py` compare the validator with real bash on many inputs; they run in Validation to catch regressions in segmentation.
- Pattern changes are regexes run on the whole string; no catastrophic backtracking is expected (all new rows use `[^;&|]*` once, like the existing rows). The tests include one long-input timing check.
- Security framing is unchanged: still "denylist speed bump, not a sandbox".

## Agreed rules checked

`ck decide match` could not run: `ck` is not installed in this container. Checked by reading instead: hard rules 1, 2, 4, 6 and 8 apply and none is contradicted (no hook exit-code change, no protected-file deletion, no new runtime dependency, counts untouched).
