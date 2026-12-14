# Plan: refuse git remotes with embedded credentials (CE remote_credential_guard port)

Tier: 3 (security validator)
Files: src/claudekit/security/remote_credentials.py, src/claudekit/security/command_validator.py, tests/test_validator_remote_credentials.py, CHANGELOG.md, .claude/plans/plan-ce-remote-cred.md, .claude/plans/INDEX.md

## Status / next step

- Status: revision 4 (round 3 review: quote chars added to the git-word lead class). Next step: Step 1.
- Step map: 1 tests (they fail until Step 2, expected), 2 module and call site, 3 changelog and index. Nothing is committed until all targeted tests pass.
- Open owner decisions: none. No settings or hook-registration change: `command-guard.sh` already runs `CommandValidator`.

## Overview

Goal: the Bash command guard refuses a git command that names a remote operation and carries a URL with embedded credentials. A token in a remote URL lands in `.git/config`, shell history and process lists.

Coverage check, run 2026-12-14 on origin/main (d2ff2b57): `python3 -m claudekit.security check-command 'git remote add origin https://u:ghp_...@github.com/o/r.git'` exits 0, and so does `git push https://user:x@github.com/o/r.git main`. `.claude/hooks/concurrency-guard.py` and `git_state.py` have no URL rule. Not covered, so this is a real gap. Source of the idea: ChaosEngine `harness/rules/remote_credential_guard.py` (read only; not copied).

Non-goals and known limits (denylist speed bump, not a sandbox, CLAUDE.md hard rule 6): not seen are a secret held in a variable (`git remote add origin "$URL"`), a URL assembled by `printf` or `$(...)` output, a bare token as the user name without a known prefix and without a password part (`https://abc123@host`), and credentials already stored in `.git/config`.

## Agreed rules checked

- G-040 (source < 300 lines, no module-level mutable state, tests < 200 lines): applied. The new logic is a small new module with constants only; `command_validator.py` is already over 300 lines and gets only an import and one call.
- G-003, G-034, G-036, G-041, G-042: not touched.

## Alternatives considered

- Add a row to `DANGEROUS_PATTERNS`: rows run on the whole command and need `git ... remote ... ://...@` gaps; the repo just spent plan `validator-linear-patterns` making such gaps linear, and a new gap row invites the same quadratic risk. A separate function with single-pass regexes is simpler to prove linear.
- Parse with `shlex` and walk argv: handles quotes exactly, but fails on malformed quoting (the guard must still answer) and misses URLs inside `bash -c "..."`. Text scanning refuses more, which is the safe direction here.
- Scan every git command for credential URLs: would refuse `git commit -m "...https://u:p@x..."`. Limited to remote-capable subcommands instead.

## Design (exact)

New `src/claudekit/security/remote_credentials.py`, constants only, one public function `credential_url_violation(command: str) -> Optional[str]`:

```python
_SEPARATORS = re.compile(r"[;&|\n]")
_GIT_WORD = re.compile(r"(?:^|[\s/('\"])git(?=\s)")
_SUBCOMMAND = re.compile(
    r"\s(?:remote|push|pull|fetch|clone|ls-remote|config|submodule)(?=\s|$)")
_USER_PASS = re.compile(r"://[^/\s:@'\"]+:[^/\s@'\"]+@")
_TOKEN_USER = re.compile(
    r"://(?:gh[oprsu]_|github_pat_|glpat-|xox[abprs]-|sk-|AKIA)[^/\s@'\"]*@")
REASON = "git remote URL embeds credentials (use SSH or a credential helper)"
```

Algorithm: `_SEPARATORS.split(command)`; for each piece, skip it unless it contains `://` (cheap `in` test); then it is a violation when `_GIT_WORD`, `_SUBCOMMAND` and (`_USER_PASS` or `_TOKEN_USER`) all search-match in the piece. Each regex is applied once per piece, none has nested unbounded repeats and none starts with a repeated character class that restarts per character (the URL regexes start with the literal `://`), so the cost is linear. Return `REASON` (a fixed string; no part of the command is ever put in the reason) or `None`.

Matching decisions, stated so tests pin them:
- Global options and paths are fine: `git -C d remote add`, `git -c k=v push`, `/usr/bin/git push`, and text inside `bash -c "git push ..."` or `$(git ...)` all match, because the piece only has to contain the word `git`, a subcommand word, and a credential URL.
- Quotes are not parsed. A `;` `&` `|` inside quotes splits the piece; the credential URL and `git push` can end up in different pieces and then pass (known limit). The loose rule can refuse a harmless command that merely contains those words (`git log --grep push https://u:p@x`); this is accepted as the safe direction and is a test case documenting the choice.
- scp-style `git@github.com:o/r`, `ssh://git@host/r` (user only) and `https://github.com/o/r` do not match.
- The token prefix list is fixed as above; `x-access-token:tok@` matches `_USER_PASS`.

Call site: in `CommandValidator.validate`, inside the existing `if not self._all_heads_are_project_tools(command):` block (src/claudekit/security/command_validator.py, after the `_git_restore_violation` check, about line 545). That block is not conditioned on `safe_mode`, so the guard applies in both modes (a test runs both). Snippet:

```python
            reason = credential_url_violation(command)
            if reason:
                return False, f"Dangerous pattern ({reason})"
```

`cli.check_command` writes the reason to stderr and exits 2; `command-guard.sh` `deny` logs the same fixed reason to `hooks.log` and stderr.

## Steps

### Step 1 - tests first (`tests/test_validator_remote_credentials.py`, under 200 lines)
Fake secrets built in the test (`"ghp_" + "0" * 36`, password `s3cr3tPW`), never real ones.
- Validator, `safe_mode` True and False, refuse: `git remote add origin URL`, `git remote set-url origin URL`, `git push URL main`, `git pull URL`, `git fetch URL`, `git clone URL`, `git ls-remote URL`, `git config remote.origin.url URL`, `git -C d remote add o URL`, `/usr/bin/git push URL`, `cd x && git push URL`, quoted URL, `bash -c "git push URL"`, with URL in the forms `https://user:pw@host/r`, `https://x-access-token:TOKEN@host/r`, `https://ghp_xxx@host/r`, `https://glpat-xxx@host/r`.
- Validator allow: `git remote add origin https://github.com/o/r.git`, `git remote add origin git@github.com:o/r.git`, `git push ssh://git@host/r main`, `git commit -m "see https://u:p@x"`, `echo https://u:p@x`.
- Documented loose cases: `git log --grep push https://u:p@x` is refused; `git commit -m "a; git push" https://u:p@x` is judged per piece (assert the actual verdict, with a comment).
- No echo: the reason from `validate` and the stderr of `python3 -m claudekit.security check-command <cmd>` (rc 2) contain neither the password nor the token.
- Hook level: run `.claude/hooks/command-guard.sh` by `subprocess` with the payload `{"tool_name":"Bash","tool_input":{"command":...}}` (shape copied from `tests/test_command_guard_crash.py:80-83`), `ECC_HOOK_PROFILE=standard`, `CLAUDE_PROJECT_DIR` and `LOG_FILE` in `tmp_path`, (extending the env of the `run_hook` helper idea in that file with `LOG_FILE`) and a `claudekit` shim first on PATH that runs `PYTHONPATH=<repo>/src python3 -m claudekit.security "$@"`, so the repo code is what runs. Credential URL: exit 2, stderr non-empty and without the secret, and the log file without the secret. Positive control: a clean URL in the same payload shape exits 0.
- Linear: for the inputs `("git remote add " + "https://a:b@h ") * n`, `"://" * n`, `"git push " + "a:" * n + "@"`, and `"git push " * n`, time n=500 and n=2000 with `time.process_time()`, best of 3; fail when the 2000 time is over 20 ms and over 9 times the 500 time (linear is 4x, quadratic 16x).

### Step 2 - `remote_credentials.py` and the call in `command_validator.py`
As in the Design and Code quality sections (the module is about 50 lines; `_piece_violates` holds the three searches).

### Step 3 - changelog and index
`CHANGELOG.md` `## [Unreleased]`, `### Fixed` (or a new `### Git guards` heading): "The Bash command guard refuses git remote, push, pull, fetch, clone, ls-remote and config commands whose URL embeds credentials (`https://user:token@host`, or a `ghp_`/`github_pat_`/`glpat-` token as the user); the refusal never repeats the secret." Then `python3 scripts/gen-plan-index.py`. If `gen-docs.py --check` or `gen-registry.py --check` report drift caused by the new module, fix it only with the generators and add the changed generated files to the plan's `Files:` list first.

## Code quality

`credential_url_violation` is a short function (under 25 lines, cyclomatic complexity under 8) built from one helper `_piece_violates(piece)`; the split, then per-piece matching, keeps each part small. The module holds only compiled-regex and string constants (immutable), no mutable module state. Import line in `command_validator.py`, placed after `from typing import ...` at line 15 and matching `cli.py`'s relative style: `from .remote_credentials import credential_url_violation`.

## Rollback

Revert the single commit: it removes the new module, the import and the three-line call in `command_validator.py`, the new test file and the CHANGELOG bullet; run `python3 scripts/gen-plan-index.py` to refresh INDEX.md. No settings, hook registration, state file or installed tree changes, so nothing else needs to be undone.

## Testing

Step 1 is the test plan. Timing tests compare the 500 and 2000 repeat runs as a ratio (not an absolute limit) with a 20 ms floor, so a loaded machine does not flake them.

## Risks

- False refusals of harmless commands that contain the words and a credential-looking URL: rare, and the reason says how to fix it.
- A bypass via variables or quoting: accepted and stated above (speed bump, not a sandbox).
- Timing tests flake on a loaded machine: the 20 ms floor and the ratio test (not an absolute limit) keep them stable; the existing linear-patterns test uses the same method.

## Verification

Targeted: the new test file, `tests/test_security_hardening.py`, `tests/test_validator_linear_patterns.py`, `tests/test_command_guard_crash.py`; `ruff check` on touched files; `mypy`; `gen-docs.py --check`, `gen-registry.py --check`, `gen-plan-index.py --check`. The full suite stays for CI (owner rule: targeted only here).
