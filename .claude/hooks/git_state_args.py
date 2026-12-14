"""Argv and flag parsing for git_state (stdlib only, Python 3.9 syntax)."""
from __future__ import annotations

from types import MappingProxyType
from typing import Dict, List, Optional, Sequence

REBASE_CONTROL = frozenset({
    "--abort", "--continue", "--skip", "--quit", "--edit-todo", "--show-current-patch",
})
REBASE_VALUE_LONG = frozenset({
    "--onto", "--strategy", "--strategy-option", "--exec", "--empty", "--whitespace",
})
REBASE_VALUE_SHORT = "sXxC"
# Options whose value may be a SEPARATE argument, per subcommand (long, short letters).
VALUE_OPTS = MappingProxyType({
    "fetch": (frozenset({"--depth", "--deepen", "--jobs", "--shallow-since", "--shallow-exclude",
                         "--upload-pack", "--receive-pack", "--server-option", "--filter",
                         "--refmap", "--negotiation-tip", "--submodule-prefix", "--repo"}), "jo"),
    "push": (frozenset({"--push-option", "--receive-pack", "--exec", "--repo",
                        "--recurse-submodules"}), "o"),
    "update-ref": (frozenset({"--message"}), "m"),
    "branch": (frozenset({"--contains", "--no-contains", "--merged", "--no-merged",
                          "--points-at", "--set-upstream-to", "--sort", "--format"}), "u"),
})


def rebase_target(args: Sequence[str]) -> Optional[Dict[str, object]]:
    """Parse `rebase` args (after the verb): None for control forms, else {target}."""
    operands: List[str] = []
    skip = False
    for tok in args:
        if skip:
            skip = False
        elif tok in REBASE_CONTROL:
            return None
        elif tok.startswith("--"):
            skip = tok in REBASE_VALUE_LONG
        elif tok.startswith("-") and tok != "-":
            first = next((i for i, c in enumerate(tok[1:]) if c in REBASE_VALUE_SHORT), None)
            skip = first is not None and first == len(tok) - 2
        else:
            operands.append(tok)
    return {"target": operands[-1] if len(operands) >= 2 else None}


def _flags(args: Sequence[str], sub: str = ""):
    """(short letters, long flags, operands) with separate option values consumed."""
    longs_val, shorts_val = VALUE_OPTS.get(sub, (frozenset(), ""))
    shorts, longs, operands = "", [], []
    skip = rest = False
    for tok in args:
        if skip:
            skip = False
        elif rest or not tok.startswith("-") or tok == "-":
            operands.append(tok)
        elif tok == "--":
            rest = True
        elif tok.startswith("--"):
            longs.append(tok)
            skip = tok in longs_val
        else:
            shorts += tok[1:]
            first = next((i for i, c in enumerate(tok[1:]) if c in shorts_val), None)
            skip = first is not None and first == len(tok) - 2
    return shorts, longs, operands
