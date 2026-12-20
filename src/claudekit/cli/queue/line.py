"""``ck queue line``: one statusline line; prints nothing when nothing applies."""
from __future__ import annotations

import sys

from claudekit.queue import line
from claudekit.queue.store import Store


def show_line(store: Store, args, is_mirror: bool) -> int:
    result = line.build(store, args.repo, is_mirror, store.clock())
    for err in result.errors:
        print(err, file=sys.stderr)
    if result.text:
        print(result.text)
    return 0
