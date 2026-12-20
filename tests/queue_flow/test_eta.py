from __future__ import annotations

import pytest

from claudekit.queue import eta
from tests.queue_flow.helpers.fakes import make_entry

S, U = 600, 60


@pytest.mark.parametrize("idx,cap,elapsed,want", [
    (1, 4, None, 660), (4, 4, None, 660), (5, 4, None, 1320),
    (1, 4, 200, 1120), (1, 4, 900, 660), (3, 1, None, 1980),
])
def test_eta(idx, cap, elapsed, want):
    assert eta.eta_s(idx, cap, S, U, elapsed) == want


def test_unknown_suite_time():
    assert eta.eta_s(1, 4, None, U, None) is None
    assert eta.member_eta_s(None, U, 10) is None


def test_member_eta():
    assert eta.member_eta_s(S, U, 200) == 460
    assert eta.member_eta_s(S, U, 900) == 0


def test_order_hotfix_first_then_ready_at_then_pr():
    old = make_entry(pr=5, ready_at="2026-12-20T10:00:00Z")
    new = make_entry(pr=2, ready_at="2026-12-20T11:00:00Z")
    hot = make_entry(pr=9, ready_at="2026-12-20T11:30:00Z", labels=["hotfix"])
    tie_a = make_entry(pr=3, ready_at="2026-12-20T11:00:00Z")
    assert [e.pr for e in eta.order_waiting([new, old, hot, tie_a])] == [9, 5, 2, 3]
