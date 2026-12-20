"""Subprocess runner for block-no-verify.sh (receipt/inbox path block tests)."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Union

HOOK = Path(__file__).resolve().parents[3] / ".claude" / "hooks" / "block-no-verify.sh"


def run_block(payload: Union[str, dict], profile: str = "standard",
              hook: Path = HOOK) -> subprocess.CompletedProcess:
    """Run the hook with ECC_HOOK_PROFILE forced; payload is a dict or a raw string."""
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    env = dict(os.environ, ECC_HOOK_PROFILE=profile)
    return subprocess.run(["bash", str(hook)], input=stdin, capture_output=True,
                          text=True, env=env, timeout=30)


def tool_payload(tool: str, **fields: str) -> dict:
    """PreToolUse payload: fields go under tool_input."""
    return {"tool_name": tool, "tool_input": dict(fields)}
