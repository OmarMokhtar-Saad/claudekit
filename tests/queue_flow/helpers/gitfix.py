"""Real git fixtures: a bare origin plus a clone, PRs pushed to ``refs/pull/<n>/head``."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Dict

from claudekit.queue.dispatch_ports import scrub_env, subprocess_run
from claudekit.queue.staging_git import GitStaging

_IDENT = ["-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false"]


class GitFix:
    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path
        self.origin = tmp_path / "origin.git"
        self.clone = tmp_path / "clone"
        self.env = scrub_env(None, {"PATH": os.environ["PATH"], "HOME": str(tmp_path)})
        self.env["GIT_CONFIG_NOSYSTEM"] = "1"
        self.git("init", "--bare", "-q", str(self.origin), cwd=tmp_path)
        self.git("symbolic-ref", "HEAD", "refs/heads/main", cwd=self.origin)
        self.git("clone", "-q", str(self.origin), str(self.clone), cwd=tmp_path)
        self.git("checkout", "-q", "-b", "main", cwd=self.clone)
        self.base0 = self.commit({"shared.txt": "one\ntwo\nthree\n", "src/a.py": "a = 1\n"})
        self.git("push", "-q", "origin", "main", cwd=self.clone)

    def git(self, *args: str, cwd: Path) -> str:
        done = subprocess.run(["git", *args], cwd=cwd, env=self.env, capture_output=True,
                              text=True, check=True)
        return done.stdout

    def commit(self, files: Dict[str, str], message: str = "c") -> str:
        for name, text in files.items():
            path = self.clone / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A", cwd=self.clone)
        self.git(*_IDENT, "commit", "-q", "-m", message, cwd=self.clone)
        return self.git("rev-parse", "HEAD", cwd=self.clone).strip()

    def make_pr(self, n: int, files: Dict[str, str]) -> str:
        """Commit ``files`` on top of the first trunk commit and publish as pull/<n>/head."""
        self.git("checkout", "-q", "--detach", self.base0, cwd=self.clone)
        sha = self.commit(files, f"pr {n}")
        self.git("push", "-q", "origin", f"HEAD:refs/pull/{n}/head", cwd=self.clone)
        self.git("checkout", "-q", "main", cwd=self.clone)
        return sha

    def advance_trunk(self, files: Dict[str, str]) -> str:
        self.git("checkout", "-q", "main", cwd=self.clone)
        sha = self.commit(files, "trunk")
        self.git("push", "-q", "origin", "main", cwd=self.clone)
        return sha

    def trunk_sha(self) -> str:
        return self.git("rev-parse", "refs/heads/main", cwd=self.origin).strip()

    def origin_refs(self) -> str:
        return self.git("for-each-ref", "--format=%(refname)", cwd=self.origin)

    def staging(self, run=subprocess_run) -> GitStaging:
        return GitStaging(self.clone, run, self.env)
