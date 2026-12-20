import json

import pytest

from claudekit.queue.mcp_tools import describe, tool_specs
from queue_flow.helpers.fakes import make_entry
from queue_flow.helpers.mcp_driver import (
    run_tool,
    seed,
    seed_many,
    seed_states,
    store_for,
)

WRITE_VERBS = ("enqueue", "approve", "drop", "pause", "resume", "merge", "land", "write", "set",
               "delete", "remove", "cancel", "grant", "adopt")


def test_specs_are_four_read_only_tools():
    descs = [describe(s) for s in tool_specs()]
    assert {d["name"] for d in descs} == {
        "queue_status", "queue_mine", "queue_needs_owner", "queue_pr"}
    for d in descs:
        assert not any(v in d["name"] for v in WRITE_VERBS)
        assert d["annotations"]["readOnlyHint"] is True
        assert d["inputSchema"]["additionalProperties"] is False
        assert len(d["description"].encode()) <= 160 and d["description"].startswith("Read-only.")
    assert len(json.dumps(descs).encode()) <= 3000


def test_fifty_entries_stay_within_two_kb(tmp_path):
    seed_many(tmp_path)
    for name, args in [("queue_status", {}), ("queue_mine", {"work_id": "w1"}),
                       ("queue_needs_owner", {}), ("queue_pr", {"repo": "alpha", "pr": 3})]:
        text, err = run_tool(tmp_path, name, args)
        assert not err and len(text.encode()) <= 2048
    text, _ = run_tool(tmp_path, "queue_status", {})
    assert text.split("\n")[-1].startswith("+") and "more; narrow" in text


@pytest.mark.parametrize("name,args", [
    ("queue_pr", {"repo": "demo", "pr": "1"}), ("queue_pr", {"repo": "demo", "pr": True}),
    ("queue_pr", {"repo": "demo", "pr": 0}), ("queue_status", {"x": "SECRETVALUE"}),
    ("queue_status", {"repo": "bad/SECRETVALUE"}), ("queue_pr", {"repo": "demo"}),
    ("queue_mine", {"work_id": "S" * 101}), ("queue_mine", {"work_id": 5}),
])
def test_validation_errors_do_not_echo(tmp_path, name, args):
    text, err = run_tool(tmp_path, name, args)
    assert err and "SECRET" not in text and "SSSS" not in text


def test_status_counts_and_mirror(tmp_path):
    seed_states(tmp_path)
    text, _ = run_tool(tmp_path, "queue_status", {}, is_mirror=True)
    assert "repo=demo paused=false open=4 ready=1 testing=2 failed=1 median_suite_s=null" in text
    assert 'mirror_at="unknown"' in text
    plain, _ = run_tool(tmp_path, "queue_status", {"repo": "demo"})
    assert "mirror_at" not in plain


def test_status_line_identical_across_tools(tmp_path):
    seed(tmp_path, "demo", make_entry(pr=7, title="same", position=2, eta_s=90))
    line = 'demo #7 queued pos=2 eta_s=90 title="same"'
    for name, args in [("queue_status", {}), ("queue_mine", {"work_id": "w1"}),
                       ("queue_pr", {"repo": "demo", "pr": 7})]:
        assert line in run_tool(tmp_path, name, args)[0].split("\n")


def test_mine_matches_by_equality_only(tmp_path):
    seed(tmp_path, "demo", make_entry(pr=1, work_id="w1"), make_entry(pr=2, work_id="w10"),
         make_entry(pr=3, work_id="w1", state="merged"))
    text, _ = run_tool(tmp_path, "queue_mine", {"work_id": "w1"})
    assert "#1 " in text and "#3 " in text and "#2 " not in text
    assert text.index("#1 ") < text.index("#3 ")
    assert "last: 1 queued" in text


def test_needs_owner_predicates(tmp_path):
    seed(tmp_path, "demo",
         make_entry(pr=1, state="failed", failure_reason="boom", attempts=3),
         make_entry(pr=2, labels=["needs-owner"]), make_entry(pr=3, over_20min=True),
         make_entry(pr=4, attempts=3), make_entry(pr=5, attempts=2),
         make_entry(pr=6, state="merged", attempts=3), make_entry(pr=7, state="cancelled",
                                                                  attempts=3),
         make_entry(pr=8, state="removed", attempts=4))
    text, _ = run_tool(tmp_path, "queue_needs_owner", {})
    assert text.count("#1 ") == 1 and 'why=failed reason="boom"' in text
    assert "#2 " in text and "why=label" in text and "why=over_20min" in text
    assert "#4 " in text and "why=attempts" in text
    assert not any(f"#{n} " in text for n in (5, 6, 7, 8))
    empty, _ = run_tool(tmp_path / "none", "queue_needs_owner", {})
    assert "nothing needs the owner" in empty


def test_needs_owner_lists_paused_repos(tmp_path):
    seed(tmp_path, "demo", make_entry(pr=1), paused=True)
    assert "paused repos: \"demo\"" in run_tool(tmp_path, "queue_needs_owner", {})[0]


def test_pr_found_and_not_found(tmp_path):
    seed(tmp_path, "demo", make_entry(pr=4, labels=["a", "b"]))
    text, err = run_tool(tmp_path, "queue_pr", {"repo": "demo", "pr": 4})
    assert not err and "head=" + "a" * 40 in text and 'labels="a", "b"' in text
    assert "ev 1 " in text
    text, err = run_tool(tmp_path, "queue_pr", {"repo": "demo", "pr": 99})
    assert not err and "not in queue" in text


def test_unreadable_files(tmp_path):
    seed(tmp_path, "good", make_entry(pr=1))
    (tmp_path / "bad.json").write_text("{not json")
    (tmp_path / "v2.json").write_text(json.dumps({"version": 2, "repo": "v2"}))
    (tmp_path / "dir.json").mkdir()
    text, err = run_tool(tmp_path, "queue_status", {})
    assert not err and "good #1" in text
    for repo in ("bad", "v2", "dir"):
        assert f"{repo} unreadable " in text
        single, err = run_tool(tmp_path, "queue_status", {"repo": repo})
        assert err and f"{repo} unreadable" in single
    assert "read failed (IsADirectoryError)" in text
    assert str(tmp_path) not in text
    assert store_for(tmp_path).root == tmp_path
