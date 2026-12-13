"""Shared helpers for the tri-state outcome / flake triage tests."""

import importlib
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / ".claude" / "operations" / "scripts"


def load_script(name: str) -> Any:
    """Import an ops script by module name (the scripts dir is put on sys.path)."""
    sys.path.insert(0, str(SCRIPTS))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(SCRIPTS))


def run_cli(script: str, text: str, *args: str) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        input=text, capture_output=True, text=True, timeout=60,
    )


class FakeRun:
    """Scripted runner: returns the results in order (the last one repeats)."""

    def __init__(self, results: List[Tuple[Optional[int], str]]) -> None:
        self.results = results
        self.calls: List[Tuple[List[str], Dict[str, str], float]] = []

    def __call__(self, argv: List[str], env: Dict[str, str], timeout: float):
        i = min(len(self.calls), len(self.results) - 1)
        self.calls.append((list(argv), dict(env), timeout))
        return self.results[i]


PASS = (0, "3 passed in 0.1s")
FAIL = (1, "1 failed, 2 passed in 0.1s")
