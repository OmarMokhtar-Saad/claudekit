"""CI look-ahead: the config keys that drive it and how the dispatcher gets it."""
from __future__ import annotations

import pytest

from claudekit.cli.queue import dispatch as cli
from claudekit.queue import dispatch_config as dc
from claudekit.queue.store import Store
from tests.queue_flow.helpers.dispatch_fakes import make_cfg
from tests.queue_flow.helpers.fakes import FixedClock


def parse(tmp_path, **kw):
    raw = {"owner_login": "owner"}
    raw.update(kw)
    return dc.parse(raw, tmp_path / "state")


def _repo(tmp_path, **extra):
    item = {"slug": "o/r", "clone": "/abs/r"}
    item.update(extra)
    return parse(tmp_path, repos={"r": item}).repos["r"]


def test_r11_lookahead_is_on_by_default_and_can_be_switched_off(tmp_path):
    assert parse(tmp_path, lookahead=0).lookahead == 0
    assert parse(tmp_path).lookahead == 1


@pytest.mark.parametrize("value", [2, True, "1"])
def test_r11_bad_lookahead(tmp_path, value):
    with pytest.raises(dc.DispatchConfigError, match="lookahead must be an integer"):
        parse(tmp_path, lookahead=value)


def test_r11_required_checks(tmp_path):
    assert _repo(tmp_path).required_checks == ()
    cfg = _repo(tmp_path, required_checks=["ci-ok", "security-scan"])
    assert cfg.required_checks == ("ci-ok", "security-scan")


@pytest.mark.parametrize("names", [
    [], "ci-ok", ["a", "b", "c", "d", "e", "f"], ["ci\nok"], ["x" * 81], [""], [1],
])
def test_r11_bad_required_checks(tmp_path, names):
    with pytest.raises(dc.DispatchConfigError, match=r"required_checks must be 1\.\.5 names"):
        _repo(tmp_path, required_checks=names)


def _wired(tmp_path, dry_run=False, **cfg):
    store = Store(tmp_path / "state", FixedClock())
    return cli._deps(make_cfg(tmp_path, **cfg), tmp_path / "inbox", store, object(), {}, None,
                     dry_run=dry_run)


def test_r12_the_dispatcher_gets_the_lookahead(tmp_path):
    from claudekit.queue.lookahead import Lookahead

    assert isinstance(_wired(tmp_path).lookahead, Lookahead)


def test_r12_switched_off_means_no_lookahead(tmp_path):
    assert _wired(tmp_path, lookahead=0).lookahead is None


def test_r12_the_plan_path_gets_no_lookahead(tmp_path):
    assert _wired(tmp_path, dry_run=True).lookahead is None
