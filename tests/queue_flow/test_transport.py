"""Transport seam: ssh argv, host/remote_ck rules, local drop, payload validation."""
from __future__ import annotations

import json

import pytest

from claudekit.queue.inbox import Inbox
from claudekit.queue.transport import (
    LocalDrop,
    SshEnqueue,
    TransportError,
    make_transport,
    validate_enqueue,
)
from tests.queue_flow.helpers.fakes import enqueue_payload
from tests.queue_flow.helpers.ship_fakes import (
    NOW,
    FakeRun,
    FixedClock,
    fail,
    make_cfg,
    ok,
    seq_uuid,
)

SSH_ARGV = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "air", "ck", "queue",
            "enqueue", "--json", "-"]


def test_ssh_argv_and_stdin_only_payload():
    run = FakeRun().on("ssh", answer=ok())
    payload = enqueue_payload(7)
    SshEnqueue(run, "air").send(payload)
    argv, _cwd, _timeout, stdin = run.calls[0]
    assert argv == SSH_ARGV
    assert json.loads(stdin.decode("utf-8")) == payload
    assert not any("head_sha" in a or "PR 7" in a for a in argv)


@pytest.mark.parametrize("host", ["air", "me@air.example.invalid", "a.b-c_d"])
def test_host_ok(host):
    SshEnqueue(FakeRun(), host)


@pytest.mark.parametrize("host", ["-oProxyCommand=x", "a b", "", "a" * 101, "a;b"])
def test_host_rejected(host):
    with pytest.raises(TransportError):
        SshEnqueue(FakeRun(), host)


@pytest.mark.parametrize("remote_ck", ["ck", "~/bin/ck", "/usr/local/bin/ck", "a.b-c"])
def test_remote_ck_ok(remote_ck):
    SshEnqueue(FakeRun(), "air", remote_ck)


@pytest.mark.parametrize("remote_ck", ["-x", "", "ck --x", "ck;ls", "$(id)"])
def test_remote_ck_rejected(remote_ck):
    with pytest.raises(TransportError):
        SshEnqueue(FakeRun(), "air", remote_ck)


def test_nonzero_exit_strips_control_chars():
    run = FakeRun().on("ssh", answer=fail("bad\x1b[31m\nthing\x00", 255))
    with pytest.raises(TransportError) as err:
        SshEnqueue(run, "air", sleep=lambda _s: None).send(enqueue_payload(1))
    text = str(err.value)
    assert "255" in text and "bad[31mthing" in text
    assert not any(ord(c) < 32 for c in text)


def _exits(*codes):
    """A run fake that returns ``codes`` in order, and the list of calls it saw."""
    left, calls = list(codes), []

    def run(argv, cwd, timeout, stdin):
        calls.append(argv)
        code = left.pop(0)
        return ok() if code == 0 else fail("no", code)

    return run, calls


@pytest.mark.parametrize("first", [124, 255])
def test_enqueue_timeout_is_retried_once_after_a_pause(first):
    run, calls = _exits(first, 0)
    slept = []
    assert SshEnqueue(run, "air", sleep=slept.append).send(enqueue_payload(1)) == "sent to air"
    assert len(calls) == 2 and slept == [2.0]


def test_enqueue_fails_after_the_second_timeout():
    run, calls = _exits(255, 255)
    with pytest.raises(TransportError):
        SshEnqueue(run, "air", sleep=lambda _s: None).send(enqueue_payload(1))
    assert len(calls) == 2


@pytest.mark.parametrize("command, code", [("enqueue", 1), ("grant", 124), ("dry-run", 255)])
def test_no_retry_for_other_exits_or_commands(command, code):
    run, calls = _exits(code, 0)
    slept = []
    with pytest.raises(TransportError):
        SshEnqueue(run, "air", command=command, sleep=slept.append).send({})
    assert len(calls) == 1 and slept == []


def test_local_drop_writes_one_file(tmp_path):
    inbox = Inbox(tmp_path / "inbox", FixedClock(), seq_uuid())
    note = LocalDrop(inbox).send(enqueue_payload(3))
    files = list((tmp_path / "inbox").glob("*.json"))
    assert [f.name for f in files] == [note]
    assert json.loads(files[0].read_text())["kind"] == "enqueue"


def test_local_drop_oversize(tmp_path):
    inbox = Inbox(tmp_path / "inbox", FixedClock(), seq_uuid())
    with pytest.raises(TransportError):
        LocalDrop(inbox).send(enqueue_payload(3, title="x" * 20000))


def test_make_transport_by_role(tmp_path):
    args = (FakeRun(), FixedClock(), seq_uuid())
    assert isinstance(make_transport(make_cfg(tmp_path, "air"), *args), LocalDrop)
    assert isinstance(make_transport(make_cfg(tmp_path, "pro"), *args), SshEnqueue)
    with pytest.raises(TransportError, match="air_host"):
        make_transport(make_cfg(tmp_path, "pro", air_host=None), *args)


def test_validate_accepts_good_payload(tmp_path):
    payload = enqueue_payload(5)
    assert validate_enqueue(payload, make_cfg(tmp_path), NOW) == payload


def _no_work_id():
    payload = enqueue_payload(5)
    del payload["work_id"]
    return payload


@pytest.mark.parametrize("payload", [
    enqueue_payload(0), enqueue_payload(True), enqueue_payload("7"),
    enqueue_payload(5, head_sha="abc123"), enqueue_payload(5, head_sha="A" * 40),
    _no_work_id(), enqueue_payload(5, machine="laptop"),
    enqueue_payload(5, repo="other"), enqueue_payload(5, repo=".."), ["not", "a", "dict"], None,
])
def test_validate_rejects(payload, tmp_path):
    with pytest.raises(ValueError):
        validate_enqueue(payload, make_cfg(tmp_path), NOW)


def test_grant_command_and_connect_timeout_argv():
    run = FakeRun().on("ssh", answer=ok())
    SshEnqueue(run, "air", command="grant", connect_timeout=5).send({"verb": "pause"})
    assert run.calls[0][0] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "air", "ck",
                               "queue", "grant", "--json", "-"]


def test_unknown_remote_command_rejected():
    with pytest.raises(TransportError, match="not allowed"):
        SshEnqueue(FakeRun(), "air", command="rm")


def test_local_drop_kind_grant(tmp_path):
    inbox = Inbox(tmp_path / "inbox", FixedClock(), seq_uuid())
    LocalDrop(inbox, kind="grant").send({"verb": "pause"})
    [path] = (tmp_path / "inbox").glob("*.json")
    assert json.loads(path.read_text())["kind"] == "grant"


def test_defaults_keep_enqueue_and_connect_timeout_10():
    ssh = SshEnqueue(FakeRun(), "air")
    assert ssh.argv() == SSH_ARGV
