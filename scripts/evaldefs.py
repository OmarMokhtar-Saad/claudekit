"""Eval definitions: paths, schema constants, loading and fixture workspaces.

Split out of run-evals.py; behaviour unchanged.
"""
import json
import os
import shutil
import subprocess
import tempfile


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFS_DIR = (os.environ.get("CK_EVAL_DEFS")
            or os.path.join(ROOT, "evals", "definitions"))
FIXTURES_DIR = os.path.join(ROOT, "evals", "fixtures")
PREREG_DIR = (os.environ.get("CK_EVAL_PREREG")
              or os.path.join(ROOT, "evals", "prereg"))

REQUIRED_KEYS = ("id", "description", "agent", "tier", "allowed_tools",
                 "fixture", "prompt", "checks")
CHECK_TYPES = ("regex_present", "regex_absent", "workspace_file_contains",
               "tool_called", "tool_not_called", "max_steps")


def load_definitions():
    defs = []
    for fname in sorted(os.listdir(DEFS_DIR)):
        if not fname.endswith(".json"):
            continue
        with open(os.path.join(DEFS_DIR, fname)) as fh:
            d = json.load(fh)
        missing = [k for k in REQUIRED_KEYS if k not in d]
        if missing:
            raise ValueError(f"{fname}: missing keys {missing}")
        agent_file = os.path.join(ROOT, ".claude", "agents", d["agent"] + ".md")
        if not os.path.isfile(agent_file):
            raise ValueError(f"{fname}: unknown agent {d['agent']!r}")
        if not os.path.isdir(os.path.join(FIXTURES_DIR, d["fixture"])):
            raise ValueError(f"{fname}: unknown fixture {d['fixture']!r}")
        if "model" in d:
            raise ValueError(
                f"{fname}: definitions name a capability `tier`, never a vendor `model` "
                f"(see .claude/model-policy.json)")
        for c in d["checks"]:
            if c.get("type") not in CHECK_TYPES:
                raise ValueError(f"{fname}: unknown check type {c.get('type')!r}")
        defs.append(d)
    return defs


def build_workspace(definition):
    """Fixture copy + the kit's prompt assets (no hooks/settings — evals judge
    prompts, not hook behavior) in a temp dir with its own git repo."""
    ws = tempfile.mkdtemp(prefix=f"ckeval-{definition['id']}-")
    fixture = os.path.join(FIXTURES_DIR, definition["fixture"])
    for entry in os.listdir(fixture):
        src = os.path.join(fixture, entry)
        dst = os.path.join(ws, entry)
        shutil.copytree(src, dst) if os.path.isdir(src) else shutil.copy2(src, dst)
    claude_dir = os.path.join(ws, ".claude")
    for sub in ("agents", "skills", "operations"):
        shutil.copytree(os.path.join(ROOT, ".claude", sub),
                        os.path.join(claude_dir, sub))
    os.makedirs(os.path.join(claude_dir, "plans"), exist_ok=True)
    for rel, content in definition.get("setup_files", {}).items():
        path = os.path.join(ws, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
    subprocess.run(["git", "-c", "user.email=eval@claudekit", "-c",
                    "user.name=ckeval", "commit", "-qm", "fixture"],
                   cwd=ws, check=True)
    return ws
