import re
from datetime import timedelta

import pytest

from claudekit.queue import checks
from claudekit.queue.board import age_text, eta_text, load_template, recent_events, render
from claudekit.queue.board_html import WorkRow
from claudekit.queue.schema_types import Queue
from queue_flow.helpers.board_fixture import BREAKOUT, XSS, hostile_queues, three_state_queue
from queue_flow.helpers.fakes import NOW, make_entry

FIXED_IDS = ('id="needs-you"', 'id="sessions"', 'id="events"', 'id="health"')


def _section(out: str, section_id: str) -> str:
    match = re.search(rf'<section[^>]*id="{section_id}".*?</section>', out, re.S)
    assert match, section_id
    return match.group(0)


def test_hostile_text_is_escaped_everywhere():
    out = render(hostile_queues(), NOW)
    assert XSS not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert out.count("<script") == load_template().count("<script")
    assert ' onmouseover="' not in out
    assert 'id="repo-x--onmouseover--alert-1-"' in out


def test_three_state_fixture_shows_every_section():
    out = render([("demo", three_state_queue())], NOW)
    for fixed in FIXED_IDS + ('id="repo-demo"',):
        assert fixed in out
    need = _section(out, "needs-you")
    assert "#102" in need and "#103" in need and "#101" not in need
    assert "lock not released (test_lock)" in need
    table = _section(out, "repo-demo")
    assert all(f"#{pr}" in table for pr in (101, 102, 103))
    assert "attempt 2" in table and "over 20m" in table


def test_events_newest_first_capped_and_name_repo_and_pr():
    queues = []
    for repo in ("aa", "bb"):
        queue = Queue(repo=repo)
        entry = make_entry(pr=5 if repo == "aa" else 6)
        queue.entries.append(entry)
        for i in range(13):
            moment = NOW + timedelta(minutes=i * 2 + (repo == "bb"))
            checks.append_event(queue, entry, "queued", f"n{i}", moment)
        queues.append((repo, queue))
    rows = recent_events(queues)
    assert len(rows) == 20
    assert rows[0].repo == "bb" and rows[0].pr == 6 and rows[0].at == "12:25"
    assert [r.at for r in rows] == sorted((r.at for r in rows), reverse=True)
    assert {(r.repo, r.pr) for r in rows} == {("aa", 5), ("bb", 6)}


def test_sessions_group_by_work_id_and_work_source_replaces_default():
    queue = Queue(repo="demo", entries=[make_entry(pr=1, work_id="same"),
                                        make_entry(pr=2, work_id="same")])
    out = render([("demo", queue)], NOW)
    sessions = _section(out, "sessions")
    assert sessions.count("<code>same</code>") == 1 and "#1" in sessions and "#2" in sessions
    custom = render([("demo", queue)], NOW, work_source=lambda _q: [WorkRow("custom-id", "air", [])])
    assert "custom-id" in custom and "<code>same</code>" not in custom


@pytest.mark.parametrize("iso,expected", [
    ("2026-12-20T12:00:00Z", "<1m"), ("2026-12-20T11:55:00Z", "5m"),
    ("2026-12-20T09:30:00Z", "2h 30m"), ("2026-12-18T12:00:00Z", "2d"),
    ("garbage", "unknown"), (None, "unknown"),
])
def test_age_text(iso, expected):
    assert age_text(NOW, iso) == expected


@pytest.mark.parametrize("eta,expected", [(None, "-"), (540, "9m"), (0, "0m")])
def test_eta_text(eta, expected):
    assert eta_text(eta) == expected


def test_empty_render_has_fixed_ids_and_is_deterministic():
    out = render([], NOW)
    assert all(fixed in out for fixed in FIXED_IDS)
    assert 'id="repo-' not in out
    assert out == render([], NOW)
    queues = [("demo", three_state_queue())]
    assert render(queues, NOW) == render(queues, NOW)


def test_breakout_repo_name_is_inert():
    assert BREAKOUT not in render(hostile_queues(), NOW)
