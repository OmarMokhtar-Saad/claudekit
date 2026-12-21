from __future__ import annotations

import pytest

from claudekit.queue import dispatch_config as dc

CREDS = "/etc/ck/app.json"


def parse(tmp_path, **kw):
    raw = {"owner_login": "owner"}
    raw.update(kw)
    return dc.parse(raw, tmp_path / "state")


def test_land_defaults_to_off(tmp_path):
    cfg = parse(tmp_path)
    assert cfg.land == 0 and cfg.app_credentials_path is None


def test_land_on_with_credentials(tmp_path):
    cfg = parse(tmp_path, land=1, app_credentials_path=CREDS)
    assert cfg.land == 1 and str(cfg.app_credentials_path) == CREDS


def test_land_without_credentials_path(tmp_path):
    with pytest.raises(dc.DispatchConfigError, match="app_credentials_path"):
        parse(tmp_path, land=1)


def test_land_needs_oracle(tmp_path):
    with pytest.raises(dc.DispatchConfigError, match="oracle"):
        parse(tmp_path, land=1, oracle=0, app_credentials_path=CREDS)


def test_credentials_inside_state_dir(tmp_path):
    inside = str(tmp_path / "state" / "app.json")
    with pytest.raises(dc.DispatchConfigError, match="state dir"):
        parse(tmp_path, land=1, app_credentials_path=inside)


@pytest.mark.parametrize("bad", [2, -1, True, "1"])
def test_unknown_land_value(tmp_path, bad):
    with pytest.raises(dc.DispatchConfigError):
        parse(tmp_path, land=bad, app_credentials_path=CREDS)


def test_relative_credentials_path(tmp_path):
    with pytest.raises(dc.DispatchConfigError, match="absolute"):
        parse(tmp_path, app_credentials_path="app.json")
