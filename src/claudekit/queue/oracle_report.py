"""The G1 counter: summarize the oracle journal and render PASS / COUNTING / FAIL (Decision 7)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, List, Tuple

from claudekit.queue import batch as bt
from claudekit.queue.oracle_store import Journal
from claudekit.queue.oracle_types import OracleEntry

NEED_DAYS = 7.0
NEED_BATCHES = 10
_UNDECIDED = ("pending", "running", "yielding")
_DECIDED = ("match", "mismatch")
Rows = Tuple[Dict[str, Any], ...]


@dataclass(frozen=True)
class Report:
    since: str
    days: float
    counted: int
    matches: int
    mismatches: int
    flakes: int
    undecided: int
    unresolved: int
    ci_failed: int
    ci_pending: int
    ci_unknown: int
    remaining_days: float
    remaining_batches: int
    blocked_by: Tuple[str, ...]
    restarts: Tuple[Dict[str, Any], ...]
    g1: str
    mismatch_rows: Rows
    flake_rows: Rows
    ci_rows: Rows
    unresolved_rows: Rows
    free_losses: int = 0


def _days(since: str, now: datetime) -> float:
    start = bt.parse_iso(since)
    return round(max(0.0, (now - start).total_seconds() / 86400), 2) if start else 0.0


def _failed_checks(entry: OracleEntry) -> List[str]:
    return sorted({name for m in entry.ci_members for name in m.failed})


def _rows(entries: List[OracleEntry], kind: str) -> Rows:
    if kind == "mismatch":
        return tuple({"parent": e.parent_id, "exit": e.exit, "failed_tests": e.failed_tests[:10]}
                     for e in entries)
    if kind == "flake":
        return tuple({"parent": e.parent_id, "first_fail": (e.first_fail or {}).get("run_id")}
                     for e in entries)
    if kind == "ci":
        return tuple({"parent": e.parent_id, "verdict": e.ci_verdict,
                      "checks": _failed_checks(e), "note": e.note} for e in entries)
    return tuple({"parent": e.parent_id, "reason": e.note or "unresolved", "tries": e.tries,
                  "free_losses": e.free_losses} for e in entries)


def _blockers(days: float, counted: int, undecided: int, unresolved: int,
              pending: int, unknown: int, notes: List[str]) -> Tuple[str, ...]:
    out = []
    for name, count in (("undecided", undecided), ("unresolved", unresolved),
                        ("ci_pending", pending), ("ci_unknown", unknown)):
        if count:
            out.append(f"{name} {count}")
    if days < NEED_DAYS:
        out.append(f"days remaining {round(NEED_DAYS - days, 2)}")
    if counted < NEED_BATCHES:
        out.append(f"batches remaining {NEED_BATCHES - counted}")
    return tuple(out + sorted(set(notes)))


def summarize(journal: Journal, now: datetime) -> Report:
    mine = [e for e in journal.entries if e.would_land_at >= journal.since]
    done = [e for e in mine if e.state in _DECIDED]
    mism = [e for e in done if e.state == "mismatch"]
    flakes = [e for e in done if e.flake]
    ci_bad = [e for e in done if e.ci_verdict == "failed"]
    ci_pend = [e for e in done if e.ci_verdict == "pending"]
    ci_unk = [e for e in done if e.ci_verdict == "unknown"]
    undecided = [e for e in mine if e.state in _UNDECIDED]
    unresolved = [e for e in mine if e.state == "unresolved"]
    days = _days(journal.since, now)
    notes = [e.note for e in unresolved + ci_unk if e.note in ("suite_timeout", "oracle_ci_forbidden")]
    blocked = _blockers(days, len(done), len(undecided), len(unresolved),
                        len(ci_pend), len(ci_unk), notes)
    failing = bool(mism or ci_bad)
    passing = (days >= NEED_DAYS and len(done) >= NEED_BATCHES and not failing
               and not undecided and not unresolved and not ci_pend and not ci_unk)
    return Report(
        journal.since, days, len(done), len(done) - len(mism), len(mism), len(flakes),
        len(undecided), len(unresolved), len(ci_bad), len(ci_pend), len(ci_unk),
        round(max(0.0, NEED_DAYS - days), 2), max(0, NEED_BATCHES - len(done)),
        () if passing else blocked, tuple(journal.restarts[-1:]),
        "FAIL" if failing else "PASS" if passing else "COUNTING",
        _rows(mism, "mismatch"), _rows(flakes, "flake"), _rows(ci_bad + ci_pend + ci_unk, "ci"),
        _rows(unresolved, "unresolved"),
        free_losses=sum(e.free_losses for e in mine))


def as_dict(report: Report) -> Dict[str, Any]:
    out = asdict(report)
    out["blocked_by"] = list(report.blocked_by)
    return out


def render(report: Report) -> str:
    r = report
    lines = [f"G1 oracle: {r.g1}",
             f"since {r.since}  days {r.days} of {NEED_DAYS:g}  counted {r.counted} of {NEED_BATCHES}",
             f"matches {r.matches}  mismatches {r.mismatches}  flakes {r.flakes}  "
             f"unresolved {r.unresolved}  undecided {r.undecided}",
             f"ci failed {r.ci_failed}  pending {r.ci_pending}  unknown {r.ci_unknown}"]
    if r.free_losses:
        lines.append(f"free re-runs {r.free_losses}")
    lines += [f"mismatch {x['parent']} exit {x['exit']} {', '.join(x['failed_tests'])}"
              for x in r.mismatch_rows]
    lines += [f"flake {x['parent']} (first failed run {x['first_fail']})" for x in r.flake_rows]
    lines += [f"ci {x['verdict']} {x['parent']} {', '.join(x['checks'])} {x['note']}".rstrip()
              for x in r.ci_rows]
    lines += [f"unresolved {x['parent']}: {x['reason']}"
              + (f" (free re-runs {x['free_losses']})" if x["free_losses"] else "")
              for x in r.unresolved_rows]
    if r.blocked_by:
        lines.append("blocked_by: " + "; ".join(r.blocked_by))
    if r.g1 == "FAIL":
        lines.append("fix, then run `ck queue oracle restart --yes` in a terminal")
    for row in r.restarts:
        lines.append(f"last {row.get('kind')} {row.get('at')} by {row.get('by')} "
                     f"(was counted {row.get('counted')}, mismatches {row.get('mismatches')}, "
                     f"ci_failed {row.get('ci_failed')}) {row.get('reason', '')}".rstrip())
    return "\n".join(lines)
