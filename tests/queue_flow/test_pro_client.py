from __future__ import annotations

import json
from pathlib import Path

import pytest

from claudekit.queue.pro_client import ProClient, ProUnreachable
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv

BID, SHA, NONCE = "b-20261220-abc123", "a" * 40, "b" * 32
KEY = Path("/keys/pro")
HEAD = ["ssh", "-i", "/keys/pro", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "ConnectTimeout=10", "-o", "IdentitiesOnly=yes"]


def client(run, user=None):
    return ProClient(run, "pro.local", KEY, {"PATH": "/bin"}, user)


def ok(**kw):
    return json.dumps({"ok": True, **kw})


def test_exact_argv_per_verb():
    run = FakeRunEnv().on("ssh", ok())
    c = client(run)
    c.start(BID, SHA, NONCE)
    c.status(BID)
    c.cancel(BID)
    assert run.argvs() == [HEAD + ["pro.local", f"start {BID} {SHA} {NONCE}"],
                           HEAD + ["pro.local", f"status {BID}"],
                           HEAD + ["pro.local", f"cancel {BID}"]]


def test_user_target():
    run = FakeRunEnv().on("ssh", ok())
    client(run, "queue").status(BID)
    assert run.argvs()[0][-2] == "queue@pro.local"


def test_bad_inputs_raise_before_any_process():
    run = FakeRunEnv()
    c = client(run)
    for call in (lambda: c.start("bad", SHA, NONCE), lambda: c.start(BID, "zz", NONCE),
                 lambda: c.start(BID, SHA, "n"), lambda: c.status("x y"),
                 lambda: c.cancel(BID + " ; rm")):
        with pytest.raises(ValueError):
            call()
    for host, user, key in (("-oX", None, KEY), ("h", "-oY", KEY), ("h", None, Path("rel"))):
        with pytest.raises(ValueError):
            ProClient(run, host, key, {}, user)
    assert run.calls == []


@pytest.mark.parametrize("stdout,code", [("", 255), ("not json", 0), ("[]", 0), ("{}", 0),
                                         ("x" * (64 * 1024 + 1), 0)])
def test_unreachable(stdout, code):
    run = FakeRunEnv().on("ssh", stdout, code)
    with pytest.raises(ProUnreachable):
        client(run).status(BID)


def test_busy_and_error_and_mismatch():
    busy = json.dumps({"ok": False, "error": "busy"})
    assert client(FakeRunEnv().on("ssh", busy, 3)).start(BID, SHA, NONCE)["kind"] == "busy"
    refused = json.dumps({"ok": False, "error": "sha_mismatch"})
    assert client(FakeRunEnv().on("ssh", refused, 2)).start(BID, SHA, NONCE)["kind"] == "error"
    reply = ok(suite={"nonce": "c" * 32, "state": "running"})
    c = client(FakeRunEnv().on("ssh", reply))
    assert c.status(BID, NONCE)["kind"] == "mismatch"
    assert c.status(BID, "c" * 32)["kind"] == "ok"
    assert c.status(BID)["kind"] == "ok"


def test_failing_exact_argv():
    run = FakeRunEnv().on("ssh", ok())
    client(run).failing(BID, SHA, NONCE, ["tests/a.py::t", "tests/b.py::u"])
    assert run.argvs() == [HEAD + ["pro.local", f"failing {BID} {SHA} {NONCE} tests/a.py::t tests/b.py::u"]]


def test_failing_bad_token_refused():
    run = FakeRunEnv()
    with pytest.raises(ValueError):
        client(run).failing(BID, SHA, NONCE, ["tests/a.py::t", "bad id; rm"])
    assert run.calls == []


def test_failing_too_long_refused():
    run = FakeRunEnv()
    tests = [f"tests/test_{i:04d}.py::" + "t" * 80 for i in range(60)]
    with pytest.raises(ValueError):
        client(run).failing(BID, SHA, NONCE, tests)
    assert run.calls == []
