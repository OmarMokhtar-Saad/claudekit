"""make_sender + submit over the real transport classes with a FakeRun."""
from __future__ import annotations

import json

import pytest

from claudekit.queue.grant_send import SendError, make_sender, submit
from tests.queue_flow.helpers.ship_fakes import FakeRun, FixedClock, fail, make_cfg, ok, seq_uuid

HASH = "cd" * 32


def payload(**kw) -> dict:
    base = {"verb": "approve", "repo": "demo", "pr": 4, "prompt_sha256": HASH,
            "session_id": "sess-1", "work_id": "w1"}
    base.update(kw)
    return base


def sender(cfg, run):
    return make_sender(cfg, run, FixedClock(), seq_uuid())


def test_air_with_state_dir_drops_grant_file(tmp_path):
    cfg = make_cfg(tmp_path, "air")
    cfg.state_dir.mkdir()
    submit(cfg, payload(), sender(cfg, FakeRun()))
    [path] = (tmp_path / "inbox").glob("*.json")
    msg = json.loads(path.read_text())
    assert msg["kind"] == "grant" and msg["payload"]["prompt_sha256"] == HASH


def test_air_without_state_dir_refuses(tmp_path):
    with pytest.raises(SendError, match="not the dispatcher host"):
        sender(make_cfg(tmp_path, "air"), FakeRun())


def test_pro_without_air_host_refuses(tmp_path):
    with pytest.raises(SendError, match="air_host"):
        sender(make_cfg(tmp_path, "pro", air_host=None), FakeRun())


def test_pro_argv_stdin_and_timeout(tmp_path):
    cfg = make_cfg(tmp_path, "pro", air_host="air")
    run = FakeRun().on("ssh", answer=ok())
    submit(cfg, payload(), sender(cfg, run))
    argv, _cwd, timeout, stdin = run.calls[0]
    assert argv == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "air", "ck", "queue",
                    "grant", "--json", "-"]
    assert timeout == 8.0
    assert json.loads(stdin.decode())["prompt_sha256"] == HASH
    assert not any(HASH in a for a in argv)


def test_bad_host_refuses(tmp_path):
    with pytest.raises(SendError):
        sender(make_cfg(tmp_path, "pro", air_host="-oProxyCommand=x"), FakeRun())


@pytest.mark.parametrize("code", [1, 124])
def test_ssh_failure_is_send_error(tmp_path, code):
    cfg = make_cfg(tmp_path, "pro", air_host="air")
    run = FakeRun().on("ssh", answer=fail("down", code))
    with pytest.raises(SendError, match=f"exit {code}"):
        submit(cfg, payload(), sender(cfg, run))


@pytest.mark.parametrize("bad", [payload(verb="merge"), payload(repo="other"),
                                 payload(prompt_sha256="x")])
def test_invalid_or_unlisted_never_sent(tmp_path, bad):
    cfg = make_cfg(tmp_path, "pro", air_host="air")
    run = FakeRun()
    with pytest.raises(SendError):
        submit(cfg, bad, sender(cfg, run))
    assert run.calls == [] and not (tmp_path / "inbox").exists()
