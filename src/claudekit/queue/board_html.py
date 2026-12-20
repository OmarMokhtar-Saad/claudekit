"""Escaped HTML fragments of the queue board. Every value reaches the page through ``esc``."""
from __future__ import annotations

import html
import re
from types import MappingProxyType
from typing import List, NamedTuple, Optional, Tuple

from claudekit.queue import checks

CHIP_CLASS = MappingProxyType({
    "ready": "ok", "testing": "run", "bisecting": "run", "failed": "bad", "queued": "warn",
})
RETRY_HINT = "comment /queue retry, /queue drop or /queue pause on the PR"


class WorkRow(NamedTuple):
    work_id: str
    machine: str
    prs: List[Tuple[str, int, str]]  # (repo, pr, state)


class EventRow(NamedTuple):
    at: str
    repo: str
    pr: int
    state: str
    note: str


class NeedRow(NamedTuple):
    repo: str
    pr: int
    state: str
    labels: List[str]
    why: str
    work_id: str


class TableRow(NamedTuple):
    pr: int
    title: str
    state: str
    labels: List[str]
    position: str
    eta: str
    batch: str
    detail: str
    detail_bad: bool
    over_20min: bool


class HealthView(NamedTuple):
    mirror_age: str
    mirror_at: str
    pro_at: str
    last_tick: str
    median: str
    over_total: str


def esc(value: object, cap: int = 200) -> str:
    return html.escape(checks.clean_text(str(value), cap), quote=True)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", name.lower())[:40]


def chip(state: str) -> str:
    return f'<span class="chip {CHIP_CLASS.get(state, "dim")}">{esc(state)}</span>'


def labels_html(labels: List[str]) -> str:
    return "".join(f' <span class="lbl">{esc(x, 60)}</span>' for x in labels)


def heading(repo_count: int, trunks: str) -> str:
    return (f'  <h1>Queue board <span class="dim">&middot; {repo_count} repo{"" if repo_count == 1 else "s"} &middot; trunk '
            f"<code>{esc(trunks)}</code> &middot; times UTC</span></h1>")


def pills(needs: int, over: int, last_tick: str, mirror_age: str) -> str:
    items = [
        ("warn" if needs else "dim", f"{needs} need you"),
        ("warn" if over else "dim", f"{over} over 20m"),
        ("run", f"last tick {last_tick}"),
        ("warn", f"Air copy {mirror_age}"),
    ]
    return "\n".join(f'  <span class="pill {cls}">{esc(text)}</span>' for cls, text in items)


def needs_section(rows: List[NeedRow]) -> str:
    if not rows:
        body = '    <p class="dim">Nothing needs you.</p>'
    else:
        items = "\n".join(_need_item(r) for r in rows)
        body = f'    <ul class="plain">\n{items}\n    </ul>'
    return ('  <section class="need" id="needs-you">\n'
            "    <h2>Needs you <small>state failed, or label <code>needs-owner</code></small></h2>\n"
            f"{body}\n  </section>")


def _need_item(r: NeedRow) -> str:
    failed = r.state == "failed"
    sub = f"{esc(RETRY_HINT)} &middot; " if failed else ""
    return (f"      <li><b>{esc(r.repo)} #{esc(r.pr)}</b> {chip(r.state)}{labels_html(r.labels)}\n"
            f'        <span class="why{"" if failed else " w"}">{esc(r.why, 300)}</span>\n'
            f'        <span class="sub">{sub}work id <code>{esc(r.work_id)}</code></span></li>')


def _table_row(r: TableRow) -> str:
    detail_attrs = 'class="why" style="margin:0"' if r.detail_bad else 'class="sub"'
    over = '<span class="sub">over 20m</span>' if r.over_20min else ""
    return (
        f'      <tr><td class="n"><b>#{esc(r.pr)}</b><span class="sub">{esc(r.title, 80)}</span></td>'
        f"<td>{chip(r.state)}{labels_html(r.labels)}</td>\n"
        f'          <td class="n hide-s">{esc(r.position)}</td><td class="n">{esc(r.eta)}</td>'
        f'<td class="hide-s mono">{esc(r.batch)}</td>'
        f"<td><span {detail_attrs}>{esc(r.detail, 300)}</span>{over}</td></tr>"
    )


def repo_section(name: str, rows: List[TableRow], running: Optional[str], red_rate: float) -> str:
    batch = f"batch {esc(running)}" if running else "no batch running"
    head = f"{len(rows)} open &middot; {batch} &middot; red rate last 20: {round(red_rate * 100)}%"
    table = "\n".join(_table_row(r) for r in rows) or (
        '      <tr><td colspan="6" class="dim">No open PRs.</td></tr>')
    return (f'  <section id="repo-{esc(slug(name))}">\n'
            f"    <h2>{esc(name)} <small>{head}</small></h2>\n    <table>\n"
            '      <tr><th>PR</th><th>State</th><th class="hide-s">Pos</th><th>ETA</th>'
            '<th class="hide-s">Batch</th><th>Detail</th></tr>\n'
            f"{table}\n    </table>\n  </section>")


def sessions_section(rows: List[WorkRow]) -> str:
    def prs(row: WorkRow) -> str:
        return ", ".join(f"{esc(r)} #{esc(p)} {chip(s)}" for r, p, s in row.prs)

    body = "\n".join(
        f"      <tr><td><code>{esc(w.work_id)}</code></td><td>{esc(w.machine)}</td>"
        f"<td>{prs(w)}</td></tr>" for w in rows
    ) or '      <tr><td colspan="3" class="dim">No sessions.</td></tr>'
    return ('  <section id="sessions">\n'
            "    <h2>Sessions per work id <small>from queue entries</small></h2>\n    <table>\n"
            "      <tr><th>Work id</th><th>Machine</th><th>PRs</th></tr>\n"
            f"{body}\n    </table>\n  </section>")


def events_section(rows: List[EventRow]) -> str:
    items = "\n".join(
        f'      <li><span class="dim mono">{esc(e.at)}</span><span>{esc(e.repo)} #{esc(e.pr)}'
        f'</span><span class="{CHIP_CLASS.get(e.state, "dim")}">{esc(e.state)}: '
        f"{esc(e.note, 120)}</span></li>" for e in rows
    ) or '      <li class="dim">No events.</li>'
    return ('  <section id="events">\n'
            "    <h2>Last 20 events <small>newest first, all repos</small></h2>\n"
            f'    <ol class="ev">\n{items}\n    </ol>\n  </section>')


def _health_row(label: str, value: str, sub: str, cls: str = "") -> str:
    return (f'      <tr><td>{label}</td><td class="r {cls}">{esc(value)} '
            f'<span class="sub">{esc(sub)}</span></td></tr>')


def health_section(v: HealthView) -> str:
    rows = [
        _health_row("Air copy age", v.mirror_age, f"stats.mirror_at {v.mirror_at}", "warn"),
        _health_row("Pro reachable", v.pro_at, "stats.pro_reachable_at"),
        _health_row("Last tick", v.last_tick, "stats.last_tick_at"),
        _health_row("Median suite", v.median, "stats.median_suite_s"),
        _health_row("Over 20m, total", v.over_total, "stats.over_20min_total"),
    ]
    return ('  <section id="health">\n    <h2>Air copy and dispatcher</h2>\n    <table>\n'
            + "\n".join(rows) + "\n    </table>\n  </section>")
