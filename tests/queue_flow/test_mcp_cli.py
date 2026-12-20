import json
import os
import subprocess
import sys
from pathlib import Path

from queue_flow.helpers.fakes import make_entry
from queue_flow.helpers.mcp_driver import init_line, rpc, seed, tool_line

SRC = str(Path(__file__).resolve().parents[2] / "src")


def _ck(tmp_path, *argv, stdin=""):
    env = dict(os.environ, HOME=str(tmp_path / "home"), PYTHONPATH=SRC)
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", *argv],
                          input=stdin, capture_output=True, text=True, env=env, timeout=60)


def test_mcp_serves_all_tools_over_stdio(tmp_path):
    root = tmp_path / "state"
    seed(root, "demo", make_entry(pr=1))
    lines = [init_line(), rpc("notifications/initialized", None), rpc("tools/list", 2),
             tool_line("queue_status", {}, 3), tool_line("queue_mine", {"work_id": "w1"}, 4),
             tool_line("queue_needs_owner", {}, 5),
             tool_line("queue_pr", {"repo": "demo", "pr": 1}, 6)]
    out = _ck(tmp_path, "mcp", "--root", str(root),
              stdin="".join(line.decode() for line in lines))
    assert out.returncode == 0 and out.stderr == ""
    got = [json.loads(x) for x in out.stdout.splitlines()]
    assert [g["id"] for g in got] == [1, 2, 3, 4, 5, 6]
    assert "demo #1 queued" in got[2]["result"]["content"][0]["text"]


def test_bad_config_exits_2_with_empty_stdout(tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"role": "nope"}))
    out = _ck(tmp_path, "mcp", "--config", str(cfg))
    assert out.returncode == 2 and out.stdout == "" and "role must be" in out.stderr


def test_help_and_status_regression(tmp_path):
    assert "mcp" in _ck(tmp_path, "--help").stdout
    assert "--root" in _ck(tmp_path, "mcp", "--help").stdout
    out = _ck(tmp_path, "status", "--root", str(tmp_path / "nope"))
    assert (out.returncode, out.stdout.strip()) == (0, "queue empty")
