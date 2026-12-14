"""Time the real `dispatch.sh PreToolUse` on a noop payload (audit row B3)."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import time
from pathlib import Path
from typing import Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DISPATCH = REPO_ROOT / ".claude" / "hooks" / "dispatch.sh"
DEFAULT_CEILING_MS = 1500.0
MEDIAN_RUNS = 7
WARMUPS = 2
CEILING_ENV = "CK_HOOK_LATENCY_CEILING_MS"


def noop_payload() -> str:
    return json.dumps(
        {"hook_event_name": "PreToolUse", "tool_name": "NoSuchTool", "tool_input": {}}
    )


def child_env() -> dict:
    env = dict(os.environ, ECC_HOOK_PROFILE="standard")
    env.pop("CK_PAYLOAD", None)
    return env


def time_dispatch_once(hooks_dir: Optional[Path] = None) -> float:
    """One timed dispatch in ms; a nonzero exit raises so a dead dispatcher is not fast."""
    dispatch = DEFAULT_DISPATCH if hooks_dir is None else Path(hooks_dir) / "dispatch.sh"
    start = time.perf_counter()
    proc = subprocess.run(
        ["bash", str(dispatch), "PreToolUse"],
        input=noop_payload(), capture_output=True, text=True,
        cwd=REPO_ROOT, env=child_env(), timeout=60,
    )
    elapsed = (time.perf_counter() - start) * 1000.0
    if proc.returncode != 0:
        raise RuntimeError(f"dispatch.sh exited {proc.returncode}: {proc.stderr.strip()[:200]}")
    return elapsed


def median_dispatch_ms(
    runs: int = MEDIAN_RUNS, warmups: int = WARMUPS, hooks_dir: Optional[Path] = None
) -> float:
    for _ in range(warmups):
        time_dispatch_once(hooks_dir)
    return statistics.median(time_dispatch_once(hooks_dir) for _ in range(runs))


def ceiling_ms(env: Optional[Mapping[str, str]] = None) -> float:
    source = os.environ if env is None else env
    raw = source.get(CEILING_ENV)
    if raw is None:
        return DEFAULT_CEILING_MS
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
