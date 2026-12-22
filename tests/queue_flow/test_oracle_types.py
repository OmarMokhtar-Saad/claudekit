"""Oracle types: ids, classification, entry round trip, deps."""
from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from claudekit.queue import oracle_types as ot
from claudekit.queue import runner_args
from claudekit.queue.bisect_state import probe_id
from claudekit.queue.oracle_deps import OracleDeps

PARENT = "b-20261220-abcdef"
QUEUE_DIR = Path(__file__).resolve().parents[2] / "src" / "claudekit" / "queue"


def _entry(**kw):
    base = dict(parent_id=PARENT, staging_sha="a" * 40, base_sha="b" * 40,
                members=[{"pr": 1, "head_sha": "c" * 40}], seed="s" * 8,
                would_land_at="2026-12-20T00:00:00Z")
    base.update(kw)
    return ot.OracleEntry(**base)


def test_ids_pass_runner_regexes_and_are_stable():
    rid, nonce = ot.oracle_id(PARENT, 1), ot.run_nonce("seed", 1)
    assert runner_args.is_batch_id(rid) and runner_args.is_nonce(nonce)
    assert rid == ot.oracle_id(PARENT, 1) and nonce == ot.run_nonce("seed", 1)


def test_fifty_attempts_give_distinct_ids_and_nonces():
    ids = {ot.oracle_id(PARENT, n) for n in range(50)}
    nonces = {ot.run_nonce("seed", n) for n in range(50)}
    assert len(ids) == 50 and len(nonces) == 50
    assert probe_id(PARENT, 1, 0) not in ids


@pytest.mark.parametrize("result,want", [
    ({"exit": 0}, "match"), ({"exit": 1}, "fail"), ({"exit": 2}, "fail"),
    ({"exit": 124}, "infra"), ({"exit": 125}, "infra"), ({"exit": 126}, "infra"),
    ({"exit": 143}, "infra"), ({"exit": 1, "cancelled": True}, "infra"),
    ({"exit": 1, "lost": True}, "infra"), ({"exit": 1, "timed_out": True}, "infra"),
])
def test_classify_table(result, want):
    assert ot.classify(result) == want


def test_entry_round_trip():
    entry = _entry(ci_members=[ot.MemberCi(3, "d" * 40, "ok", [])])
    back = ot.OracleEntry.from_dict(entry.to_dict())
    assert back == entry


def test_from_dict_rejects_unknown_key_and_bad_types():
    raw = _entry().to_dict()
    with pytest.raises(ValueError):
        ot.OracleEntry.from_dict({**raw, "bogus": 1})
    with pytest.raises(ValueError):
        ot.OracleEntry.from_dict({**raw, "attempts": "3"})
    with pytest.raises(ValueError):
        ot.OracleEntry.from_dict({**raw, "state": "nope"})


def test_free_losses_round_trip_and_default():
    entry = _entry(free_losses=2)
    assert ot.OracleEntry.from_dict(entry.to_dict()) == entry
    old = _entry().to_dict()
    old.pop("free_losses", None)
    assert ot.OracleEntry.from_dict(old).free_losses == 0


def test_from_dict_rejects_bad_free_losses():
    raw = _entry().to_dict()
    with pytest.raises(ValueError, match="bad type for free_losses"):
        ot.OracleEntry.from_dict({**raw, "free_losses": "x"})


def test_deps_frozen():
    deps = OracleDeps(None, None, None, None, None, None, None, 1, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        deps.enabled = False  # type: ignore[misc]


def test_deterministic_names_exist_in_runner_sources():
    text = (QUEUE_DIR / "runner_args.py").read_text() + (QUEUE_DIR / "runner.py").read_text()
    for name in ot.DETERMINISTIC_ERRORS + ot.NO_CHARGE_ERRORS:
        assert name in text or name in (QUEUE_DIR / "lock.py").read_text(), name
