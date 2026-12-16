"""dod_checks: review, delivery and learning checks for dod-stop-gate.py (imported by it).

Pure functions over facts the gate already scanned from the transcript. No module-level
mutable state; the only I/O is the injected reflection loader (learning check, opt-in).
"""
import os
import re
from typing import Any, Callable, List, Mapping, Optional, Tuple

import dod_cmd

# Narrower than dod-stop-gate VERIFIER_AGENTS on purpose: a verifier run is a verification
# receipt there, but it is not an independent code review.
REVIEW_AGENTS = ("code-reviewer", "reviewer")
# Keep in sync with AGENT_TOOLS in dod-stop-gate.py (the gate keeps its own copy: mutant D2).
AGENT_TOOLS = ("Agent", "Task")
_GIT = r"git\s+(?:-[Cc]\s+\S+\s+)*"
DELIVERY = re.compile(r"^(?:" + _GIT + r"(?:commit|push)\b|gh\s+pr\s+create\b)")
PUSHING = re.compile(r"^(?:" + _GIT + r"push\b|gh\s+pr\s+create\b)")
REVIEW_MSG = ("review: a push or PR was made after the last code edit and no "
              "code-reviewer/reviewer subagent ran after that edit")
DELIVERY_MSG = ("delivery: code was edited after the last commit/push/PR, so the "
                "delivered state is stale")
LEARNING_MSG = ("learning: code was edited and this session's reflection ledger has no "
                "reflection-receipt with a durableDisposition")
_MODES = ("off", "warn", "block")


def event_kind(name: object, tool_input: object) -> Optional[str]:
    """`review`, `push`, `commit` or None for one tool_use."""
    if not isinstance(tool_input, dict):
        return None
    if name == "Bash":
        command = tool_input.get("command")
        if not isinstance(command, str):
            return None
        words = dod_cmd.command_words(dod_cmd.strip_heredocs(command))
        if any(PUSHING.match(w) for w in words):
            return "push"
        return "commit" if any(DELIVERY.match(w) for w in words) else None
    if name in AGENT_TOOLS and tool_input.get("subagent_type") in REVIEW_AGENTS:
        return "review"
    return None


def mode(env: Mapping[str, str], key: str, default: str) -> str:
    """`off|warn|block` from env; anything else (a typo) falls back to `default`."""
    value = env.get(key, "").strip().lower()
    return value if value in _MODES else default


def learning_routed(session_id: object, load_reflection: Callable[[], Any],
                    getuid: Callable[[], int] = os.getuid) -> Optional[bool]:
    """True: a routed receipt exists; False: none (owed); None: unknown (silent)."""
    try:
        if not isinstance(session_id, str) or not session_id.strip():
            return None
        ref = load_reflection()
        if ref is None or not ref.ledger_dir_trusted():
            return None
        path = ref.ledger_path(session_id)
        if path.is_symlink():
            return None
        if not path.exists():
            return False
        if path.stat().st_uid != getuid():
            return None
        return any(r.get("kind") == "reflection-receipt"
                   and r.get("durableDisposition") in ref.DISPOSITIONS
                   for r in ref.entries(session_id))
    except Exception:
        return None


def _review_owed(last_edit: float, events: list) -> bool:
    pushed = any(k == "push" and s > last_edit for s, k, _ in events)
    return pushed and not any(k == "review" and s > last_edit for s, k, _ in events)


def _delivery_stale(last_edit: float, events: list) -> bool:
    kinds = [(s, k) for s, k, _ in events if k in ("commit", "push")]
    return any(s < last_edit for s, _ in kinds) and not any(s > last_edit for s, _ in kinds)


def evaluate(edits: list, events: list, failed: set, env: Mapping[str, str],
             session_id: object, load_reflection: Callable[[], Any]
             ) -> Tuple[List[str], List[str]]:
    """(blocks, warns) finding texts in the fixed order review, delivery, learning."""
    if not edits:
        return [], []
    events = [e for e in events if e[2] is None or e[2] not in failed]
    last_edit = edits[-1][0]
    checks = (("CK_DOD_REVIEW", "warn", REVIEW_MSG,
               lambda: _review_owed(last_edit, events)),
              ("CK_DOD_DELIVERY", "warn", DELIVERY_MSG,
               lambda: _delivery_stale(last_edit, events)),
              ("CK_DOD_LEARNING", "off", LEARNING_MSG,
               lambda: learning_routed(session_id, load_reflection) is False))
    blocks: List[str] = []
    warns: List[str] = []
    for key, default, message, owed in checks:
        level = mode(env, key, default)
        if level != "off" and owed():
            (blocks if level == "block" else warns).append(message)
    return blocks, warns
