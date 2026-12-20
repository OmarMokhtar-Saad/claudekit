import ast
import hashlib
from pathlib import Path
from typing import List

import pytest

from queue_flow.helpers.fakes import make_entry
from queue_flow.helpers.mcp_driver import init_line, rpc, seed, seed_states, serve_bytes, tool_line

ROOT = Path(__file__).resolve().parents[2]
FILES = ["src/claudekit/queue/mcp_server.py", "src/claudekit/queue/mcp_tools.py",
         "src/claudekit/queue/mcp_render.py", "src/claudekit/cli/queue/mcp.py"]
BAD_CALLS = {"write_text", "write_bytes", "mkdir", "unlink", "rename", "replace", "transaction"}
BAD_IMPORTS = {"shutil", "tempfile", "subprocess", "socket"}


def forbidden(source: str) -> List[str]:
    found: List[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id == "open":
                found.append("open()")
            if isinstance(fn, ast.Attribute):
                if fn.attr == "open" and isinstance(fn.value, ast.Name) \
                        and fn.value.id in ("io", "os"):
                    found.append("io/os.open")
                if fn.attr in BAD_CALLS:
                    found.append(fn.attr)
        if isinstance(node, ast.Attribute) and node.attr == "_write_unlocked":
            found.append("_write_unlocked")
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split(".")[0] in BAD_IMPORTS
                      or a.name == "claudekit.queue.inbox"]
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod.split(".")[0] in BAD_IMPORTS or mod == "claudekit.queue.inbox":
                found.append(mod)
            if mod == "claudekit.queue" and any(a.name == "inbox" for a in node.names):
                found.append("inbox")
    return found


@pytest.mark.parametrize("snippet", [
    'open("x", "w")', "io.open(p)", 'p.write_text("")', "p.mkdir()", "p.unlink()",
    "a.rename(b)", "s.transaction()", "import shutil", "import tempfile",
    "from claudekit.queue.inbox import Inbox", "from claudekit.queue import inbox",
])
def test_guard_flags_writers(snippet):
    assert forbidden(snippet)


def test_guard_passes_clean_code():
    assert forbidden("import json\nx = json.dumps({})\n") == []


@pytest.mark.parametrize("rel", FILES)
def test_server_sources_are_clean(rel):
    path = ROOT / rel
    if not path.exists():
        pytest.skip("not written yet")
    assert forbidden(path.read_text(encoding="utf-8")) == []


def _snapshot(root: Path):
    return sorted((str(p), p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()
                   if p.is_file() else "") for p in root.rglob("*"))


def _sweep() -> bytes:
    calls = [init_line(), rpc("tools/list", 2), tool_line("queue_status", {}),
             tool_line("queue_status", {"repo": "demo"}), tool_line("queue_status", {"repo": "x/"}),
             tool_line("queue_mine", {"work_id": "w1"}), tool_line("queue_needs_owner", {}),
             tool_line("queue_pr", {"repo": "demo", "pr": 1}), tool_line("queue_pr", {"x": 1}),
             b"x" * (1 << 20) + b"\n", b"garbage\n"]
    return b"".join(calls)


def test_state_tree_is_byte_identical_after_sweep(tmp_path):
    root = tmp_path / "state"
    seed_states(root)
    seed(root, "other", make_entry(pr=1))
    (root / "bad.json").write_text("{not json")
    (root / "v2.json").write_text('{"version": 2, "repo": "v2"}')
    before = _snapshot(root)
    serve_bytes(root, _sweep())
    assert _snapshot(root) == before


def test_missing_root_is_not_created(tmp_path):
    root = tmp_path / "nope"
    rc, lines = serve_bytes(root, _sweep())
    assert rc == 0 and lines and not root.exists()
