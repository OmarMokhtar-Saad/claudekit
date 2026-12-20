"""Pro side of the mirror: build the rsync pull argv and guard ``--delete`` against a wrong dest."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

from claudekit.queue.dispatch_config import HOST_RE

MARKER = ".ck-queue-mirror"
RSYNC = "/usr/bin/rsync"
_PATH_RE = re.compile(r"^/[A-Za-z0-9._/-]*$")


class PullError(Exception):
    pass


def _abs_path(label: str, value: str) -> str:
    if not _PATH_RE.match(value) or ".." in value.split("/"):
        raise PullError("%s must be an absolute path of [A-Za-z0-9._/-] without '..'" % label)
    return value


def check_dest(dest: str, home: str, is_empty_or_missing: bool, has_marker: bool) -> None:
    """Refuse a dest that --delete could wreck. ``is_empty_or_missing``/``has_marker`` come from the fs."""
    _abs_path("dest", dest)
    d = Path(dest)
    h = Path(home)
    if d == Path("/") or d == h or d in h.parents:
        raise PullError("dest is / or $HOME or an ancestor of it")
    if not is_empty_or_missing and not has_marker:
        raise PullError("dest exists, is not empty and has no %s marker" % MARKER)


def build_argv(host: str, user: Optional[str], key: str, src: str, dest: str) -> List[str]:
    for label, value in (("host", host), ("user", user)):
        if value is not None and not HOST_RE.match(value):
            raise PullError("bad %s" % label)
    _abs_path("key", key)
    _abs_path("src", src)
    _abs_path("dest", dest)
    target = host if user is None else "%s@%s" % (user, host)
    ssh = ("ssh -i %s -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes "
           "-o ConnectTimeout=10" % key)
    return [RSYNC, "-a", "--delete", "--timeout=20", "--exclude=/" + MARKER, "--exclude=/inbox/",
            "-e", ssh, "%s:%s/" % (target, src.rstrip("/")), dest.rstrip("/") + "/"]


def prepare_dest(dest: str, home: str) -> None:
    """Check the guard against the real filesystem and create dest plus its marker when new."""
    p = Path(dest)
    empty = not p.exists() or (p.is_dir() and not any(p.iterdir()))
    check_dest(dest, home, empty, (p / MARKER).exists())
    if not p.exists():
        p.mkdir(parents=True, mode=0o700)
    if empty:
        (p / MARKER).write_text("ck queue mirror dest\n", encoding="utf-8")
