"""Shared setup for the dod-stop-gate tests: transcript builders, hook runner, mutants."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"
HOOK = HOOKS / "dod-stop-gate.py"
MIB = 1024 * 1024


def load_hook(path=HOOK):
    name = "_hook_" + Path(path).stem.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _record(role, content, usage=None):
    message = {"role": role, "content": content}
    if usage is not None:
        message["usage"] = usage
    return json.dumps({"type": role, "message": message})


def use(tool_id, name, **tool_input):
    return _record("assistant", [{"type": "tool_use", "id": tool_id, "name": name,
                                  "input": tool_input}])


def edit(path="a.py", tool_id="e1", name="Edit"):
    key = "notebook_path" if name == "NotebookEdit" else "file_path"
    return use(tool_id, name, **{key: path})


def bash(command, tool_id="b1"):
    return use(tool_id, "Bash", command=command)


def result(tool_id, text="ok", is_error=None):
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": text}
    if is_error is not None:
        block["is_error"] = is_error
    return _record("user", [block])


def filler(count=1, size=1024):
    line = _record("assistant", [{"type": "text", "text": "x" * size}])
    return [line] * count


def usage_record(tokens):
    return _record("assistant", [{"type": "text", "text": "hi"}],
                   usage={"input_tokens": tokens, "output_tokens": 1})


def write_transcript(directory, lines):
    path = Path(directory) / "t.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def run_hook(payload=None, profile="standard", hook_path=HOOK, warn=None, raw=None):
    """Run the hook as a subprocess; returns (returncode, stderr). Env is pinned."""
    env = dict(os.environ, ECC_HOOK_PROFILE=profile)
    env.pop("CK_CONTEXT_WARN", None)
    if warn is not None:
        env["CK_CONTEXT_WARN"] = str(warn)
    stdin = raw if raw is not None else json.dumps(payload)
    proc = subprocess.run([sys.executable, str(hook_path)], input=stdin, env=env,
                          capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stderr


def red(directory, extra=()):
    """A red transcript: a code edit with no verification, plus optional extra lines."""
    return write_transcript(directory, [edit()] + list(extra))


def mutant_hook(directory, old, new):
    """Copy the hook (and its sibling context-budget-gate.py) with `old` -> `new` applied."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copy(HOOKS / "context-budget-gate.py", directory)
    shutil.copy(HOOKS / "dod_cmd.py", directory)
    src = HOOK.read_text(encoding="utf-8")
    assert src.count(old) == 1, "mutant anchor drifted: %r" % old
    target = directory / "dod-stop-gate.py"
    target.write_text(src.replace(old, new), encoding="utf-8")
    return target


def big_transcript(directory, edit_first, mib=9):
    """More than `mib` MiB of filler with the edit record first or last (no receipt)."""
    lines = filler(mib * 1024 + 8, 1024)
    return write_transcript(directory, [edit()] + lines if edit_first else lines + [edit()])
