"""A throwaway project that runs a COPY of the hooks, so dispatch tests never write into the
checkout they run from (hooks.log, .state files, ck-checkpoint tags).

dispatch.sh has no env override for its log path: it appends to hooks.log beside whichever
dispatch.sh runs, so the only way to keep the live log clean is to run a copy.
"""
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Env keys a developer may have exported; the callers pop their own hatch list too.
_IGNORE = shutil.ignore_patterns("hooks.log", ".state", "__pycache__", "_mutant_*")


def sandbox(tmp_path):
    """Return (project, dispatch_path, env). Idempotent per tmp_path.

    The project has NO .claude/plans and is not a git repo, so checkpoint-gate.sh exits early
    and no tag can be created anywhere.
    """
    proj = Path(tmp_path) / "proj"
    claude = proj / ".claude"
    if not claude.exists():
        shutil.copytree(ROOT / ".claude" / "hooks", claude / "hooks", ignore=_IGNORE)
        shutil.copytree(ROOT / ".claude" / "operations" / "scripts",
                        claude / "operations" / "scripts", ignore=_IGNORE)
        (claude / "agents").mkdir()
        shutil.copy2(ROOT / ".claude" / "agents" / "planner.md", claude / "agents" / "planner.md")
        shutil.copy2(ROOT / ".claude" / "model-policy.json", claude / "model-policy.json")
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(proj)
    return proj, claude / "hooks" / "dispatch.sh", env
