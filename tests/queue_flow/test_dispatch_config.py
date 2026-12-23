from __future__ import annotations

import json

import pytest

from claudekit.queue import dispatch_config as dc


def parse(tmp_path, **kw):
    raw = {"owner_login": "owner"}
    raw.update(kw)
    return dc.parse(raw, tmp_path / "state")


def test_defaults(tmp_path):
    cfg = parse(tmp_path)
    assert cfg.batch_cap == 4 and cfg.max_diff_files == 200 and cfg.heartbeat_s == 600
    assert cfg.board_path() == tmp_path / "board.html"


@pytest.mark.parametrize("cap", [0, 9, True, "4"])
def test_bad_cap(tmp_path, cap):
    with pytest.raises(dc.DispatchConfigError):
        parse(tmp_path, batch_cap=cap)


@pytest.mark.parametrize("key", ["remote_ck", "bogus"])
def test_unknown_key(tmp_path, key):
    with pytest.raises(dc.DispatchConfigError, match="unknown"):
        parse(tmp_path, **{key: "x"})


@pytest.mark.parametrize("host", ["-oProxy", "a b", "", "x" * 101])
def test_bad_host(tmp_path, host):
    with pytest.raises(dc.DispatchConfigError):
        parse(tmp_path, pro_host=host)


def test_pro_user_leading_dash(tmp_path):
    with pytest.raises(dc.DispatchConfigError):
        parse(tmp_path, pro_user="-oFoo")


@pytest.mark.parametrize("key", ["pro_key", "bot_token_path", "board_out"])
def test_relative_paths_refused(tmp_path, key):
    with pytest.raises(dc.DispatchConfigError, match="absolute"):
        parse(tmp_path, **{key: "rel/path"})


def test_token_inside_state_dir_refused(tmp_path):
    with pytest.raises(dc.DispatchConfigError, match="state dir"):
        parse(tmp_path, bot_token_path=str(tmp_path / "state" / "sub" / "tok"))
    assert parse(tmp_path, bot_token_path=str(tmp_path / "tok")).bot_token_path


@pytest.mark.parametrize("n", [0, 2001])
def test_max_diff_files_range(tmp_path, n):
    with pytest.raises(dc.DispatchConfigError):
        parse(tmp_path, max_diff_files=n)


def test_repos(tmp_path):
    cfg = parse(tmp_path, repos={"r": {"slug": "o/r", "clone": "/abs/r"}})
    assert cfg.repos["r"].slug == "o/r"
    for bad in ({"slug": "o/r", "clone": "rel"}, {"slug": "nope", "clone": "/a"}, {"slug": "o/r"}):
        with pytest.raises(dc.DispatchConfigError):
            parse(tmp_path, repos={"r": bad})


def test_effective_cap():
    assert dc.effective_cap(4, 481) == 1
    assert dc.effective_cap(4, 480) == 4
    assert dc.effective_cap(4, None) == 4


def test_load_reads_dispatch_object(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"state_dir": str(tmp_path / "s"),
                                "dispatch": {"owner_login": "o", "batch_cap": 2}}))
    cfg = dc.load(path)
    assert cfg.batch_cap == 2 and cfg.state_dir == tmp_path / "s"
    path.write_text("{bad")
    with pytest.raises(dc.DispatchConfigError):
        dc.load(path)


def test_from_fixture(tmp_path):
    cfg = dc.from_fixture({"owner_login": "o", "batch_cap": 3, "prs": {}}, tmp_path)
    assert cfg.batch_cap == 3 and cfg.state_dir == tmp_path


def test_oracle_default_and_values(tmp_path):
    assert parse(tmp_path).oracle == 1
    assert parse(tmp_path, oracle=0).oracle == 0
    assert parse(tmp_path, oracle=1).oracle == 1


@pytest.mark.parametrize("bad", [2, "yes", True, -1])
def test_bad_oracle(tmp_path, bad):
    with pytest.raises(dc.DispatchConfigError):
        parse(tmp_path, oracle=bad)


@pytest.mark.parametrize("value", [-1, 86401, True, "5", 1.5])
def test_bad_batch_linger(tmp_path, value):
    with pytest.raises(dc.DispatchConfigError):
        parse(tmp_path, batch_linger_s=value)


def test_batch_linger_default_and_set(tmp_path):
    assert parse(tmp_path).batch_linger_s == 0
    assert parse(tmp_path, batch_linger_s=600).batch_linger_s == 600


def test_unreachable_cap_defaults_to_suite_timeout_plus_heartbeat(tmp_path):
    assert parse(tmp_path).unreachable_cap_s == 4350
    assert parse(tmp_path, heartbeat_s=100).unreachable_cap_s == 3850


def test_unreachable_cap_explicit(tmp_path):
    assert parse(tmp_path, unreachable_cap_s=7200).unreachable_cap_s == 7200


def test_unreachable_cap_below_heartbeat_refused(tmp_path):
    with pytest.raises(dc.DispatchConfigError, match="unreachable_cap_s must be"):
        parse(tmp_path, unreachable_cap_s=100)


def test_adaptive_window_default_and_off(tmp_path):
    assert parse(tmp_path).adaptive_window == 1
    assert parse(tmp_path, adaptive_window=0).adaptive_window == 0


@pytest.mark.parametrize("bad", [2, True])
def test_bad_adaptive_window(tmp_path, bad):
    with pytest.raises(dc.DispatchConfigError, match="adaptive_window must be"):
        parse(tmp_path, adaptive_window=bad)
