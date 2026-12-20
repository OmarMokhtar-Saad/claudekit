from __future__ import annotations

import pytest

from claudekit.queue import eligibility as el
from claudekit.queue.dispatch_ports import DiffInfo
from tests.queue_flow.helpers.dispatch_fakes import facts
from tests.queue_flow.helpers.fakes import SHA, make_entry

RULES = el.Rules(owner_login="owner", bot_login="bot", max_diff_lines=2000, max_diff_files=200)


def ev(entry=None, fact=None, rules=RULES, heavy=None):
    return el.evaluate(entry or make_entry(), fact or facts(head_sha=SHA), "main", rules, heavy)


def heavy(**kw):
    return el.Heavy(DiffInfo(**kw))


def test_clean_pr_passes():
    assert ev() is None
    assert ev(heavy=heavy(paths=("src/a.py",), files=1, lines=3)) is None


@pytest.mark.parametrize("fact,want", [
    (dict(draft=True), "draft"),
    (dict(fork=True), "fork"),
    (dict(state="closed"), "not_open"),
    (dict(state="merged"), "not_open"),
    (dict(base="dev"), "base_not_trunk"),
    (dict(author="stranger"), "author_not_owner"),
    (dict(head_sha="f" * 40), "head_changed"),
])
def test_cheap_reasons(fact, want):
    fields = dict(head_sha=SHA)
    fields.update(fact)
    assert ev(fact=facts(**fields)) == want


def test_entry_reasons():
    assert ev(entry=make_entry(failure_reason="red_batch")) == "red_batch"
    rules = el.Rules(owner_login="owner", would_land_shas=frozenset({SHA}))
    assert ev(rules=rules) == "already_would_land"


def test_order_first_failure_wins():
    fact = facts(draft=True, fork=True, head_sha=SHA)
    assert ev(fact=fact) == "draft"
    assert el.REASONS.index("draft") < el.REASONS.index("fork")


def test_author_case_insensitive():
    assert ev(fact=facts(author="Owner", head_sha=SHA)) is None


def test_protected_and_size_and_binary():
    assert ev(heavy=heavy(paths=(".claude/hooks/x.sh",), files=1)) == "protected_paths"
    assert ev(heavy=heavy(files=1, lines=2000)) is None
    assert ev(heavy=heavy(files=1, lines=2001)) == "diff_too_large"
    assert ev(heavy=heavy(files=201)) == "diff_too_large"
    small = el.Rules(owner_login="owner", max_diff_lines=400)
    assert ev(rules=small, heavy=heavy(files=1, binary_files=1)) == "diff_too_large"


def test_secret_scan_reports_count_only():
    secret = "Zk3Xv9Qm7Lp2Rt8Wy4Hn6Bc1Dg5Fj0Sa"
    text = f"diff --git a/s.py b/s.py\n+++ b/s.py\n@@ -0,0 +1 @@\n+api_key = \"{secret}\"\n"
    got = ev(heavy=heavy(paths=("s.py",), files=1, lines=1, text=text))
    assert got == "secret_scan:1" and el.reason_code(got) == "secret_scan"
    assert secret not in got


@pytest.mark.parametrize("path", [".Claude/Hooks/x", "./.claude/hooks/x", ".claude/settings.json",
                                  "DECISIONS/G-1.md", ".ai/decisions/x"])
def test_is_protected_variants(path):
    assert el.is_protected(path)


def test_is_protected_nfd_and_negatives():
    assert not el.is_protected("src/.claude/hooks/x")
    assert not el.is_protected(".claude/hooks")  # the bare directory name is not a file path
    assert el.is_protected("decisions/e\u0301.md")


def verdict(labels, actor, entry_labels=()):
    entry = make_entry(labels=list(entry_labels))
    return el.accepted_labels(entry, facts(labels=tuple(labels)), RULES, lambda _l: actor)


@pytest.mark.parametrize("actor,kept", [("stranger", False), ("owner", True), ("BOT", True),
                                        (None, False)])
def test_hotfix_label_actor(actor, kept):
    v = verdict(["hotfix"], actor)
    assert (v.labels == ("hotfix",)) is kept and (v.dropped == ()) is kept


def test_other_and_already_accepted_labels_pass():
    assert verdict(["docs"], "stranger").labels == ("docs",)
    assert verdict(["hotfix"], "stranger", entry_labels=["hotfix"]).labels == ("hotfix",)
