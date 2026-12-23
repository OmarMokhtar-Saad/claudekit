"""``ck queue dry-run``: transport (C1), inbox drop (C2), refusals (C3), ingest (C6), sha (C7)."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from claudekit.queue.dry_run_store import DryRunStore, make_handler
from claudekit.queue.handlers import build_handlers
from claudekit.queue.inbox import Inbox
from claudekit.queue.runner_git import ExecResult
from queue_flow.helpers.fakes import NOW, SHA, SHA2, FixedClock, seq_uuid, tmp_store
from queue_flow.helpers.ship_fakes import FakeRun

SRC = str(Path(__file__).resolve().parents[2] / "src")
HEAD = ("git", "rev-parse", "HEAD")


def _config(tmp_path, role="air", trunk=("demo",)):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({
        "role": role, "air_host": "air", "trunk": {r: "main" for r in trunk},
        "state_dir": str(tmp_path / "state"), "inbox_dir": str(tmp_path / "inbox"),
        "mirror_dir": str(tmp_path / "mirror")}), encoding="utf-8")
    return str(cfg)


def _cli(tmp_path, monkeypatch, *argv, role="air", stdin=b"", run=None, trunk=("demo",)):
    from claudekit.cli import main
    from claudekit.cli.queue import dry_run

    run = run if run is not None else FakeRun()  # an unscripted call raises
    monkeypatch.delenv("CK_QUEUE_REMOTE_CK", raising=False)  # set on the owner's Pro
    monkeypatch.setattr(dry_run, "real_run", run)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin)))
    monkeypatch.setattr(sys, "argv", ["ck", "queue", "dry-run", *argv, "--config",
                                      _config(tmp_path, role, trunk)])
    try:
        return main.main() or 0
    except SystemExit as exc:
        return exc.code


def _dropped(tmp_path):
    return [json.loads(p.read_text()) for p in sorted((tmp_path / "inbox").glob("*.json"))]


def _wire(**over):
    return json.dumps({"repo": "demo", "pr": 7, "head_sha": SHA, **over}).encode()


def _item(**over):
    return {"kind": "dry-run", "payload": json.loads(_wire(**over))}


def test_role_pro_sends_the_pinned_request_over_ssh(tmp_path, monkeypatch):
    run = FakeRun().on("ssh", answer=ExecResult(0, "", ""))
    assert _cli(tmp_path, monkeypatch, "7", "--sha", SHA, role="pro", run=run) == 0
    argv, data = run.calls[0][0], run.calls[0][-1]
    assert argv[-5:] == ["ck", "queue", "dry-run", "--json", "-"]
    assert json.loads(data) == {"repo": "demo", "pr": 7, "head_sha": SHA}


@pytest.mark.parametrize("argv,stdin", [(("7", "--sha", SHA), b""),
                                        (("--json", "-"), _wire(tries=99))])
def test_role_air_drops_one_item_and_leaves_state_alone(tmp_path, monkeypatch, argv, stdin):
    assert _cli(tmp_path, monkeypatch, *argv, stdin=stdin) == 0
    assert _dropped(tmp_path) == [_item()]
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize("head,extra,want", [(SHA2, (), SHA2), (SHA2, ("--sha", SHA), SHA)])
def test_head_sha_defaults_to_local_head(tmp_path, monkeypatch, head, extra, want):
    run = FakeRun().on(*HEAD, answer=ExecResult(0, head + "\n", ""))
    assert _cli(tmp_path, monkeypatch, "7", *extra, run=run) == 0
    assert _dropped(tmp_path)[0]["payload"]["head_sha"] == want


@pytest.mark.parametrize("argv,stdin,reason", [
    ((), b"", "exactly one of"),
    (("7", "--json", "-"), _wire(), "exactly one of"),
    (("0", "--sha", SHA), b"", "pr: need"),
    (("7", "--sha", "abc"), b"", "head_sha: need 40"),
    (("7", "--sha", SHA + "\n"), b"", "head_sha: need 40"),
    (("7", "--sha", ""), b"", "head_sha: need 40"),
    (("7", "--sha", SHA, "--repo", "other"), b"", "not a configured repo"),
    (("7", "--sha", SHA, "--repo", "demo\n"), b"", "not a configured repo"),
    (("--json", "-"), _wire(repo="other"), "not a configured repo"),
    (("--json", "-"), _wire(repo="demo\n"), "not a configured repo"),
    (("--json", "-"), _wire(repo=["demo"]), "not a configured repo"),
    (("--json", "-"), _wire(pr=True), "pr: need"),
    (("--json", "-"), _wire(head_sha=SHA + "\n"), "head_sha: need 40"),
    (("--json", "-"), b"[1]", "JSON object"),
    (("--json", "-"), b"{nope", "dry-run:"),
    (("--json", "-"), b" " * 20000, "too large"),
    (("--json", "-", "--sha", SHA), _wire(), "takes no --sha or --repo"),
    (("--json", "-", "--repo", "demo"), _wire(), "takes no --sha or --repo"),
])
def test_bad_requests_exit_2_and_drop_nothing(tmp_path, monkeypatch, capsys, argv, stdin, reason):
    assert _cli(tmp_path, monkeypatch, *argv, stdin=stdin) == 2
    assert reason in capsys.readouterr().err
    assert _dropped(tmp_path) == []


def test_repo_must_be_named_when_several_are_configured(tmp_path, monkeypatch, capsys):
    trunk = ("demo", "other")
    assert _cli(tmp_path, monkeypatch, "7", "--sha", SHA, trunk=trunk) == 2
    assert "--repo" in capsys.readouterr().err
    assert _cli(tmp_path, monkeypatch, "7", "--sha", SHA, "--repo", "other", trunk=trunk) == 0
    assert _dropped(tmp_path)[0]["payload"]["repo"] == "other"


@pytest.mark.parametrize("argv,reason", [
    (("--json", "-"), "dispatcher host"),
    (("7", "--sha", SHA, "--repo", "other"), "not a configured repo"),
    (("7", "--sha", "abc"), "head_sha: need 40"),
])
def test_role_pro_refusals_send_nothing(tmp_path, monkeypatch, capsys, argv, reason):
    run = FakeRun()
    assert _cli(tmp_path, monkeypatch, *argv, role="pro", stdin=_wire(), run=run) == 2
    assert reason in capsys.readouterr().err
    assert run.calls == []


def test_ssh_failure_and_git_failure_exit_2(tmp_path, monkeypatch, capsys):
    run = FakeRun().on("ssh", answer=ExecResult(255, "", "no route"))
    assert _cli(tmp_path, monkeypatch, "7", "--sha", SHA, role="pro", run=run) == 2
    assert "no route" in capsys.readouterr().err
    run = FakeRun().on(*HEAD, answer=ExecResult(128, "", "not a git repository"))
    assert _cli(tmp_path, monkeypatch, "7", run=run) == 2
    assert "not a git repository" in capsys.readouterr().err


def test_the_real_command_routes_to_the_inbox(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "claudekit.cli.main", "queue", "dry-run", "--json", "-",
         "--config", _config(tmp_path)], input=_wire(), capture_output=True,
        env=dict(os.environ, PYTHONPATH=SRC), timeout=60)
    assert done.returncode == 0, done.stderr
    assert _dropped(tmp_path) == [_item()]


def _ingest(tmp_path, handlers, **over):
    inbox = Inbox(tmp_path / "inbox", FixedClock(NOW), seq_uuid())
    inbox.drop("dry-run", _item(**over)["payload"])
    return inbox.ingest(tmp_store(tmp_path), handlers)


@pytest.mark.parametrize("over", [{"repo": "other"}, {"pr": True}, {"head_sha": "abc"}])
def test_ingest_rejects_forged_items(tmp_path, over):
    runs = DryRunStore(tmp_path / "dry")
    handlers = build_handlers(dry_run=make_handler(runs, ["demo"]))
    assert _ingest(tmp_path, handlers, **over) == {"ingested": 0, "rejected": 1}
    assert runs.requests(over.get("repo", "demo")) == []


def test_ingest_ignores_payload_counters(tmp_path):
    runs = DryRunStore(tmp_path / "dry")
    handlers = build_handlers(dry_run=make_handler(runs, ["demo"]))
    assert _ingest(tmp_path, handlers, tries=99, losses=99) == {"ingested": 1, "rejected": 0}
    assert [(r["tries"], r["losses"]) for r in runs.requests("demo")] == [(0, 0)]


def test_an_ingester_without_the_handler_rejects_the_item(tmp_path):
    assert _ingest(tmp_path, build_handlers()) == {"ingested": 0, "rejected": 1}
