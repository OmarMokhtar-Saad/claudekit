"""`ck queue enqueue --json -` as a real subprocess, plus the Air-side round trip."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from claudekit.queue.handlers import HANDLERS
from claudekit.queue.inbox import MAX_BYTES, Inbox
from claudekit.queue.transport import SshEnqueue
from queue_flow.helpers.fakes import FixedClock, enqueue_payload, seq_uuid, tmp_store

SRC = str(Path(__file__).resolve().parents[2] / "src")


def write_config(tmp_path: Path, role: str = "air") -> Path:
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"role": role, "trunk": {"demo": "main"},
                               "state_dir": str(tmp_path / "state"),
                               "inbox_dir": str(tmp_path / "inbox"),
                               "mirror_dir": str(tmp_path / "mirror")}), encoding="utf-8")
    return cfg


def run_enqueue(tmp_path: Path, stdin: bytes, role: str = "air") -> subprocess.CompletedProcess:
    cfg = write_config(tmp_path, role)
    env = dict(os.environ, PYTHONPATH=SRC)
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", "enqueue",
                           "--json", "--config", str(cfg)], input=stdin, capture_output=True,
                          env=env, timeout=60)


def dropped(tmp_path: Path) -> List[Path]:
    inbox = tmp_path / "inbox"
    return sorted(p for p in inbox.rglob("*") if p.is_file()) if inbox.exists() else []


def good(pr: int = 7) -> bytes:
    return json.dumps(enqueue_payload(pr)).encode("utf-8")


def assert_rejected(tmp_path: Path, stdin: bytes, word: Optional[str] = None) -> None:
    done = run_enqueue(tmp_path, stdin)
    assert done.returncode == 2
    assert done.stdout == b""
    if word:
        assert word in done.stderr.decode()
    assert dropped(tmp_path) == []


def test_air_good_json_drops_one_file(tmp_path):
    done = run_enqueue(tmp_path, good())
    assert done.returncode == 0, done.stderr
    assert done.stdout.decode().startswith("queued ")
    assert len(dropped(tmp_path)) == 1


def test_role_pro_is_refused_and_writes_nothing(tmp_path):
    done = run_enqueue(tmp_path, good(), role="pro")
    assert done.returncode == 2
    assert "dispatcher host" in done.stderr.decode()
    assert dropped(tmp_path) == []


def test_repo_not_in_config_is_rejected(tmp_path):
    assert_rejected(tmp_path, json.dumps(enqueue_payload(7, repo="other")).encode(), "repo")


def test_invalid_json_is_rejected(tmp_path):
    assert_rejected(tmp_path, b"{not json")


def test_non_utf8_is_rejected(tmp_path):
    assert_rejected(tmp_path, b"\xff\xfe\x00")


def test_payload_over_limit_is_rejected(tmp_path):
    big = json.dumps(enqueue_payload(7, title="x" * (MAX_BYTES + 10))).encode()
    assert len(big) > MAX_BYTES
    assert_rejected(tmp_path, big, "too large")


def test_round_trip_through_ingest(tmp_path):
    assert run_enqueue(tmp_path, good(9)).returncode == 0
    store = tmp_store(tmp_path)
    result = Inbox(tmp_path / "inbox", FixedClock(), seq_uuid()).ingest(store, HANDLERS)
    assert result == {"ingested": 1, "rejected": 0}
    assert [e.pr for e in store.load("demo").entries] == [9]


def test_accepts_the_exact_argv_the_ssh_transport_sends(tmp_path):
    remote = SshEnqueue(lambda *a: None, "air").argv()[7:]   # queue enqueue --json -
    assert remote == ["queue", "enqueue", "--json", "-"]
    cfg = write_config(tmp_path)
    env = dict(os.environ, PYTHONPATH=SRC)
    done = subprocess.run([sys.executable, "-m", "claudekit.cli.main", *remote, "--config", str(cfg)],
                          input=good(), capture_output=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    assert len(dropped(tmp_path)) == 1
