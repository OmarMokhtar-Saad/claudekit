"""Tool pins and tool verification for the CI `checks` script.

A missing or wrong-version tool is a fault, never a skip. Process execution and PATH lookup
are injected so the judging logic stays testable.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

PINS_PATH = "scripts/ci-tool-pins.txt"

_PIN_LINE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][A-Za-z0-9.+!]*)")

# (tool, check ids that cannot be trusted without it); these tools are pinned.
_PINNED_TOOL_CHECKS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("ruff", ("ruff",)),
    ("mypy", ("mypy",)),
)
_SHELL_CHECKS: Tuple[str, ...] = ("shellcheck-install", "shellcheck-hooks")

Run = Callable[[Sequence[str]], Tuple[int, str]]
Which = Callable[[str], Optional[str]]


class PinError(ValueError):
    """The pins file is not a strict list of `name==version` lines."""


class ToolFault(NamedTuple):
    check_id: str
    message: str


def read_pins(path: Path) -> Dict[str, str]:
    """Parse the pins file. Any other non-comment line raises PinError."""
    pins: Dict[str, str] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _PIN_LINE.fullmatch(line)
        if match is None:
            raise PinError(f"{path}:{number}: expected name==version, got {line!r}")
        pins[match.group(1)] = match.group(2)
    return pins


def tool_problem(python: str, name: str, want: str, run: Run) -> Optional[str]:
    """None when `<python> -m <name> --version` reports `want`, else a one-line message."""
    code, output = run([python, "-m", name, "--version"])
    lines = output.strip().splitlines()
    found = lines[0] if lines else "no output"
    fix = f"run: {python} -m pip install -r {PINS_PATH}"
    if code != 0:
        return f"{name} is missing ({found}); {fix}"
    if want in output.split():
        return None
    return f"{name} is the wrong version, want {want}, got: {found}; {fix}"


def shell_problem(which: Which) -> Optional[str]:
    """None when shellcheck is on PATH, else a one-line message."""
    if which("shellcheck"):
        return None
    return "shellcheck is missing; run: brew install shellcheck"


def preflight(root: Path, python: str, run: Run, which: Which) -> List[ToolFault]:
    """Every tool fault under `root`. A bad or unreadable pins file raises."""
    path = root / PINS_PATH
    pins = read_pins(path)
    faults: List[ToolFault] = []
    for tool, check_ids in _PINNED_TOOL_CHECKS:
        if tool not in pins:
            raise PinError(f"{path}: no pin for {tool}")
        problem = tool_problem(python, tool, pins[tool], run)
        if problem is not None:
            faults.extend(ToolFault(check_id, problem) for check_id in check_ids)
    problem = shell_problem(which)
    if problem is not None:
        faults.extend(ToolFault(check_id, problem) for check_id in _SHELL_CHECKS)
    return faults
