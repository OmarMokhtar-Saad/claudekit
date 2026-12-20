"""The real ``RunEnv`` of the dispatcher: argv list, no shell, own session, capped output."""
from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path
from typing import Mapping, Optional, Sequence

from claudekit.queue.dispatch_ports import scrub_env
from claudekit.queue.runner_git import OUT_CAP, ExecResult

EXIT_TIMEOUT = 124
EXIT_MISSING = 255


def run_env(argv: Sequence[str], cwd: Optional[Path], timeout: float,
            env: Optional[Mapping[str, str]], stdin: Optional[str]) -> ExecResult:
    """Run ``argv`` with ``env`` (default: the scrubbed one); on timeout kill the group and reap."""
    child_env = dict(env) if env is not None else scrub_env()
    try:
        proc = subprocess.Popen(
            list(argv), cwd=cwd, env=child_env, shell=False, start_new_session=True,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        return ExecResult(EXIT_MISSING, "", type(exc).__name__)
    try:
        out, err = proc.communicate(stdin.encode("utf-8") if stdin is not None else None,
                                    timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()  # reap: a killed child nobody waits for stays a zombie
        return ExecResult(EXIT_TIMEOUT, "", "timeout")
    return ExecResult(proc.returncode, out.decode("utf-8", "replace")[:OUT_CAP],
                      err.decode("utf-8", "replace")[:OUT_CAP])
