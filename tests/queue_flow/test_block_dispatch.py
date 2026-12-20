"""Dispatcher + real registry: the block-no-verify row must reach Write/Edit tools."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from tests.queue_flow.helpers.block_hook import tool_payload

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = Path(".claude") / "hooks" / "dispatch-registry.json"
TEXT = "use ck receipt / ck ship"
RECEIPT = "/w/repo/.git/claudekit/receipts/abc.json"


def dispatch(payload: dict, hooks: Path = ROOT / ".claude" / "hooks"):
    env = dict(os.environ, ECC_HOOK_PROFILE="standard")
    env.pop("CK_PAYLOAD", None)
    return subprocess.run(["bash", str(hooks / "dispatch.sh"), "PreToolUse"],
                          input=json.dumps(payload), capture_output=True, text=True,
                          cwd=ROOT, env=env, timeout=120)


def _find_row(node):
    if isinstance(node, dict):
        if node.get("id") == "block-no-verify":
            return node
        node = list(node.values())
    if isinstance(node, list):
        for kid in node:
            found = _find_row(kid)
            if found:
                return found
    return None


def test_write_to_receipts_path_blocked_with_receipt_text():
    p = dispatch(tool_payload("Write", file_path=RECEIPT, content="x"))
    assert p.returncode == 2
    assert TEXT in p.stderr


def test_write_elsewhere_runs_dispatch_without_receipt_text():
    p = dispatch(tool_payload("Write", file_path="/tmp/x.py", content="x"))
    assert TEXT not in p.stderr


def test_bash_no_verify_still_blocked_through_dispatch():
    p = dispatch(tool_payload("Bash", command="git commit --no-verify -m x"))
    assert p.returncode == 2
    assert "--no-verify" in p.stderr


def test_real_registry_row_lists_write_edit():
    row = _find_row(json.loads((ROOT / REGISTRY).read_text()))
    for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        assert tool in row["matcher"].split("|")


def test_bash_only_matcher_misses_write(tmp_path):
    hooks = tmp_path / "hooks"
    shutil.copytree(ROOT / ".claude" / "hooks", hooks)
    reg = hooks / "dispatch-registry.json"
    data = json.loads(reg.read_text())
    _find_row(data)["matcher"] = "Bash"
    reg.write_text(json.dumps(data))
    p = dispatch(tool_payload("Write", file_path=RECEIPT, content="x"), hooks)
    assert TEXT not in p.stderr
