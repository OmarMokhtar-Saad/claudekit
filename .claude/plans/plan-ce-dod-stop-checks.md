# Implementation Plan: ce-dod-stop-checks - independent-review, delivery-status and learning-loop checks at the Stop hook

Tier: 3

Files: `.claude/plans/plan-ce-dod-stop-checks.md`, `.claude/hooks/dod-stop-gate.py`, `.claude/hooks/dod_checks.py`, `.claude/hooks/dod_cmd.py`, `.claude/hooks/README.md`, `tests/_dod_stop_fixtures.py`, `tests/test_dod_stop_gate_config.py`, `tests/test_hook_inventory.py`, `tests/test_dod_stop_gate.py`, `tests/test_dod_stop_gate_review.py`, `tests/test_dod_stop_gate_delivery.py`, `tests/test_dod_stop_gate_aggregate.py`, `tests/test_dod_stop_gate_learning.py`, `changelog.d/ce-dod-stop-checks.md`, `.ai/BACKLOG.md`, `.ai/SESSION_STATE.md`, `.ai/CHANGELOG_AI.md`

(Why a new plan name: `.claude/plans/plan-ce-dod-stop.md` already exists in this tree as the approved plan for PR #154; overwriting it would break its recorded approval. Not touched: `.claude/settings.json` (owner-only), `.claude/hooks/dispatch-registry.json`, `src/`, `.claude/profiles/*`, `.claude/operations/scripts`, `.claude/agents`, `.claude/skills`, `evals`.)

## Status / next step
- **Status:** rev 2 (round-1 REVISE 86 fixed: systemMessage output channel, hot-context rule, message template, `evaluate` contract, `learning_routed` pinned to `reflection.py`, fixture shapes, `git -C`, RED-first test marks). Owner decisions D1-D6 are CLOSED (see end); searches are done (see end).
- **Next step:** Step 1.
- **Step map:** 1 `dod_cmd.py` public segment helper (:29-32); 2 new `dod_checks.py`; 3 `dod-stop-gate.py` import (:26), `_scan` (:147-180), `decide` (:183-226), `main` (:244-254); 4 fixtures (:68-77, :85-95) + two copy lists; 5 three new test files + one changed assertion in `test_dod_stop_gate.py:131-135`; 6 README (:166-186); 7 changelog + `.ai` notes; 8 verify.
- **Blocked verdict: NOT BLOCKED** for review and delivery; learning-loop is **partly pre-built but dead in production** (finding 4). See Phase 0.

## Agreed rules checked
`ck decide match`, `review-record.py rejections search dod stop` and `knowledge-ledger.py search dod` were run by the main session (results under "Search results" at the end). The relevant prior lesson is `agent-memory-learning`: a helper reached across a line break escaped `_is_helper_module` and inflated the hook count. This plan imports the new helper on ONE line (`import dod_checks  # noqa: E402`, the same shape as `dod-stop-gate.py:26`) and Step 8 runs `gen-docs.py --check` to prove the count is unchanged.
Injected global rules: **G-040** observed (no file over ~300 lines: `dod-stop-gate.py` 257 -> <=290, new `dod_checks.py` <=170, `dod_cmd.py` 227 -> ~233; three test files each <200; no module-level mutable state, injected deps; one helper `mode()` for the three repeated mode lookups). **G-036** n/a. G-041, G-042, G-034 n/a. **G-010** (no block on the costliest turn) observed: every new verdict downgrades to the existing advisory when context is hot. No active rule is contradicted.

## Phase 0: design precheck
Ownership/data model: `dod-stop-gate.py` stays a pure function of the Stop payload plus the main-session transcript (`transcript_path`), exactly as PR #154 built it. New facts are derived from the same `tool_use` stream: a reviewer spawn (`Agent|Task` with `subagent_type` `code-reviewer|reviewer`), delivery events (`git commit`, `git push`, `gh pr create` as a real command word in a Bash segment) and, for learning, one read of the session's reflection ledger. The value sits in `dod-stop-gate.py` + a new sibling `dod_checks.py` + their tests; the model covers every file in `Files:`.

Is it still blocked on "durable typed event log + single hook dispatcher" (BACKLOG.md:30-32, RESEARCH.md:35)? Findings, each read in this worktree at 78c7aa10:
1. The event log exists (`src/claudekit/enforcement/eventlog.py`) but no review, delivery or verification kind exists and nothing at Stop writes it; only `team-event-log.py`/`team-session-start.py`/`lib.sh` reference it (grep). `plan-ce-dod-stop.md:21` recorded the same in v1.
2. The dispatcher exists (`dispatch.sh`, `dispatch-registry.json`) but routes **PreToolUse only** (`dispatch-registry.json:49` `"blocking_events": ["PreToolUse"]`); every Stop hook is a direct entry in `settings.json:317-399`, including `dod-stop-gate.py` at :386. So the dispatcher is not the discriminator and a Stop gate does not need it.
3. Review verdicts have a durable store (`review-record.py` `record-code-review`, `cmd_record_code_review` :1439-1468, sidecar `<slug>.post.jsonl`) but it is keyed by a plan file and written only when the user asks for a review; a session with no plan has no row. Not a usable per-session receipt.
4. **Learning loop is already mechanical but inert.** `reflection-gate.py:576-594` (`handle_stop`) blocks once on `reflection.duty_summary`, which includes `reflection.learning_loop_pending` (`reflection.py:993-1010`: "mutated or delivered, and no `reflection-receipt` with a `durableDisposition`"). Its only input is `reflection.record_activity` (`reflection.py:880`), called solely from `reflection-gate.py:373-379` on PostToolUse. `settings.json` has no PostToolUse reflection-gate entry (reflection-gate appears at :256, :377, :406, :417 = SessionStart, Stop, PostToolUseFailure, SubagentStop), and the registry marks it `docs_only` "deliberately unwired" (`dispatch-registry.json:51`, whose cited lines SESSION_STATE.md:107-109 / CHANGELOG.md:384 do not discuss it: stale reason). So `learning_loop_pending` is always False live. This plan does NOT add a second block for it by default.

Verdict: review and delivery can be built now from the transcript. Learning can read the real ledger receipt (`reflection.entries`, a durable per-session record that exists) but the "work happened" half comes from the transcript, not from the dead PostToolUse path. Nothing here invents infrastructure.

## Overview
Add three checks to the one existing Stop gate and make the gate report ALL failing checks in ONE message (`stop_hook_active` allows a single interruption, so a first-failure return would hide the others). Verification-after-edit stays a hard block exactly as today. Each new check has a mode `off|warn|block` read from env (`CK_DOD_REVIEW`, `CK_DOD_DELIVERY`, `CK_DOD_LEARNING`); defaults are warn/warn/off, so a default install gains no new way to trap a session. Everything inherits the existing fail-open envelope (internal error, unreadable transcript, 5 s deadline, `stop_hook_active`, `minimal` profile, hot context).

### Definitions (each is an Open owner decision, recommended pick shown)
- **Review owed** only when a push or PR-create ran after the last code edit (the review floor is "before it merges", `.ai/TOKEN_MODEL_POLICY.md:54`, not per Stop). **Review done** = an `Agent|Task` call with `subagent_type` `code-reviewer` or `reviewer` AFTER the last edit whose tool_result is not an error. A `verifier` call does not count (it is verification, already a receipt). No verdict text is parsed.
- **Delivery stale** = a `git commit|push` or `gh pr create` ran earlier in the session AND a code edit came after the last such event (delivered state != final state). Edits with no delivery event at all stay silent: the owner may not have asked for a commit (CLAUDE.md "Only commit when the DoD gate passes", releases are owner-gated).
- **Learning owed** = code edits exist AND the session's reflection ledger has no `reflection-receipt` with a valid `durableDisposition` (same predicate as `reflection.py:1005-1010`). Needs `session_id` in the payload and a trusted ledger dir; anything else = unknown = silent.

### Rejected alternatives
- **New persisted receipt kinds in the event log** (`review_receipt`, `delivery_receipt`): no writer exists at Stop, PostToolUse dispatch is not wired, and adding one is exactly the infrastructure the Stop-and-ask clause forbids inventing; the transcript already holds the same facts.
- **A second Stop entry / second hook file**: `settings.json` edits are owner-only, and two hooks would each block once on the same stop and race.
- **Port ChaosEngine `guard.py` wholesale** (~470 lines): breaks the 300-line cap; only the idea is reused.
- **`git status` / `git log` subprocess at Stop** for delivery: unbounded I/O in a fail-open gate, and a dirty tree is legitimate when no commit was asked for.
- **Parse the reviewer's verdict (APPROVE/REJECT) from the tool_result**: spoofable prose; `review-record.py` already owns verdicts.
- **Call `reflection.record_activity` from the Stop hook** to revive the learning duty: a Stop hook mutating another hook's state, with undefined ordering against the parallel `reflection-gate.py --event Stop`.
- **Wire PostToolUse reflection-gate** (the real fix for the dead learning duty): owner-only settings edit and the original "deliberately unwired" reason is unverified; surfaced as decision D4, not done here.

## Scope
In: the files in `Files:`. Out: `settings.json`, dispatch registry, `src/claudekit/profiles.py` (no profile coupling: the new modes are env-only so `profiles.GUARDED_HOOKS` behaviour tests at `profiles.py:548-558` are unaffected), `reflection*.py` (read only), any change to what counts as a verification receipt.

## Prerequisites
Worktree `claudekit-ce-dod-stop`, branch `feat/ce-dod-stop` from origin/main 78c7aa10. Plan reviewed and APPROVED before any edit (plan-gate). Owner answers D1-D6 (defaults below apply if the owner says "your picks").

## Implementation Steps

### Step 1 - `.claude/hooks/dod_cmd.py`
- **Action:** add a public `command_words(command)` right after `_segments` (:29-32): `return [command_word_rest(seg) for seg, _ in _segments(command)]`. Quoted text is already blanked by `blank_quotes` inside `_segments`, so `echo "git push"` yields the word `echo`.
- **Done when:** a unit assertion in Step 5 shows `command_words('echo "git push"; git push origin x')` has exactly one entry starting with `git push`. File stays <=235 lines.

### Step 2 - new `.claude/hooks/dod_checks.py` (<=170 lines, pure functions, stdlib, py3.9)
Contents, one concern each. No module-level mutable state (tuples, compiled regexes and str constants only).
- Constants:
  - `REVIEW_AGENTS = ("code-reviewer", "reviewer")` with the comment `# Narrower than dod-stop-gate VERIFIER_AGENTS on purpose: a verifier run is a verification receipt there, but it is not an independent code review.`
  - `AGENT_TOOLS = ("Agent", "Task")` (current Claude Code name is `Agent`; old transcripts say `Task`; same tuple as `dod-stop-gate.py:33`). The spawn's `input.subagent_type` is the agent name.
  - `_GIT = r"git\s+(?:-[Cc]\s+\S+\s+)*"` (so `git -C <dir> push` and `git -c k=v commit` count; `blank_quotes` turns a quoted dir into `""`, which `\S+` matches).
  - `DELIVERY = re.compile(r"^(?:" + _GIT + r"(?:commit|push)\b|gh\s+pr\s+create\b)")`; `PUSHING = re.compile(r"^(?:" + _GIT + r"push\b|gh\s+pr\s+create\b)")`.
  - Finding texts (exact, also asserted by tests):
    - `REVIEW_MSG = "review: a push or PR was made after the last code edit and no code-reviewer/reviewer subagent ran after that edit"`
    - `DELIVERY_MSG = "delivery: code was edited after the last commit/push/PR, so the delivered state is stale"`
    - `LEARNING_MSG = "learning: code was edited and this session's reflection ledger has no reflection-receipt with a durableDisposition"`
- `event_kind(name: object, tool_input: object) -> Optional[str]` -> `"review"`, `"push"`, `"commit"` or None. Non-dict `tool_input` -> None. Bash: for each entry of `dod_cmd.command_words(tool_input.get("command"))` (non-str command -> None): `PUSHING` match -> `"push"`, else `DELIVERY` match -> `"commit"`; a command with both returns `"push"` (the later, stronger event). `AGENT_TOOLS`: `tool_input.get("subagent_type") in REVIEW_AGENTS` -> `"review"`.
- `mode(env: Mapping[str, str], key: str, default: str) -> str`: `env.get(key, "").strip().lower()` if it is one of `off|warn|block`, else `default` (a typo like `blokc` can never turn a check into a block). The ONE helper used for all three checks.
- `learning_routed(session_id: object, load_reflection: Callable[[], Any], getuid: Callable[[], int] = os.getuid) -> Optional[bool]`. True = a routed receipt exists; False = no receipt (learning owed); None = unknown (silent). Body, all inside one `try/except Exception: return None`:
  1. `not isinstance(session_id, str) or not session_id.strip()` -> None (same test as `reflection.valid_session`, `reflection.py:427-428`).
  2. `ref = load_reflection()`; None -> None.
  3. `not ref.ledger_dir_trusted()` -> None (`reflection.py:315-332`; NOTE an explicit `CLAUDEKIT_REFLECTION_DIR` is always trusted there, `:327-328`, so tests cannot make the root untrusted via mode bits; the trust tests below use the file checks in 4).
  4. `path = ref.ledger_path(session_id)` (`:378-379`). `path.is_symlink()` -> None. If `path.exists()` and `path.stat().st_uid != getuid()` -> None (a foreign-owned ledger is not this user's history). If not `path.exists()` -> False (no receipt was ever written; the dead PostToolUse path means the file may never exist, and the duty is still owed).
  5. `rows = ref.entries(session_id)` (`:452-470`, rows are dicts; a corrupt line is skipped there). Return `any(r.get("kind") == "reflection-receipt" and r.get("durableDisposition") in ref.DISPOSITIONS for r in rows)` (predicate of `:1005-1008`, `DISPOSITIONS` at `:87`).
  The gate's loader (Step 3) imports `reflection.py` from the hooks dir by path, the `_context_at_warn_line` idiom (`dod-stop-gate.py:229-241`); it is only called when `CK_DOD_LEARNING` is not `off`, so the default path does no extra import or I/O.
- `evaluate(edits, events, failed, env, session_id, load_reflection) -> Tuple[List[str], List[str]]` returning `(blocks, warns)`:
  - `edits`: list of `(seq: float, path: str, ident: Optional[str])`, already failed-filtered by `decide` (`dod-stop-gate.py:204`). Empty -> `([], [])` (decide never calls it empty, but the function is total).
  - `events`: list of `(seq: float, kind: str, ident: Optional[str])` in record order; `failed`: set of tool_use ids. Events whose ident is in `failed` are dropped first (a failed push is not delivery).
  - `last_edit = edits[-1][0]`. "After" is strict `>` everywhere; an edit and a delivery in one Bash command get `seq` and `seq + 0.5` (Step 3), so the delivery is after. Equal seq cannot happen across records.
  - Review finding: some `push` event with seq > last_edit AND no `review` event with seq > last_edit.
  - Delivery finding: some `commit|push` event with seq < last_edit AND none with seq > last_edit.
  - Learning finding: mode is not `off` AND `learning_routed(...) is False`.
  - Order is fixed: review, delivery, learning. Each finding goes to `blocks` for mode `block`, `warns` for `warn`, nowhere for `off`. Defaults: review `warn`, delivery `warn`, learning `off`.
- **Done when:** no top-level mutable state, no I/O except through the injected loader, every public function exercised by Step 5.

### Step 3 - `.claude/hooks/dod-stop-gate.py`
Edit sites (all verified at 78c7aa10):
- :26 `import dod_cmd  # noqa: E402`: add one line below, `import dod_checks  # noqa: E402` (single line, so `gen-docs.py _is_helper_module` classifies it as a helper).
- `_scan` :147-180: in the `tool_use` branch, after the edit/receipt logic at :168-177, add `event = dod_checks.event_kind(name, tool_input)` and, when set, `events.append((seq + 0.5 if wp else seq, event, ident))` (`wp` is None for non-Bash tools; same half-step ordering the receipts use at :177 so `sed -i x.py && git commit` orders edit then commit). For a non-Bash tool `wp` is unset on the edit branch: compute `event` only in the `else` branch (an Edit/Write is never an event). Initialise `events = []` at :152; return `edits, receipts, failed, events` at :180; update the docstring :148-150.
- New `_load_reflection()` beside `_context_at_warn_line`: importlib by path of `Path(__file__).resolve().parent / "reflection.py"`, module name `_ck_reflection`; returns the module or None; never raises.
- `decide` :183-226, still returns `(exit_code, message)` (the mutant tests call it directly, `test_dod_stop_gate_mutants.py:94,102`): unpack four values at :199-204 (the `not scanned[0]` fail-open at :202 is unchanged). Compute `verify_msg` = the existing verification sentence (text unchanged, :221-225) or None. Then `blocks, warns = dod_checks.evaluate(edits, events, failed, env, payload.get("session_id"), _load_reflection)` inside its own `try/except Exception: blocks, warns = [], []` (a broken new check must never change the verdict). Compose, exact templates:
  1. `verify_msg or blocks`, context hot (`context_hot(path)`, M7, G-010): `return 0, ADVISORY + "".join("; " + f for f in blocks + warns)`. An opt-in `block` mode is therefore best-effort: it never blocks a hot-context stop.
  2. `verify_msg`: `return 2, verify_msg + "".join("\n- " + b for b in blocks) + ("\nAlso (warning): " + "; ".join(warns) if warns else "")`.
  3. `blocks` only: `return 2, "dod-stop-gate: " + "; ".join(blocks) + ". Fix it, or say why not and stop again - this blocks once." + (same warnings tail)`.
  4. `warns` only: `return 0, "dod-stop-gate (advisory): " + "; ".join(warns)`.
  5. Otherwise `return 0, ""`.
- `main` :244-254, output channel (Claude Code hooks docs, code.claude.com/docs/en/hooks: stderr of an exit-0 hook is never shown; `{"systemMessage": ...}` on stdout is shown to the user as a warning; exit 2 feeds stderr to Claude and blocks the stop): code 2 -> message on stderr (unchanged); code 0 with a message -> `sys.stdout.write(json.dumps({"systemMessage": message}) + "\n")` and nothing on stderr. This also fixes the existing ADVISORY path, which wrote to stderr on exit 0 and was invisible.
- **Done when:** file <=290 lines; existing tests `test_dod_stop_gate*.py` and `test_dod_stop_gate_mutants*.py` pass with ONE intended change: `test_dod_stop_gate.py:131-135` (c12) now reads the advisory from stdout JSON. Existing fixtures send only `{"transcript_path": ...}`, so learning is unknown and silent, and contain no push/commit, so no new line can appear.

### Step 4 - shared test plumbing
- `tests/_dod_stop_fixtures.py`:
  - `mutant_hook` (:85-95): also `shutil.copy(HOOKS / "dod_checks.py", directory)` and `shutil.copy(HOOKS / "reflection.py", directory)` next to :90 (otherwise every mutant dies on import).
  - `run_hook` (:68-77) keeps returning `(returncode, stderr)` and gains `extra_env=None` (merged into `env` after the pins; the three `CK_DOD_*` vars and `CLAUDEKIT_REFLECTION_DIR` are popped from the inherited env first so the developer's shell cannot leak in). New `run_hook_io(...)`, same args, returns `(returncode, stdout, stderr)`. New `system_message(stdout) -> str`: `json.loads(stdout)["systemMessage"]` if stdout is non-empty, else `""`.
  - `agent(tool_id="a1", subagent_type="code-reviewer", name="Agent")` -> `use(tool_id, name, subagent_type=subagent_type, description="d", prompt="p")` next to `bash` (:41).
  - `stop_payload(path, **kw)` -> `dict({"transcript_path": path}, **kw)` (tests pass `session_id="s1"`, `stop_hook_active=True`).
- `tests/test_dod_stop_gate_config.py:15`: add `"dod_checks.py"`, `"reflection.py"` to the copied names tuple.
- `tests/test_hook_inventory.py:26-30`: add `"dod_checks.py"` to `HELPER` with comment `# imported by dod-stop-gate.py`.
- `tests/test_dod_stop_gate.py:131-135` (c12): use `run_hook_io`; assert `code == 0`, `err == ""`, `"downgraded to advisory" in system_message(out)`.
- **Done when:** `pytest tests/test_hook_inventory.py tests/test_dod_stop_gate_config.py tests/test_dod_stop_gate.py -q` green.

### Step 5 - tests (behavioral: run the hook as a subprocess; force `ECC_HOOK_PROFILE=standard` explicitly, `minimal` where stated)
Each file <200 lines, shared setup only from `_dod_stop_fixtures.py`. Base transcript `T` = `edit()`, `bash("pytest -q","b1")`, `result("b1")` (verification green), then the listed lines. Assertions check exit code AND text (the exact `*_MSG` constants, read from `dod_checks`). **RED** marks tests that must fail on the pre-change hook (Step 3 reverted); the others are guards that pass before and after.
- `tests/test_dod_stop_gate_review.py`:
  - RED: `T` + `git push` ok + no reviewer -> rc 0, stderr "", `REVIEW_MSG in system_message(out)`.
  - RED: same with `CK_DOD_REVIEW=block` -> rc 2, `REVIEW_MSG in err`, `"blocks once" in err`.
  - RED: `git -C /x push` and `cd x && git push` each count (rc 2 under block).
  - Guards: reviewer (`agent(...)`, both `Agent` and `Task` names, both subagent types) after the push -> rc 0, out ""; reviewer BEFORE the last edit -> still owed (RED); `verifier` instead of reviewer -> still owed (RED); no push -> silent even under block; `echo "git push"` and a quoted heredoc body containing `git push` -> silent under block; failed push (`is_error=True`) -> silent under block; `CK_DOD_REVIEW=blokc` -> rc 0 with warning (default warn, never block); `stop_hook_active` -> rc 0 silent; `minimal` -> rc 0 silent; `off` -> silent.
  - Mutants via `mutant_hook` are on the hook only; mutants of `dod_checks.py` are done by copying it with one replacement into the mutant dir after `mutant_hook` (a 3-line helper in this file). Each mutant must flip a named test: drop the `failed` filter (the failed-push guard turns rc 2 under block); replace the `PUSHING` pattern with `r"(?!)"` (the push test turns silent); change the review rule's "review after last edit" to "any review" (the reviewer-before-edit test turns clean).
- `tests/test_dod_stop_gate_delivery.py`:
  - RED: commit then edit (then green tests) -> rc 0, `DELIVERY_MSG in system_message(out)`; `CK_DOD_DELIVERY=block` -> rc 2 with `DELIVERY_MSG in err`; `gh pr create` then edit counts.
  - Guards: edit then commit -> silent; `sed -i s/a/b/ a.py && git commit -m m` in one command -> silent (half-step); no delivery at all -> silent; `off` -> silent.
  - Unit: `command_words('echo "git push"; git push origin x')` has exactly one entry starting with `git push`; `event_kind("Bash", {"command": "git -C d push"}) == "push"`; `event_kind("Bash", {"command": "git commit -m 'git push'"}) == "commit"`; `event_kind("Agent", {"subagent_type": "verifier"}) is None`.
- `tests/test_dod_stop_gate_aggregate.py`:
  - RED: no verification + review block + delivery block (commit, edit, push, no tests) -> rc 2, ONE message starting with `"dod-stop-gate: code files were edited"`, containing `"\n- " + REVIEW_MSG` and `"\n- " + DELIVERY_MSG`, with `err.index(REVIEW_MSG) < err.index(DELIVERY_MSG)`.
  - RED: only a new-check block with green tests -> rc 2, message starts `"dod-stop-gate: " + REVIEW_MSG`.
  - RED: block + warn mix (`CK_DOD_REVIEW=block`, delivery default warn) -> rc 2, `"\nAlso (warning): " + DELIVERY_MSG in err`.
  - RED: hot context (`warn=1`, `usage_record(130000)`) with `CK_DOD_REVIEW=block` and a push -> rc 0, err "", system message starts with `ADVISORY` and contains `REVIEW_MSG`.
  - Guard: `dod_checks.evaluate` raising (hook mutant replacing `dod_checks.evaluate(` with `(lambda *a: 1 / 0)(`) -> verification red still rc 2 with the unchanged sentence; green transcript with a push -> rc 0 silent.
- `tests/test_dod_stop_gate_learning.py` (split out to keep aggregate <200):
  - All set `CLAUDEKIT_REFLECTION_DIR=tmp_path/"led"` and `session_id="s1"` with the green base `T`.
  - Guard: default (`off`) -> silent, and `_load_reflection` is not called (unit: `evaluate` with a loader that raises AssertionError returns no learning finding).
  - RED: `CK_DOD_LEARNING=warn`, no ledger file -> rc 0, `LEARNING_MSG in system_message(out)`; `block` -> rc 2, `LEARNING_MSG in err`.
  - Guards: ledger seeded with `{"kind":"reflection-receipt","durableDisposition":"nothing-durable"}` -> clean under block; receipt with a bad disposition -> still owed (RED); no `session_id` -> silent under block.
  - Unit (import `dod_checks` from the hooks dir by path): symlinked ledger file -> `learning_routed` None; `getuid=lambda: os.getuid() + 1` with an existing ledger -> None; loader raising `RuntimeError` -> None; loader returning a module whose `entries` raises -> None; loader returning None -> None. Slowness: the loader is one local file read on the opt-in path; no timer is added (stated limit, README).
- **Done when:** all pass after the change, and every RED test fails on the pre-change hook. Proof run: copy `git show HEAD:.claude/hooks/dod-stop-gate.py` plus the new `dod_checks.py` into a tmp dir and point the fixtures' `HOOK` at it via `CK_DOD_TEST_HOOK` (a 2-line override in `_dod_stop_fixtures.py`, default unset); report the RED fail count. No git stash.


### Step 6 - `.claude/hooks/README.md` :166-186
Rewrite the `## dod-stop-gate` section: the three new checks, their definitions, the env modes and defaults, "one message, one interruption", the fail-open list unchanged, and the honest limit (transcript-derived, a denylist speed bump, not proof; `verifier` != review; tail window can lose an old edit). Correct :182-186 only if wording drifts; do not touch counts.

### Step 7 - docs and notes
`changelog.d/ce-dod-stop-checks.md` (user-visible: three new checks, env modes, defaults); `.ai/BACKLOG.md:34-39` update the "Partial" note (review/delivery checks shipped, learning loop = receipt check shipped, default off; PostToolUse reflection-gate wiring stays a separate owner item, so the BACKLOG box stays unchecked) and the "blocked" heading note at :28-32 (not blocked, with the reason from finding 2); `.ai/SESSION_STATE.md` and `.ai/CHANGELOG_AI.md` one entry each. Counts are never hand-edited.

### Step 8 - verify (paste output into the handoff)
```bash
python3 -m pytest tests/test_dod_stop_gate*.py tests/test_hook_inventory.py -q
python3 -m pytest tests/ -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/ .claude/hooks/dod_checks.py .claude/hooks/dod-stop-gate.py .claude/hooks/dod_cmd.py
mypy
python3 scripts/gen-docs.py --check        # hook count unchanged: dod_checks.py is a helper
python3 scripts/gen-registry.py --check
python3 scripts/gen-plan-index.py --check
wc -l .claude/hooks/dod-stop-gate.py .claude/hooks/dod_checks.py .claude/hooks/dod_cmd.py tests/test_dod_stop_gate_*.py   # gate <=290, dod_checks <=170, dod_cmd <=235, each test file <200
ck doctor --strict
```
Live smoke (profile forced): `printf '{"transcript_path":"<t.jsonl>","session_id":"s1"}' | ECC_HOOK_PROFILE=standard python3 .claude/hooks/dod-stop-gate.py; echo rc=$?` against a transcript with edit, pytest, push, no reviewer: expect rc 0, empty stderr, and stdout `{"systemMessage": "dod-stop-gate (advisory): review: ..."}`; with `CK_DOD_REVIEW=block` expect rc 2. Prove nothing else moved: `git diff --stat` shows no path under `.claude/operations/scripts`, `.claude/agents`, `.claude/skills`, `evals`, and no `settings.json`.

## Testing Strategy
Behavioral subprocess tests per Step 5, mutation pins for the failed-filter, push-pattern and review-ordering rules, and the existing suite (one intended assertion change, c12) as the regression net for the verification path.

## Rollback Plan
Revert the branch; or per check set `CK_DOD_REVIEW=off CK_DOD_DELIVERY=off CK_DOD_LEARNING=off`, or `ECC_HOOK_PROFILE=minimal` (whole gate off). Nothing is wired or persisted, so no cleanup.

## Risk Assessment
- **Policy tension (D1):** CLAUDE.md "No auto review" and `TOKEN_MODEL_POLICY.md:54-56`: a Stop block demanding a reviewer pushes the model to spawn one unasked. Hence warn by default and a push/PR trigger only.
- **Visibility (checked):** Claude Code hooks docs (code.claude.com/docs/en/hooks): stderr of an exit-0 hook is never shown; `systemMessage` JSON on stdout is shown to the user. Step 3 moves warn and ADVISORY output to `systemMessage`. Warnings reach the user, not the model; only a block reaches the model, by design (a warning must not push the model to spawn a reviewer unasked).
- **Double block risk:** if the owner later wires PostToolUse reflection-gate, reflection-gate and `CK_DOD_LEARNING=block` would both block the same stop on one missing receipt (each once). That is why learning defaults to `off` and block is discouraged.
- **God-node / blast radius:** `dod-stop-gate.py` is a Stop entry in every project; no project graph was run (hub status UNVERIFIED; the gate is a leaf Stop entry and only test files import it). Fail-open envelope is unchanged and pinned by the existing M1-M10 tests.
- **Transcript heuristics:** a push issued through a wrapper script is not seen (silent, fail-open direction); a reviewer spawn in a subagent transcript is not seen (only the main session transcript is read).
- **Prior-art hit:** `agent-memory-learning` (helper count inflation) addressed by the one-line import and `gen-docs --check`; the other three search matches (`review-panel-fixes`, `iron-law-enforcement-hook`, `INDEX.jsonl`) are not about this gate.

## Owner decisions background (CLOSED, answers below)
- **D1 - review check: block or warn?** Pick: `warn` by default, `CK_DOD_REVIEW=block` opt-in, owed only after a push/PR-create that follows the last edit. Alternative: block-once by default (conflicts with "No auto review").
- **D2 - what is "delivery status"?** Pick: stale delivery (a commit/push/PR happened, then more code was edited). Alternatives: "no commit at all" (noisy when no commit was asked for), "working tree clean" (needs a git subprocess).
- **D3 - delivery check mode.** Pick: `warn` default, `block` opt-in.
- **D4 - learning loop.** Pick: this plan ships the ledger-receipt check but defaults it `off`; separately decide whether to wire PostToolUse `reflection-gate.py --event PostToolUse` in `settings.json` (owner-only), which revives the existing, already-tested `learning_loop_pending` Stop duty and makes this check redundant. Also decide whether the stale "deliberately unwired" reason (`dispatch-registry.json:51`) is still true.
- **D5 - reviewer identity.** Pick: any fresh `code-reviewer|reviewer` subagent after the last edit counts; `verifier` does not; no verdict parsing; independence is enforced only by "a spawned subagent", not by an author check (the transcript cannot prove it).
- **D6 - config surface.** Pick: three env vars now, no profile coupling. Alternative: a `dod` section in `.claude/hooks/config.json` (the file `dod_cmd.configured_test_cmds` already reads) so a project can pin modes in git.

## Owner decisions (answered 2026-12-16, main session)
- D1/D3: review and delivery checks default warn; block is opt-in via CK_DOD_REVIEW / CK_DOD_DELIVERY=block.
- D4: learning-loop check ships default off; settings.json is not touched (PostToolUse reflection-gate wiring decided later).
- D2 (stale delivery), D5 (code-reviewer or reviewer subagent counts, verifier does not), D6 (env vars): planner's picks taken.

## Search results (run by main session 2026-12-16 at 78c7aa10)
- `review-record.py rejections search dod stop`: 4 matches; relevant: agent-memory-learning (a helper invoked across a line break escaped gen-docs `_is_helper_module` and inflated the hook count). `dod_checks.py` must be classified as a helper; `gen-docs --check` pins the count.
- `knowledge-ledger.py search dod`: no match. `ck decide match "stop hook definition of done"`: rc 0, empty.
