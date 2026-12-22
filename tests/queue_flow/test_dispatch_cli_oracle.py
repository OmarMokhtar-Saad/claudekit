"""The CLI hands the dispatcher's unreachable cap to the oracle, not just the heartbeat."""
from __future__ import annotations

from claudekit.cli.queue.dispatch import _oracle
from claudekit.queue.store import Store
from tests.queue_flow.helpers.dispatch_fakes import make_cfg
from tests.queue_flow.helpers.fakes import FixedClock


def test_oracle_gets_the_unreachable_cap(tmp_path):
    cfg = make_cfg(tmp_path, oracle=1, heartbeat_s=600, unreachable_cap_s=4350)
    oracle = _oracle(cfg, Store(cfg.state_dir, FixedClock()), object(), {})
    assert oracle.deps.heartbeat_s == 600
    assert oracle.deps.unreachable_cap_s == 4350, "oracle would fall back to the 600 s heartbeat"
