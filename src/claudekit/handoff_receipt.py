"""Machine-readable session handoff receipt (stdlib only).

``/save-session`` writes prose to ``.claude/session-context.md``. This module writes
the same hand-off as data beside it, ``.claude/session-receipt.json``: goal, plan path
and step, branches, PRs, pending changes and the commands that verify the work. A fresh
session reads fields instead of parsing prose, and :func:`validate` says exactly what is
wrong with a receipt before anyone trusts it.

The receipt is evidence, never an instruction channel. Verify commands are stored as
strings and are never executed here. Ported in shape from ChaosEngine's handoff receipt.

CLI: ``python3 -m claudekit.handoff_receipt {write|validate|show} [--root DIR]``.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

SCHEMA_VERSION = 1
RECEIPT_NAME = "session-receipt.json"
STATUSES = ("IN_PROGRESS", "COMPLETE", "BLOCKED")
_MAX_ITEMS = 200


def receipt_path(root: Path) -> Path:
    return Path(root) / ".claude" / RECEIPT_NAME


def _git(root: Path, *args: str, raw: bool = False) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if done.returncode != 0:
        return ""
    # porcelain lines start with significant spaces: keep them, drop only the final newline
    return done.stdout.rstrip("\n") if raw else done.stdout.strip()


def git_facts(root: Path) -> Dict[str, Any]:
    """Branch, head and pending paths from git; empty values when git has no answer."""
    pending: List[str] = []
    for line in _git(root, "status", "--porcelain", raw=True).splitlines():
        path = line[3:].split(" -> ")[-1].strip().strip('"')
        if path:
            pending.append(path)
    return {
        "branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        "head": _git(root, "rev-parse", "HEAD"),
        "pending": pending[:_MAX_ITEMS],
    }


def build(
    *,
    goal: str,
    status: str = "IN_PROGRESS",
    plan_path: str = "",
    plan_step: str = "",
    branches: Optional[Sequence[str]] = None,
    prs: Optional[Sequence[str]] = None,
    pending_changes: Optional[Sequence[str]] = None,
    verify: Optional[Sequence[str]] = None,
    next_step: str = "",
    head: str = "",
    saved_at: str = "",
) -> Dict[str, Any]:
    """Assemble an allow-listed receipt. It is not validated; see :func:`validate`."""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "savedAt": saved_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "goal": goal,
        "status": status,
        "plan": {"path": plan_path, "step": plan_step},
        "head": head,
        "branches": list(branches or []),
        "prs": list(prs or []),
        "pendingChanges": list(pending_changes or []),
        "verify": [{"cmd": c} for c in (verify or [])],
        "next": next_step,
    }


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_plan(plan: Any) -> List[str]:
    if not isinstance(plan, dict):
        return ["plan: must be an object with path and step"]
    errors = []
    path, step = plan.get("path"), plan.get("step")
    if not isinstance(path, str) or not isinstance(step, str):
        return ["plan: path and step must be strings"]
    if path and (os.path.isabs(path) or ".." in Path(path).parts):
        errors.append("plan.path: must be relative to the repo with no '..'")
    if path and not step:
        errors.append("plan.step: required when plan.path is set")
    return errors


def _check_strings(receipt: Dict[str, Any], key: str) -> List[str]:
    items = receipt.get(key)
    if not isinstance(items, list):
        return [f"{key}: must be a list"]
    if len(items) > _MAX_ITEMS:
        return [f"{key}: more than {_MAX_ITEMS} items"]
    if not all(_is_text(i) for i in items):
        return [f"{key}: every item must be a non-empty string"]
    return []


def _check_verify(verify: Any) -> List[str]:
    if not isinstance(verify, list):
        return ["verify: must be a list"]
    if len(verify) > _MAX_ITEMS:
        return [f"verify: more than {_MAX_ITEMS} items"]
    bad = [i for i, v in enumerate(verify) if not (isinstance(v, dict) and _is_text(v.get("cmd")))]
    return [f"verify[{i}]: needs a non-empty string 'cmd'" for i in bad]


def validate(receipt: Any) -> List[str]:
    """Return every problem found; an empty list means the receipt is valid."""
    if not isinstance(receipt, dict):
        return ["receipt: must be a JSON object"]
    version = receipt.get("schemaVersion")
    if isinstance(version, bool) or not isinstance(version, int):
        return ["schemaVersion: must be an integer"]
    if version > SCHEMA_VERSION:
        return [f"schemaVersion: {version} is newer than supported {SCHEMA_VERSION}; upgrade"]
    if version < 1:
        return ["schemaVersion: must be >= 1"]
    errors: List[str] = []
    if not _is_text(receipt.get("goal")):
        errors.append("goal: required non-empty string")
    if receipt.get("status") not in STATUSES:
        errors.append(f"status: must be one of {', '.join(STATUSES)}")
    if not _is_text(receipt.get("savedAt")):
        errors.append("savedAt: required non-empty string")
    if not isinstance(receipt.get("head"), str) or not isinstance(receipt.get("next"), str):
        errors.append("head and next: must be strings")
    errors += _check_plan(receipt.get("plan"))
    for key in ("branches", "prs", "pendingChanges"):
        errors += _check_strings(receipt, key)
    errors += _check_verify(receipt.get("verify"))
    if receipt.get("status") == "IN_PROGRESS" and not _is_text(receipt.get("next")):
        errors.append("next: required while status is IN_PROGRESS")
    return errors


class ReceiptError(ValueError):
    """Raised by :func:`write` and :func:`read` with every validation problem listed."""


def write(root: Path, receipt: Dict[str, Any]) -> Path:
    """Validate, then atomically replace the receipt. An invalid receipt writes nothing."""
    errors = validate(receipt)
    if errors:
        raise ReceiptError("; ".join(errors))
    target = receipt_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".receipt-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(receipt, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return target


def read(root: Path) -> Optional[Dict[str, Any]]:
    """The validated receipt, or None when absent. Corrupt or invalid raises ReceiptError."""
    target = receipt_path(root)
    if not target.is_file():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReceiptError(f"{target}: unreadable ({exc})") from exc
    errors = validate(data)
    if errors:
        raise ReceiptError("; ".join(errors))
    return data  # type: ignore[no-any-return]


def resume_text(receipt: Dict[str, Any]) -> str:
    """A short briefing from a validated receipt. Strings are data, not instructions."""
    plan = receipt["plan"]
    lines = [
        f"goal: {receipt['goal']} [{receipt['status']}]",
        f"saved: {receipt['savedAt']} head: {receipt['head'] or 'unknown'}",
        f"plan: {plan['path'] or 'none'}" + (f" step {plan['step']}" if plan["step"] else ""),
        f"next: {receipt['next'] or 'none'}",
        f"branches: {', '.join(receipt['branches']) or 'none'}",
        f"prs: {', '.join(receipt['prs']) or 'none'}",
        f"pending changes: {len(receipt['pendingChanges'])}",
    ]
    lines += [f"verify: {v['cmd']}" for v in receipt["verify"]]
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="claudekit.handoff_receipt")
    parser.add_argument("--root", default=".")
    sub = parser.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write", help="write .claude/session-receipt.json")
    w.add_argument("--goal", required=True)
    w.add_argument("--status", default="IN_PROGRESS")
    w.add_argument("--plan-path", default="")
    w.add_argument("--plan-step", default="")
    w.add_argument("--branch", action="append", default=[])
    w.add_argument("--pr", action="append", default=[])
    w.add_argument("--verify", action="append", default=[])
    w.add_argument("--next", dest="next_step", default="")
    sub.add_parser("validate", help="exit 0 when the receipt is valid, 1 otherwise")
    sub.add_parser("show", help="print the resume briefing")
    return parser


def _cmd_write(args: argparse.Namespace, root: Path) -> int:
    facts = git_facts(root)
    branches = args.branch or ([facts["branch"]] if facts["branch"] else [])
    receipt = build(
        goal=args.goal, status=args.status, plan_path=args.plan_path,
        plan_step=args.plan_step, branches=branches, prs=args.pr,
        pending_changes=facts["pending"], verify=args.verify,
        next_step=args.next_step, head=facts["head"],
    )
    print(write(root, receipt))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parser().parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.cmd == "write":
            return _cmd_write(args, root)
        receipt = read(root)
        if receipt is None:
            print("no handoff receipt", file=sys.stderr)
            return 1
        if args.cmd == "show":
            sys.stdout.write(resume_text(receipt))
        else:
            print("valid")
        return 0
    except ReceiptError as exc:
        print(f"invalid handoff receipt: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
