"""Detection result and the read-only detect() entry point."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Dict, Optional

from .commands import _STACK_BY_MARKER, DETECT_ORDER, _commands_from, unsafe_to_write


class Detection:
    """What was found, and where from. Never what was RUN."""

    __slots__ = ("stack", "sources", "has_git", "dirty", "commands", "command_sources",
                 "refused")

    def __init__(self, stack: Optional[str], sources: Dict[str, str],
                 has_git: bool, dirty: Optional[bool],
                 commands: Optional[Dict[str, str]] = None,
                 command_sources: Optional[Dict[str, str]] = None,
                 refused: Optional[Dict[str, str]] = None):
        self.stack, self.sources = stack, sources
        self.has_git, self.dirty = has_git, dirty
        #: key -> command line, and key -> the evidence source it came from. Two
        #: maps rather than one of pairs, so `region_body` and `apply_commands` can
        #: take the plain command map every other caller already expects.
        self.commands = dict(commands or {})
        self.command_sources = dict(command_sources or {})
        #: key -> the reason a derived command was NOT written. Carried so the report
        #: names it: a command dropped without a reason reads as "none was found",
        #: which is a different fact.
        self.refused = dict(refused or {})


def vcs_dirty(target: Path) -> Optional[bool]:
    """Whether the checkout has uncommitted changes; None when that is unknowable.

    Deliberately NOT inside :func:`detect`. Detection's contract is that it executes
    NOTHING, and this runs `git`. It is a fixed VCS query rather than a command
    discovered in the target — it can create no file and run no stranger's script —
    but it is still an execution, so it sits on the far side of that line where a
    reader can see which one it is.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(target), "status", "--porcelain"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return bool(proc.stdout.strip())


def detect(target: Path) -> Detection:
    """Read-only inspection of files on disk. Executes NOTHING.

    A discovered command is reported with its provenance so a wrong guess is visible
    rather than run. This is the whole reason detection is separate from application:
    running a stranger's `Makefile` target to find out what it does is not detection.
    """
    target = Path(target)
    sources: Dict[str, str] = {}
    for rel in DETECT_ORDER:
        path = target / rel
        if path.is_dir():
            if any(path.glob("*.yml")) or any(path.glob("*.yaml")):
                sources[rel] = "present"
        elif path.is_file():
            sources[rel] = "present"

    stack: Optional[str] = None
    for marker, name in _STACK_BY_MARKER:
        if marker in sources:
            stack = name
            break

    # CI-first, and the ORDER of DETECT_ORDER is the whole rule: what CI actually
    # runs beats what a Makefile claims, which beats what a manifest claims. First
    # writer wins, per key, so a Makefile can still supply a key CI never mentions.
    commands: Dict[str, str] = {}
    command_sources: Dict[str, str] = {}
    refused: Dict[str, str] = {}
    for rel in DETECT_ORDER:
        if rel not in sources:
            continue
        for key, value in _commands_from(target, rel).items():
            if key in commands or key in refused:
                continue
            char = unsafe_to_write(value)
            if char is not None:
                refused[key] = (
                    "%s in %s contains %r, so it is shell composition rather than a "
                    "single command; refusing to write it into a file the hooks "
                    "execute" % (key, rel, char))
                continue
            commands[key] = value
            command_sources[key] = rel

    return Detection(stack=stack, sources=sources,
                     has_git=(target / ".git").exists(),
                     dirty=None, commands=commands,
                     command_sources=command_sources, refused=refused)
