"""Time the real `dispatch.sh PreToolUse` on a noop, a Bash and an Edit payload."""

from __future__ import annotations

import json
import math
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DISPATCH = REPO_ROOT / ".claude" / "hooks" / "dispatch.sh"
DEFAULT_CEILING_MS = 1500.0
MEDIAN_RUNS = 7
WARMUPS = 2
CEILING_ENV = "CK_HOOK_LATENCY_CEILING_MS"
NOOP_TOOL = "NoSuchTool"
CEILING_FACTOR = 3
# Idle-machine medians (ms): 7 timed runs after 2 warm-ups, median of 3 runs on an idle
# MacBook Air M1 (load ~2), 2026-12-16. Noop control there: 255-266 ms.
BASELINE_MS = {"Bash": 1510.0, "Edit": 1890.0}


def _ceiling_from_baseline(ms: float) -> float:
    return 50 * math.ceil(CEILING_FACTOR * ms / 50)


TOOL_CEILING_MS = {NOOP_TOOL: DEFAULT_CEILING_MS,
                   **{t: _ceiling_from_baseline(b) for t, b in BASELINE_MS.items()}}


def payload_for(tool: str, project_dir: Optional[Path] = None) -> str:
    inputs = {NOOP_TOOL: {}, "Bash": {"command": "true"}}
    if tool == "Edit":
        target = str(Path(project_dir or ".") / "notes.txt")
        inputs["Edit"] = {"file_path": target, "old_string": "a", "new_string": "b"}
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool,
                       "tool_input": inputs[tool]})


def noop_payload() -> str:
    return payload_for(NOOP_TOOL)


def child_env(project_dir: Optional[Path] = None) -> dict:
    env = dict(os.environ, ECC_HOOK_PROFILE="standard")
    env.pop("CK_PAYLOAD", None)
    if project_dir is not None:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return env


def _timed_run(dispatch: Path, tool: str, project: Optional[Path]) -> float:
    start = time.perf_counter()
    proc = subprocess.run(
        ["bash", str(dispatch), "PreToolUse"],
        input=payload_for(tool, project), capture_output=True, text=True,
        cwd=project or REPO_ROOT, env=child_env(project), timeout=60,
    )
    elapsed = (time.perf_counter() - start) * 1000.0
    if proc.returncode != 0:
        raise RuntimeError(f"dispatch.sh exited {proc.returncode}: {proc.stderr.strip()[:200]}")
    return elapsed


def time_dispatch_once(
    hooks_dir: Optional[Path] = None, tool: str = NOOP_TOOL, project_dir: Optional[Path] = None
) -> float:
    """One timed dispatch in ms; a nonzero exit raises so a dead dispatcher is not fast.

    Bash and Edit run in a fresh temp project (empty `.claude/`, one `notes.txt`) so no
    gate blocks and nothing is written into the repo.
    """
    dispatch = DEFAULT_DISPATCH if hooks_dir is None else Path(hooks_dir) / "dispatch.sh"
    if tool == NOOP_TOOL:
        return _timed_run(dispatch, tool, None)
    if project_dir is not None:
        return _timed_run(dispatch, tool, Path(project_dir))
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        (project / ".claude").mkdir()
        (project / "notes.txt").write_text("a\n")
        return _timed_run(dispatch, tool, project)


def median_dispatch_ms(
    runs: int = MEDIAN_RUNS, warmups: int = WARMUPS, hooks_dir: Optional[Path] = None,
    tool: str = NOOP_TOOL,
) -> float:
    for _ in range(warmups):
        time_dispatch_once(hooks_dir, tool)
    return statistics.median(time_dispatch_once(hooks_dir, tool) for _ in range(runs))


def ceiling_ms(env: Optional[Mapping[str, str]] = None, tool: str = NOOP_TOOL) -> float:
    source = os.environ if env is None else env
    raw = source.get(CEILING_ENV)
    if raw is None:
        return TOOL_CEILING_MS[tool]
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{CEILING_ENV} must be a number, got {raw!r}") from None
    if value <= 0:
        raise ValueError(f"{CEILING_ENV} must be positive, got {raw!r}")
    return value


def verdict(median_ms: float, ceiling: float) -> Optional[str]:
    if median_ms <= ceiling:
        return None
    return (
        f"hook latency: dispatch.sh PreToolUse median {median_ms:.1f} ms "
        f"exceeds ceiling {ceiling:.1f} ms"
    )
