"""Owner-typed ``restart`` / ``retry`` (OD3): TTY, --yes, role, lock, audit."""
from __future__ import annotations

import fcntl
import json

from claudekit.cli.queue import oracle
from tests.queue_flow.helpers.oracle_rig import (
    FakeIo,
    args,
    ck,
    ent,
    write_config,
    write_journal,
)

MANY = [ent(n) for n in range(10)]


def setup(tmp_path, entries=MANY, role="air"):
    path = write_journal(tmp_path / "state", entries)
    return path, write_config(tmp_path, role)


def audit_lines(tmp_path):
    log = tmp_path / "state" / "oracle" / "audit.log"
    return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []


def test_restart_with_a_tty_moves_since_and_resets_the_count(tmp_path, capsys):
    path, cfg = setup(tmp_path)
    assert oracle.run(args("restart", yes=True, config=str(cfg)), io=FakeIo()) == 0
    data = json.loads(path.read_text())
    assert data["restarts"][-1]["kind"] == "restart" and data["restarts"][-1]["counted"] == 10
    assert data["since"] != "2020-01-01T00:00:00Z"
    capsys.readouterr()
    oracle.run(args("report", json=True, config=str(cfg)))
    assert json.loads(capsys.readouterr().out)["counted"] == 0
    assert [a["outcome"] for a in audit_lines(tmp_path)] == ["done"]


def test_no_tty_subprocess_is_refused_and_leaves_the_journal_alone(tmp_path):
    path, cfg = setup(tmp_path)
    before = path.read_bytes()
    res = ck(tmp_path, "restart", "--yes", "--config", str(cfg), "--repo", "r")
    assert res.returncode == 2 and "needs_tty" in res.stderr
    assert path.read_bytes() == before
    assert audit_lines(tmp_path)[0]["outcome"] == "refused:needs_tty"


def test_refusals_leave_one_audit_line_each(tmp_path):
    path, cfg = setup(tmp_path)
    before = path.read_bytes()
    cases = [(dict(config=str(cfg)), FakeIo(), "needs_yes"),
             (dict(config=str(cfg), yes=True), FakeIo(tty_out=False), "needs_tty"),
             (dict(config=str(cfg), yes=True), FakeIo(tty_in=False), "needs_tty"),
             (dict(root=str(tmp_path / "state"), yes=True), FakeIo(), "root_read_only")]
    for kw, io, why in cases:
        assert oracle.run(args("restart", **kw), io=io) == 2, why
    pro = write_config(tmp_path, "pro")
    assert oracle.run(args("restart", yes=True, config=str(pro)), io=FakeIo()) == 2
    assert path.read_bytes() == before
    assert [a["outcome"] for a in audit_lines(tmp_path)] == [
        "refused:needs_yes", "refused:needs_tty", "refused:needs_tty",
        "refused:root_read_only", "refused:not_air"]
    assert all(a["user"] for a in audit_lines(tmp_path))


def test_a_busy_dispatcher_blocks_the_write_until_released(tmp_path):
    path, cfg = setup(tmp_path)
    before = path.read_bytes()
    lock = open(tmp_path / "state" / ".dispatch.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        assert oracle.run(args("restart", yes=True, wait=1.0, config=str(cfg)), io=FakeIo()) == 2
        assert path.read_bytes() == before
    finally:
        lock.close()
    assert oracle.run(args("restart", yes=True, wait=1.0, config=str(cfg)), io=FakeIo()) == 0


def test_retry_reopens_unresolved_and_unknown_ci_entries(tmp_path):
    entries = [ent(1, "unresolved", tries=["x"], note="suite_timeout"),
               ent(2, ci_verdict="unknown")]
    path, cfg = setup(tmp_path, entries)
    for entry in entries:
        code = oracle.run(args("retry", yes=True, parent=entry.parent_id, config=str(cfg)),
                          io=FakeIo())
        assert code == 0
    data = json.loads(path.read_text())
    assert [e["state"] for e in data["entries"]] == ["pending", "match"]
    assert [e["ci_verdict"] for e in data["entries"]] == ["ok", "pending"]
    assert [r["kind"] for r in data["restarts"]] == ["retry", "retry"]
