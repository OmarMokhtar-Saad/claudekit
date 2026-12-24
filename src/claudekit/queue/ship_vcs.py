"""git and gh calls for `ck ship`, all through the injected `Run` (argv lists, never a shell)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from claudekit.queue import checks
from claudekit.queue.docs_glob import EXCLUDE_PATHSPECS, DocsDiff
from claudekit.queue.transport import Run

QUICK_S = 30.0
SLOW_S = 120.0
_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
_PR_FIELDS = "number,state,headRefOid,title,author,baseRefName"


class VcsError(Exception):
    pass


@dataclass(frozen=True)
class PrInfo:
    number: int
    state: str
    head_sha: str
    title: str
    author: Optional[str]
    base: str


def check_branch(branch: str) -> str:
    if not isinstance(branch, str) or branch.startswith("-") or _BRANCH.match(branch) is None:
        raise VcsError("invalid branch name")
    return branch


def _author(raw: object) -> Optional[str]:
    if isinstance(raw, dict):
        raw = raw.get("login")
    return raw if isinstance(raw, str) and raw else None


def parse_pr(raw: object) -> PrInfo:
    if not isinstance(raw, dict):
        raise VcsError("gh returned a malformed pull request entry")
    number, sha = raw.get("number"), raw.get("headRefOid")
    if isinstance(number, bool) or not isinstance(number, int) or not isinstance(sha, str):
        raise VcsError("gh pull request entry lacks number or headRefOid")
    return PrInfo(number=number, state=str(raw.get("state", "")).lower(), head_sha=sha,
                  title=str(raw.get("title") or ""), author=_author(raw.get("author")),
                  base=str(raw.get("baseRefName") or ""))


class Vcs:
    def __init__(self, run: Run, cwd: Path) -> None:
        self.run = run
        self.cwd = cwd

    def _out(self, argv: List[str], timeout: float = QUICK_S) -> str:
        res = self.run(argv, self.cwd, timeout, None)
        if res.returncode != 0:
            msg = checks.clean_text(res.stderr, 300)
            raise VcsError(f"{' '.join(argv[:2])} failed ({res.returncode}): {msg}")
        return res.stdout.strip()

    def _soft(self, argv: List[str]) -> str:
        res = self.run(argv, self.cwd, QUICK_S, None)
        return res.stdout.strip() if res.returncode == 0 else ""

    def head_sha(self) -> str:
        sha = self._out(["git", "rev-parse", "HEAD"])
        if not checks.is_sha40(sha):
            raise VcsError("git rev-parse HEAD did not return a commit id")
        return sha

    def branch(self) -> str:
        return self._out(["git", "rev-parse", "--abbrev-ref", "HEAD"])

    def common_dir(self) -> Path:
        path = Path(self._out(["git", "rev-parse", "--git-common-dir"]))
        return path if path.is_absolute() else (self.cwd / path).resolve()

    def dirty(self) -> bool:
        return bool(self._out(["git", "status", "--porcelain", "--untracked-files=no"]))

    def docs_diff(self, base: str) -> DocsDiff:
        """What HEAD changes since `base`, judged against the docs allowlist."""
        flags = ["--no-renames", "--no-relative"]
        span = f"{base}...HEAD"
        res = self.run(["git", "diff", "--quiet", *flags, span], self.cwd, QUICK_S, None)
        if res.returncode == 0:
            return DocsDiff(True, None)
        if res.returncode != 1:
            msg = checks.clean_text(res.stderr, 300)
            raise VcsError(f"git diff failed ({res.returncode}): {msg}")
        names = self._out(["git", "diff", "--name-only", "-z", *flags, span,
                           "--", ":/", *EXCLUDE_PATHSPECS])
        return DocsDiff(False, names.split("\0", 1)[0] or None)

    def origin_url(self) -> str:
        return self._soft(["git", "config", "--get", "remote.origin.url"])

    def rules_sha(self) -> str:
        return self._soft(["git", "rev-parse", "HEAD:CLAUDE.md"])

    def push(self, branch: str) -> None:
        self._out(["git", "push", "--set-upstream", "origin", check_branch(branch)], SLOW_S)

    def pr_list(self, branch: str) -> List[PrInfo]:
        argv = ["gh", "pr", "list", "--head", check_branch(branch), "--state", "all",
                "--json", _PR_FIELDS, "--limit", "20"]
        try:
            data = json.loads(self._out(argv, SLOW_S))
        except ValueError as exc:
            raise VcsError("gh pr list returned invalid JSON") from exc
        if not isinstance(data, list):
            raise VcsError("gh pr list returned invalid JSON")
        return [parse_pr(item) for item in data]

    def pr_create(self, branch: str, base: str) -> str:
        argv = ["gh", "pr", "create", "--head", check_branch(branch), "--base",
                check_branch(base), "--fill"]
        return self._out(argv, SLOW_S)
