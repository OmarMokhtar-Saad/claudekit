"""quarantine_store.py - append-only flake quarantine register (JSON lines).

Pure functions: every path and date is an argument, no module state. A row is
{"test", "owner", "ticket", "date", "verdict", "runs"}. Python 3.9, stdlib only.
"""

import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

DEFAULT_STORE = ".claude/knowledge/quarantine.jsonl"
MAX_AGE_DAYS = 30
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def validate_test_id(test: str) -> None:
    if not test or not test.strip():
        raise ValueError("test id must not be empty")
    if _CONTROL.search(test):
        raise ValueError("test id must not contain control characters")
    if test.startswith("-"):
        raise ValueError("test id must not start with '-' (would read as a runner option)")


def validate_entry(test: str, owner: str, ticket: str) -> None:
    validate_test_id(test)
    if not owner or not owner.strip():
        raise ValueError("owner must not be empty")
    parsed = urlparse(ticket or "")
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("ticket must be an https:// URL with a host")


def make_row(test: str, owner: str, ticket: str, today: date, runs: Sequence[str],
             evidence: Optional[str] = None) -> Dict[str, Any]:
    row: Dict[str, Any] = {
        "test": test, "owner": owner.strip(), "ticket": ticket,
        "date": today.isoformat(), "verdict": "flake", "runs": list(runs),
    }
    if evidence:
        row["failure_log_sha256"] = evidence
    return row


def _ends_without_newline(fh: Any) -> bool:
    fh.seek(0, 2)
    if fh.tell() == 0:
        return False
    fh.seek(-1, 2)
    return bool(fh.read(1) != b"\n")


def append_row(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as fh:
        lead = "\n" if _ends_without_newline(fh) else ""
        fh.write((lead + json.dumps(row) + "\n").encode("utf-8"))


def read_rows(path: Path) -> Tuple[List[Dict[str, Any]], int]:
    """Return (valid rows in file order, malformed line count)."""
    if not path.exists():
        return [], 0
    rows: List[Dict[str, Any]] = []
    bad = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            date.fromisoformat(row["date"])
            if not isinstance(row.get("test"), str):
                raise ValueError("test")
        except (ValueError, KeyError, TypeError):
            bad += 1
            continue
        rows.append(row)
    return rows, bad


def effective_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One row per test id: the newest date; the same date -> the later line wins."""
    best: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        cur = best.get(row["test"])
        if cur is None or row["date"] >= cur["date"]:
            best[row["test"]] = row
    return list(best.values())


def expired(row: Dict[str, Any], today: date, max_age_days: int = MAX_AGE_DAYS) -> bool:
    return (today - date.fromisoformat(row["date"])).days > max_age_days


def list_entries(path: Path, today: date, out: Any = None, err: Any = None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    rows, bad = read_rows(path)
    if bad:
        print("%d malformed line(s) skipped" % bad, file=err)
    eff = effective_rows(rows)
    if not eff:
        print("no quarantine entries", file=out)
        return 0
    rc = 0
    for row in eff:
        stale = expired(row, today)
        rc = 1 if stale else rc
        print("%s owner=%s ticket=%s date=%s%s" % (
            row["test"], row.get("owner", ""), row.get("ticket", ""), row["date"],
            " EXPIRED" if stale else ""), file=out)
    return rc


def store_path(arg: Optional[str]) -> Path:
    return Path(arg or DEFAULT_STORE)
