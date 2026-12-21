# Implementation Plan: Queue S13 - auto-land for claudekit + D-002 alerts

Tier: 3
Base: origin/main ea6395d1 (branch feat/queue-s13-autoland, worktree claudekit-wt-s13)

Files:
- `src/claudekit/queue/app_token.py`
- `src/claudekit/queue/app_token_io.py`
- `src/claudekit/queue/land_git.py`
- `src/claudekit/queue/land_rules.py`
- `src/claudekit/queue/land.py`
- `src/claudekit/queue/alerts.py`
- `src/claudekit/queue/batch.py`
- `src/claudekit/queue/dispatch_config.py`
- `src/claudekit/queue/dispatch_stats.py`
- `src/claudekit/queue/dispatch_follow.py`
- `src/claudekit/queue/dispatch.py`
- `src/claudekit/queue/reaper.py`
- `src/claudekit/cli/queue/dispatch.py`
- `tests/queue_flow/helpers/land_fakes.py`
- `tests/queue_flow/test_batch_land.py`
- `tests/queue_flow/test_dispatch_config_land.py`
- `tests/queue_flow/test_app_token.py`
- `tests/queue_flow/test_land_rules.py`
- `tests/queue_flow/test_land_argv.py`
- `tests/queue_flow/test_land_flow.py`
- `tests/queue_flow/test_land_refuse.py`
- `tests/queue_flow/test_alerts.py`
- `tests/queue_flow/test_dispatch_land.py`
- `tests/queue_flow/test_dispatch_cli_land.py`
- `tests/queue_flow/test_reaper_land.py`
- `docs/queue-flow/INSTALL.md`
- `docs/queue-flow/SHIP.md`
- `docs/queue-flow/LANDING.md`
- `docs/queue-flow/DISPATCH.md`
- `changelog.d/queue-s13-land.md`

## Status / next step
- **Status:** APPROVED 12-21 (reviewer round 2, 93/100); implementing
- **Next step:** Step 1 (see step map)
- **Step map:** S1 :136-157, S2 :158-170, S3 :171-185, S4 :186-235, S5 :236-274, S6 :275-303, S7 :304-345, S8 :346-384, S9 :385-392, Testing :393+
- **Owner decisions (12-21):** Q1 = per-batch oracle `match` (default kept); Q2 = post no statuses (default kept). The Q6 force-push ruleset is now a prerequisite before `land` is set to 1. Revision 1 folds in the review panel (reviewer 89, design REVISE, readiness NOT READY).

## Phase 0 design precheck
Ownership model: the Air dispatcher (user `ckqueue`) already owns the queue store, the clone and the tick lock, and
is the only writer of batch state; S13 adds one more writer step inside the same tick (`follow_up`), under the same
`.dispatch.lock`, so there is no second writer to race. The value of this change sits in three places the existing
model does not cover on its own: (1) the credential that is allowed to move `main` (the GitHub App
`ck-queue-omar`, never the PAT in `bot_token_path`, which ruleset 29496345 refuses), (2) the gate that decides a
batch may land (oracle `match` + switch), and (3) the owner-run install on the Air. All three are in the Files
list (`app_token*.py`, `land_rules.py`/`land.py`, `docs/queue-flow/INSTALL.md`). Nothing needs the Pro runner to
change: the Pro still only runs suites.

Prior searches (run 12-21 by the main session, keywords "queue landing auto-merge app token push main"):
`review-record.py rejections search` gave 12 keyword-only hits (retro2-backfill etc.), none about landing or App
tokens; `knowledge-ledger.py search` gave 1 wontfix hit (research cache), unrelated. `ck decide match`: D-001,
D-002, G-046 (all in Agreed rules checked). No prior known.

## Overview
S13 makes the dispatcher land a green claudekit batch itself and raise D-002 alerts. A batch lands only when: the
dispatch config switch `land` is 1 (default 0), the repo is in the code constant allow-list {claudekit}, the batch is
`would_land` AND its G1 oracle journal entry is `match` with CI verdict `ok`, and every recheck passes (members
open, heads unchanged, gated labels unchanged, trunk == `base_sha`, not paused, the fetched batch branch tip ==
tested `staging_sha`). The landing push is exactly `git push origin <staging_sha>:refs/heads/main`, authenticated as
the GitHub App through an installation token that is minted per landing from `app.json` and travels only in the
environment of that one subprocess. Alerts add the reason to every PR over 20 minutes and never block anything.

### Open questions (conflicts between blueprint, owner facts and code; the plan states its default)
1. **Oracle gate cost.** The brief says land only batches whose oracle verdict matched. The oracle re-runs the full
   suite only when the runner is idle (`oracle_hold.idle`, `src/claudekit/queue/oracle_hold.py:27-30`: no active
   batch, no bisect, not paused, nothing ready to build), so while PRs keep arriving a `would_land` batch can wait
   behind real work, and every landing costs two suites. That cuts against the 20-minute target (D-002; alerts fire,
   nothing blocks). **Owner chose this default on 12-21.** **Default in this plan:** the literal brief (per-batch `match`, one predicate
   `oracle_clears` in `land_rules.py`). **Alternative:** gate on the G1 report being PASS once, then land on the batch
   suite alone. Swapping is a one-function change; owner picks before the switch is turned on.
2. **Required statuses.** Blueprint lines 122-125 say the bot posts `ci-ok` and `security-scan` on the sha. G2
   (`docs/queue-flow/LANDING.md:26-31`) showed a bot status does not satisfy the Actions-pinned check and the push is
   accepted through the bypass alone; the runner has no `security-scan` verb (`security-scan` lives in
   `.github/workflows/security.yml:20`). G2's own clause says a required check with no local equivalent means stop and
   ask. **Owner chose this default on 12-21.** S13 posts no statuses; the bypass actor is the gate. Listed so the owner can choose to add them.
3. **Blueprint Files list.** Blueprint lines 370 names only `land.py`, `alerts.py` and two tests. The App token,
   git port, config keys, batch transitions and docs make this plan larger; the blueprint's list is superseded.
4. **`over_20min` already exists.** The flag is set by S11 (`dispatch_stats.py:78-85`) and shown by the board, the
   statusline (`line.py:122`) and `needs_owner` (`mcp_tools.py:149`). Blueprint line 368 says S13 "sets over_20min";
   this plan only adds the reason as an event, and changes the flag's `would_land` exclusion (see Step 3) because with
   landing on, a `would_land` batch is real waiting, not dry-run noise.
5. **`app.json` key names (resolved 12-21):** the main session read key names only from the Pro copy: the App id is
   `id` and the PEM is `pem` (others: client_id, client_secret, webhook_secret, slug, ...). `load_creds` reads
   `id` and `pem` only and refuses a file with other keys (`creds_bad`). The Air gets a stripped two-key file:
   `client_secret` and `webhook_secret` never leave the Pro. INSTALL A6 builds it with a key-filter one-liner.
6. **Force-push ruleset (now a prerequisite):** a second ruleset on `main` that blocks force pushes with no
   bypass actors (`LANDING.md:40-41`). Because the bypass lets the bot force-push (G2 table row 4), this is the only
   server-side guard; the code guard is the exact argv. The owner creates it before `land` is set to 1
   (Prerequisites; INSTALL A6 lists the command). The code does not create it.

## Scope
- **In scope:** App installation-token minting; a landing git port; the landing decision and transitions; D-002
  alerts; config keys `land` and `app_credentials_path`; wiring in the tick and the CLI; docs for the owner install,
  the undocumented shared inbox and owner-user `ck` path; changelog.
- **Out of scope:** posting statuses (Q2); changing decisions or global rules (G3 is an owner edit); the G1 soak
  itself; any non-claudekit repo landing; the hardening ruleset; Pro-side changes; `.claude/` hooks or settings; a
  new command, hook or skill (so no gen-docs output changes: `gen-docs.py --check` must stay clean).

## Prerequisites
- S11, S11b and S12 are on main (this branch is cut from them: dispatcher, oracle, bisect, reaper exist).
- Owner: G3 done (G-001/G-004 reworded for the claudekit exception; the owner answered "allow bot for claudekit").
  The plan does not edit `decisions/`.
- Owner: the Air has a copy of `app.json` for user `ckqueue` (INSTALL step A6) before `land` is set to 1.
- Owner: the force-push-blocking ruleset on `main` (Q6) exists before `land` is set to 1.
- Owner: the INSTALL A6 smoke test passed on the Air as `<queue-user>`: one token minted, then
  `git push --dry-run origin <trunk-sha>:refs/heads/main` as the App. This proves the credential path.
- Gate G1 (7 days and 10 batches, all matched) passed before `land` is set to 1. The code merges earlier; the switch
  is what waits.

## Agreed rules checked
`ck decide match "queue landing auto-merge app token push main"` (run 12-21 by the main session) returned D-001, G-046, G-001, G-004 and G-006. G-001 and G-004 carry the claudekit exception from G3: bot landing through the queue is the gatekeeper path for claudekit. G-006 covers hermes docs only and is not touched. G-046 applies to the implementer's own PR pushes.
- **D-001** (claudekit auto-lands green batches, claudekit only): touched, implemented. The allow-list is the
  constant `LAND_REPOS = frozenset({"claudekit"})` in `land_rules.py`, plus a slug check (`<owner>/claudekit`).
  Other repos get "green, ready for your merge" (Step 5).
- **D-002** (20 min target, alerts only; "never blocks or cancels"): touched, implemented in `alerts.py`. Not
  allowed: blocking, cancelling or skipping tests to meet 20 minutes. Alerts run last in the tick, in their own
  transaction, behind a try/except; no landing or build code reads alert state.
- **G-001 / G-004** (never merge or push main yourself; all merges via the gatekeeper): not contradicted. They carry
  an owner-approved claudekit exception (G3); landing stays off by default and the plan does not widen the exception
  past claudekit. GitHub still blocks every other login (`LANDING.md:42-43`).
- **G-040** (clean start: gates, no module-level mutable state, files over ~300 lines split, tests over 200 split,
  one helper for repeated checks): applies. New modules take injected ports; constants are immutable
  (`frozenset`, tuples); every new file is planned under 200 lines; `dispatch.py` gains at most 8 lines (check
  `wc -l` stays under 300); repeated checks reuse `checks.iso_utc`, `checks.append_event`, `batch.parse_iso`.
- **G-046** (gh pr view before pushing more commits): applies at implement time, before the first push.
- **G-041, G-042, G-034:** not touched (no Allure, no UI, no games).
- **Memory-backed process rules (not ledger ids):** one full suite at the end on the Pro, no per-step full suites.

## Implementation Steps

### Step 1: GitHub App installation token (mint, never on argv)
- **File:** `src/claudekit/queue/app_token.py` (create), `src/claudekit/queue/app_token_io.py` (create)
- **Action:** Create
- **Description:** `app_token.py` (pure, about 120 lines): `TokenError(reason)` with fixed codes
  `creds_unreadable|creds_bad|sign_failed|http_failed|bad_reply`; `AppCreds(app_id, pem)` frozen, read from JSON keys `id` and `pem` (Q5 resolved), `pem` with
  `repr=False`; `load_creds(path) -> AppCreds`: `os.open(path, O_RDONLY|O_NOFOLLOW)` then `fstat`. A symlink, a non-regular file, or `st_mode & 0o077 != 0` -> `TokenError("creds_unreadable")`. JSON that is not an object with exactly the keys `id` (int) and `pem` (str starting `-----BEGIN`) -> `creds_bad`; `jwt(creds, now, sign)`
  builds `header.payload` (RS256, `iat = now - 60`, `exp = now + 540`, `iss = app_id`) and appends the signature;
  `AppTokens(creds_path, sign, http, clock).token_for(slug) -> str` does
  `GET /repos/<slug>/installation` then `POST /app/installations/<id>/access_tokens` with the JWT as a Bearer header
  and the body `{"repositories": ["<repo name from slug>"], "permissions": {"contents": "write"}}`. The token is
  scoped to one repo, contents only. Returns the `token` field. No caching across landings (one token per landing, valid 1 h).
  `app_token_io.py` (about 70 lines): `openssl_sign(run, tmp_root=None)` writes the PEM (`None` = `tempfile.gettempdir()`, the per-user 0700 `/var/folders/...` dir on macOS, never the state dir) to a 0600 file inside a fresh 0700
  `mkdtemp`, runs `["openssl","dgst","-sha256","-sign",<keyfile>,"-out",<sigfile>]` with the signing input on stdin
  and env `scrub_env()`, reads the signature bytes from the file (not stdout: the runner decodes stdout as text),
  deletes the directory in `finally`; `urllib_http(method, url, headers, body)` accepts only
  `https://api.github.com/` URLs, timeout 30 s, returns `(status, parsed_json)`.
- **Details:** secrets: the PEM and the JWT appear in no argv, no exception text, no `repr`, no log line. Error
  messages carry only the fixed reason code. The signer and the http function are constructor arguments, so tests
  pass fakes (no network, no openssl).
- **Done when:** `pytest tests/queue_flow/test_app_token.py -q` passes (Step 7 writes it; write it first, red, then
  implement). (~35 min)

### Step 2: Config keys `land` and `app_credentials_path`
- **File:** `src/claudekit/queue/dispatch_config.py`
- **Action:** Modify
- **Description:** `_KEYS` (line 14-18) gains `"land"` and `"app_credentials_path"`. `DispatchConfig` (line 34-50)
  gains `land: int = 0` and `app_credentials_path: Optional[Path] = None`. `parse` (line 124-146) reads them with the
  existing `_int(raw, "land", 0, 0, 1)` and `_abs(raw, "app_credentials_path")`, applies `_check_token_path` to the
  new path too (refused inside the state dir, line 116-121), and raises `DispatchConfigError` when `land == 1`
  without `app_credentials_path`, or with `oracle == 0` (the landing gate needs the oracle).
- **Details:** default 0 is the whole "code merges before the soak ends" promise; a test pins it.
  `from_fixture` (line 163-168) is untouched (dry-run never lands). File stays near 185 lines.
- **Done when:** `pytest tests/queue_flow/test_dispatch_config_land.py tests/queue_flow/test_dispatch_config.py -q`
  passes. (~15 min)

### Step 3: Batch transitions and the `would_land` waiting flag
- **File:** `src/claudekit/queue/batch.py`, `src/claudekit/queue/dispatch_stats.py`
- **Action:** Modify
- **Description:** `batch.py` (140 lines) gains two pure functions beside `apply_green` (line 94-97):
  `apply_stale(queue, batch, now, note)` = cancel the batch, free every member (`_cancel` at 117-122 already does
  both), append event `ready` with the note (so `_build` re-picks them: this is "trunk moved, rebuild"), and
  `apply_landed(queue, batch, sha, now)` = `batch.state = "landed"`, each member entry gets event `merged`
  ("landed <sha7> on main"), `merged_at = iso_utc(now)`, `batch_id = None`. `dispatch_stats.py`: `_flag_slow`
  (line 78-85) and `refresh` (line 88-101) get a keyword `count_would_land: bool = False`; when true the
  `_is_would_land` exclusion (line 47-49, used at line 82) is skipped, because with landing on a `would_land`
  batch that has not landed is waiting, not a dry run.
- **Details:** default False keeps every existing S11 behaviour and test unchanged. `dispatch.py` passes the flag in
  Step 6.
- **Done when:** `pytest tests/queue_flow/test_batch_land.py tests/queue_flow/test_dispatch_stats.py -q` passes. (~20 min)

### Step 4: Landing git port and the pure recheck rules
- **File:** `src/claudekit/queue/land_git.py` (create), `src/claudekit/queue/land_rules.py` (create)
- **Action:** Create
- **Description:** `land_git.py` (about 100 lines), `LandGit(clone, run, env_read, remote="origin")` over the same
  `RunEnv` as `staging_git.py:40-58`: `fetch_trunk(trunk)` (reuse the fetch pattern, no PR), `fetch_branch(batch_id)`
  fetching `refs/heads/queue/batch-<id>` and returning the sha, `has_commit(sha)`, `is_ancestor(base, sha)`
  (`git merge-base --is-ancestor`), and `push_main(sha, token)`. **The push argv is exactly
  `["git", "push", "origin", f"{sha}:refs/heads/main"]`** (validated with `runner_args.is_sha`; no `-c`, no flag, no
  `+`). Credentials reach git through the environment, so the argv stays bare: env = `scrub_env(token)` plus
  `GIT_CONFIG_COUNT=2`, `GIT_CONFIG_KEY_0=credential.helper`, `GIT_CONFIG_VALUE_0=` (clear),
  `GIT_CONFIG_KEY_1=credential.helper`, `GIT_CONFIG_VALUE_1=!gh auth git-credential` (git 2.31+; `staging_git._AUTH`
  at line 14 is the argv form this replaces for the push only). The cwd is the dispatcher clone.
  **Fallback, chosen by the INSTALL A6 smoke test, not by the implementer:** the module constant `PUSH_AUTH` picks
  the env builder. Default `"helper"` is the form above. `"extraheader"` uses `GIT_CONFIG_COUNT=1`,
  `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader`, `GIT_CONFIG_VALUE_0=AUTHORIZATION: basic
  <base64("x-access-token:" + token)>` and needs no `gh`. Both builders exist and are tested in `test_land_argv.py`.
  Either way the token is env-only and the argv is unchanged.
  `fetch_branch` returns `None` when the remote branch does not exist (no such ref). It raises `StagingGitError`
  only for other failures.
  `land_rules.py` (about 110 lines), all pure: `LAND_REPOS = frozenset({"claudekit"})`;
  `allowed(repo, slug) -> bool` (name in the set and `slug.split("/")[1] == repo`);
  `oracle_clears(entry) -> bool` (journal entry state `match` and `ci_verdict == "ok"`; `oracle_types.py:10,18`);
  `LandFacts` frozen dataclass: `paused: bool`, `prs: Mapping[int, PrFacts]` (`dispatch_ports.py:63`),
  `trunk_sha: str`, `branch_sha: Optional[str]` (None = branch gone), `has_commit: bool`, `is_ff: bool`,
  `journal_sha: str` (the sha the oracle journal entry tested).
  `recheck(batch: Batch, members: Sequence[Entry], facts: LandFacts) -> Optional[str]` returns the first failing
  code from `REASONS = ("paused", "member_not_open", "head_changed", "label_changed", "trunk_moved",
  "journal_mismatch", "sha_missing", "sha_mismatch", "not_ff")`. `CANCEL = REASONS minus {"paused"}`.
  | Reason | Condition | Lander action |
  |---|---|---|
  | `paused` | `facts.paused` | return; batch untouched |
  | `member_not_open` | any member PR `state != "open"` | `apply_stale` (cancel, members `ready`) |
  | `head_changed` | PR `head_sha` != member `head_sha` | `apply_stale` |
  | `label_changed` | gated labels differ (Details) | `apply_stale` |
  | `trunk_moved` | `trunk_sha != batch.base_sha` | `apply_stale` |
  | `journal_mismatch` | `journal_sha != batch.staging_sha` | `apply_stale` |
  | `sha_missing` | `branch_sha is None` or not `has_commit` | `apply_stale` |
  | `sha_mismatch` | `branch_sha != batch.staging_sha` | `apply_stale` |
  | `not_ff` | `not is_ff` (`is_ancestor(trunk, staging)` false) | `apply_stale` |
  Forge or git *exceptions* are not reason codes: the lander notes them and retries next tick.
  `already_landed(batch, trunk_sha, is_ancestor) -> bool`: `staging_sha == trunk_sha`, or staging is an ancestor
  of trunk. The lander checks it **before** `recheck` (crash recovery, Step 5 item 3b).
- **Details:** "label unchanged" means the gated labels (`eligibility.GATED_LABELS`, `eligibility.py:13`) on the
  forge equal those accepted on the entry: compare
  `sorted(l for l in facts.prs[pr].labels if l in GATED_LABELS)` with `sorted(l for l in entry.labels if l in
  GATED_LABELS)` (`schema_types.py:49`, filled by `eligibility.accepted_labels`, `eligibility.py:101-118`). "Head unchanged" compares forge `head_sha` to the batch member's
  recorded `head_sha`. `push_main` returns the `ExecResult`; the caller never logs stderr beyond the first 200
  characters after redacting the token.
- **Done when:** `pytest tests/queue_flow/test_land_rules.py tests/queue_flow/test_land_argv.py -q` passes. (~40 min)

### Step 5: The lander and the D-002 alerts
- **File:** `src/claudekit/queue/land.py` (create), `src/claudekit/queue/alerts.py` (create)
- **Action:** Create
- **Description:** `land.py` (about 180 lines): `LandDeps` frozen dataclass (store, journal `OracleStore`, forge,
  `git_for`, `tokens`, clock, `audit_root`) and `Lander.step(repo, repo_cfg, report)`. Algorithm, each branch a
  report note and never an exception (the caller also wraps it):
  1. `land_rules.allowed(repo, slug)` false -> return (alerts give the owner item, below).
  2. Load the queue; paused -> note `land_paused`, return.
  3. Load the oracle journal (`OracleStoreError` -> note `land_journal`, return). Pick the oldest `would_land`
     batch whose journal entry passes `oracle_clears`; none -> return. At most one landing per tick.
  3b. `land_rules.already_landed` is true (an earlier tick pushed, then crashed before step 7) -> run step 7
     without a push, note `land_recovered:<batch_id>`, return.
  4. Facts for the members from the forge, trunk sha (`fetch_trunk`), branch sha (`fetch_branch`), `has_commit`,
     `is_ancestor`; any `ForgeError` / `StagingGitError` -> note, return (retry next tick).
  5. `land_rules.recheck(...)`: `paused` -> return; any CANCEL reason -> transaction `batch.apply_stale` (the
     rebuild), note `land_stale:<reason>`, return. No push in either case.
  6. Re-load the queue once more immediately before the push (paused or batch no longer `would_land` -> return),
     mint the token (`TokenError` -> note `land_token:<reason>`, return), call `push_main`. Non-zero exit -> note
     `land_push_failed`, return, batch unchanged (it retries next tick; alerts surface it).
  7. Success: transaction `batch.apply_landed`. Then append one JSON line to `<audit_root>/land.log`
     (`at, repo, batch, sha, prs`; no token) inside its own `try/except OSError`; on failure note
     `land_log_failed` and the batch stays landed. Note `landed:<batch_id>`. If the `apply_landed` transaction
     itself fails after a good push, the next tick takes step 3b, so members are never rebuilt onto main twice.
  `alerts.py` (about 110 lines): `reason_for(queue, entry, now, heartbeat_s) -> str` in the order `paused`, `red`
  (entry `failure_reason` set, or its batch `red`/`bisecting`), `pro_unreachable` (`stats.pro_reachable_at` older
  than `heartbeat_s`, passed in from `cfg.heartbeat_s`, `dispatch_config.py:41`, default 600), else `waiting_for_suite`; `apply(queue, now, heartbeat_s) -> int` appends, for each open
  entry with `over_20min`, an event in the entry's current state with note `over 20 min: <reason>` unless the last
  event already has that exact note (no event spam; a changed reason adds one); `ready_for_merge(queue, now)` for
  repos that are not landable: each `would_land` batch's members get one event "green, ready for your merge" and the
  `needs-owner` label (`batch.NEEDS_OWNER`), once:
  skipped when `NEEDS_OWNER` is already in `entry.labels` or the last event already has that note. It runs in the
  same store transaction as `apply`, after the lander. Adding `needs-owner` is the one stated exception to "alerts
  never change labels" (D-002 owner item). Neither function touches batch state, picks, or labels other
  than `needs-owner`.
- **Details:** the statusline and `needs_owner` already read `over_20min`; the new event gives the reason (D-002
  "alert with the reason (statusline + owner item)"). Alerts read only; the lander never reads alert state.
- **Done when:** `pytest tests/queue_flow/test_land_flow.py tests/queue_flow/test_land_refuse.py
  tests/queue_flow/test_alerts.py -q` passes. (~60 min)

### Step 6: Wire it into the tick and the CLI
- **File:** `src/claudekit/queue/dispatch.py`, `src/claudekit/queue/dispatch_follow.py`,
  `src/claudekit/cli/queue/dispatch.py`
- **Action:** Modify
- **Description:** `dispatch.py` `Deps` (line 36-49) gains `lander: Optional[LandPort] = None` (a Protocol declared
  in `land.py`, imported under TYPE_CHECKING like `dispatch_follow`'s own imports). In `_tick` (line 203-235): pass
  `count_would_land=` (true when `d.lander is not None` and the repo is landable) into `refresh` (line 231); after
  the `refresh` transaction add the alerts transaction inside `try/except Exception` that appends
  `alerts_failed:<Exc>` to `report.notes` (same pattern as the board at 232-235). `dispatch_follow.follow_up`
  (line 54-77): a new `_land_step(d, repo, repo_cfg, report)` (try/except, never raises, note
  `land_failed:<Exc>`) runs after the oracle step (line 67) and before the reaper (line 68), so the tick order is
  ingest, facts, promote, reconcile, bisect, oracle, **land**, reap, build. Landing first means a build in the same
  tick starts from the new trunk. The existing early `return` at line 65-66 (bisect failure) skips landing that tick,
  which is the safe side. `cli/queue/dispatch.py`: `_tick` (line 116-135) builds the lander only when `cfg.land == 1`:
  `AppTokens(cfg.app_credentials_path, openssl_sign, urllib_http, _now)`, `OracleStore(cfg.state_dir / "oracle")`,
  `LandGit` factory; passes it to `_deps` (line 46-57, new keyword `lander`). `_dry_run_dispatcher` (line 60-75)
  passes none: dry-run never lands. The PAT env (`bot_token_path`) is unchanged and is never given to the push.
  `reaper.py`: `REAPABLE` is unchanged, but the reap entry point gains `keep_would_land: bool = False`. When it is
  true, a `would_land` batch's branch and worktree are kept, because landing still needs them.
  `dispatch_follow` passes `keep_would_land=d.lander is not None and land_rules.allowed(repo, slug)`. With `land` 0
  the reaper behaves as today. Backstop: if a branch is gone anyway, `fetch_branch` returns `None` -> `sha_missing`
  -> rebuild (Step 4).
- **Details:** with `land` 0 nothing new is constructed, so the dispatcher behaves exactly as at ea6395d1 (alerts
  apply either way). Check `wc -l src/claudekit/queue/dispatch.py` is under 300 after the edit; if it is not, move the alerts transaction and its try/except into `dispatch_follow.py` as `_alerts_step(d, repo, store, report)` (same shape as `_land_step`) and call it from `_tick`.
- **Done when:** `pytest tests/queue_flow/test_dispatch_land.py tests/queue_flow/test_dispatch_cli_land.py
  tests/queue_flow/test_dispatch_tick.py tests/queue_flow/test_dispatch_follow.py tests/queue_flow/test_dispatch_cli.py
  tests/queue_flow/test_reaper_land.py -q`
  passes. (~30 min)

### Step 7: Tests and shared fakes
- **File:** the test files in the Files list
- **Action:** Create (write each before its source step; they are listed here so the verify is in one place)
- **Description:** shared fakes in `tests/queue_flow/helpers/land_fakes.py` (about 120 lines, built on
  `dispatch_fakes.FakeRunEnv`/`FakeForge`/`make_cfg`/`Rig`): `FakeLandGit` (scriptable trunk, branch and ancestry
  answers, records `push_main` calls), `FakeTokens` (returns a fixed fake token or raises `TokenError`), and
  `land_rig(tmp_path, ...)` that seeds a queue with a `would_land` batch of two members, an oracle journal with a
  `match`/`ok` entry, and a fake clock. Each file under 200 lines, one job each:
  - `test_app_token.py`: JWT header/claims (RS256, iss, exp - iat <= 600) with a fake signer; signer argv holds
    the key file path and never the PEM; http fake sees `Authorization: Bearer`; the token and PEM never appear in
    an exception text or `repr`; bad creds file mode (0644) or a symlink -> `creds_unreadable`; an extra key (`client_secret`) -> `creds_bad`; the POST body scopes `repositories` to the one repo and `permissions` to `contents: write`; bad reply -> `bad_reply`.
  - `test_dispatch_config_land.py`: `land` defaults to 0; `land: 1` without credentials path -> error; with
    `oracle: 0` -> error; credentials path inside the state dir -> error; unknown value 2 -> error.
  - `test_batch_land.py`: `apply_stale` frees members and cancels the batch; `apply_landed` merges the members.
  - `test_land_rules.py`: allow-list (claudekit yes; `demo`, a slug whose name differs, empty -> no);
    `oracle_clears` for each journal state; one case per recheck reason code, and CANCEL vs skip classification.
  - `test_land_argv.py`: real `LandGit` over `FakeRunEnv`: the push call's argv equals
    `["git","push","origin",f"{sha}:refs/heads/main"]` exactly; no argv element contains `force`, `-f`, a leading
    `+`, or `--force-with-lease`; the token is in env `GH_TOKEN` only, never in argv; a non-hex sha is refused
    before any process starts; the `extraheader` builder puts the token only in `GIT_CONFIG_VALUE_0`, base64, never in argv; a missing remote branch makes `fetch_branch` return `None`.
  - `test_land_flow.py`: happy path lands once (one push call, batch `landed`, members `merged`, audit line
    written, no token in the audit line); two `would_land` batches land one per tick, the second then rebuilds.
  - `test_land_refuse.py` (one test per blueprint verify item): trunk moved -> no push, batch cancelled, members
    `ready` again (rebuild); repo not allow-listed -> no push and the owner item exists; fetched branch sha != tested
    sha -> no push; paused -> no push and the batch is untouched; paused set between recheck and push (second load) ->
    no push; oracle `mismatch`/`pending`/`unresolved` or ci_verdict not `ok` -> no push; member head changed or
    PR closed or gated label changed -> no push; token failure -> no push; push non-zero exit -> batch stays
    `would_land`; branch deleted (reaped) -> `sha_missing`, batch rebuilt, no push; journal sha differs ->
    `journal_mismatch`, no push; trunk already contains staging (pushed, then crashed before `apply_landed`) -> no
    push, batch `landed`, note `land_recovered:`; `land.log` write fails -> batch still `landed`, note
    `land_log_failed`.
  - `test_alerts.py`: not over 20 min -> no event; over 20 min with each of the four reasons -> one event with that
    reason; same reason again -> no new event; reason change -> one more; alerts raising inside the tick leaves
    the tick report `status ok` and the build still happens; `ready_for_merge` adds the label once.
  - `test_dispatch_land.py`: tick with `land` off (no lander) and an oracle-matched batch -> no push, same state as
    today; with a lander -> lands; a lander that raises -> `land_failed:` note, tick still builds and renders.
  - `test_dispatch_cli_land.py`: config with `land: 0` builds no lander; `land: 1` builds one (token source fakes).
  - `test_reaper_land.py`: `keep_would_land=True` keeps a `would_land` batch's branch and worktree past the grace
    period; `False` reaps it as today; `landed`, `red` and `cancelled` are reaped either way.
- **Done when:** the ten test files plus the two existing config/stats files pass; `wc -l` of each new test file is
  under 200. (~90 min across the steps)

### Step 8: Docs (owner install, the hand-built Air pieces, G2 result, hardening choice)
- **File:** `docs/queue-flow/INSTALL.md`, `docs/queue-flow/SHIP.md`, `docs/queue-flow/LANDING.md`,
  `docs/queue-flow/DISPATCH.md`
- **Action:** Modify
- **Description:**
  - `INSTALL.md` (165 lines; keep its placeholder convention, no real hosts): in A1 item 2-3 (line 75-78) say the
    PAT is for fetch and `queue/batch-*` pushes only and that ruleset 29496345 refuses it for `main`. A3 (line
    91-118) JSON gains `"land": 0` and `"app_credentials_path"`, with the rule "set `land` to 1 only after G1
    PASS". New **A6 Landing identity (GitHub App)**: owner-run commands, each with a leading `!`: copy `app.json`
    from the Pro `~/.config/ck-queue/app.json` to `<queue-user>`'s home as `__APP_JSON__`, mode 0600, owner
    `<queue-user>`, outside the state dir (`install -m 600 -o <queue-user> ...` over ssh; the secret never goes on a
    command line, it is read from a file); a key-names-only check (`python3 -c "import json,sys;
    print(sorted(json.load(open(sys.argv[1]))))" __APP_JSON__`); `openssl version` and `gh --version` as `<queue-user>`. The stripped
    file is built on the Pro with `python3 -c 'import json,sys; d=json.load(open(sys.argv[1]));
    json.dump({"id":d["id"],"pem":d["pem"]},sys.stdout)' <app.json>`, piped over ssh into `install -m 600`. The
    **smoke test** (Prerequisites): mint one token as `<queue-user>`, run `git push --dry-run origin
    <trunk-sha>:refs/heads/main` with the helper env, then with the extraheader env. Record which one works and set
    `PUSH_AUTH` to match before `land` is 1. Then the force-push ruleset (Q6), with the `gh api` command that
    creates it. Rollback: set `land` to 0 (or `/queue pause`); delete `__APP_JSON__`. New **A7
    Shared inbox and the owner-user `ck`** (undocumented hand setup of 12-21): a shared directory
    (for example `/Users/Shared/ck-queue/inbox`) owned by `<queue-user>`, group `staff`, mode 770, set as
    `inbox_dir` in the Air `config.json` (with the `trunk` map `{"<repo>": "main"}`) so the owner-user `ck ship` /
    `ck queue enqueue` and the `<queue-user>` dispatcher read and write the same inbox; the owner user's `ck` binary
    path is what the Pro's `CK_QUEUE_REMOTE_CK` points at. Real values set on 12-21: the inbox dir owner `ckqueue`, group
    `staff`, parent mode 750, inbox mode 770; owner-user ck at `~/.local/ck-queue/venv/bin/ck` (pinned ea6395d).
  - `SHIP.md` "Owner setup" (line 52-58): add the shared inbox, `inbox_dir`, `trunk`, and `CK_QUEUE_REMOTE_CK`
    pointing at the owner-user `ck` on the Air (not the `<queue-user>` pipx one), with the failure you see when it is
    missing (`ck: command not found` over non-login ssh).
  - `LANDING.md` (44 lines): section "S13 behaviour" (gates, the exact push argv, App identity, what a refused landing
    looks like in `land.log` and report notes) and "Optional hardening (owner's choice)" restating lines 40-41 with
    the trade-off: the code guard is the exact argv, the server guard is the second ruleset.
  - `DISPATCH.md` (101 lines): a "Landing (S13)" section with the tick order and the note vocabulary (`landed:`,
    `land_stale:`, `land_paused`, `land_push_failed`, `land_token:`, `land_failed:`, `alerts_failed:`) and the
    alert reasons.
- **Details:** no `gen-docs.py` output changes (no command/hook added).
- **Done when:** `python3 scripts/gen-docs.py --check` is clean;
  `grep -nE 'ghs_|BEGIN (RSA )?PRIVATE|clpAdam|100\.117|OmarMokhtar' docs/queue-flow/*.md` prints nothing;
  `grep -o '__[A-Z_]*__' docs/queue-flow/INSTALL.md | sort -u` lists only names defined in A6 and A7. (~30 min)

### Step 9: Changelog
- **File:** `changelog.d/queue-s13-land.md`
- **Action:** Create
- **Description:** one user-visible entry in the style of the other `changelog.d/queue-*.md` files: auto-land
  for claudekit behind `dispatch.land` (default off), App-identity push, D-002 alert reasons.
- **Done when:** `pytest tests/test_changelog_check.py -q` passes with the new file present.
  (~5 min)

## Testing Strategy
- Depth: Tier 3 (+1: it pushes to `main`) -> behavioural tests per safety property, plus real-process argv tests.
- Every blueprint verify item has a named test (Step 7): moved trunk -> rebuild; not allow-listed -> no push;
  fetched sha != tested -> no push; paused -> no push; push argv exactly `git push origin <sha>:refs/heads/main`,
  never `--force`; alert > 20 min with each reason; alerts never block.
- Per step: `ruff check src/ tests/ scripts/`, `mypy`, the step's tests, `python3 scripts/gen-docs.py --check`.
- Once at the end: the full suite on the Pro, on the branch tip (G-035 per blueprint line 373; not per step, not on
  the Air). Plan-gate and CI shape checks: `python3 scripts/gen-plan-index.py --check` after the plan is recorded.
- Live checks (owner-watched, not CI): G2 already passed on 12-20 on a throwaway branch; the owner also approved a
  throwaway private repo test for the bot's check-post/push path. Exit criterion: the first real landing watched by
  the owner after G1 PASS and `land: 1`.

## Rollback Plan
- Runtime: set `dispatch.land` to 0 and restart nothing (read per tick), or `/queue pause` (stops landing at once,
  checked before the push); to be safe delete `__APP_JSON__` on the Air.
- Code: `git revert` the S13 merge; nothing persists besides `land.log` and `landed` batch states, which older code
  treats as terminal (`dispatch_stats._DONE` already lists `landed`; the reaper already reaps it).
- A landed commit on `main` is reverted the normal way (a revert PR); the bot never force-pushes.
- Pre-edit checkpoint tag as the repo's `/rollback` convention.

## Risk Assessment
- **High:** the credential that can move `main`. Mitigations: App token only in one subprocess env, minted per
  landing, never argv/log/exception; `load_creds` refuses a group/other-readable file; the exact push argv is a
  test; the bypass also allows force pushes (G2 row 4), so the argv test is a safety test, and the optional second
  ruleset (Q6) is the server-side net. Do not turn `land` on before G1 PASS.
- **High:** the PEM is written to a 0600 temp file for the signing call (openssl has no stdin key option together
  with stdin data). Dir is 0700 under the queue user's temp, deleted in `finally`; residual risk is a crash between
  write and delete (leaves a 0600 file only the queue user reads).
- **Medium:** git env-based credential helper (`GIT_CONFIG_COUNT`, git 2.31+) and `gh auth git-credential` honouring
  `GH_TOKEN` for an App installation token (`ghs_`): not yet proven on the Air. The INSTALL A6
  smoke test (a prerequisite for `land` 1) proves it; if the helper fails, `PUSH_AUTH = "extraheader"` (Step 4).
- **Medium:** latency and starvation from the oracle gate (Q1), and the second batch of a pair always rebuilds after
  the first lands (trunk moved). Alerts will fire during soak-less operation; that is D-002 working as designed.
- **Medium:** a stale oracle journal entry for a batch cancelled by `apply_stale` can still be picked and run once
  (`oracle_start._pick`, line 87-90, does not look at the batch state). It wastes one idle suite and cannot cause a
  landing (the batch is no longer `would_land`). Left as is; noted for the owner.
- **Medium:** blast radius: `dispatch.py` (imported by CLI, board, oracle tests), `batch.py` (used by bisect, reaper,
  oracle, eta) and `dispatch_stats.py` are widely imported; changes are additive with defaults (`count_would_land=False`,
  `lander=None`). Project-graph hubs were not queried (no shell); the implementer runs
  `project-graph.py query <file> --direction in` for those three and records it.
- **Low:** docs only for the owner-install steps; no host or secret enters the repo.
- Resolved: Phase 0 prior searches, `app.json` keys (`id`, `pem`), `ck decide match` ids (D-001, D-002, G-046).
  Hand-built Air pieces recorded in the handoff: `/Users/Shared/ck-queue/inbox` (ckqueue:staff 770),
  owner-user ck at `~/.local/ck-queue/venv/bin/ck`, `CK_QUEUE_REMOTE_CK`; Step 8 folds them into docs.

## Code Quality
- `app_token.py` - single responsibility: turn App credentials into one installation token. `app_token_io.py` - the
  two real effects (openssl, https) behind function ports.
- `land_git.py` - git effects for landing only. `land_rules.py` - pure decisions. `land.py` - orchestration and
  transitions. `alerts.py` - D-002 events only.
- New cases are added by: a row in `land_rules.REASONS` plus its CANCEL/skip classification; a new alert reason is a
  branch in `alerts.reason_for` with a table-driven test row, not a new module.
- Limits: functions <= 50 lines, complexity <= 10, <= 5 params (`recheck` takes a small frozen `RecheckInput`
  dataclass instead of eight arguments), nesting <= 4; new source files <= 200 lines, test files < 200.
- No module-level mutable state: only immutable constants (`frozenset`, tuples); ports are injected through
  `LandDeps` / constructor arguments.
- Over-limit functions touched: `Dispatcher._tick` (`dispatch.py:203-235`, 33 lines) and `follow_up`
  (`dispatch_follow.py:54-77`) gain a few lines each; both stay under 50; the land and alerts logic lives in the new
  modules, not in them.
