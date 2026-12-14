"""Gate-proven-red helper: a blocking hook must be shown to FAIL (exit 2) on a known-bad fixture.

A gate that only ever passes has never been shown to bind. ``prove_red`` runs a hook on a
known-bad payload and raises unless it exits 2 with a reason on stderr (kit hard rule 2).
``blocking_hooks`` lists the registered hooks that can block, so a meta-test can name the
ones with no red proof. Idea ported from ChaosEngine's ``gate_proven_red`` (L74).
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".claude" / "hooks"
HOOK_REF = re.compile(r"\.claude/hooks/([A-Za-z0-9_.-]+\.(?:sh|py))")
EXIT_2 = re.compile(r"\bexit 2\b|sys\.exit\(2\)|SystemExit\(2\)|return 2\b")


def registered_hook_files():
    """File names listed in dispatch-registry.json or pointed at by settings.json."""
    names = set()
    registry = json.loads((HOOKS / "dispatch-registry.json").read_text())
    for handlers in registry["events"].values():
        names.update(h["file"] for h in handlers)
    settings = REPO / ".claude" / "settings.json"
    if settings.is_file():
        names.update(HOOK_REF.findall(settings.read_text()))
    return names


def blocking_hooks():
    """Registered hooks whose source can exit 2."""
    return {n for n in registered_hook_files()
            if (HOOKS / n).is_file() and EXIT_2.search((HOOKS / n).read_text(errors="replace"))}


def run_gate(hook, payload, env=None):
    """Run *hook* with *payload* (str or JSON-able) on stdin, from the repo root."""
    text = payload if isinstance(payload, str) else json.dumps(payload)
    path = str(HOOKS / hook)
    cmd = ["bash", path] if hook.endswith(".sh") else [sys.executable, path]
    run_env = {**os.environ, "ECC_HOOK_PROFILE": "standard", **(env or {})}
    return subprocess.run(cmd, input=text, capture_output=True, text=True,
                          cwd=str(REPO), env=run_env, timeout=30)


def prove_red(hook, bad_payload, *, env=None, expect=None):
    """Raise AssertionError unless *hook* blocks *bad_payload*; return the process."""
    proc = run_gate(hook, bad_payload, env)
    if proc.returncode != 2:
        raise AssertionError(f"{hook}: expected exit 2 on a known-bad fixture, got "
                             f"{proc.returncode}; stderr={proc.stderr[:200]!r}")
    if not proc.stderr.strip():
        raise AssertionError(f"{hook}: exited 2 with no reason on stderr")
    if expect and expect not in proc.stderr:
        raise AssertionError(f"{hook}: stderr lacks {expect!r}: {proc.stderr[:200]!r}")
    return proc


def unproven(blocking, proven, allowed):
    """Blocking hooks with neither a red proof nor an allow-list reason."""
    return sorted(set(blocking) - set(proven) - set(allowed))
