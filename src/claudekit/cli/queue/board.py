"""``ck queue board``: render the board to stdout or atomically to ``--out``."""
from __future__ import annotations

import sys
from pathlib import Path


def _refused(target: Path, root: Path) -> bool:
    if target.is_dir():
        return True
    resolved_root = root.resolve()
    inside = target == resolved_root or resolved_root in target.parents
    return inside and not target.name.lower().endswith(".html")


def run(store, args) -> int:
    from claudekit.queue.board import render, write_atomic

    queues = [(r, store.load(r)) for r in store.repos()]
    text = render(queues, store.clock())
    if not args.out:
        sys.stdout.write(text)
        return 0
    target = Path(args.out).resolve()
    if _refused(target, store.root):
        print("queue board: --out would overwrite queue state", file=sys.stderr)
        return 2
    try:
        write_atomic(target, text)
    except OSError as exc:
        print(f"queue board: write failed ({type(exc).__name__})", file=sys.stderr)
        return 2
    return 0
