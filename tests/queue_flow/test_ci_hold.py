"""CI hold (plan Step 6): no final 6 h ``unknown`` CI verdict while GitHub Actions is down."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from claudekit.cli.queue.dispatch import _oracle
from claudekit.queue import actions_health
from claudekit.queue.checks import iso_utc
from claudekit.queue.forge_ci import CiFacts
from claudekit.queue.store import Store
from tests.queue_flow.helpers.dispatch_fakes import make_cfg
from tests.queue_flow.helpers.fakes import FixedClock
from tests.queue_flow.helpers.oracle_rig import REPO, entry, make
from tests.queue_flow.helpers.oracle_rig import step as oracle_step

CFG = dataclasses.make_dataclass("Cfg", [("slug", str)])("o/demo")
FIXTURE = Path(__file__).parent / "fixtures" / "githubstatus_components.json"
SIX_H = 21600


class Probe:
    """A fake ``actions_down`` that counts its calls; flip ``down`` to change the answer."""

    def __init__(self, down: bool) -> None:
        self.down, self.calls = down, 0

    def __call__(self) -> bool:
        self.calls += 1
        return self.down


def decided(tmp_path, facts: CiFacts, probe) -> object:
    """A rig whose one batch is decided, CI reading ``facts``, the hold probe ``probe``."""
    rig = make(tmp_path)
    rig.oracle.deps = dataclasses.replace(rig.oracle.deps, actions_down=probe)
    rig.ci.default = facts
    oracle_step(rig, cfg=CFG)
    e = entry(rig)
    rig.pro.finish(e.run_id, e.nonce, e.staging_sha, 0)
    oracle_step(rig, cfg=CFG)
    return rig


def recheck(rig, seconds: int) -> str:
    rig.advance(seconds)
    oracle_step(rig, cfg=CFG)
    return str(entry(rig).ci_verdict)


def down_at(rig) -> object:
    return rig.store.load(REPO).actions_down_at


def payload(actions_status=None) -> bytes:
    data = json.loads(FIXTURE.read_text())
    comps = [c for c in data["components"] if c["name"] != "Actions" or actions_status]
    for comp in comps:
        if comp["name"] == "Actions":
            comp["status"] = actions_status
    return json.dumps(dict(data, components=comps)).encode()


def test_expired_pending_is_held_while_actions_is_down(tmp_path):
    probe = Probe(down=True)
    rig = decided(tmp_path, CiFacts("pending"), probe)
    assert recheck(rig, SIX_H + 601) == "pending", "outage turned into a final unknown"
    assert probe.calls == 1
    assert down_at(rig) == iso_utc(rig.clock.moment), "sighting not stamped"


@pytest.mark.parametrize("verdict", ["failed", "ok"])
def test_failed_and_ok_are_final_and_never_ask_the_probe(tmp_path, verdict):
    probe = Probe(down=True)
    rig = decided(tmp_path, CiFacts(verdict), probe)
    assert entry(rig).ci_verdict == verdict
    assert probe.calls == 0, f"probe asked for a final {verdict}"
    assert down_at(rig) is None


def test_unexpired_pending_never_asks_the_probe(tmp_path):
    probe = Probe(down=True)
    rig = decided(tmp_path, CiFacts("pending"), probe)
    assert recheck(rig, 601) == "pending"
    assert recheck(rig, SIX_H - 1300) == "pending"
    assert probe.calls == 0, "probe asked before the 6 h wait ran out"


def test_no_probe_keeps_the_old_6h_expiry(tmp_path):
    rig = decided(tmp_path, CiFacts("pending"), None)
    assert recheck(rig, SIX_H + 601) == "unknown"
    assert down_at(rig) is None


def test_each_down_recheck_refreshes_and_expiry_runs_6h_after_the_last(tmp_path):
    probe = Probe(down=True)
    rig = decided(tmp_path, CiFacts("pending"), probe)
    recheck(rig, SIX_H + 601)
    first = down_at(rig)
    recheck(rig, 601)
    last = down_at(rig)
    assert last != first and last == iso_utc(rig.clock.moment), "sighting not refreshed"
    probe.down = False
    assert recheck(rig, 601) == "pending", "recovery did not get a fresh 6 h"
    assert down_at(rig) == last, "a healthy answer must leave the stamp"
    assert recheck(rig, SIX_H - 601 - 1) == "pending"
    assert recheck(rig, 602) == "unknown", "expiry never ran after recovery"


def test_operational_fixture_lets_the_pending_expire(tmp_path):
    probe = actions_health.probe(fetch=lambda: FIXTURE.read_bytes())
    assert probe() is False, "real operational payload read as an outage"
    rig = decided(tmp_path, CiFacts("pending"), actions_health.probe(fetch=FIXTURE.read_bytes))
    assert recheck(rig, SIX_H + 601) == "unknown"
    assert down_at(rig) is None


@pytest.mark.parametrize("status", ["major_outage", "partial_outage", "degraded_performance"])
def test_actions_not_operational_holds(status):
    assert actions_health.probe(fetch=lambda: payload(status))() is True


def _boom() -> bytes:
    raise OSError("no route")


@pytest.mark.parametrize("fetch", [
    lambda: payload(None),                    # no Actions component
    _boom,                                    # unreadable page
    lambda: b"<html>",                        # not JSON
    lambda: b'{"components": {}}',            # odd shape
    lambda: b"[]",                            # not an object
    lambda: FIXTURE.read_bytes() + b" " * 1_000_001,  # valid JSON, over the 1 MB cap
], ids=["no-actions", "unreadable", "not-json", "odd-shape", "list", "too-big"])
def test_doubt_holds(fetch):
    assert actions_health.probe(fetch=fetch)() is True, "doubt must hold, never go green"


def test_unreadable_page_prints_one_note(capsys):
    actions_health.probe(fetch=_boom)()
    assert capsys.readouterr().out.count("holding CI") == 1


def test_probe_reads_the_page_once():
    reads = []

    def fetch() -> bytes:
        reads.append(1)
        return FIXTURE.read_bytes()

    probe = actions_health.probe(fetch=fetch)
    assert (probe(), probe()) == (False, False)
    assert len(reads) == 1


def test_cli_oracle_wires_the_probe(tmp_path, monkeypatch):
    sentinel = Probe(down=False)
    monkeypatch.setattr(actions_health, "probe", lambda fetch=None: sentinel)
    cfg = make_cfg(tmp_path, oracle=1)
    oracle = _oracle(cfg, Store(cfg.state_dir, FixedClock()), object(), {})
    assert oracle.deps.actions_down is sentinel, "the dispatcher never asks about Actions"
