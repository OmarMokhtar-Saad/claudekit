"""Every PostToolUse hook is advisory, bounded by a timeout, and read-dedupe is wired."""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / ".claude" / "settings.json"
HOOKS = ROOT / ".claude" / "hooks"
DEDUPE_MATCHER = "Read|Edit|Write|MultiEdit|NotebookEdit"


def post_tool_use_entries():
    doc = json.loads(SETTINGS.read_text(encoding="utf-8"))
    return [(e.get("matcher", ""), h.get("command", ""), h)
            for e in doc["hooks"]["PostToolUse"] for h in e["hooks"]]


def script_of(command):
    found = re.findall(r"\.claude/hooks/([A-Za-z0-9._-]+)", command)
    return found[0] if found else None


def _is_two(node):
    return isinstance(node, ast.Constant) and node.value == 2 and not isinstance(
        node.value, bool)


def python_blocks(source):
    """True when code (never prose or comments) exits or returns 2."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Return) and node.value is not None and _is_two(node.value):
            return True
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            func = node.exc.func
            if (isinstance(func, ast.Name) and func.id == "SystemExit"
                    and node.exc.args and _is_two(node.exc.args[0])):
                return True
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in ("exit", "_exit") and node.args and _is_two(node.args[0]):
                return True
    return False


def shell_blocks(source):
    for line in source.splitlines():
        if re.search(r"\bexit 2\b", line.split("#", 1)[0]):
            return True
    return False


def test_scanners_ignore_prose_and_catch_code():
    assert not python_blocks('"""exit 2 blocks"""\n# sys.exit(2)\nx = 1\n')
    assert python_blocks("import sys\nsys.exit(2)\n")
    assert python_blocks("def f():\n    return 2\n")
    assert python_blocks("raise SystemExit(2)\n")
    assert not shell_blocks("# exit 2 here\nexit 0\n")
    assert shell_blocks("echo x\nexit 2\n")


def test_every_post_tool_use_hook_is_advisory():
    for _matcher, command, _hook in post_tool_use_entries():
        name = script_of(command)
        assert name, command
        source = (HOOKS / name).read_text(encoding="utf-8")
        blocks = shell_blocks(source) if name.endswith(".sh") else python_blocks(source)
        assert not blocks, name + " can exit 2 in code but is registered PostToolUse"
        if name == "context-budget-gate.py":
            assert "--advise" in command


def test_every_post_tool_use_hook_has_a_bounded_timeout():
    for _matcher, command, hook in post_tool_use_entries():
        value = hook.get("timeout")
        assert isinstance(value, int) and not isinstance(value, bool), command
        assert 5 <= value <= 10, command


def test_read_dedupe_is_wired_as_a_post_tool_use_trial():
    found = [(m, c, h) for m, c, h in post_tool_use_entries() if "read-dedupe.py" in c]
    assert len(found) == 1
    matcher, command, hook = found[0]
    assert matcher == DEDUPE_MATCHER
    assert "dispatch.sh" not in command
    assert "timeout" in hook
