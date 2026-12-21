# Implementation Plan: ce2 follow-ups (installer hook count + checkpoint-gate identity cause)

Tier: 3

Files: `.claude/plans/plan-ce2-followups.md`, `install.sh`, `scripts/gen-docs.py`, `setup.py`, `tests/test_packaging.py`, `.claude/hooks/checkpoint-gate.sh`, `tests/test_install_hook_count.py`, `tests/test_checkpoint_gate_identity.py`, `changelog.d/fix-ce2-followups.md`

## Agreed rules checked
`ck decide match` run by the main session 2026-12-16 for `"installer hook count"`, `"checkpoint gate git identity"`, `"doctor strict"`: all rc 0, empty output (no matching rule). Injected rules: G-040 observed (new test files < 200 lines, no module-level mutable state, one helper for repeated checks, no new source file over ~300 lines; the already-large `install.sh` and `gen-docs.py` get ~20 lines each); G-036 (parallel tracks) observed; G-041, G-042, G-034, G-029, G-027 not applicable. No active rule is contradicted; no supersede needed.

Prior searches (main session 2026-12-16): `review-record.py rejections search installer hook count checkpoint identity` -> 9 matches; the relevant one is `agent-memory-learning`: a helper invoked across a line break escaped `_is_helper_module` and inflated the hook count. This plan avoids that class on purpose: the installer does not detect helpers itself and does not copy the pattern; it runs gen-docs' own `count_hooks()` on the installed hooks dir, so whatever gen-docs treats as a helper (today and after any future fix) the installer treats the same, and `gen-docs.py --check` plus Step 6 test 1 pin the two numbers together. `knowledge-ledger.py search checkpoint identity` -> no match.

## Status / next step
- **Status:** in review round 2 (revised after round-1 REVISE 84). Tier 3: written once; never edited after APPROVED; progress lives in the handoff.
- **Next step:** Step 1
- **Step map (by heading):** Step 1 gen-docs `--count-hooks`; Step 2 setup.py + test_packaging; Step 3 install.sh count + label; Step 4 install.sh closing NOTE; Step 5 checkpoint-gate cause; Step 6 test (a) installer count; Step 7 test (b) gate identity; Step 8 changelog fragment; Step 9 verify.
- **Open owner decisions:** none. Trade-off flagged: the wheel now ships one extra file, `scripts/gen-docs.py`.
- **Forbidden dirs:** nothing under `.claude/operations/scripts`, `.claude/agents`, `.claude/skills`, `evals` is touched (eval cassettes stay fresh). Step 9 proves it.

## Phase 0 design precheck
Ownership model: `scripts/gen-docs.py` `count_hooks()` owns "what is a hook" (structural `_is_helper_module`); the published 56 comes only from there. Item 1's value sits in `install.sh` (the wrong count at :543-555 / :1212) and in the delivery path that lets `install.sh` reach gen-docs: a git checkout has `$SCRIPT_DIR/scripts/gen-docs.py`; a wheel does NOT, because `setup.py:_asset_data_files` ships only `.claude/`, `templates/`, `install.sh`, `config.schema.json` under `<prefix>/share/claudekit/` (`find_claudekit_root`, `main.py:139-143`; `install.sh:31` makes `$SCRIPT_DIR` that dir). The sdist already carries `scripts/*.py` (`MANIFEST.in:18` `recursive-include scripts *.py`, verified). So the files that carry the value are install.sh + gen-docs.py + setup.py, none in a forbidden dir. Item 2's value is wholly in `checkpoint-gate.sh`. The model covers both.

### Rejected alternatives
- **Shared counter (Item 1):** (1) a new shared module imported by gen-docs and install: `tests/test_hook_count.py:12-17` loads gen-docs by `spec_from_file_location` with no sys.path entry for `scripts/`, so an import would break; (2) a copy of the logic in `.claude/operations/scripts` or `.claude/hooks`: forbidden dir and a second copy; (3) a Python helper in `src/claudekit`: install.sh runs standalone from a checkout with no package installed.
- **Wheel delivery:** copy gen-docs under `src/claudekit/`: rejected, a second copy that drifts from `scripts/gen-docs.py`; shipping the one file as data is chosen.
- **NOTE / doctor:** relax `ck doctor --strict` so blank commands do not warn: rejected, the owner pick keeps strict strict; only the installer text changes.
- **Item 2 (identity):** fall back to `git -c user.name=... -c user.email=...` for the tag: rejected, it writes a fabricated identity into restore-point tags and hides the misconfiguration. Capturing git's real stderr only (no hint): rejected as the sole fix because git's text names no remedy; it is kept as an add-on to the hint (Step 5).

## Overview
Item 1: make install.sh print the same hook count the docs publish by asking gen-docs.py (one implementation) via a new `--count-hooks <hooks-dir>` mode run on the installed hooks dir; ship that file in the wheel; when it is unreachable or answers non-numerically, fall back to the current executable count with wording "hook scripts" (no wired-hook claim). Fix the closing NOTE. Item 2: when `git var GIT_COMMITTER_IDENT` fails, both checkpoint-gate denies add a "Likely cause: no git identity" hint with the `git config` fix, and the tag deny also quotes git's own first error line.

## Scope
- **In:** the 9 files in `Files:`.
- **Out:** `ck doctor` code (stays strict: `main.py:1189-1192`, any warning + `--strict` = exit 1); doc counts (gen-docs owned, already 56); the latent masking at `checkpoint-gate.sh:60-62` (a failed `git stash create` silently falls back to `HEAD`) is pre-existing and not changed (see Risk).

## Prerequisites
- Worktree `claudekit-ce2-followups`, branch `fix/ce2-followups` from origin/main dcdc4895.
- Plan reviewed and approved before any edit (plan-gate). Checkpoint tag taken automatically by checkpoint-gate.

## Implementation Steps

### Step 1: gen-docs gets `--count-hooks [DIR]`
- **File:** `scripts/gen-docs.py`
- **Action:** Modify
- **Description:** Let the one counter run on an arbitrary hooks dir, printing only the integer.
- **Details:**
  - `:86-88` `_hook_files()` -> `_hook_files(hooks_dir=None)`: `d = Path(hooks_dir) if hooks_dir else ROOT / ".claude" / "hooks"`; the rest unchanged (zero-arg callers in `tests/test_hook_count.py`, `test_dispatch_payload.py:202,387`, `test_structure.py:254` keep working).
  - `:155-157` `count_hooks()` -> `count_hooks(hooks_dir=None)`: `files = _hook_files(hooks_dir)`; same filter.
  - New `_print_hook_count(rest) -> int` (<= 12 lines) above `main`: `d = rest[0] if rest else None`; if `d` is given and not a directory print an error to stderr and return 2; else `print(count_hooks(d))`, return 0. Nothing else on stdout.
  - `main()` `:296-298`: right after `argv = ...`, `if argv[:1] == ["--count-hooks"]: return _print_hook_count(argv[1:])` (before `counts()` and the README read, so it works where README/docs do not exist, i.e. a wheel).
  - Module docstring (lines 1-17): add one usage line `python3 scripts/gen-docs.py --count-hooks [DIR]  # print the hook count for DIR (default .claude/hooks)`.
  - Do NOT touch `_is_helper_module` (:91-152).
- **Done when:** `python3 scripts/gen-docs.py --count-hooks` prints the same integer as `Counts: ... hooks=N` of a plain run (56 now) and `python3 scripts/gen-docs.py --check` is still green (~10 min).

### Step 2: ship gen-docs.py in the wheel
- **File:** `setup.py`
- **Action:** Modify
- **Description:** Make the shared counter reachable from a wheel install (`<prefix>/share/claudekit/scripts/gen-docs.py`, sibling dir of `install.sh`).
- **Details:** in `_asset_data_files()` (`:79-87`) after the `root_files` block (which uses the cwd-relative `os.path.exists(f)` at `:84`) add the same-style check:
  `script_files = [f for f in (os.path.join("scripts", "gen-docs.py"),) if os.path.exists(f)]` then `if script_files: data.append((os.path.join(_DEST_ROOT, "scripts"), script_files))`, with a 2-line comment naming install.sh as the consumer. It is cwd-relative exactly like its neighbours; pip/build run setup.py from the project root, and `tests/test_packaging.py:108` does `os.chdir(REPO)` before calling `_asset_data_files()` (verified).
- **File:** `tests/test_packaging.py`
- **Action:** Modify
- **Details:** in `test_setup_bundles_runtime_assets` (`:88-123`) after `:120` add `assert any(f.replace(os.sep, "/").endswith("scripts/gen-docs.py") for f in flat)` and `assert os.path.join("share", "claudekit", "scripts") in {d for d, _ in data}`.
- **Done when:** `pytest tests/test_packaging.py -q` green; spot-check: reverting the setup.py hunk turns it red (~10 min).

### Step 3: install.sh counts hooks through gen-docs, with a worded fallback
- **File:** `install.sh`
- **Action:** Modify
- **Description:** Replace the comment and print at `:552-555`; keep the executable loop `:543-551` (it still does `chmod +x` and supplies the fallback count).
- **Details:** replace lines 552-555 (`# Counts executables, which legitimately differs ...` through `print_ok "$HOOK_COUNT hook scripts installed (executables, including shared libraries)"`) with:
  ```
      # The published count (AGENTS.md, README) is gen-docs.py's count_hooks(): hooks
      # only, shared libraries excluded by its structural helper detection. Ask that
      # one implementation; never re-derive it here. It is missing from a wheel built
      # before setup.py bundled it and from a hand-trimmed kit: then report what the
      # loop above counted -- executables, libraries included -- and say so.
      HOOK_LABEL="hook scripts"
      HOOK_REAL=""
      if [[ -f "$SCRIPT_DIR/scripts/gen-docs.py" ]]; then
          HOOK_REAL="$(python3 -I "$SCRIPT_DIR/scripts/gen-docs.py" \
              --count-hooks "$DEST/hooks" 2>/dev/null || true)"
      fi
      case "$HOOK_REAL" in
          ''|*[!0-9]*)
              print_ok "$HOOK_COUNT hook scripts installed (executables, including shared libraries)" ;;
          *)
              HOOK_COUNT="$HOOK_REAL"; HOOK_LABEL="hooks"
              print_ok "$HOOK_COUNT hooks installed (shared libraries not counted)" ;;
      esac
  ```
  (`|| true` inside `$()` because `set -Eeuo pipefail` + the ERR trap at :154 would otherwise run `_cleanup_on_failure`; same idiom as :510-515. `case`, not `=~`, keeps bash 3.2 safe. `$DEST` is the staged `.claude` of the target project, so the count is of what was installed and the header at :1206 stays true.) Then `:1212`: `echo "    - ${HOOK_COUNT} hooks"` -> `echo "    - ${HOOK_COUNT} ${HOOK_LABEL:-hook scripts}"`.
- **Done when:** a full install from the checkout prints `56 hooks installed (shared libraries not counted)` and `    - 56 hooks`; the same install from a kit copy without `scripts/` prints `NN hook scripts installed (executables, including shared libraries)` with NN > 56; `shellcheck install.sh` clean (~20 min).

### Step 4: closing NOTE
- **File:** `install.sh`
- **Action:** Modify
- **Description:** `:1237-1240`. Verified against doctor: each blank build/test/lint command gives a `warn` (`main.py:928`), a missing optional `jsonschema` gives a `warn` (`main.py:305-309`), and any warn under `--strict` returns 1 (`main.py:1189-1192`). Both statements below are therefore true.
- **Details:** replace the four echo lines with:
  ```
      echo "  NOTE: .claude/hooks/config.json has no build/test/lint command configured,"
      echo "  so the pre-commit and pre-push hooks will SKIP those steps and say so -"
      echo "  they will never report a pass for a step they did not run. Until you fill"
      echo "  them in, 'ck doctor --strict' will warn about each unset command and exit 1."
      echo "  That is deliberate. (It also warns, and exits 1, while the optional jsonschema"
      echo "  package is not installed: pip install 'claudekit-agents[validation]'.)"
  ```
  Keep the surrounding `if` (`:1234-1235`) and its comment. No change to `ck doctor`.
- **Done when:** an install into a project whose commands cannot be detected prints the new NOTE; `ck doctor --strict` still exits 1 there (code unchanged) (~5 min).

### Step 5: checkpoint-gate names the likely cause
- **File:** `.claude/hooks/checkpoint-gate.sh`
- **Action:** Modify
- **Description:** Add one helper after `ck_git()` (`:58`), capture git's own error on the tag failure, and append both to the two denies. Text is byte-identical to today when an identity exists and git printed nothing.
- **Details:**
  - Helper (after `:58`):
    ```
    # `git stash create` and `git tag -a` both need a committer identity; a fresh machine
    # or CI runner has none and git's error never reaches the deny. Empty when fine.
    # A failing `git var` suggests, not proves, the cause: hence "Likely".
    ck_identity_hint() {
        ck_git var GIT_COMMITTER_IDENT >/dev/null 2>&1 && return 0
        printf '\n%s\n%s\n%s' \
            "Likely cause: no git identity on this machine ('git var GIT_COMMITTER_IDENT' fails)." \
            "Fix:   git config user.name \"Your Name\" && git config user.email \"you@example.com\"" \
            "       (add --global to set it for every repository), then retry the edit."
    }
    ```
  - Tag failure `:72`: `if ! ck_git tag -a -m "$MSG" "ck-checkpoint/$NOW" "$SNAP" >/dev/null 2>&1; then` becomes `if ! TAG_ERR=$(ck_git tag -a -m "$MSG" "ck-checkpoint/$NOW" "$SNAP" 2>&1 >/dev/null); then` (stderr captured, stdout dropped; the `2>&1 >/dev/null` order is deliberate). Before the `deny`, `GIT_SAID=$(printf '%s' "$TAG_ERR" | head -n 1)`.
  - `:85-86` deny: `... without a restore point.${GIT_SAID:+
git said: $GIT_SAID}$(ck_identity_hint)"`.
  - `:64-65` deny: `... without a restore point.$(ck_identity_hint)"`. Its failed `git stash create` stderr is not captured: stash errors are masked by the HEAD fallback at `:61-63`, so at this deny the stash stderr is unrelated (HEAD itself is missing); capturing it would be noise. Stated so a reviewer does not read it as an omission.
  - Cost: `ck_git var` runs only on a path that is already denying, and carries the existing 5 s `perl alarm`, so the worst-case extra delay is 5 s (the happy path adds none). The hook header says "Budget 5 s" for the checkpoint itself; a denied edit may now take up to 5 s longer.
  - `deny` (lib.sh:70-74) prints `$*` to stderr and exits 2, unchanged. `grep -n identity checkpoint-gate.sh` finds nothing today, so "identity" in the output can only come from the new hint (relied on by Step 7 tests 3 and 4).
- **Done when:** `tests/test_checkpoint_gate_race.py` still passes (its shimmed tag failure has an identity and prints nothing, so text is unchanged) and Step 7 passes; `shellcheck .claude/hooks/checkpoint-gate.sh` clean (~20 min).

### Step 6: test (a) installer count equals gen-docs
- **File:** `tests/test_install_hook_count.py` (new, < 140 lines, no module-level mutable state)
- **Action:** Create
- **Details:** helpers (pytest, `tmp_path`):
  - `_install(kit, project)`: `subprocess.run(["bash", str(kit / "install.sh"), str(project), "--full", "--yes", "--force"], capture_output=True, text=True, timeout=600, env=dict(os.environ, ECC_HOOK_PROFILE="minimal"))` (shape of `test_install_receipts.py:216-219`). `project = tmp_path / "proj"` (a fresh tmp dir, never the repo); DEST is `project / ".claude"`, so the installed hooks dir is `project / ".claude" / "hooks"`.
  - `_printed(out)`: `re.search(r"(\d+) (hooks|hook scripts) installed", out)` -> `(int, label)`.
  - `_cli_count(hooks_dir)`: `subprocess.run([sys.executable, REPO/"scripts"/"gen-docs.py", "--count-hooks", str(hooks_dir)])` stdout as int.
  - `_exec_count(hooks_dir)`: number of regular files in the dir whose first line starts with `#!` (the installer's own rule, `install.sh:544-551`).
  - Test 1 `test_printed_count_equals_gen_docs_on_the_real_tree` (install from `REPO`): `rc == 0`; installed hooks dir `is_dir()`; `n, label = _printed(out)`; `label == "hooks"`; `n == _cli_count(installed_hooks)` (gen-docs on the INSTALLED dir); `n == _cli_count(REPO/".claude"/"hooks")` (the docs number); `n != _exec_count(installed_hooks)` (the old over-count, proves the fix); summary line `re.search(rf"^\s+- {n} hooks$", out, re.M)`; `"hook scripts installed" not in out`.
  - Test 2 `test_fallback_reports_the_executable_count` (kit copy without `scripts/`): `kit = tmp_path/"kit"`; `shutil.copy2(install.sh)`; `shutil.copytree(.claude, symlinks=True)` and `templates` (mirrors `test_install_receipts.py:203-211`). After install: `rc == 0`; installed hooks dir exists; `label == "hook scripts"`; `n == _exec_count(installed_hooks)` (expected value computed from the staged dir, not a literal); `"including shared libraries" in out`; `" hooks installed" not in out`; summary `- {n} hook scripts`.
  - Test 3 `test_an_unusable_counter_falls_back` parametrized over two stub bodies written to `kit/scripts/gen-docs.py` (same kit copy as test 2, stubs held in an immutable module tuple): (a) exits 3 with no output; (b) prints `oops` and exits 0 (non-numeric). Assert `rc == 0`, `label == "hook scripts"`, `n == _exec_count(installed_hooks)`. Proves `|| true` and the numeric guard keep a `set -e` install alive and honest.
- **Done when:** `pytest tests/test_install_hook_count.py -q` green; spot-check: replacing the `case` guard with a raw `$HOOK_REAL` print turns test 3(b) red (~30 min).

### Step 7: test (b) gate deny text names the identity
- **File:** `tests/test_checkpoint_gate_identity.py` (new, < 160 lines)
- **Action:** Create
- **Details:** fixture style from `tests/test_checkpoint_gate_race.py:37-52` (copytree of `.claude/hooks`, a `.claude/plans` dir, tracked `src/a.py` then modified). Differences: init/commit use `git -c user.name=t -c user.email=t@t commit`, and NO `user.*` in the repo config; `commit=False` gives an unborn-HEAD repo.
  - `_noid_env(repo, tmp_path)` builds the env in this order: copy `os.environ`; DROP every key starting `GIT_CONFIG`, `GIT_AUTHOR_`, `GIT_COMMITTER_`, and `EMAIL`; THEN set `GIT_CONFIG_COUNT="1"`, `GIT_CONFIG_KEY_0="user.useConfigOnly"`, `GIT_CONFIG_VALUE_0="true"`, `GIT_CONFIG_GLOBAL="/dev/null"`, `GIT_CONFIG_NOSYSTEM="1"`, `HOME`/`XDG_CONFIG_HOME` to an empty tmp dir, `CLAUDE_PROJECT_DIR=repo`, `CK_CHECKPOINT_FRESH_SECONDS="0"`, `ECC_HOOK_PROFILE="standard"`. The repo also gets `git config user.useConfigOnly true` so the repro holds on git older than 2.31 (where `GIT_CONFIG_COUNT` is ignored).
  - HARD precondition in every no-identity test: `subprocess.run(["git","-C",repo,"var","GIT_COMMITTER_IDENT"], env=env).returncode != 0` is `assert`ed (not skipped), so a git that still autodetects an identity makes the test red instead of vacuous.
  - Gate driver as in the race test: `bash .claude/hooks/checkpoint-gate.sh`, payload `{"tool_name":"Edit","tool_input":{"file_path": repo/src/a.py}}` on stdin, `cwd=repo`, 60 s timeout.
  - Test 1 `test_missing_identity_is_named_when_the_tag_fails`: reaches the **:85 tag deny**. Why: with a modified tracked file and no identity `git stash create` fails (it must author a commit), but `:61-63` falls back to `rev-parse HEAD` (HEAD exists), so `SNAP` is non-empty and `:64` is skipped; `git tag -a` then fails on the missing tagger identity, the 5-poll loop finds no tag, `:85` denies. Assert: `rc == 2`; `"could not tag the checkpoint"`, `"Likely cause: no git identity"`, `"git config user.name"`, `"git config user.email"`, `"git said:"` all in stderr; no `ck-checkpoint/*` tag exists.
  - Test 2 `test_missing_identity_is_named_when_no_checkpoint_can_be_made` (`commit=False`, same env): reaches the **:64 stash-create deny**. Why: an unborn HEAD makes `git stash create` print nothing and `rev-parse HEAD` fail, so `SNAP` is empty at `:64`. Assert `rc == 2`, `"could not create a checkpoint"` and `"user.email"` in stderr.
  - Test 3 `test_other_tag_failures_keep_their_text`: identity configured in the repo (`user.name`, `user.email`) and a git shim first on PATH. Shim is built like the race test's `GIT_FAIL_SHIM` (`test_checkpoint_gate_race.py:18-19`): a `#!/bin/bash` script in a tmp dir, `case " $* " in *" tag -a "*) exit 1 ;; esac` then `exec <real git> "$@"`, `chmod 0o755`; the gate reaches it because `ck_git` runs `perl -e 'alarm 5; exec @ARGV' git -C ...` and finds `git` via PATH. Reaches the **:85 tag deny** (stash create works; only `tag -a` is made to fail). Assert `rc == 2`, `"could not tag the checkpoint"` in stderr, and the identity hint text ABSENT: none of `"Likely cause"`, `"no git identity"`, `"git config user."`, `"git said:"` (shim prints nothing) appear; `checkpoint-gate.sh` itself contains no `identity` string today, so this is a valid negative.
  - Test 4 `test_with_an_identity_the_gate_still_allows` (identity set, no shim): no deny branch is reached. Assert `rc == 0`; none of the deny strings (`"CHECKPOINT GATE"`, `"Likely cause"`, `"no git identity"`) in stderr (rather than `err == ""`, which would break on harmless git warnings); exactly one `ck-checkpoint/*` tag.
- **Done when:** `pytest tests/test_checkpoint_gate_identity.py tests/test_checkpoint_gate_race.py -q` green; spot-check: reverting Step 5 turns tests 1 and 2 red (~35 min).

### Step 8: changelog fragment
- **File:** `changelog.d/fix-ce2-followups.md`
- **Action:** Create
- **Details:** fragments are validated by `tests/test_changelog_check.py` (one `### Title` heading, bullets, no second heading, no blank lines inside, UTF-8; cases at `:15-22`), `tests/test_changelog_hardening.py` and `tests/test_changelog_release.py`. So ONE heading and no blank lines (the owner's `### Fixed / ### Changed` style would be rejected as `second_heading` / `blank_inside` in a single fragment; the NOTE rewording goes under Fixed):
  ```
  ### Fixed
  - The installer's hook count now comes from the same counter the docs use (`scripts/gen-docs.py --count-hooks`), so it prints the real hook count instead of every executable including shared libraries; when that script is not reachable it says "hook scripts" and reports the executable count. The wheel now ships `scripts/gen-docs.py` for this.
  - `checkpoint-gate` now names the likely cause (no git identity) and the `git config user.name` / `user.email` fix, and quotes git's own error, when it cannot create the restore point.
  - The installer's closing NOTE says `ck doctor --strict` warns about each unset build/test/lint command and exits 1 until they are set (and while the optional `jsonschema` package is missing). `--strict` itself is unchanged.
  ```
- **Done when:** `pytest tests/test_changelog_check.py tests/test_changelog_hardening.py tests/test_changelog_release.py -q` green (~5 min).

### Step 9: verify
- Run the commands below; confirm the diff is exactly the `Files:` list and no forbidden dir is touched.

## Testing Strategy
- Depth: Tier 3 -> behavioural tests that run the real installer and the real hook. Test (a) in Step 6 (4 cases), test (b) in Step 7 (4 cases), plus the delivery assertion in `test_packaging.py`.
- Regression: `tests/test_hook_count.py`, `test_dispatch_payload.py`, `test_structure.py` (zero-arg `_hook_files()`), `test_checkpoint_gate_race.py`, `test_install*.py`, the changelog tests.
- Each new test is proven to fail without its fix (spot-checks in Steps 2, 6, 7).

## Validation commands
```
python3 -m pytest tests/test_install_hook_count.py tests/test_checkpoint_gate_identity.py tests/test_checkpoint_gate_race.py tests/test_hook_count.py tests/test_packaging.py tests/test_eval_cassettes_fresh.py tests/test_changelog_check.py tests/test_changelog_hardening.py tests/test_changelog_release.py -q
python3 scripts/gen-docs.py --check
python3 scripts/gen-docs.py --count-hooks          # 56
python3 -m pytest tests/ -q                        # zero failures
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
shellcheck install.sh .claude/hooks/*.sh
# diff vs the base commit must equal Files: exactly (untracked new files included), and no forbidden dir:
(git diff --name-only dcdc4895; git ls-files --others --exclude-standard) | sort -u
(git diff --name-only dcdc4895; git ls-files --others --exclude-standard) | grep -E '^(\.claude/(operations/scripts|agents|skills)/|evals/)' && echo FORBIDDEN-TOUCHED || echo clean
# wheel proof (mandatory):
python3 -m pip wheel . --no-deps -w "$TMPDIR/w" && unzip -l "$TMPDIR"/w/*.whl | grep scripts/gen-docs.py
```
The first diff listing must match the nine `Files:` entries and nothing else.

## Rollback Plan
`/rollback` to the `ck-checkpoint/<epoch>` tag taken before the first Tier-3 edit, or `git revert` the branch commit. Any order is safe: install.sh without Step 3 prints the old count; a wheel with the extra data file is harmless.

## Risk Assessment
- **Low:** gen-docs gains an optional parameter and a mode; zero-arg callers unchanged. NOTE text is prose. The hint prints nothing when an identity exists.
- **Medium:** (1) the count is taken on the installed `hooks/`, not the source tree; a project skip-list that drops a shared library would make its dependents look like hooks. Rare, and it is what was installed. Test 1 pins equality with the source-tree number. (2) `install.sh` (>1200 lines) and `gen-docs.py` (375 lines) are already over the ~300-line guidance (grandfathered); this plan adds ~20 lines to each and creates no over-limit file. (3) Trade-off: the wheel ships one more data file; a wheel built before this change has no `scripts/gen-docs.py`, so those installs use the "hook scripts" fallback until rebuilt. (4) The denied path can take up to 5 s longer (the `git var` alarm), only when already denying.
- **Pre-existing, out of scope:** `checkpoint-gate.sh:60-62` falls back to `HEAD` when `git stash create` fails, so a dirty tree can get a snapshot missing the edits; the failure only surfaces at tag time. The hint covers the symptom users see; the masking is not changed.
- **UNVERIFIED:** (a) whether any test pins a hash of `checkpoint-gate.sh`; the full suite in Step 9 shows it. (b) No wheel built during planning; Step 9 makes the wheel proof mandatory.

## Code Quality
- gen-docs `--count-hooks` — single responsibility: expose the existing counter to shell callers; no new classification logic.
- install.sh count block — one responsibility: choose label and number from the counter's answer; no duplicate helper detection.
- `ck_identity_hint` — one responsibility: describe the likely identity cause or print nothing.
- New cases are added by: a new `case` arm / a new parametrize row; no if/elif growth.
- Limits: every new function <= 50 lines, complexity <= 10, <= 5 params, nesting <= 4; new test files < 200 lines.
- Over-limit functions touched: `main()` in gen-docs gains a 2-line early return only (no split needed).
