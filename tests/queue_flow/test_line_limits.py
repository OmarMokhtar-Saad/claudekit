import pytest

from claudekit.queue.line import SEP, WIDTH, _fit, build
from claudekit.queue.store import Store
from queue_flow.helpers.fakes import NOW, FixedClock, iso_ago, make_entry, seed_queue

TAIL = "99+ needs you · 99+ over 20m · queue unreadable · Pro unreachable · (Air copy 999m+ old)"


def _build(root, is_mirror=False):
    return build(Store(root, FixedClock()), None, is_mirror, NOW)


def _labelled(n, **kw):
    return [make_entry(pr=i, labels=["needs-owner"], **kw) for i in range(1, n + 1)]


@pytest.mark.parametrize("lead,tail,want", [
    ("x" * 120, "", "x" * 120),
    ("x" * 130, "", "x" * 119 + "…"),
    ("", "T", "T"),
    ("x" * 107, "t" * 10, "x" * 107 + SEP + "t" * 10),
    ("x" * 108, "t" * 10, "x" * 106 + "…" + SEP + "t" * 10),
    ("abcdef", "t" * 115, "a…" + SEP + "t" * 115),
    ("abc", "t" * 116, "t" * 116),
    ("abc", "t" * 117, "t" * 117),
])
def test_fit_table(lead, tail, want):
    got = _fit(lead, tail)
    assert got == want
    assert len(got) <= max(WIDTH, len(tail))


def test_tail_constant_is_88_chars():
    assert len(TAIL) == 88


@pytest.mark.parametrize("count,want", [(99, "99 needs you"), (100, "99+ needs you")])
def test_needs_you_cap(tmp_path, count, want):
    seed_queue(tmp_path, "demo", _labelled(count, state="failed"))
    assert _build(tmp_path).text == want


@pytest.mark.parametrize("count,want", [(99, "99 over 20m"), (100, "99+ over 20m")])
def test_over_20m_cap(tmp_path, count, want):
    entries = [make_entry(pr=i, state="queued", over_20min=True) for i in range(1, count + 1)]
    seed_queue(tmp_path, "demo", entries)
    assert _build(tmp_path).text == want


@pytest.mark.parametrize("age,want", [(59940, "(Air copy 999m old)"), (59999, "(Air copy 999m old)"),
                                      (60000, "(Air copy 999m+ old)")])
def test_copy_age_cap(tmp_path, age, want):
    seed_queue(tmp_path, "demo", [make_entry(pr=1)], mirror_at=iso_ago(age))
    assert _build(tmp_path, is_mirror=True).text == want


def test_worst_case_tail_keeps_every_warning(tmp_path):
    repo = "r" * 100
    seed_queue(tmp_path, repo, _labelled(200, state="ready", over_20min=True),
               pro_reachable_at=iso_ago(181), mirror_at=iso_ago(60000))
    (tmp_path / "bad.json").write_text("{not json")
    text = _build(tmp_path, is_mirror=True).text
    assert text == "r" * 28 + "…" + SEP + TAIL
    assert len(text) == WIDTH and "\n" not in text


def test_worst_case_lead_without_tail(tmp_path):
    repo = "r" * 100
    entry = make_entry(pr=123456789, state="bisecting", batch_id="b-12345678", eta_s=7200)
    seed_queue(tmp_path, repo, [entry])
    text = _build(tmp_path).text
    assert text == "r" * 100 + " #123456789 bisecti" + "…"
    assert len(text) == WIDTH


def test_many_ready_entries_stay_on_one_line(tmp_path):
    repo = "r" * 100
    seed_queue(tmp_path, repo, [make_entry(pr=i, state="ready") for i in range(1, 201)])
    text = _build(tmp_path).text
    assert text == "r" * 100 + " #1 ready"
    assert len(text) == 109 and "\n" not in text
