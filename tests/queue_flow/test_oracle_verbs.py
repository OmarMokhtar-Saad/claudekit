"""Trust boundary: the oracle adds no runner verb. Plus rig self-tests (behaviour, not shape)."""
from __future__ import annotations

import json

import pytest

from claudekit.queue import runner_args
from claudekit.queue.dispatch_ports import ForgeError
from claudekit.queue.oracle_types import oracle_id, run_nonce
from claudekit.queue.pro_client import ProClient
from claudekit.queue.runner_git import ExecResult
from tests.queue_flow.helpers.oracle_fakes import FakeCi, StrictProPort, forbidden
from tests.queue_flow.helpers.oracle_rig import make_oracle

PARENT = "b-20261220-abcdef"
SHA = "a" * 40


def test_oracle_is_not_a_runner_verb():
    with pytest.raises(runner_args.ArgError) as err:
        runner_args.parse(f"oracle {oracle_id(PARENT, 1)} {SHA} {run_nonce('s', 1)}")
    assert err.value.reason == "bad_verb"


def test_oracle_id_is_a_valid_start():
    rid, nonce = oracle_id(PARENT, 2), run_nonce("seed", 2)
    cmd = runner_args.parse(f"start {rid} {SHA} {nonce}")
    assert (cmd.verb, cmd.batch_id, cmd.sha, cmd.nonce) == ("start", rid, SHA, nonce)


def test_pro_client_builds_exactly_the_start_verb(tmp_path):
    seen = []

    def ssh(argv, cwd, timeout, env, stdin):
        seen.append(list(argv))
        return ExecResult(0, json.dumps({"ok": True}), "")

    client = ProClient(ssh, "pro-host", tmp_path / "key", {})
    rid, nonce = oracle_id(PARENT, 1), run_nonce("seed", 1)
    client.start(rid, SHA, nonce)
    assert seen[0][-1] == f"start {rid} {SHA} {nonce}"


def test_strict_pro_refuses_reused_id_and_accepts_fresh():
    pro = StrictProPort()
    first, second = oracle_id(PARENT, 1), oracle_id(PARENT, 2)
    assert pro.start(first, SHA, "n" * 32)["ok"] is True
    pro.finish(first, "n" * 32, SHA, 0)
    reply = pro.start(first, SHA, "n" * 32)
    assert reply == {"ok": False, "kind": "error", "error": "already_run"}
    assert pro.start(second, SHA, "m" * 32)["kind"] == "ok"


def test_strict_pro_busy_carries_holder():
    pro = StrictProPort()
    pro.busy = {"batch_id": "b-20261220-ffffff"}
    reply = pro.start(oracle_id(PARENT, 1), SHA, "n" * 32)
    assert reply["kind"] == "busy" and reply["holder"]["batch_id"] == "b-20261220-ffffff"


def test_fake_ci_raises_its_scripted_error():
    ci = FakeCi()
    ci.by_sha[SHA] = forbidden()
    with pytest.raises(ForgeError) as err:
        ci.member_ci("o/r", SHA)
    assert err.value.reason == "ci_forbidden"
    assert ci.member_ci("o/r", "b" * 40).verdict == "ok"


def test_first_step_on_empty_queue_changes_nothing(tmp_path):
    rig = make_oracle(tmp_path)
    before = rig.store.load("demo")
    rig.oracle.step("demo", None, None)
    assert rig.store.load("demo") == before
    assert rig.pro.started == [] and rig.git.calls == []
