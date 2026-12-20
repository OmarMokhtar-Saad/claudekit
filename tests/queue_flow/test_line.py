from claudekit.queue.line import build
from claudekit.queue.store import Store
from queue_flow.helpers.fakes import NOW, FixedClock, iso_ago, make_entry, seed_queue


def _text(root, repo=None, is_mirror=False):
    return build(Store(root, FixedClock()), repo, is_mirror, NOW).text


def test_no_root_dir_is_empty_and_creates_nothing(tmp_path):
    root = tmp_path / "none"
    result = build(Store(root, FixedClock()), None, False, NOW)
    assert (result.text, result.errors) == ("", ())
    assert not root.exists()


def test_clean_queue_with_stale_stats_is_empty(tmp_path):
    entries = [make_entry(pr=1, state="merged"), make_entry(pr=2, state="cancelled")]
    seed_queue(tmp_path, "demo", entries, pro_reachable_at=iso_ago(900), mirror_at=iso_ago(900))
    assert _text(tmp_path, is_mirror=True) == ""


def test_lead_text_with_batch_and_eta(tmp_path):
    entry = make_entry(pr=12, state="testing", batch_id="b-0001", eta_s=540)
    seed_queue(tmp_path, "demo", [entry])
    assert _text(tmp_path) == "demo #12 testing b-0001·ETA 9m"


def test_lead_ranking(tmp_path):
    entries = [
        make_entry(pr=1, state="queued"),
        make_entry(pr=2, state="ready", position=1),
        make_entry(pr=3, state="testing", position=5, enqueued_at="2026-12-20T12:00:05Z"),
        make_entry(pr=4, state="bisecting", position=5, enqueued_at="2026-12-20T12:00:01Z"),
    ]
    seed_queue(tmp_path, "demo", entries)
    assert _text(tmp_path) == "demo #4 bisecting"


def test_ready_beats_queued_and_position_breaks_ties(tmp_path):
    entries = [make_entry(pr=1, state="queued", position=0),
               make_entry(pr=2, state="ready", position=3),
               make_entry(pr=3, state="ready", position=2)]
    seed_queue(tmp_path, "demo", entries)
    assert _text(tmp_path) == "demo #3 ready"


def test_queued_only_prints_nothing_but_still_warns_about_pro(tmp_path):
    entries = [make_entry(pr=1), make_entry(pr=2)]
    seed_queue(tmp_path, "demo", entries, pro_reachable_at=iso_ago(10))
    assert _text(tmp_path) == ""
    seed_queue(tmp_path, "demo", [], pro_reachable_at=iso_ago(181))
    assert _text(tmp_path) == "Pro unreachable"


def test_needs_you_counts(tmp_path):
    lab = ["needs-owner"]
    entries = [make_entry(pr=1, state="failed", labels=lab), make_entry(pr=2, state="merged", labels=lab),
               make_entry(pr=3, state="cancelled", labels=lab), make_entry(pr=4, state="removed", labels=lab),
               make_entry(pr=5, state="queued", labels=lab)]
    seed_queue(tmp_path, "demo", entries)
    assert _text(tmp_path) == "2 needs you"


def test_failed_needs_owner_only_prints_one_needs_you(tmp_path):
    entries = [make_entry(pr=1, state="failed", labels=["needs-owner"])]
    seed_queue(tmp_path, "demo", entries, pro_reachable_at=iso_ago(900))
    assert _text(tmp_path) == "1 needs you"


def test_three_needs_you(tmp_path):
    entries = [make_entry(pr=i, state="queued", labels=["needs-owner"]) for i in (1, 2, 3)]
    seed_queue(tmp_path, "demo", entries)
    assert _text(tmp_path) == "3 needs you"


def test_over_20m_counts_open_entries_only(tmp_path):
    entries = [make_entry(pr=1, state="queued", over_20min=True),
               make_entry(pr=2, state="failed", over_20min=True),
               make_entry(pr=3, state="ready", over_20min=True)]
    seed_queue(tmp_path, "demo", entries)
    assert _text(tmp_path) == "demo #3 ready · 2 over 20m"


def test_unreachable_boundary_and_garbage(tmp_path):
    seed_queue(tmp_path, "demo", [make_entry(pr=1, state="queued")])
    for stamp, want in ((iso_ago(180), ""), (iso_ago(181), "Pro unreachable"), (None, ""),
                        ("garbage", ""), (iso_ago(-500), "")):
        seed_queue(tmp_path, "demo", (), pro_reachable_at=stamp)
        assert _text(tmp_path) == want, stamp


def test_unreachable_needs_an_open_entry(tmp_path):
    seed_queue(tmp_path, "demo", [make_entry(pr=1, state="merged")], pro_reachable_at=iso_ago(900))
    assert _text(tmp_path) == ""


def test_freshest_repo_wins(tmp_path):
    seed_queue(tmp_path, "a", [make_entry(pr=1)], pro_reachable_at=iso_ago(900))
    seed_queue(tmp_path, "b", [make_entry(pr=2)], pro_reachable_at=iso_ago(10))
    assert _text(tmp_path) == ""


def test_mirror_segment(tmp_path):
    entry = [make_entry(pr=1, state="queued")]
    seed_queue(tmp_path, "demo", entry, mirror_at=iso_ago(300))
    assert _text(tmp_path, is_mirror=True) == "(Air copy 5m old)"
    assert _text(tmp_path, is_mirror=False) == ""
    seed_queue(tmp_path, "demo", (), mirror_at=iso_ago(180))
    assert _text(tmp_path, is_mirror=True) == ""
    seed_queue(tmp_path, "demo", (), mirror_at=None)
    assert _text(tmp_path, is_mirror=True) == ""


def test_full_example(tmp_path):
    entry = make_entry(pr=12, state="testing", batch_id="b-0001", eta_s=540, labels=["needs-owner"])
    seed_queue(tmp_path, "claudekit", [entry], pro_reachable_at=iso_ago(181), mirror_at=iso_ago(300))
    want = "claudekit #12 testing b-0001·ETA 9m · 1 needs you · Pro unreachable · (Air copy 5m old)"
    assert _text(tmp_path, is_mirror=True) == want


def test_two_repos_aggregate_and_repo_filter(tmp_path):
    lab = ["needs-owner"]
    seed_queue(tmp_path, "a", [make_entry(pr=1, state="ready", labels=lab)])
    seed_queue(tmp_path, "b", [make_entry(pr=2, state="testing", labels=lab)])
    assert _text(tmp_path) == "b #2 testing · 2 needs you"
    assert _text(tmp_path, repo="a") == "a #1 ready · 1 needs you"
