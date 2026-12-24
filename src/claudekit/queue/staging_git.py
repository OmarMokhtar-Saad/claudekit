"""Real ``StagingGit``: git over argv lists on a dispatcher-owned clone. Never ``--force``."""
from __future__ import annotations

from pathlib import Path
from typing import List, Mapping, Optional, Sequence, Tuple

from claudekit.queue import runner_args
from claudekit.queue.dispatch_ports import DiffInfo, RunEnv
from claudekit.queue.runner_git import ExecResult

TIMEOUT_S = 120.0
_IDENT = ["-c", "user.name=ck-queue", "-c", "user.email=ck-queue@localhost",
          "-c", "commit.gpgsign=false"]
_AUTH = ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]


class StagingGitError(Exception):
    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


def parse_nul(raw: str) -> Tuple[str, ...]:
    return tuple(p for p in raw.split("\0") if p)


def parse_numstat(raw: str) -> Tuple[int, int, int]:
    """(files, lines, binary files) from ``--numstat -z --no-renames`` output."""
    files = lines = binary = 0
    for record in parse_nul(raw):
        added, deleted, _path = record.split("\t", 2)
        files += 1
        if added == "-" or deleted == "-":
            binary += 1
        else:
            lines += int(added) + int(deleted)
    return files, lines, binary


class GitStaging:
    def __init__(self, clone: Path, run: RunEnv, env: Mapping[str, str], remote: str = "origin"):
        self.clone = clone
        self._run = run
        self._env = env
        self._remote = remote

    def _git(self, args: Sequence[str], cwd: Optional[Path] = None, kind: str = "git_failed") -> str:
        res: ExecResult = self._run(["git", *args], cwd or self.clone, TIMEOUT_S, self._env, None)
        if res.returncode != 0:
            raise StagingGitError(kind)
        return res.stdout

    def _fetch(self, ref: str) -> str:
        self._git([*_AUTH, "fetch", "--no-tags", "--quiet", "--", self._remote, ref], kind="fetch")
        sha = self._git(["rev-parse", "--verify", "FETCH_HEAD^{commit}"], kind="fetch").strip()
        if not runner_args.is_sha(sha):
            raise StagingGitError("fetch")
        return sha

    def fetch_trunk(self, trunk: str) -> str:
        if not trunk or trunk.startswith("-") or ".." in trunk or " " in trunk:
            raise StagingGitError("bad_trunk")
        return self._fetch(f"refs/heads/{trunk}")

    def fetch_pr(self, pr: int) -> str:
        return self._fetch(f"pull/{int(pr)}/head")

    def diff(self, base: str, head: str) -> DiffInfo:
        if not (runner_args.is_sha(base) and runner_args.is_sha(head)):
            raise StagingGitError("bad_sha")
        rng = f"{base}...{head}"
        names = self._git(["diff", rng, "--name-only", "-z", "--no-renames"], kind="diff")
        stat = self._git(["diff", rng, "--numstat", "-z", "--no-renames"], kind="diff")
        text = self._git(["diff", rng, "-U0", "--no-renames", "--no-color"], kind="diff")
        files, lines, binary = parse_numstat(stat)
        return DiffInfo(paths=parse_nul(names), files=files, lines=lines,
                        binary_files=binary, text=text)

    def open_tree(self, batch_id: str, base: str) -> Path:
        if not (runner_args.is_batch_id(batch_id) and runner_args.is_sha(base)):
            raise StagingGitError("bad_id")
        tree = self.clone.parent / f"{self.clone.name}-wt-batch-{batch_id}"
        self._git(["worktree", "add", "-q", "-b", f"queue/batch-{batch_id}", str(tree), base],
                  kind="worktree")
        return tree

    def merge(self, tree: Path, sha: str) -> bool:
        if not runner_args.is_sha(sha):
            raise StagingGitError("bad_sha")
        res = self._run(["git", *_IDENT, "merge", "--no-ff", "--no-edit", sha], tree,
                        TIMEOUT_S, self._env, None)
        if res.returncode == 0:
            return True
        self._run(["git", "merge", "--abort"], tree, TIMEOUT_S, self._env, None)
        return False

    def merge_check(self, base: str, head: str) -> Optional[bool]:
        """``merge-tree`` in memory. git also exits 1 on a bad object, so a proven
        conflict is exit 1 *with* the merged tree id on stdout."""
        if not (runner_args.is_sha(base) and runner_args.is_sha(head)):
            return None
        res = self._run(["git", "merge-tree", "--write-tree", "--no-messages", base, head],
                        self.clone, TIMEOUT_S, self._env, None)
        if res.returncode == 0:
            return True
        conflict = res.returncode == 1 and runner_args.is_sha(res.stdout.partition("\n")[0])
        return False if conflict else None

    def tree_head(self, tree: Path) -> str:
        return self._git(["rev-parse", "HEAD"], tree, "rev_parse").strip()

    def push_batch(self, tree: Path, batch_id: str) -> None:
        if not runner_args.is_batch_id(batch_id):
            raise StagingGitError("bad_id")
        ref = f"refs/heads/queue/batch-{batch_id}"
        self._git([*_AUTH, "push", "--quiet", self._remote, f"{ref}:{ref}"], tree, "push")

    def close_tree(self, tree: Path) -> None:
        argv: List[str] = ["worktree", "remove", "--force", str(tree)]
        self._run(["git", *argv], self.clone, TIMEOUT_S, self._env, None)
