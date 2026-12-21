"""Pure recheck rules for the lander."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import List

import pytest

from claudekit.queue import land_rules
from claudekit.queue.land_rules import CANCEL, REASONS, LandFacts, recheck
from claudekit.queue.schema_types import Batch, Entry
from tests.queue_flow.helpers.dispatch_fakes import facts as pr_facts

SHA = "a" * 40
BASE = "b" * 40
STAGING = "c" * 40


@dataclass
class J:
    state: str
    ci_verdict: str


def batch() -> Batch:
    return Batch(id="b-1", base_sha=BASE, staging_sha=STAGING, members=[], state="would_land",
                 nonce="n", started_at="", worktree="")


def members() -> List[Entry]:
    return [Entry(pr=1, title="t", author="o", head_sha=SHA, base="main", work_id="w",
                  machine="m", labels=["hotfix"])]


def good() -> LandFacts:
    return LandFacts(paused=False, prs={1: pr_facts(head_sha=SHA, labels=("hotfix", "other"))},
                     trunk_sha=BASE, branch_sha=STAGING, has_commit=True, is_ff=True,
                     journal_sha=STAGING)


def test_clean_facts_pass() -> None:
    assert recheck(batch(), members(), good()) is None


@pytest.mark.parametrize("repo,slug,ok", [
    ("claudekit", "me/claudekit", True), ("demo", "me/demo", False),
    ("claudekit", "me/other", False), ("", "", False), ("claudekit", "noslash", False),
])
def test_allowed(repo: str, slug: str, ok: bool) -> None:
    assert land_rules.allowed(repo, slug) is ok


@pytest.mark.parametrize("state,ci,ok", [
    ("match", "ok", True), ("match", "pending", False), ("match", "failed", False),
    ("match", "unknown", False), ("pending", "ok", False), ("running", "ok", False),
    ("yielding", "ok", False), ("mismatch", "ok", False), ("unresolved", "ok", False),
])
def test_oracle_clears(state: str, ci: str, ok: bool) -> None:
    assert land_rules.oracle_clears(J(state, ci)) is ok


CASES = {
    "paused": dict(paused=True),
    "member_not_open": dict(prs={1: pr_facts(state="closed", head_sha=SHA, labels=("hotfix",))}),
    "head_changed": dict(prs={1: pr_facts(head_sha="d" * 40, labels=("hotfix",))}),
    "label_changed": dict(prs={1: pr_facts(head_sha=SHA, labels=("hotfix", "auto-merge"))}),
    "trunk_moved": dict(trunk_sha="e" * 40),
    "journal_mismatch": dict(journal_sha="f" * 40),
    "sha_missing": dict(branch_sha=None),
    "sha_mismatch": dict(branch_sha="9" * 40),
    "not_ff": dict(is_ff=False),
}


@pytest.mark.parametrize("code", REASONS)
def test_each_reason_code(code: str) -> None:
    assert recheck(batch(), members(), replace(good(), **CASES[code])) == code


def test_has_commit_false_is_sha_missing() -> None:
    assert recheck(batch(), members(), replace(good(), has_commit=False)) == "sha_missing"


def test_first_failing_code_wins() -> None:
    both = replace(good(), paused=True, is_ff=False)
    assert recheck(batch(), members(), both) == "paused"


def test_cancel_excludes_only_paused() -> None:
    assert "paused" not in CANCEL
    assert set(CANCEL) == set(REASONS) - {"paused"}


def test_already_landed() -> None:
    b = batch()
    assert land_rules.already_landed(b, STAGING, lambda x, y: False) is True
    assert land_rules.already_landed(b, BASE, lambda x, y: True) is True
    assert land_rules.already_landed(b, BASE, lambda x, y: False) is False
