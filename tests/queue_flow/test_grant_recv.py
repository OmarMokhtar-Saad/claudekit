"""The grant receiver on the Air: validates like the sender, drops a grant file, never echoes."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.queue_flow.helpers.events_rig import rig

ROOT = Path(__file__).resolve().parents[2]
GOOD = {"verb": "approve", "repo": "demo", "pr": 12, "prompt_sha256": "a" * 64,
        "session_id": "sess-1", "work_id": "w-a"}


def receive(tmp_path, data, role="air"):
    r = rig(tmp_path, role=role)
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    env = dict(os.environ, HOME=str(tmp_path / "home"), PYTHONPATH=str(ROOT / "src"))
    done = subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", "grant",
                           "--json", "-", "--config", str(r.config)], input=raw,
                          capture_output=True, timeout=30, env=env, check=False)
    return r, done


def test_good_grant_lands_in_the_inbox(tmp_path):
    r, done = receive(tmp_path, GOOD)
    assert done.returncode == 0
    (path,) = r.inbox_files()
    assert json.loads(path.read_text())["kind"] == "grant"


@pytest.mark.parametrize("data", [
    dict(GOOD, verb="merge"),
    {k: v for k, v in GOOD.items() if k != "prompt_sha256"},
    dict(GOOD, repo="other"),
    b"not json",
    json.dumps(dict(GOOD, work_id="x" * 17000)).encode(),
])
def test_bad_grant_is_refused_and_not_echoed(tmp_path, data):
    r, done = receive(tmp_path, data)
    assert done.returncode == 2 and not r.inbox_files()
    assert b"a" * 64 not in done.stdout + done.stderr


def test_role_pro_is_refused(tmp_path):
    r, done = receive(tmp_path, GOOD, role="pro")
    assert done.returncode == 2 and not r.inbox_files()
