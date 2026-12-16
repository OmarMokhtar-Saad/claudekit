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


_CK_VARS = ("CK_DOD_REVIEW", "CK_DOD_DELIVERY", "CK_DOD_LEARNING", "CLAUDEKIT_REFLECTION_DIR")


def run_hook_io(payload=None, profile="standard", hook_path=None, warn=None, raw=None,
                extra_env=None):
    """Run the hook as a subprocess; returns (returncode, stdout, stderr). Env is pinned.

    `CK_DOD_TEST_HOOK` (unset by default) points the default hook at another copy.
    """
    hook_path = hook_path or os.environ.get("CK_DOD_TEST_HOOK") or HOOK
    env = dict(os.environ, ECC_HOOK_PROFILE=profile)
    for key in ("CK_CONTEXT_WARN",) + _CK_VARS:
        env.pop(key, None)
    if warn is not None:
        env["CK_CONTEXT_WARN"] = str(warn)
    env.update(extra_env or {})
    stdin = raw if raw is not None else json.dumps(payload)
    proc = subprocess.run([sys.executable, str(hook_path)], input=stdin, env=env,
                          capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


def run_hook(payload=None, profile="standard", hook_path=None, warn=None, raw=None,
             extra_env=None):
    """Like run_hook_io but returns (returncode, stderr)."""
    code, _, err = run_hook_io(payload, profile, hook_path, warn, raw, extra_env)
    return code, err


def system_message(stdout):
    """The `systemMessage` of the hook's stdout JSON, or "" when stdout is empty."""
    return json.loads(stdout)["systemMessage"] if stdout.strip() else ""


def agent(tool_id="a1", subagent_type="code-reviewer", name="Agent"):
    return use(tool_id, name, subagent_type=subagent_type, description="d", prompt="p")


def stop_payload(path, **kw):
    return dict({"transcript_path": path}, **kw)


def red(directory, extra=()):
    """A red transcript: a code edit with no verification, plus optional extra lines."""
    return write_transcript(directory, [edit()] + list(extra))


def mutant_hook(directory, old, new):
    """Copy the hook (and its sibling context-budget-gate.py) with `old` -> `new` applied."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copy(HOOKS / "context-budget-gate.py", directory)
    shutil.copy(HOOKS / "dod_cmd.py", directory)
    shutil.copy(HOOKS / "dod_checks.py", directory)
    shutil.copy(HOOKS / "reflection.py", directory)
    src = HOOK.read_text(encoding="utf-8")
    assert src.count(old) == 1, "mutant anchor drifted: %r" % old
    target = directory / "dod-stop-gate.py"
    target.write_text(src.replace(old, new), encoding="utf-8")
    return target


def big_transcript(directory, edit_first, mib=9):
    """More than `mib` MiB of filler with the edit record first or last (no receipt)."""
    lines = filler(mib * 1024 + 8, 1024)
    return write_transcript(directory, [edit()] + lines if edit_first else lines + [edit()])
