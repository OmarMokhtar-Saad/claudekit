# Audit: ChaosEngine additions in claudekit (PRs #101-#170), commit 510331b2

Date: 2026-12-15. Plan: `plan-audit-ce-additions.md`. Owner request: "i need to test all what we add to find bugs gaps enhances".

Evidence: `audit-ce-evidence/<X>/audit-<X>.md` (full area reports, with repro commands) plus each area's probe scripts in the same folder. A repro cell reads `<X>:<line>` = `audit-ce-evidence/<X>/audit-<X>.md:<line>`. Probe paths in the reports use `<root>` = the area's scratch copy; to rerun, make a fresh copy (`git archive 510331b2 | tar -x -C <dir>; git -C <dir> init`) and point the probe at it.

IDs are area-prefixed: A = Stop/PostToolUse hooks and profiles, B = validator/guards/entropy, C = runtime libs (tasks, receipts, quarantine, review-risk, fleet-sync), D = install/doctor/CLI/eval/release, E = CI, test hygiene, docs.

Replay column: **T** = replayed by the area tester on a fresh archive copy; **M** = replayed again by the main session on a fresh copy no tester touched (`audit-ce/main/replay.md`, copied to `audit-ce-evidence/main/replay.md`); **T1** = tester ran it once only; **read** = code read only (listed under Suspected, not as a bug).

## 1. Bugs (ranked)

| # | ID | Sev | What | file:line | Repro | Fix sketch | Replay |
|---|---|---|---|---|---|---|---|
| 1 | C-F4 | medium | One task file with a wrong-typed field (`"created":"x"`) makes `task-checkpoint list` raise; session-start then shows NO unfinished tasks, no log line | task-checkpoint.py:118 (sort at :128); session-start.sh:394-403 | C:186-192, `C/r5/probe-f47.sh` | validate types in parse(); skip bad files in list with a WARN | T, M |
| 2 | B-E1 | medium | One non-UTF-8 byte anywhere in the staged diff silences the whole entropy advisory | src/claudekit/security/cli.py:90 inside `except Exception: pass` :96-97; pre-commit.sh:261-283 | B:144-147 | `sys.stdin.buffer.read().decode("utf-8","replace")`; stderr note on abort | T, M |
| 3 | B-F2 | medium | Credential-URL refusal bypassed by backslash-newline (`git clone \<NL>https://u:p@h/r.git` allowed) | git_checks.py:48 (`_CRED_SEPARATORS`), :68 | B:133, `B/tools/val_probe.py cred` | strip `\\\n` before splitting | T, M |
| 4 | B-F1 | medium | `git restore` guard checks only the first restore segment: `git restore --staged f && git restore g` allowed | git_checks.py:13-28 (returns at :27) | B:132, `B/tools/val_probe.py lin` | check every segment | T, M |
| 5 | A-F1 (+F27) | medium | dod-stop-gate credits any command containing the word `pytest` (`pip install pytest`, `grep pytest`, `git commit -m 'ran pytest'`) and `pytest \| tail` with "3 failed" as a passing test run | .claude/hooks/dod-stop-gate.py:35-41 | A:58, A:212, `A/tools/dod_probe.py` | match the runner as the command word of a segment; don't credit piped runs without exit status | T, M |
| 6 | C-N8 = D-D19 | medium | fleet-sync carry helpers raise on a non-UTF-8 settings.json / code-reviewer.md, or on a stack name missing from CHECKLIST_LINE; fleet-sync.py calls them with no per-project try, so one bad repo is expected to abort the whole sync with no report | fleet_sync_carry.py:41-46, 62-66, 95-99; fleet-sync.py:92, 186 | C:117, D:250-253, `C/r4/probe-fs.py`, `D/r3/fleet_t.py` | catch ValueError per project, return ("skipped", reason) | T, M (whole run on a fake fleet: exit 1 UnicodeDecodeError, first repo already edited, later repos untouched, no report) |
| 7 | C-F1 + A-F11 + A-F17 | medium | install.sh's target `.gitignore` block misses runtime state the hooks write, so it shows up in `git status` / `git add -A`: `.claude/state/`, `.claude/hooks/.state/` (read-dedupe, delegate-nudge, memory-first, batch-reads-nudge, context-budget-gate, review-risk.json), `.claude/runtime/` (loop-detect), `.claude/project-map.md`, `.claude/project-map.cache.json`, `.claude/session-receipt.json` (C tester only; not seen in the M run), `__pycache__/` | install.sh:1116-1128 (ENTRIES) | C:121, A:72, A:133, `C/r4/replay-f1.sh` | add the 7 entries; add a test that installs, runs each state-writing hook, and asserts `git status --porcelain` is empty | T, M |
| 8 | D-D2 | medium | `ck doctor` crashes with a traceback and no verdict on a wrong-typed (`[]`, `{"project":[]}`) or non-UTF-8 config/settings | src/claudekit/cli/main.py:804, 886 (only JSONDecodeError caught at :807, :895) | D:59-64, D:126 | also catch OSError/UnicodeDecodeError; isinstance(dict) guard; report a failing check | T, M |
| 9 | D-D1 | medium | `doctor --json` counts 3 "config.json: X not configured" warnings in `summary` but has no `checks[]` row for them; `--strict --json` can fail on warnings it does not list | main.py:889-892 (`warn` at :891) | D:53-58, D:125 | route through `check(name,"warn",...)` | T, M |
| 10 | D-D17 | medium | All 6 committed eval cassettes are STALE since c512f79e (#156) / 35619534 (#164); `run-evals.py --replay` exits 1 (0/6); CI step is `continue-on-error` so nothing notices | evals cassettes; ci.yml:335-338 | D:240-245, `D/r3/bisect.sh` | re-record; pytest comparing stored fingerprint to `fingerprint(defn)` | T, M |
| 11 | D-D16 (+D4, D15) | medium | prereg accepts NaN/Infinity thresholds; a NaN-threshold record makes every honest run NOT_CONFIRMED and fails its own `--prereg-verify` (SPEC_CHANGED); `--prereg-verify` accepts a NaN claimed value (0 flags) | scripts/evalprereg.py:45 (`_is_number`); evalprereg_eval.py:103-104, 125-127 | D:72-77, D:231-239, `D/r3/nan.sh` | `math.isfinite` in validate_spec; NaN-safe compare; `json.load(parse_constant=raise)` | T, M partial (SPEC_CHANGED on an unmodified report reproduced; NOT_CONFIRMED half inconclusive, stub grades 0.000) |
| 12 | D-D12 = C-N2 (+C-N1) | medium | review-risk `read_range` parses `git diff --name-status` without `-z`: non-ASCII paths arrive git-quoted (miss `*.md`, `.py` suffix checks; src-no-test silent), and a rename keeps only the new path (deleting `install.sh` via `git mv` rates medium, not high) | .claude/operations/scripts/review-risk.py:56-66 (call :60, `parts[-1]` :63, `-U0` diff :64-65); consumer src-no-test.py:46-47, 63-67 | C:110-111, C:179-180, D:149-154, `C/r4/probe-rr.sh`, `D/t156b.sh` | `--name-status -z`, NUL records, score both rename paths | T, M (D12) |
| 13 | C-F2 | medium | handoff_receipt `_git()` strips stdout, so the first `git status --porcelain` line loses its leading space and `line[3:]` cuts a char: pendingChanges `['ar.py', ...]` | src/claudekit/handoff_receipt.py:37-45 (slice :53) | C:67, `C/probe/hr1.sh` | `rstrip("\n")` or `-z` | T, M |
| 14 | C-F3 | medium | quarantine append_row with no trailing-newline check fuses two rows; `quarantine list` then reports "1 malformed line(s) skipped / no quarantine entries" | quarantine_store.py:49-51 | C:68, `C/probe/fl1.sh` | prefix `\n` when needed or use atomic_io.locked_update | T, M (function level: append_row + list) |
| 15 | E-N1 | medium (test hygiene) | `test_dispatch_refuses_a_planner_edit_end_to_end` runs dispatch with `CLAUDE_PROJECT_DIR=ROOT`; checkpoint-gate.sh then tags and `git stash create`s inside the checkout the suite runs from, and leaves `.claude/hooks/.state/agent-spend-agent-e2e.jsonl`. Mechanism is real; the 20 `ck-checkpoint/*` tags in the owner's claudekit checkout are NOT from it (they are normal per-branch session checkpoints, Dec 13-15) | tests/test_context_budget_gate.py:811-835; .claude/hooks/checkpoint-gate.sh:50-75 | E:118, E:173 | run with a tmp_path project copy | T, M |
| 16 | E-H1 (index.lock) | medium (test hygiene) | install.sh runs plain `git status` on its own checkout; 43 test files run install.sh from the live ROOT; a timeout/^C/xdist kill during that status leaves an empty `index.lock` (reproduced twice with SIGKILL) | install.sh:966; tests/test_install_receipts.py:234 | E:57-71, E:119, `E/lockdemo.py`, `E/lockkill.py` | `git --no-optional-locks`, or autouse `GIT_OPTIONAL_LOCKS=0` | T, M (mechanism: SIGKILLed git status leaves empty index.lock) |
| 17 | B-F5 | low-medium | retry-receipt-gate keyword regex blocks read-only briefs about retry code ("Review the retry logic in http.py") and misses inflections (retrying, rerun, re-run, try again) | .claude/hooks/retry-receipt-gate.py:30-35 | B:136, `B/tools/retry_probe.py` | stem match; skip "review/explain/read ... retry" shapes; document | T |
| 18 | D-D3 | low-medium | `fix_next: "ck update"` is attached to failures `ck update` does not fix (keeps locally modified broken config/profile; rc 1 on bad settings.json) | src/claudekit/cli/doctor_report.py:47-48; docs/cli.md:58 | D:65-71, D:127 | explicit hints or `ck update --force` | T |
| 19 | A-F15, A-F16 | low | brief-contract-gate: `scratchpad` has no word boundary ("scratchpadding" satisfies the cap line); headings inside a fenced code block count | .claude/hooks/brief-contract-gate.py:26, 43-45 | A:131-132, `A/tools/bl_probe.py` | `\bscratchpad\b`; strip fences before matching | T |
| 20 | A-F5 | low | dod-stop-gate catches only ValueError per line; a deeply nested JSON line raises RecursionError and the whole gate fails open | dod-stop-gate.py:121 | A:66, `A/tools/dod_big.py` | `except (ValueError, RecursionError)` | T, M |
| 21 | A-F2 | low | a failed/denied Edit counts as an edit (Stop blocks after a refused edit) | dod-stop-gate.py:68-76, 125 | A:60 | skip edits whose tool_result is in `failed` | T |
| 22 | A-F8 | low | `CK_NO_READ_DEDUPE=0` silences read-dedupe (any non-empty value) | read-dedupe.py:156 | A:70 | `== "1"` | T |
| 23 | A-F9 | low | read-dedupe false hints: Bash `sed -i` between reads is not an edit; failed reads count | read-dedupe.py | A:72 | count only successful reads; treat Bash writes conservatively | T |
| 24 | A-F10, A-F18, A-F25 | low | lock-free read-modify-write state in read-dedupe (7 of 8 parallel), loop-detect (9 of 12), memory-budget (11 of 12): lost updates only delay hints | read-dedupe.py:167-169; loop-detect.py:63-70; memory-budget.py:85-110 | A:74, A:134, A:150 | atomic_io.locked_update | T |
| 25 | A-F20 | low | batch-reads-nudge `shlex.split` over the whole command is superlinear (CPU 0.87 s at 100k, 2.33 s at 200k), so the 5 s PostToolUse timeout is reachable | batch-reads-nudge.py:66, 91 | A:142, `A/tools/cpu_scale.py` | cap input length before shlex | T |
| 26 | A-F22, F23, F26 | low | memory-budget: `CK_MEMORY_WARN_PCT=0`/negative warns on everything; `CK_MEMORY_BUDGET=OFF` does not disable; `--probe --memory-dir` with no value exits 0 silently | memory-budget.py:22, 152, 171 | A:147-151, `A/tools/mb_probe.py` | clamp 1..100; `.lower()`; validate argv | T |
| 27 | C-F5 | low | `task-checkpoint list --max -1` drops the oldest open task; `--max 0` prints nothing | task-checkpoint.py | C:70, `C/probe/tc1.sh` | argparse type >= 1 | T |
| 28 | C-F9 | low | tri_state: jest `Test Suites: 1 failed` + `Tests: 3 passed`, rc 1 -> "unmeasured / non-test gate failed" instead of fail | tri_state_outcome | C:73, `C/probe/ts2.py` | parse the suite line | T |
| 29 | C-F11, C-N4, C-N9 | low | tracebacks instead of clean errors: `quarantine list --today notadate` (flake_triage.py:163); review-risk `lens` on a state whose `budget` is not a dict (review-risk.py:208, AttributeError, header promises 0/2); fleet-private.json `{bad`/`["x"]` crash at import and `{"r":"python"}` -> KeyError 'p' (fleet_sync_config.py:30, fleet_sync_carry.py:45) | as listed | C:74, C:181, C:193-194, `C/r5/probe-n4.sh`, `C/r5/probe-n9.py` | validate inputs, exit 2 with a message | T |
| 30 | C-N3, C-N5 | low | review-risk: bare `Files:` line (bullets below) -> empty list -> "RISK: low" rc 0 (review-risk.py:76-82); state path falls back to cwd when CLAUDE_PROJECT_DIR is unset, so `lens` from a subdir prints a lens instead of NO-LENS and creates a stray `.state` (:134) | review-risk.py | C:112, C:114, `C/r4/probe-rr3.sh` | parse following bullets; resolve repo root via `git rev-parse --show-toplevel` | T |
| 31 | C-IC-a | low | instruction_conflicts rule IC-06 "(don't\|do not) run tests" can never fire: the _PROHIBITION prefilter skips lines containing "do not" | instruction_conflicts.py | C:76, `C/r3/probe3-ic.py` | reorder prefilter | T |
| 32 | D-D6, D-D7, D-D18 | low | eval CLI: `--k > --trials` clamps in pass@k but not pass^k; `run-evals.py --only` as last arg -> IndexError; `--replay` silently ignores `--trials/--k` and `--replay --json` emits empty evals | scripts/evalgrade.py:18-32; run-evals.py:~138, ~200-215 | D:82-89, D:246-249 | validate once in main(); reject trials/k with replay | T |
| 33 | D-D13 | low | `.claude/plans/INDEX.md` is tracked although `.gitignore:25` ignores it and its header says never commit it; running the generator dirties a tracked file | .gitignore:25 | D:155-159 | `git rm --cached` | T |
| 34 | E-F1 | low | session-model.py whitespace-splits `ps -o args=`, so a quoted arg containing `--model x` is read as the model | .claude/hooks/session-model.py:37-43 | E:176, `E/canary122.py` | read argv via `sysctl KERN_PROCARGS2` or only trust the claude binary's own flags | T |
| 35 | E-L1 | low | security.yml concurrency group for pushes is per-ref with no sha, so back-to-back pushes to main can skip a commit's scan (the #104 problem ci.yml fixed) | .github/workflows/security.yml:16-18 | E:121 | add the `github.sha` term + test | T |
| 36 | E-F6 | low (hygiene) | dispatch tests append BLOCK lines to the live `.claude/hooks/hooks.log` | tests/test_context_budget_gate.py:1010-1034 | E:174 | LOG_FILE under tmp_path | T |
| 37 | A-F13 | low | settings.json post-edit-diagnostics entry has no `${CLAUDE_PROJECT_DIR:-...}` fallback | .claude/settings.json | A:78 | add the fallback | read (see Suspected) |

## 2. Test gaps (surviving mutants and unpinned behaviour)

| ID | Sev | What survives | Where | Fix |
|---|---|---|---|---|
| B-G1 | medium | `git branch -D -r feat` skip: mutant M17 -> 3979 passed across the whole suite; without the skip it false-blocks | .claude/hooks/git_state_victims.py:58 | test `git branch -D -r feat` / `--remotes` rc 0 |
| A-D2 + B-BC5 | medium | dropping `Task` from AGENT_TOOLS (dod-stop-gate) and GATED (brief-contract-gate) stays green: a subagent spawned via `Task` silently stops counting / being gated | dod-stop-gate.py, brief-contract-gate.py | one parametrized test over Agent and Task |
| C-N12 (M16) | medium | task-checkpoint symlink guard removable: a dangling `tasks/evil.json -> outside/x` then creates a file outside the store; 964 tests pass | task-checkpoint.py:58 | symlink-escape test |
| C-N11 (SS2) | medium | session-start scanner gate removable: a hostile task step ("ignore all previous instructions...") gets printed; 710 tests pass | session-start.sh:397-398 | injection test through session-start |
| E-G1 | medium | three ci.yml `exit 1` guards (SHA-pin etc.) flip to `exit 0` with tests green; test_ci_job_layout pins one line per step | ci.yml:266, 296, 308 | execute step bodies against a planted bad fixture |
| D-D11 | medium | `_disambiguate` id-collision suffix removable (15 passed); no install produces a collision | src/claudekit/cli/doctor_report.py:74-82 | unit test with two same-slug checks |
| C-H1..H4 | low-medium | handoff_receipt schema-version check, item cap (2 sites), rename parsing all removable (175 passed) | handoff_receipt.py:52, 58, 114, 137 | unit tests |
| C-FS1 | low | fleet_sync_carry ambiguous-anchor refusal removable (342 passed) | fleet_sync_carry.py:65 | test with two anchors |
| C-M22 | low | failure-classify 200 KiB read cap x10 stays green | failure-classify.py:31 | test with a >200 KiB log |
| A-D3, D11, LD5, BC3, MB2, MB3, MB4 | low | dod VERIFIER_AGENTS `code-reviewer`, LINT_RUN `eslint`, loop-detect sort_keys, brief-gate scratchpad alternative, memory-budget 80% boundary, KEEP_SESSIONS cap, byte-growth clause | A:172-210 table | one test each |
| A-D5, A-MB6 | note | D5 (read_tail fragment drop) is near-equivalent; MB6 (uid check) cannot be pinned without a second uid. Not counted as plain gaps | A table | none / document |
| E-M129a | low | test_concurrency_guard minimal/strict/unset/hatch tests pass without the env they claim to set | tests/test_concurrency_guard.py | assert env reached the hook |
| E-T5 | low | conftest PYTHONPATH guard only mutation-proof when PYTHONPATH is unset in the caller | tests/test_conftest_src_path.py:14 | `monkeypatch.delenv` in a subprocess |
| E-F3 | low-medium | test_install_signals inherits SIG_IGN when the runner is backgrounded, so the INT case misbehaves (foreground: 3 passed in 13.7-15.8 s, under the 30 s limit; the timeout lead is closed as not reproduced) | tests/test_install_signals.py:66-90 | reset SIGINT to SIG_DFL in `preexec_fn` |
| A-F14 | medium | #152 latency gate measures a NoSuchTool payload (dispatcher only); per-tool PreToolUse cost is not gated, and the 1500 ms ceiling is ~5x the baseline | tests/hook_latency_probe.py:23-26 | gate Bash and Edit payloads too (numbers: Suspected) |
| B-F7 | low | gate-proven-red finds blocking hooks by a source regex; a `deny()`-only hook escapes, a comment "exit 2" matches | tests/gate_red_proof.py:19, 33-36 | use the registry tier |
| A-F3, F4 | medium/low | dod-stop-gate misses `make test`, `dotnet test`, `bundle exec rspec`, `npm t`, configured `test_cmd`; CODE_EXT case-sensitive, misses .php .kts .vue .dart ... | dod-stop-gate.py:31, 35-41 | accept configured test_cmd; lower-case suffix |
| B-F3, E2, E3, E4, E5 | low | credential subcommands miss subtree/archive/bundle; entropy skips lines >2000 chars, quoted non-ASCII paths, values with symbols; `.entropy-allow` dir prefixes and gitleaks commit-form ignored | git_checks.py:50-52; entropy.py:44, 49-54, 158-163, 187-198 | see B:133-155 |
| B-V1 | low (not in documented scope: rules cover force push to main and local `git branch -D main` only; an unaddressed gap, M reproduced) | `git push origin --delete main` / `:main` / `-d master` allowed; only force push to main is a row | src/claudekit/security/command_rules.py:108-110 | add a delete-main row if in scope |
| C-N7, C-IC-b, C-F6, C-F8, C-F10 | low | project-map maps untracked node_modules/venv in git mode; non-UTF-8 SKILL.md and commands/*.md never scanned for conflicts; task-checkpoint accepts steps on finished tasks / duplicate ids / `disk:-5`; `-m claudekit.handoff_receipt` needs the pip package; tri-state lacks mocha/rspec/TAP parsers (known-open) | C:72-77, C:115 | per item |
| D-D5, D-D20 | low | prereg sample_size unbounded; atomic_io lock file is a predictable shared temp name (symlink or foreign file there -> OSError) | evalprereg.py; atomic_io.py:76-81 | cap; per-uid lock dir |

## 3. Enhancements

- A-F6 Bash-made edits invisible to dod-stop-gate and read-dedupe. A-F7 read-dedupe ignores `ECC_HOOK_PROFILE`, so `ck profile` cannot describe it. A-F12 read-dedupe state never pruned, `_safe()` collides ids. A-F19 loop-detect advises once per key. A-F28 `stop_hook_active` truthiness ("false" string counts).
- B-F4 (by design per header comment) credential refusal fires on prose in commit messages / quoted heredocs. B-F9 concurrency-guard.py 2001 lines. B-F10 stale header comment git_checks.py:46-47.
- C-F7 session-start drops task lines silently when the scanner trips; add a WARN. C-N6 review-risk KEYWORDS fire on prose (review-risk.py:32). C-N10 build-changelog: case-sensitive section titles, blank line in indented fence rejected.
- D-D10 (M: mechanism reproduced with a live unrelated pid in the lock) a stale lock whose pid is reused is a permanent refuse (install.sh:~180-182). D-D8 (M reproduced) install.sh traps ERR/INT/TERM only: SIGQUIT leaves `.claude.install.lock` + staging (next install sweeps). D-D9 (M reproduced) refuse message names the dead lock pid, not the takeover holder (install.sh:~214-217). D-D14 `--release` replaces a read-only/symlinked CHANGELOG.md. D-D13b ce-* plans stay "open" without a Plan-Id trailer.
- E-C1 + C-N10(c) + E-C2 build-changelog: NUL byte accepted and written on `--release`; nonexistent `--root` rc 0. E-F2 `ck decide match` takes one word only. E-D1..D5 stale docs: docs/HOOKS.md:148 (retry gate "unwired"), dod-stop-gate.py:14 + .ai/BACKLOG.md:38 ("unwired"), hooks/README.md:182 ("no dispatch row"), ce-docs-round2.md CI watch loop claim, plan-ce-known-red.md:25 line cite.

## 4. Known (open items already on record, re-observed)

- B-F6 `git update-ref refs/heads/feat main` plain move and `git push origin :feat` / `--delete feat` not covered (documented residual in git_state_victims.py:18-19); also reflog expire, gc --prune=now, filter-branch.
- No per-handler timeout in dispatch.sh; Stop and PreToolUse entries have no `timeout`.
- memory-budget INDEX_CUT_LINES 199-vs-200 still marked UNVERIFIED (200 lines = "Not yet truncated").
- Eval prereg is not tamper-proof (documented); tri-state mocha/rspec/TAP parsers (follow-up).
- Takeover-mutex `.claude.install.lock.takeover` leftover: not reproduced in cases E/F, stays by design in G.

## 5. Suspected (no settled repro)

- All latency numbers: recorded at load average 200-500 (A:154-170 dispatch latency, B:178-182 3-10x the 1500 ms ceiling, C timings, E T3d 221 s). Re-measure on an idle machine before judging.
- A-F21 post-tool-use.sh 8.4 s on an 8 MB payload vs a 5 s timeout (wall time only). What an expired PostToolUse timeout does inside Claude Code (not executable here).
- A-F13 settings.json fallback (read only). Sidechain/subagent tool calls counted in the parent's receipts and read-dedupe (synthetic record only). Installer "60 hooks" vs docs "56".
- D: `ck doctor --strict` fails on every fresh standard install (3 unconfigured *_cmd warnings + optional jsonschema). GNU find `-mmin +0`.
- Stale index.lock from checkpoint-gate's `git stash create` under `perl alarm 5`.
- C: flake_triage timeout leaves grandchildren (no ps check); failure-classify reads the whole file before the tail slice.
- B: hook log written to `<cwd>/.claude/hooks/hooks.log` when cwd != project.

## 6. Not tested

- #121 conftest `CLAUDE_PROJECT_DIR` mutation (planned, not run). #133 live-file mutation canary. #131 sweep-failure branch.
- #106/#114 wiring/fail-closed inventory beyond the green suite. #127 adapt: CRLF / non-UTF-8 / symlink inputs.
- Whole `fleet-sync.py` run against the real fleet (a fake fleet run is in main/replay.md).
- A: real Claude Code behaviour (timeout kills, sidechain transcript layout, `ck profile` output for read-dedupe), Windows/bash-3.2 paths.
- B: command-guard `claudekit` PATH branch mutation; two hooks racing on git state; `ck-allow-entropy`/`.gitleaksignore` inside a real `git commit`.
- E: install_signals with a backgrounded runner beyond F3; F5 with TMPDIR redirected; security.yml/ci.yml mutation beyond the T3 family; #158/#160/#165 docs beyond D1-D5.
- Not assigned to any area: #123, #136, #170.

## 7. Dropped (did not reproduce or not a defect)

- A: N2 Windows plan path (cosmetic). B-F8 super-linear validator rows (CPU-time is linear; round-1 was load). B round-1 "command-guard under strict reaches the real checkout" (env artefact). C-F13 (test-only env), C review-risk lock-free RMW (6/6), atomic write through a symlink (correct). D `A.md` changelog case artefact, `-mmin +0` mutant (equivalent on macOS). E trace2 write-looking git calls (exit-129 usage output), T3d ruff-not-found, gen-kit-history `--check` in a 1-commit copy.
- Earlier claim of leaked `ck-checkpoint/*` tags in the claudekit checkout: retracted (by-design checkpoints).

## 8. Added after the main replay (M = reproduced on the untouched copy)

- E-F4 gap, low: the raw-bidi guard (tests/test_project_map_bidi.py:8-11) reads one file while security.yml:40 runs bandit on `.claude/operations/scripts/ src/`; a raw U+202E in another scanned file passes. M.
- E-F5 hygiene, low: tests/test_concurrency_guard.py:661-666 `_default_cwd` leaves a `cg-scratch-*` temp git repo per pytest process. M.
- Main replay: 28 rows, 0 NOT reproduced. Full table and probes: `audit-ce-evidence/main/replay.md`, `audit-ce-evidence/main/probes/`.
