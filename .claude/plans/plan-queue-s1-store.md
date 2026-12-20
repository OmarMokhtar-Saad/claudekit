# Plan: queue S1 — state store, inbox, `ck queue status|show`

Tier: 3
Blueprint: plan/queue-flow branch, .claude/plans/plan-queue-flow-blueprint.md (APPROVED 91, round 2, 2026-12-20),
step S1 plus "Data schema", "Architecture" (single writer + inbox) and "Common to every step". Carry-over notes:
.claude/plans/plan-queue-flow-carryover.md on the same branch (S1 items applied below).
Branch: feat/queue-s1-store (worktree ../claudekit-wt-queue-s1, from origin/main ffa4a067).
Round 2 (round 1: REVISE 86 + panel 0 blocker / 10 major; every finding is answered in "Round-1 fixes" at the end).

Files:
  `src/claudekit/queue/__init__.py`, `src/claudekit/queue/schema.py`, `src/claudekit/queue/schema_types.py`,
  `src/claudekit/queue/store.py`, `src/claudekit/queue/inbox.py`, `src/claudekit/queue/handlers.py`,
  `src/claudekit/queue/checks.py`, `src/claudekit/queue/config.py`,
  `src/claudekit/cli/queue/__init__.py`, `src/claudekit/cli/queue/status.py`, `src/claudekit/cli/main.py`,
  `tests/queue_flow/__init__.py`, `tests/queue_flow/helpers/__init__.py`, `tests/queue_flow/helpers/fakes.py`,
  `tests/queue_flow/test_schema.py`, `tests/queue_flow/test_store.py`, `tests/queue_flow/test_store_lock.py`,
  `tests/queue_flow/test_inbox.py`, `tests/queue_flow/test_inbox_hostile.py`, `tests/queue_flow/test_handlers.py`,
  `tests/queue_flow/test_config.py`, `tests/queue_flow/test_cli_status.py`, `changelog.d/queue-s1-store.md`

## Overview
First brick of the owner's PR queue: the on-disk queue file, the inbox the single writer drains, and a read-only
CLI. Nothing writes to GitHub; no hook, settings change or slash command, so component counts don't move. The
blueprint's "gen-docs outputs" therefore reduce to `gen-docs.py --check` / `gen-registry.py --check` passing; if
either drifts, stop and amend Files (no hand edits).

## Goals / non-goals
Goals: versioned queue file with atomic, locked writes; a crash-safe multi-writer inbox drained by one ingester;
`ck queue status|show` that reads without writing. Non-goals (later steps): queue cap 50 (S7/S11), 14-day log
rotation and `log.jsonl` writes (S11), position/ETA computation (S11; S1 prints the stored value, null until then),
grant/adopt handlers (S8), mirror freshness (S11 writes `stats.mirror_at`; S1 only shows it).

## Agreed rules checked
`ck decide match --text "merge queue store claudekit cli"` → D-001, D-002, G-001, G-004, G-034 (none constrain S1:
S1 never merges or lands). G-040 applies: no module-level mutable state; root, clock, uuid factory and config are
injected; each source file ≤ 300 lines, each test file ≤ 200; repeated checks live in one helper (`checks.py`).
Iron Law: this plan, reviewed and recorded, is the plan-gate allowlist.

## Alternatives considered
- **Storage: one JSON file per repo (chosen)** vs SQLite. SQLite gives transactions for free, but the Pro reads an
  rsync mirror (S11) and a copied live SQLite file with a WAL can be stale or unreadable (known macOS mode=ro/WAL
  trap); one small JSON file per repo is atomic under `os.replace`, diffable and rsync-safe. Size is bounded
  (≤ 50 open entries × 200 events).
- **Locking: `fcntl.flock` + atomic rename (chosen)** vs rename only. Rename alone makes each write atomic but
  loses updates when two writers load→mutate→save at once; the lock serializes the read-modify-write.
- **Writers: inbox directory (chosen)** vs a socket/daemon or direct writes. Direct writes from many sessions on two
  Macs need cross-machine locks; a socket needs a long-lived daemon on every machine. An inbox of
  write-then-rename files works locally and over ssh (S8), and the one ingester is the only state writer.

## Design
- `schema_types.py`: plain `@dataclass` (mutable, not frozen) types, fields exactly the blueprint "Data schema":
  - `Queue(version:int=1, repo:str, trunk:str="main", paused:bool=False, next_event_id:int=1,
    entries:list[Entry], batches:list[Batch], stats:Stats)`
  - `Entry(pr:int, title:str, author:str, head_sha:str, base:str, work_id:str, machine:str, state:str,
    labels:list[str], ready_at:str|None, enqueued_at:str, merged_at:str|None, batch_id:str|None,
    position:int|None, eta_s:int|None, attempts:int=0, failure_reason:str|None, failed_tests:list[str],
    over_20min:bool=False, events:list[Event])`
  - `Event(id:int, at:str, state:str, note:str)`; `Batch(id, base_sha, staging_sha, members:list[{pr, head_sha}],
    state, nonce, started_at, finished_at:str|None, worktree, created_by="dispatcher")`
  - `Stats(median_suite_s:int|None=None, setup_s:int=0, red_rate_last20:float=0.0, batches_total:int=0,
    over_20min_total:int=0, last_tick_at:str|None=None, pro_reachable_at:str|None=None,
    mirror_at:str|None=None)`.
  - Constants (immutable tuples): `STATES = ("queued","ready","testing","bisecting","merged","failed",
    "cancelled","removed")`, `TERMINAL = ("merged","failed","cancelled","removed")`, `BATCH_STATES` per blueprint.
  - Required keys = every field without a default above; times are ISO-8601 UTC strings.
- `schema.py`: `to_dict(obj)` / `queue_from_dict(d)` (and per-type helpers). Raises `SchemaError(reason)` on:
  missing required key, wrong type, unknown state, `version != 1`, sha not 40 lowercase hex, repo not valid.
  Untrusted strings (title, note, author, failure_reason) go through `checks.clean_text(s, cap)`: strips C0/C1
  control characters (every code point 0x00-0x1f and 0x7f-0x9f, newlines and tabs included) and caps length (title 200, note 500,
  others 200). Split exists so each file stays ≤ 300 lines.
- `checks.py` (the one helper for repeated checks): `is_sha40(s)`, `valid_repo(s)` (`^[A-Za-z0-9._-]{1,100}$`, not
  `.`/`..`), `clean_text(s, cap)`, and `append_event(queue, entry, state, note, now)` — the only writer of
  `entry.events`: id = `queue.next_event_id` (repo-wide, then +1), note via `clean_text`, sets `entry.state`, trims
  to the last 200 events (S1 drops the trimmed ones; S11 moves them to the log).
- `store.py`: `class Store(root: Path, clock: Callable[[], datetime])`; `StoreError(path, reason)`.
  - `path(repo)` = `root/<repo>.json` after `valid_repo` (else `StoreError`).
  - `load(repo)`: **no lock, never writes or mkdirs** (safe on the read-only mirror). Missing file → empty
    `Queue(repo=repo)`. Corrupt JSON / `SchemaError` (incl. version 2) → `StoreError`; file untouched.
  - `_write_unlocked(queue)`: `root.mkdir(parents=True, exist_ok=True)`, write `<file>.tmp-<pid>`, `os.fsync`,
    `os.replace`; on any exception remove the tmp file.
  - `transaction(repo, timeout: float | None = None)`: context manager. Opens `root/.lock`, takes `fcntl.flock
    LOCK_EX`; with a timeout, polls `LOCK_EX|LOCK_NB` every 20 ms and raises `LockTimeout` when it runs out. Yields
    the loaded `Queue`; on normal exit calls `_write_unlocked` once; on exception writes nothing (rollback = the
    file is unchanged). Lock released in `finally`. **No public `save()`** — all writes go through `transaction`,
    so there is no nested flock and no self-deadlock. One lock file per root (fine at this scale; noted for S11).
  - `repos()` lists `*.json` stems, skipping dotfiles, `*.tmp-*`, `log.jsonl`. `sweep_tmp()` removes
    `*.tmp-*` files older than 1 h (called by ingest; crashed-writer leftovers).
- `inbox.py`: `class Inbox(dir: Path, clock, uuid_factory)`; `MAX_BYTES = 16384`.
  - `drop(kind, payload) -> Path`: kind in `("enqueue","grant","adopt")`, payload a JSON object, encoded ≤ 16 KB
    (else `ValueError`). Writes `<YYYYmmddTHHMMSSffffffZ>-<uuid>.json.tmp`, fsync, `os.replace` to `.json`.
  - `ingest(store, handlers) -> dict`: `store.sweep_tmp()`; deletes `.json.tmp` files older than 1 h; then for each
    `*.json` in name order: `lstat` → skip (reject) non-regular files and symlinks; size > `MAX_BYTES` → reject
    unread; parse; unknown kind / bad JSON / not an object / no handler / handler `ValueError` → reject. A good
    file runs as **one `store.transaction(payload["repo"])` per file**, the handler mutating the yielded queue;
    a handler exception leaves the state file unchanged (transaction writes nothing) and the file is rejected.
    Success → file deleted. Returns `{"ingested": n, "rejected": m}`. Concurrent ingesters are safe because every
    mutation is inside the per-root lock; a file another ingester already took (FileNotFoundError on open/unlink)
    is skipped, not counted.
  - Reject = `os.replace` into `dir/rejected/` plus `<name>.why` holding one line `reason: <clean_text, cap 200>`.
    `rejected/` keeps the newest 200 files (oldest pairs deleted on each reject).
- `handlers.py`: `enqueue(queue, payload, now)` (the handler signature is `(queue, payload, now)`; ingest passes the
  transaction's queue and `store.clock()`). Validates `{repo, pr:int>0, head_sha:sha40, work_id:str,
  machine in ("pro","air"), title:str}` plus optional `author`, `base` (default `queue.trunk`) — else `ValueError`.
  New (repo, pr): append `Entry(state="queued", events=[], enqueued_at=now, ...)` then
  `append_event(queue, entry, "queued", "enqueued", now)`. Existing open entry, same sha → no-op (no event);
  new sha → `head_sha` updated + `append_event(..., entry.state, "head changed <old7>→<new7>", now)`. Existing
  terminal entry → re-queued as a new attempt (`attempts += 1`, state queued, event). `HANDLERS = {"enqueue":
  enqueue}` is a module constant mapping (read-only use; callers may pass their own dict).
- `config.py`: `Config(role, state_dir, inbox_dir, mirror_dir, air_host, trunk)`; `ConfigError`.
  `load(path: Optional[Path])`: missing file → role "air", dirs `~/.claude/queue/{state,inbox,mirror}`,
  `air_host=None` (no host defaults: claudekit is public), `trunk={}`. Malformed JSON, non-object, or role not in
  `("pro","air")` → `ConfigError`. `read_dir()` = mirror_dir when role is "pro", else state_dir.
- `cli/queue/__init__.py`: `add_parser(sub)` builds `ck queue` with sub-subcommands `status` and `show PR`
  (`PR` positional `int`, > 0); common flags `--root DIR`, `--config FILE`, `--repo R`, `--json`. `--root` **skips
  config loading entirely** (read dir = DIR); otherwise `config.load(--config)` and `read_dir()`. `run(args) -> int`.
- `cli/queue/status.py`:
  - `status`: for each repo (or only `--repo`), entries whose state is not in `TERMINAL`, in enqueued order. Text:
    `repo #pr state title` per line (title already cleaned; printed via `clean_text` again as defence); JSON: list
    of `{repo, pr, state, title, head_sha, position, eta_s}` (stored values; null in S1). A final text line
    `mirror: <stats.mirror_at or "unknown">` when the read dir is the mirror (role pro), so a stale mirror is
    visible; missing read dir → same as empty. Empty → `[]` with `--json`, "queue empty" otherwise. Exit 0.
  - `show PR`: the entry plus its events (text or JSON). Not found → stderr "not in queue", exit 1. Found in more
    than one repo without `--repo` → stderr "ambiguous: PR in <repos>; pass --repo", exit 2.
  - `StoreError` / `ConfigError` → stderr message with the path, exit 2. The status path never writes (load only).
- `cli/main.py`, anchored on symbols, not line numbers: next to the `decide` `add_parser` call, one
  `claudekit.cli.queue.add_parser(sub)` call; in the commands dict, `"queue": cmd_queue` beside `"decide":
  cmd_decide`; `cmd_queue` defined next to `cmd_flow` and lazily imports `claudekit.cli.queue.run` (same pattern).
  main.py is already > 3,000 lines and is exempt from the 300-line limit; the diff adds ≤ 10 lines.
- Imports are absolute (`from claudekit.queue import store`); nothing is run as a script from inside these
  packages (stdlib `queue` shadowing). Python 3.9: `from __future__ import annotations` in every module, so
  `X | None` in annotations is fine; any type used at runtime (isinstance, casts) uses `typing.Optional`/tuples.

## Code quality
Functions ≤ 50 lines, ≤ 5 parameters; no module-level mutable state (constants are tuples or read-only mappings);
clock, uuid factory, root and config injected. Size limits are checked in Verify by `wc -l` (lint has no file-size
rule in this repo; adding one is out of scope).

## Tests (tests/queue_flow/, package `queue_flow` so it can't shadow stdlib `queue`)
tests/ has no `__init__.py`, so pytest's rootdir-insert puts tests/ on sys.path and helpers import as
`from queue_flow.helpers.fakes import ...`. Process tests use the `spawn` context and `multiprocessing.Event` /
`Queue` handshakes — no timing assertions.
- helpers/fakes.py: `FixedClock`, `seq_uuid()`, `make_entry(**kw)`, `tmp_store(tmp_path)`, `enqueue_payload(pr,
  sha=...)` (repo fixed "demo"), and top-level worker functions for spawn (`drop_many(dir, start, n)`,
  `hold_lock(root, held_evt, release_evt)`, `try_lock(root, result_q)`).
- test_schema.py: round-trip; each `SchemaError` (version 2, bad sha, unknown state, missing key, bad repo);
  title capped at 200; control characters (`\x1b[31m`, `\x07`, `\x9b`) stripped from title and note.
- test_store.py: missing file → empty queue and the root dir is **not created**; transaction commit → load equal;
  exception inside transaction → file bytes unchanged; corrupt file and version-2 file → `StoreError`, bytes
  unchanged; repo `../x` and `..` refused; `sweep_tmp` removes an old `*.tmp-*`, keeps a fresh one.
- test_store_lock.py: child A holds the transaction (signals `held_evt`); child B calls
  `transaction(timeout=0.2)` → reports `LockTimeout` through the result queue; after `release_evt`, B succeeds.
  A transaction that mutates and exits returns (no self-deadlock; pytest-timeout 10 s on the test).
- test_inbox.py: 2 processes × 100 `drop()` with distinct PRs (`pr = 1000*proc + i`, repo "demo") then one
  `ingest` → 200 entries, events ids 1..200 unique, 0 lost, inbox empty (cap of 50 is S7/S11, not S1); **two
  concurrent `ingest` processes** over 200 dropped files → still 200 entries, 200 unique event ids, counts sum to
  200; `.json.tmp` files ignored (fresh) / swept (> 1 h).
- test_inbox_hostile.py: bad JSON, non-object, unknown kind, handler `ValueError` → `rejected/` + `.why`, state
  file unchanged; file > 16 KB rejected unread; symlink and directory named `x.json` rejected without following;
  `drop()` refuses > 16 KB and bad kind; `rejected/` keeps 200 newest.
- test_handlers.py: new enqueue → entry queued + one event; same sha → no-op; new sha → head updated + event;
  terminal entry re-queued with attempts 1; each invalid field → `ValueError`.
- test_config.py: missing file → defaults, `air_host` None; role pro → `read_dir` = mirror; malformed JSON and
  role "x" → `ConfigError`.
- test_cli_status.py (subprocess `python3 -m claudekit.cli.main queue ...`, `HOME` set to a tmp dir): `status
  --json --root <empty tmp>` prints exactly `[]`, exit 0, and the tmp tree is unchanged after; 2-repo fixture →
  open entries only; text output with an ANSI title prints no ESC byte; `show` found / not found (exit 1) /
  ambiguous (exit 2); corrupt file and version-2 file → exit 2 with the path on stderr, bytes unchanged;
  `--config` with role "x" → exit 2.

## Verify
```bash
python3 -m pytest tests/queue_flow -q
ruff check src/ tests/ scripts/ .claude/operations/scripts/
mypy
python3 scripts/gen-docs.py --check && python3 scripts/gen-registry.py --check
ck queue status --json --root "$(mktemp -d)"   # prints [] and exits 0 (installed editable)
wc -l src/claudekit/queue/*.py src/claudekit/cli/queue/*.py | awk '$2!="total" && $1>300{print; f=1} END{exit f}'
wc -l tests/queue_flow/*.py tests/queue_flow/helpers/*.py | awk '$2!="total" && $1>200{print; f=1} END{exit f}'
```
Full suite: not here (one suite at the top of the stack, G-035, on the Pro).

## Done when
All Verify commands pass (incl. both `wc -l` gates; main.py exempt); changelog.d entry present (`### Added`).

## Risks
- `fcntl` is POSIX-only: claudekit targets macOS/Linux already (bash-3.2/macOS rule); documented in the module.
- Multiprocessing tests can be slow on CI: `spawn` context, event handshakes, pytest-timeout per test.
- One `.lock` per root serializes all repos; acceptable for one dispatcher, revisit in S11 if ticks contend.

## Rollback
Revert the PR. No other code reads the store yet; no user state is created unless `ck queue` is run (and
`status` creates none).

## Round-1 fixes (REVISE 86 + design/readiness critics)
- Nested flock deadlock → no public `save()`; `transaction` uses `_write_unlocked`; no-deadlock test.
- Ingest lock scope / rollback / concurrent ingest → one transaction per file, exception = no write; 2-ingester test.
- Timing-based lock test → `timeout` + `LOCK_NB` polling, Event handshake.
- Inbox hostile files → lstat, size cap before parse, `.why` cap, symlink/oversize tests, rejected/ retention.
- Terminal escapes → `clean_text` strips C0/C1; ANSI test in schema and CLI.
- Size limits unenforced / no Code quality section → section added, `wc -l` gates, schema split into two files.
- Alternatives and goals/non-goals → sections added; mirror staleness shown via `mirror_at`.
- Schema fields, terminal states, position/ETA → inlined; position/eta stored values only (S11 computes).
- Distinct PRs in concurrency test; enqueue/`append_event` order and repo-wide event ids → defined.
- `--root` skips config; `show PR` shape; ambiguous → exit 2; ConfigError → exit 2; version-2 at store + CLI;
  `load` never writes; main.py anchored on symbols and exempt; Py3.9 wording fixed; tmp-file sweeping.
