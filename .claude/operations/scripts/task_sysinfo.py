"""Git HEAD and host boot-time probes for task-checkpoint.py (stdlib)."""
import os
import re
import subprocess
from typing import Optional


def _git(root: str, *args: str) -> Optional[str]:
    try:
        out = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True,
                             timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else None


def git_head(root: str) -> Optional[str]:
    return _git(root, "rev-parse", "HEAD") if os.path.isdir(root) else None


def boot_epoch(current: int) -> Optional[int]:
    raw = os.environ.get("CK_TASK_BOOT_EPOCH")
    if raw is not None:
        return int(raw) if raw.isdigit() else None
    try:
        if os.path.exists("/proc/uptime"):
            with open("/proc/uptime", encoding="utf-8") as fh:
                return current - int(float(fh.read().split()[0]))
        out = subprocess.run(["sysctl", "-n", "kern.boottime"], capture_output=True,
                             text=True, timeout=5).stdout
        match = re.search(r"sec = (\d+)", out)
        return int(match.group(1)) if match else None
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None
