"""Queue board: derive rows from validated queues and render one static HTML page."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from string import Template
from typing import Callable, Dict, List, Optional, Tuple

from claudekit.queue import board_html as bh
from claudekit.queue.schema_types import Entry, Queue

Queues = List[Tuple[str, Queue]]
WorkSource = Callable[[Queues], List[bh.WorkRow]]
CLOSED = ("merged", "cancelled", "removed")
RUNNING_BATCH = ("building", "testing", "bisecting")
ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
NEEDS_OWNER = "needs-owner"


def _parse(iso: Optional[str]) -> Optional[datetime]:
    try:
        return datetime.strptime(iso or "", ISO_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def hhmm(iso: Optional[str]) -> str:
    moment = _parse(iso)
    return moment.strftime("%H:%M") if moment else "?"


def age_text(now: datetime, iso: Optional[str]) -> str:
    moment = _parse(iso)
    if moment is None:
        return "unknown"
    minutes = max(0, int((now - moment).total_seconds() // 60))
    if minutes < 1:
        return "<1m"
    if minutes < 60:
        return f"{minutes}m"
    if minutes < 1440:
        return f"{minutes // 60}h {minutes % 60}m"
    return f"{minutes // 1440}d"


def eta_text(eta_s: Optional[int]) -> str:
    return "-" if eta_s is None else f"{round(eta_s / 60)}m"


def shown_entries(queue: Queue) -> List[Entry]:
    kept = [e for e in queue.entries if e.state not in CLOSED]
    return sorted(kept, key=lambda e: (e.position is None, e.position or 0, e.enqueued_at))


def _why(entry: Entry) -> str:
    if entry.failure_reason:
        tests = ", ".join(entry.failed_tests)
        return f"{entry.failure_reason} ({tests})" if tests else entry.failure_reason
    return entry.events[-1].note if entry.events else ""


def needs_you(queues: Queues) -> List[bh.NeedRow]:
    return [
        bh.NeedRow(repo, e.pr, e.state, e.labels, _why(e), e.work_id)
        for repo, queue in queues for e in shown_entries(queue)
        if e.state == "failed" or NEEDS_OWNER in e.labels
    ]


def recent_events(queues: Queues, limit: int = 20) -> List[bh.EventRow]:
    flat = [(ev.at, ev.id, repo, e.pr, ev) for repo, q in queues for e in q.entries
            for ev in e.events]
    flat.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    return [bh.EventRow(hhmm(at), repo, pr, ev.state, ev.note)
            for at, _id, repo, pr, ev in flat[:limit]]


def queue_work_rows(queues: Queues) -> List[bh.WorkRow]:
    groups: Dict[Tuple[str, str], List[Tuple[str, int, str]]] = {}
    for repo, queue in queues:
        for e in shown_entries(queue):
            groups.setdefault((e.work_id, e.machine), []).append((repo, e.pr, e.state))
    return [bh.WorkRow(w, m, prs) for (w, m), prs in sorted(groups.items())]


def _running_batch(queue: Queue) -> Optional[str]:
    live = [b for b in queue.batches if b.state in RUNNING_BATCH]
    return f"{live[-1].id} {live[-1].state}" if live else None


def _table_row(e: Entry) -> bh.TableRow:
    detail = _why(e)
    if e.attempts > 1:
        detail = f"{detail} (attempt {e.attempts})".strip()
    batch = e.batch_id.rsplit("-", 1)[-1] if e.batch_id else "-"
    position = "-" if e.position is None else str(e.position)
    return bh.TableRow(e.pr, e.title, e.state, e.labels, position, eta_text(e.eta_s), batch,
                       detail, e.state == "failed", e.over_20min)


def _health(queues: Queues, now: datetime) -> Tuple[bh.HealthView, str]:
    stats = [q.stats for _r, q in queues]
    mirrors = [s.mirror_at for s in stats if s.mirror_at and _parse(s.mirror_at)]
    oldest = min(mirrors, key=lambda m: _parse(m) or now) if mirrors else None
    ticks = [s.last_tick_at for s in stats if s.last_tick_at and _parse(s.last_tick_at)]
    pros = [s.pro_reachable_at for s in stats if s.pro_reachable_at and _parse(s.pro_reachable_at)]
    suites = [s.median_suite_s for s in stats if s.median_suite_s is not None]
    last_tick = hhmm(max(ticks)) if ticks else "?"
    age = f"{age_text(now, oldest)} old" if oldest else "unknown"
    view = bh.HealthView(
        age, hhmm(oldest), hhmm(max(pros)) if pros else "?", last_tick,
        f"{round(max(suites) / 60)}m" if suites else "-",
        str(sum(s.over_20min_total for s in stats)),
    )
    return view, last_tick


def load_template() -> str:
    return (Path(__file__).with_name("templates") / "board.html").read_text(encoding="utf-8")


def render(queues: Queues, now: datetime, work_source: WorkSource = queue_work_rows) -> str:
    shown = {repo: shown_entries(q) for repo, q in queues}
    needs = needs_you(queues)
    over = sum(1 for entries in shown.values() for e in entries if e.over_20min)
    health, last_tick = _health(queues, now)
    trunks = ", ".join(sorted({q.trunk for _r, q in queues})) or "-"
    repos = "\n\n".join(
        bh.repo_section(repo, [_table_row(e) for e in shown[repo]], _running_batch(q),
                        q.stats.red_rate_last20)
        for repo, q in queues
    )
    return Template(load_template()).substitute(
        heading=bh.heading(len(queues), trunks),
        pills=bh.pills(len(needs), over, last_tick, health.mirror_age),
        needs=bh.needs_section(needs),
        repos=repos,
        sessions=bh.sessions_section(work_source(queues)),
        events=bh.events_section(recent_events(queues)),
        health=bh.health_section(health),
    )


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        raise
