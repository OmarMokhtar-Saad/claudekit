"""Report, fresh-tree check, project doc path and region body rendering."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .core import COMMAND_KEYS
from .detection import Detection

# ----------------------------------------------------------------- report + orchestrate

#: A step's outcome. `skipped` is not a failure — it exits 0 with the reason named.
#: `failed` exits non-zero. The distinction is the whole honesty contract: a run that
#: could not wire MCP but did everything else must never read as "adapt complete".
DONE, SKIPPED, FAILED = "done", "skipped", "failed"


class Report:
    """What was detected, chosen, written, and skipped — and why, for each."""

    def __init__(self, target: Path, branch: str):
        self.target = Path(target)
        self.branch = branch
        self.steps: List[Tuple[str, str, str]] = []
        self.notes: List[str] = []

    def step(self, name: str, status: str, detail: str = "") -> None:
        self.steps.append((name, status, detail))

    def note(self, text: str) -> None:
        self.notes.append(text)

    @property
    def failed(self) -> bool:
        return any(status == FAILED for _n, status, _d in self.steps)

    def render(self) -> str:
        width = max([len(n) for n, _s, _d in self.steps] + [4])
        lines = [f"ck adapt — {self.target} ({self.branch} tree)", ""]
        for name, status, detail in self.steps:
            suffix = f" — {detail}" if detail else ""
            lines.append(f"  {name.ljust(width)}  {status}{suffix}")
        if self.notes:
            lines.append("")
            lines.extend(f"  note: {n}" for n in self.notes)
        lines.append("")
        lines.append("FAILED — see the steps above" if self.failed
                     else "OK — every step either completed or is reported as skipped")
        return "\n".join(lines)


def is_fresh(target: Path) -> bool:
    """"Fresh" means `.claude/` does not exist. It NEVER means "no manifest".

    This distinction is load-bearing. A tree with a hand-made `.claude/agents/` and no
    receipt, routed to the installer on the strength of the missing manifest, is moved
    aside into `.claude.bak-*` with only a heuristic subset copied back — the worst
    outcome this design exists to prevent, reached through the branch that looks safe.
    Receipt-less trees WITH a `.claude/` are a refusal, not a fresh install.
    """
    return not (Path(target) / ".claude").exists()


def project_doc(target: Path) -> Path:
    """The one CLAUDE.md adapt owns: the kit-rendered, receipted project doc.

    Never the root `CLAUDE.md`. That is the project's front door, unreceipted by
    definition, and writing into it across the downstream repositories is precisely
    the risk the fleet rule exists to prevent.
    """
    return Path(target) / ".claude" / "local" / "CLAUDE.project.md"


def region_body(detection: Detection, profile_name: Optional[str],
                commands: Dict[str, str], *,
                stack_profile: Optional[str] = None,
                sources: Optional[Dict[str, str]] = None,
                mcp_budget: Optional[str] = None) -> str:
    """The prose adapt owns. Facts only — judgement belongs to the skill, not here.

    Every command carries the evidence it came from, because a wrong guess must be
    visible rather than run. `profile_name` is the POSTURE profile (hook enablement)
    and `stack_profile` the one that carries the MCP budget and the stack defaults;
    they are different axes and conflating them is what made the budget claim
    unfalsifiable.
    """
    provenance = dict(sources or getattr(detection, "command_sources", {}) or {})
    lines = ["", "<!-- Managed by `ck adapt`. Edit outside the markers, not inside. -->",
             ""]
    lines.append(f"- Detected stack: {detection.stack or 'none matched'}")
    lines.append(f"- Posture profile: {profile_name or 'unresolved'}")
    lines.append(f"- Stack profile: {stack_profile or 'none matched'}")
    if mcp_budget:
        lines.append(f"- MCP budget: {mcp_budget}")
    if detection.sources:
        lines.append(f"- Evidence: {', '.join(sorted(detection.sources))}")
    written = False
    for key in COMMAND_KEYS:
        value = commands.get(key)
        if value:
            written = True
            origin = provenance.get(key)
            suffix = f" (from {origin})" if origin else ""
            lines.append(f"- `{key}`: `{value}`{suffix}")
    if not written:
        lines.append("- No build/test commands were written: nothing on disk "
                     "evidenced one.")
    # `dirty` is deliberately NOT written here. It is runtime state, not a project
    # fact, and writing it made the verb self-referentially non-idempotent: on a tree
    # where `.claude/` is TRACKED -- this repo and every downstream repo -- run 1 saw
    # a clean tree, wrote the region, and thereby dirtied the tree, so run 2 added a
    # "the working tree is dirty" line run 1 had not. The report prints it (`detect
    # ... dirty=`), which is where a per-run observation belongs.
    if not detection.has_git:
        lines.append("- No git repository: there is no VCS safety net for these files.")
    lines.append("")
    return "\n".join(lines)
