"""`ck queue approve|drop|pause|resume|mine|adopt|grant`. Heavy imports stay inside the functions."""
from __future__ import annotations

import argparse
import sys

NAMES = ("approve", "drop", "pause", "resume", "mine", "adopt", "grant")
_PR_VERBS = ("approve", "drop")


def add_parsers(qsub, common: argparse.ArgumentParser) -> None:
    for verb in _PR_VERBS:
        sp = qsub.add_parser(verb, parents=[common], help="Refused: the owner types /queue " + verb)
        sp.add_argument("pr", type=int, help="PR number")
    for verb in ("pause", "resume"):
        qsub.add_parser(verb, parents=[common], help="Refused: the owner types /queue " + verb)
    mine_p = qsub.add_parser("mine", parents=[common], help="Open PRs of this session's work id")
    mine_p.add_argument("--json", action="store_true", dest="as_json",
                        help="One JSON line: work_id, repo, pr, head_sha, state, last_event_id")
    adopt = qsub.add_parser("adopt", parents=[common],
                            help="Let the next session in this folder adopt a PR's work id")
    adopt.add_argument("pr", type=int, help="PR number")
    grant = qsub.add_parser("grant", help="Air: receive a grant from stdin (the owner's prompt)")
    grant.add_argument("--json", nargs="?", const="-", choices=("-",), required=True,
                       help="Read the JSON payload from stdin (the ssh call passes '-')")
    grant.add_argument("--config", metavar="FILE", help="Queue config file (role and dirs)")


def refuse(args) -> int:
    """No config, no filesystem: an agent running this through Bash only gets the refusal."""
    pr = getattr(args, "pr", None)
    typed = args.queue_cmd + (f" {pr}" if pr is not None else "")
    print(f"ck queue {args.queue_cmd}: grants are recorded only from the owner's typed prompt. "
          f"Ask the owner to type: /queue {typed}", file=sys.stderr)
    return 2


def _session_record(env):
    from datetime import datetime, timezone

    from claudekit.queue import sessions as sess

    sid = env.get("CLAUDE_CODE_SESSION_ID")
    if not isinstance(sid, str) or sess.SESSION_ID_RE.fullmatch(sid) is None:
        return None
    store = sess.SessionStore(sess.default_root(), lambda: datetime.now(timezone.utc))
    return store.load(sid)


def _store(args):
    from datetime import datetime, timezone
    from pathlib import Path

    from claudekit.queue import config
    from claudekit.queue.store import Store

    if args.root:
        read_dir = Path(args.root)
    else:
        read_dir = config.load(Path(args.config) if args.config else None).read_dir()
    return Store(read_dir, lambda: datetime.now(timezone.utc))


def _repos(store, repo):
    return [repo] if repo else store.repos()


def mine(args) -> int:
    import json
    import os

    from claudekit.queue import checks, config, workid
    from claudekit.queue.schema_types import TERMINAL
    from claudekit.queue.store import StoreError

    rec = _session_record(os.environ)
    env_id = os.environ.get("CK_WORK_ID")
    work_id = env_id if workid.valid_work_id(env_id) else (rec.work_id if rec else None)
    if work_id is None:
        print("no work id for this session", file=sys.stderr)
        return 1
    rows = []
    try:
        store = _store(args)
        for repo in _repos(store, args.repo or (rec.repo if rec else None)):
            for entry in store.load(repo).entries:
                if entry.work_id != work_id or entry.state in TERMINAL:
                    continue
                if args.as_json:
                    rows.append({"work_id": work_id, "repo": repo, "pr": entry.pr,
                                 "head_sha": entry.head_sha, "state": entry.state,
                                 "last_event_id": entry.events[-1].id if entry.events else None})
                else:
                    print(f"#{entry.pr} {entry.state} {checks.clean_text(entry.title, 200)}")
    except (StoreError, config.ConfigError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps(rows))
    return 0


def adopt(args) -> int:
    import os
    from datetime import datetime, timezone

    from claudekit.queue import config, sessions
    from claudekit.queue.store import StoreError

    rec = _session_record(os.environ)
    try:
        store = _store(args)
        for repo in _repos(store, args.repo or (rec.repo if rec else None)):
            entry = next((e for e in store.load(repo).entries if e.pr == args.pr), None)
            if entry is not None:
                sessions.write_adopt(sessions.default_root(), os.getcwd(), entry.work_id,
                                     datetime.now(timezone.utc))
                print(f"the next session started in this folder within 24 h will adopt "
                      f"{entry.work_id}")
                return 0
    except (StoreError, config.ConfigError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"adopt: PR {args.pr} not found in the queue", file=sys.stderr)
    return 1


def dispatch(args) -> int:
    if args.queue_cmd == "mine":
        return mine(args)
    if args.queue_cmd == "adopt":
        return adopt(args)
    if args.queue_cmd == "grant":
        from claudekit.cli.queue import grant

        return grant.run_grant(args)
    return refuse(args)
