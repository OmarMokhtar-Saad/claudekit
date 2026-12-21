"""The CLI builds a lander only when ``dispatch.land`` is 1."""
from __future__ import annotations

from pathlib import Path

from claudekit.cli.queue.dispatch import _lander
from claudekit.queue.dispatch_config import RepoCfg
from claudekit.queue.land import Lander
from claudekit.queue.store import Store
from tests.queue_flow.helpers.dispatch_fakes import make_cfg
from tests.queue_flow.helpers.fakes import FixedClock


def _build(tmp_path: Path, land: int):
    creds = tmp_path / "creds" / "app.json"
    cfg = make_cfg(tmp_path, land=land, app_credentials_path=creds, oracle=1,
                   repos={"claudekit": RepoCfg("o/claudekit", tmp_path / "clone")})
    store = Store(cfg.state_dir, FixedClock())
    return _lander(cfg, store, object(), {})


def test_land_0_builds_no_lander(tmp_path):
    assert _build(tmp_path, 0) is None


def test_land_1_builds_a_lander(tmp_path):
    assert isinstance(_build(tmp_path, 1), Lander)
