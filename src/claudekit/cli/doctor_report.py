"""Machine-readable `ck doctor --json` report (stdlib only; no import of main).

The human path is untouched: its verdict takes the next step ONLY from an explicit
`fix_cmd`. This module adds a fallback table used for the JSON `fix_next` alone, so every
failing or warning check carries one concrete, runnable command.
"""
import hashlib
import re
import sys
from typing import Dict, List, Optional, Tuple

SCHEMA_VERSION = 1
STATUS = {True: "pass", "skip": "skip", "warn": "warn"}
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_PARENS = re.compile(r"\([^)]*\)")
_DYNAMIC_TOKEN = re.compile(r"^v?\d")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_KEEP_TAIL_HEADS = ("script", "hook")

_INSTALL_NAMES = (
    r"\.claude/|Commands installed|Skills (installed|directory|registry)|Script:|Hook:|"
    r"settings\.json|Hooks config|Profile declarations|Install (version|matches)|"
    r"Wired hooks|Hook helper|Agent memory|Skill visibility"
)


def _pkg(darwin: str, linux: str) -> str:
    return darwin if sys.platform == "darwin" else linux


def _build_fallbacks() -> List[Tuple[str, str]]:
    """Ordered (regex, command) rules; first match wins; the last always matches."""
    return [
        (r"^Python ", _pkg("brew install python", "apt-get install python3")),
        (r"^Git available", _pkg("brew install git", "apt-get install git")),
        (r"^Bash available", _pkg("brew install bash", "apt-get install bash")),
        (r"^shellcheck", _pkg("brew install shellcheck", "apt-get install shellcheck")),
        (r"^Hooks can import claudekit", "pip install claudekit-agents"),
        (r"^Skills profile", "ck skill apply"),
        (r"^Skill roles", "ck skill roles apply"),
        (r"^Unmerged kit updates", "ck update --show-kept"),
        (r"^(" + _INSTALL_NAMES + ")", "ck update"),
        (r".*", "ck update"),
    ]


FIX_NEXT_FALLBACKS = _build_fallbacks()


def strip_ansi(line: str) -> str:
    return _ANSI.sub("", line)


def check_id(name: str) -> str:
    """A stable slug for a check: dynamic text (versions, counts, flags) is dropped."""
    text = _PARENS.sub(" ", name)
    head, sep, tail = text.partition(":")
    if sep and head.strip().lower() in _KEEP_TAIL_HEADS:
        tail_tokens = tail.split()
        text = head + " " + (tail_tokens[0] if tail_tokens else "")
    else:
        text = head
    tokens = [t for t in text.split() if not _DYNAMIC_TOKEN.match(t)]
    slug = _NON_ALNUM.sub("-", " ".join(tokens).lower()).strip("-")
    return slug or "check-" + _short_hash(name)  # e.g. a name with no ASCII letters


def _short_hash(name: str) -> str:
    """8 hex chars of the name with its dynamic text (parentheses, version/count tokens) dropped."""
    tokens = [t for t in _PARENS.sub(" ", name).split() if not _DYNAMIC_TOKEN.match(t)]
    return hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()[:8]


def _disambiguate(checks: List[Dict]) -> None:
    """Ids that more than one check shares get a hash suffix of the whole name, so
    "Hook helper: foo" and "Hook helper: bar" stay distinct but each stays stable."""
    counts: Dict[str, int] = {}
    for c in checks:
        counts[c["id"]] = counts.get(c["id"], 0) + 1
    for c in checks:
        if counts[c["id"]] > 1:
            c["id"] = c["id"] + "-" + _short_hash(c["name"])


def fix_next_for(name: str, status: str, fix_cmd: Optional[str]) -> Optional[str]:
    """A command for fail/warn (explicit fix_cmd first, then the table); else None."""
    if status not in ("fail", "warn"):
        return None
    if fix_cmd:
        return fix_cmd
    for pattern, command in FIX_NEXT_FALLBACKS:
        if re.search(pattern, name):
            return command
    return "ck update"


def build_report(records, tally, root, version, strict, min_score, exit_code,
                 verdict, log_lines) -> Dict:
    checks = []
    for rec in records:
        status = STATUS.get(rec.get("condition"), "fail")
        checks.append({
            "id": check_id(rec["name"]),
            "name": rec["name"],
            "status": status,
            "detail": "" if status == "pass" else rec.get("detail", ""),
            "fix_next": fix_next_for(rec["name"], status, rec.get("fix_cmd")),
        })
    _disambiguate(checks)
    nxt = next((c["fix_next"] for c in checks if c["status"] == "fail"), None)
    if nxt is None:
        nxt = next((c["fix_next"] for c in checks if c["status"] == "warn"), None)
    return {
        "schema_version": SCHEMA_VERSION,
        "kit_version": version,
        "root": root,
        "exit_code": exit_code,
        "ok": exit_code == 0,
        "strict": bool(strict),
        "min_score": min_score,
        "score": tally.get("score", 0),
        "summary": {
            "passed": tally.get("passed", 0),
            "warned": tally.get("warned", 0),
            "failed": tally.get("failed", 0),
            "skipped": tally.get("skipped", 0),
            "applicable": tally.get("applicable", 0),
        },
        "verdict": verdict,
        "next": nxt,
        "checks": checks,
        "log": [strip_ansi(ln) for ln in log_lines],
    }


def error_report(msg: str, log_lines=(), version=None, root=None) -> Dict:
    """Same top-level keys as `build_report`, plus `error`."""
    report = build_report([], {}, root, version, False, None, 1, msg, log_lines)
    report["ok"] = False
    report["error"] = msg
    return report
