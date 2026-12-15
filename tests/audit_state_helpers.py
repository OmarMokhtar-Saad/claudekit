"""Shared setup for the CE stop/state hook audit tests (no module-level mutable state)."""

import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
HOOKS = REPO / ".claude" / "hooks"


def hook_env(project, **extra):
    """os.environ minus every CK_* switch the hooks read, with the profile forced."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("CK_MEMORY_") or k in (
               "CK_NO_READ_DEDUPE", "CK_NO_READ_NUDGE", "CK_STATE_LOCK_TIMEOUT"))}
    env["ECC_HOOK_PROFILE"] = "standard"
    env["CLAUDE_PROJECT_DIR"] = str(project)
    env.update({k: str(v) for k, v in extra.items()})
    return env


def run_py(script, stdin, env, args=(), cwd=None):
    return subprocess.run([sys.executable, str(script), *args], input=stdin,
                          capture_output=True, text=True, env=env, timeout=60,
                          cwd=str(cwd) if cwd else None)


def run_parallel(script, payloads, env, args=()):
    """Start every process first, then collect: real overlap between the hook runs."""
    procs = [subprocess.Popen([sys.executable, str(script), *args], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              env=env) for _ in payloads]
    results = []
    for proc, payload in zip(procs, payloads):
        out, err = proc.communicate(payload, timeout=120)
        results.append(SimpleNamespace(returncode=proc.returncode, stdout=out, stderr=err))
    return results


def mutant_copy(hook, directory, old, new):
    """Copy `hook` into `directory` with one unique anchor replaced (no atomic_io sibling)."""
    src = Path(hook).read_text(encoding="utf-8")
    assert src.count(old) == 1, "mutant anchor drifted: %r" % old
    out = src.replace(old, new)
    assert out != src
    target = Path(directory) / Path(hook).name
    target.write_text(out, encoding="utf-8")
    return target


def plain_copy(hook, directory):
    """Copy without a replacement: the 'no lock available' variant."""
    target = Path(directory) / Path(hook).name
    shutil.copyfile(str(hook), str(target))
    return target


def load_atomic_io():
    path = REPO / ".claude" / "operations" / "scripts" / "atomic_io.py"
    spec = importlib.util.spec_from_file_location("atomic_io_t", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mb_index(tmp_path, lines, width=10):
    """Write a MEMORY.md of `lines` lines of `width` bytes; return the memory dir."""
    mem = Path(tmp_path) / "memory"
    mem.mkdir(exist_ok=True)
    (mem / "MEMORY.md").write_text("".join("x" * (width - 1) + "\n" for _ in range(lines)))
    return mem


def mb_event(hook, event, mem, state, session="s1", **extra):
    """Run one memory-budget hook event as a subprocess; return the result."""
    env = hook_env(Path(state).parent, CK_MEMORY_DIR=mem, CK_MEMORY_STATE_DIR=state, **extra)
    payload = json.dumps({"hook_event_name": event, "session_id": session})
    return run_py(hook, payload, env, args=("--event", event))


@contextlib.contextmanager
def hold_lock(target, seconds=5.0):
    """The test process holds the flock for `target`; a hook subprocess must wait."""
    with load_atomic_io().file_lock(str(target), seconds):
        yield
