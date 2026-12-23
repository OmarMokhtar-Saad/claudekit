"""Breaker config keys, and a garbled stored outage surviving the schema load."""
from __future__ import annotations

import pytest

from claudekit.queue import dispatch_config as dc
from claudekit.queue import outage, schema
from claudekit.queue.schema_types import Queue

REPO = {"slug": "o/n", "clone": "/tmp/n"}


def parse(tmp_path, repo=None, **kw):
    raw = dict({"owner_login": "owner", "repos": {"n": dict(REPO, **(repo or {}))}}, **kw)
    return dc.parse(raw, tmp_path / "state")


def test_breaker_is_off_by_default(tmp_path):
    cfg = parse(tmp_path)
    assert (cfg.repos["n"].canary_tests, cfg.canary_interval_s) == ((), 900)


@pytest.mark.parametrize("count", [1, 10])
def test_canary_keys_are_read(tmp_path, count):
    ids = [f"tests/t.py::test_{i}" for i in range(count)]
    cfg = parse(tmp_path, {"canary_tests": ids}, canary_interval_s=60)
    assert (cfg.repos["n"].canary_tests, cfg.canary_interval_s) == (tuple(ids), 60)
    assert parse(tmp_path, canary_interval_s=86400).canary_interval_s == 86400


@pytest.mark.parametrize("ids", [
    [], ["tests/t.py"] * 11, "tests/t.py", None, ["-x"], ["tests/../t.py"], [1],
])
def test_bad_canary_tests(tmp_path, ids):
    with pytest.raises(dc.DispatchConfigError, match="canary_tests"):
        parse(tmp_path, {"canary_tests": ids})


def test_unknown_repo_key(tmp_path):
    with pytest.raises(dc.DispatchConfigError, match="slug and clone"):
        parse(tmp_path, {"canary": ["tests/t.py"]})


@pytest.mark.parametrize("value", [59, 86401, True, "900"])
def test_bad_interval(tmp_path, value):
    with pytest.raises(dc.DispatchConfigError, match="canary_interval_s"):
        parse(tmp_path, canary_interval_s=value)


def stored(value):
    raw = schema.to_dict(Queue("demo"))
    raw["outage"] = value
    queue = schema.queue_from_dict(raw)
    assert raw["outage"] is value
    return queue


@pytest.mark.parametrize("value", ["junk", "", 5, 0, True, False, [], [1]])
def test_non_dict_outage_loads_as_outage_without_suspects(value):
    queue = stored(value)
    record = outage.load(queue)
    assert queue.outage and (record["state"], record["suspects"]) == ("outage", [])


def test_none_and_dict_outage_pass_through():
    assert stored(None).outage is None
    assert stored({"state": "suspect"}).outage == {"state": "suspect"}
