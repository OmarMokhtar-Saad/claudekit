"""Work id rules: validation, generation, resolution order, repo name and session title."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Optional, Tuple

from claudekit.queue import checks

WORK_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_HEX6 = re.compile(r"^[0-9a-f]{6}$")
TITLE_CAP = 120


def valid_work_id(s: object) -> bool:
    return isinstance(s, str) and s not in (".", "..") and WORK_ID_RE.fullmatch(s) is not None


def new_work_id(now: datetime, rand: Callable[[], str]) -> str:
    h = rand()
    if not isinstance(h, str) or _HEX6.fullmatch(h) is None:
        raise ValueError("rand() must return 6 lowercase hex characters")
    return "w-" + now.astimezone(timezone.utc).strftime("%Y%m%d") + "-" + h


def repo_name(cwd: Path, git_remote: Callable[[Path], Optional[str]]) -> Optional[str]:
    """Last path segment of the origin url; never a host or an owner."""
    url = git_remote(cwd)
    if not url:
        return None
    url = url.strip().rstrip("/")
    if url.endswith(".git"):
        url = url[: -len(".git")]
    parts = [p for p in re.split(r"[/:]", url) if p]
    if not parts:
        return None
    name = parts[-1]
    return name if checks.valid_repo(name) else None


def format_title(repo: str, work_id: str, pr: Optional[int]) -> str:
    title = f"{repo}:{work_id}"
    if pr:
        title += f" #{pr}"
    return checks.clean_text(title, TITLE_CAP)


def resolve(env: Mapping[str, str], adopted: Optional[str], existing: Optional[str],
            now: datetime, rand: Callable[[], str]) -> Tuple[str, str]:
    """Return (work_id, source) with source in env | adopt | existing | new."""
    for source, value in (("env", env.get("CK_WORK_ID")), ("adopt", adopted),
                          ("existing", existing)):
        if valid_work_id(value):
            return str(value), source
    return new_work_id(now, rand), "new"
