"""Runner-outage breaker: the state machine over ``Queue.outage``. Pure (no git, no Pro).

Transitions rewrite ``queue.outage`` with a normalised record; none of them touches ``paused``.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Mapping, Optional, Sequence

from claudekit.queue import batch as bt
from claudekit.queue import bisect_apply, runner_args
from claudekit.queue.checks import append_event, iso_utc
from claudekit.queue.schema_types import Entry, Queue

SUSPECT, OUTAGE = "suspect", "outage"
VIAS = ("batch", "bisect")
REASON_CAP = 200
CHARGED_NOTE = "runner check passed; attempt charged"

Record = Dict[str, Any]


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text_or_none(value: Any) -> bool:
    return value is None or isinstance(value, str)


def _suspect_ok(item: Any) -> bool:
    return (isinstance(item, dict) and _int(item.get("pr"))
            and isinstance(item.get("head_sha"), str) and item.get("via") in VIAS)


def _run_ok(run: Any) -> bool:
    if run is None:
        return True
    return (isinstance(run, dict) and runner_args.is_batch_id(run.get("id"))
            and runner_args.is_nonce(run.get("nonce")) and isinstance(run.get("sha"), str)
            and isinstance(run.get("created_at"), str) and isinstance(run.get("asked"), bool)
            and _text_or_none(run.get("asked_at")))


def _valid(raw: Any) -> bool:
    if not isinstance(raw, dict) or raw.get("state") not in (SUSPECT, OUTAGE):
        return False
    suspects, probes = raw.get("suspects"), raw.get("probes")
    return (isinstance(raw.get("since"), str) and isinstance(raw.get("reason"), str)
            and _text_or_none(raw.get("probe_at")) and _int(probes) and int(probes or 0) >= 0
            and isinstance(suspects, list) and all(_suspect_ok(s) for s in suspects)
            and _run_ok(raw.get("run")))


def _record(state: str, since: str, reason: str) -> Record:
    return {"state": state, "since": since, "reason": reason[:REASON_CAP], "probe_at": None,
            "probes": 0, "suspects": [], "run": None}


def load(queue: Queue) -> Optional[Record]:
    """A copy of the stored record; None = healthy. Garbled = ``outage`` with no suspects."""
    raw: Any = queue.outage
    if raw is None:
        return None
    if not _valid(raw):
        return _record(OUTAGE, "", "garbled outage record")
    run = raw.get("run")
    return dict(raw, suspects=[dict(s) for s in raw["suspects"]],
                run=None if run is None else dict(run))


def is_open(queue: Queue) -> bool:
    return load(queue) is not None


def trip(queue: Queue, now: datetime, why: str, suspects: Sequence[Mapping[str, Any]],
         via: str) -> None:
    """Record a fault. ``suspects`` are ``{pr, head_sha}`` maps (``batch.members``)."""
    if via not in VIAS:
        raise ValueError(f"unknown via: {via!r}")
    record = load(queue) or _record(SUSPECT, iso_utc(now), why)
    seen = {(s["pr"], s["head_sha"]) for s in record["suspects"]}
    for item in suspects:
        key = (item["pr"], item["head_sha"])
        if key not in seen:
            seen.add(key)
            record["suspects"].append({"pr": key[0], "head_sha": key[1], "via": via})
    queue.outage = record


def _eligible(entry: Entry, head_sha: str) -> bool:
    return entry.state == "ready" and entry.head_sha == head_sha and entry.batch_id is None


def canary_passed(queue: Queue, now: datetime) -> List[int]:
    """Runner healthy: charge each still-eligible suspect once, close the outage."""
    record = load(queue)
    if record is None:
        return []
    by_pr = {e.pr: e for e in queue.entries}
    charged: List[int] = []
    for suspect in record["suspects"]:
        entry = by_pr.get(suspect["pr"])
        if entry is None or entry.pr in charged or not _eligible(entry, suspect["head_sha"]):
            continue
        if suspect["via"] == "batch":
            bt.charge_lost(queue, entry, now, note=CHARGED_NOTE)
        else:
            bisect_apply.charge(entry)
            append_event(queue, entry, "ready", CHARGED_NOTE, now)
        charged.append(entry.pr)
    queue.outage = None
    return charged


def canary_failed(queue: Queue, now: datetime, why: str) -> None:
    """Runner broken: confirmed outage. The suspects are cleared, so none is charged."""
    record = load(queue)
    if record is None:
        return
    record.update(state=OUTAGE, reason=why[:REASON_CAP], probe_at=iso_utc(now),
                  suspects=[], run=None)
    queue.outage = record


def healthy(result: Any) -> bool:
    """Canary verdict: only a clean ``exit 0``, nothing waived or retried, passes."""
    if not isinstance(result, dict):
        return False
    code = result.get("exit")
    return (_int(code) and code == 0 and not result.get("infra_fault")
            and not result.get("suspended") and result.get("quarantined_failed", []) == []
            and not result.get("flaky_tests"))


def due(queue: Queue, now: datetime, interval_s: int) -> bool:
    """May a new canary be created? Suspect: at once. Outage: ``probe_at + interval_s``."""
    record = load(queue)
    if record is None:
        return False
    last = bt.parse_iso(record["probe_at"])
    if record["state"] == SUSPECT or last is None:
        return True
    return now >= last + timedelta(seconds=interval_s)


def new_run(queue: Queue, now: datetime, run_id: str, sha: str,
            nonce: str) -> Optional[Dict[str, Any]]:
    """Open a canary run on the open outage and return it; None when no outage is open."""
    record = load(queue)
    if record is None:
        return None
    record["probes"] += 1
    run: Dict[str, Any] = {"id": run_id, "sha": sha, "nonce": nonce,
                           "created_at": iso_utc(now), "asked": False, "asked_at": None}
    record["run"] = run
    queue.outage = record
    return run


def _set_asked(queue: Queue, at: Optional[str]) -> None:
    record = load(queue)
    if record is None or record["run"] is None:
        return
    record["run"].update(asked=at is not None, asked_at=at)
    queue.outage = record


def asked(queue: Queue, now: datetime) -> None:
    """The runner accepted the run: the heartbeat clock starts here."""
    _set_asked(queue, iso_utc(now))


def reask(queue: Queue) -> None:
    """Suspended mid-run: ask again with the same id and nonce."""
    _set_asked(queue, None)


def drop_run(queue: Queue, now: datetime) -> None:
    """Give up on this run without a verdict (git error, unreachable past the cap)."""
    record = load(queue)
    if record is None:
        return
    record.update(probe_at=iso_utc(now), run=None)
    queue.outage = record
