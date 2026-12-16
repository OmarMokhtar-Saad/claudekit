"""Git process runner and ref/branch/stash queries for git_state (stdlib only)."""
from __future__ import annotations

import os
import re
import subprocess
from typing import Dict, List, Optional, Sequence

TIMEOUT = 5
REV_CAP = 5000
OWNER_RE = re.compile(r"^(?:WIP on|On) ([^:]+): ")


class StateUnreadable(Exception):
    """Git state could not be read; callers fail closed."""


class NotARepo(StateUnreadable):
    """`cwd` is not inside a git repository; git itself will fail the command."""


def _git(cwd: str, *args: str, ok_codes: Sequence[int] = (0,)) -> str:
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        proc = subprocess.run(
            ["git"] + list(args), cwd=cwd, env=env, capture_output=True,
            text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise StateUnreadable(str(exc))
    if proc.returncode not in ok_codes:
        if "not a git repository" in proc.stderr:
            raise NotARepo(proc.stderr.strip())
        raise StateUnreadable("git %s failed (rc %d)" % (args[0] if args else "?", proc.returncode))
    return proc.stdout


def worktrees(cwd: str) -> List[Dict[str, Optional[str]]]:
    """Return [{path, head, branch}] for every non-bare, non-prunable worktree."""
    out = _git(cwd, "worktree", "list", "--porcelain")
    found: List[Dict[str, Optional[str]]] = []
    for block in out.split("\n\n"):
        entry: Dict[str, Optional[str]] = {"path": None, "head": None, "branch": None}
        skip = False
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            if key == "worktree":
                entry["path"] = value
            elif key == "HEAD":
                entry["head"] = value
            elif key == "branch":
                entry["branch"] = value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
            elif key in ("bare", "prunable"):
                skip = True
        if entry["path"] and not skip:
            found.append(entry)
    return found


def toplevel(cwd: str) -> str:
    return os.path.realpath(_git(cwd, "rev-parse", "--show-toplevel").strip())


def current_branch(cwd: str) -> Optional[str]:
    """Short branch name, or None on a detached HEAD."""
    out = _git(cwd, "symbolic-ref", "-q", "--short", "HEAD", ok_codes=(0, 1))
    return out.strip() or None


def stash_entries(cwd: str) -> List[Dict[str, str]]:
    out = _git(cwd, "stash", "list", "--format=%H%x09%gs")
    entries = []
    for line in out.splitlines():
        sha, _, subject = line.partition("\t")
        entries.append({"sha": sha, "subject": subject})
    return entries


def stash_owner(cwd: str, ref: Optional[str]) -> Optional[str]:
    """Owner branch of the stash entry `ref` names, or None (unattributable/unresolvable)."""
    entries = stash_entries(cwd)
    entry: Optional[Dict[str, str]] = None
    index: Optional[int] = None
    if ref is None:
        index = 0
    else:
        m = re.fullmatch(r"(\d+|stash@\{(\d+)\})", ref)
        if m:
            index = int(m.group(2) or m.group(1))
    if index is not None:
        entry = entries[index] if index < len(entries) else None
    else:
        try:
            sha = _git(cwd, "rev-parse", "--verify", "--quiet", ref + "^{commit}").strip()
        except StateUnreadable:
            return None
        entry = next((e for e in entries if e["sha"] == sha), None)
    if entry is None:
        return None
    m = OWNER_RE.match(entry["subject"])
    return m.group(1) if m else None


def _rev_list(cwd: str, *args: str) -> List[str]:
    out = _git(cwd, "rev-list", "--max-count=%d" % (REV_CAP + 1), *args).split()
    if len(out) > REV_CAP:
        raise StateUnreadable("rev-list over cap")
    return out


def unpushed(cwd: str, rev: str) -> List[str]:
    """Commits reachable from `rev` and from no remote-tracking ref."""
    return _rev_list(cwd, rev, "--not", "--remotes")


def other_heads(cwd: str) -> List[str]:
    """HEAD shas of every worktree except the one containing `cwd`."""
    here = toplevel(cwd)
    return [w["head"] for w in worktrees(cwd)
            if w["head"] and os.path.realpath(w["path"] or "") != here]


def branch_exists(cwd: str, name: str) -> bool:
    out = _git(cwd, "rev-parse", "--verify", "--quiet", "refs/heads/" + name, ok_codes=(0, 1))
    return bool(out.strip())


def only_on_branch(cwd: str, name: str) -> bool:
    """True when `name` holds commits reachable from no other branch and no remote."""
    out = _git(cwd, "rev-list", "-1", "refs/heads/" + name, "--not",
               "--exclude=" + name, "--branches", "--remotes")
    return bool(out.strip())


def branch_move_loses(cwd: str, name: str, newrev: str) -> bool:
    """True when moving `refs/heads/<name>` to `newrev` drops commits held nowhere else."""
    if not newrev or newrev.startswith("-"):
        raise StateUnreadable("unusable update-ref value")
    out = _git(cwd, "rev-list", "-1", "refs/heads/" + name, "--not", newrev,
               "--exclude=" + name, "--branches", "--remotes")
    return bool(out.strip())


def remote_names(cwd: str) -> List[str]:
    return _git(cwd, "remote").split()


def only_on_remote_branch(cwd: str, remote: str, name: str) -> bool:
    """True when `<remote>/<name>` exists and holds commits no local branch or other remote has."""
    ref = "refs/remotes/%s/%s" % (remote, name)
    if not _git(cwd, "rev-parse", "--verify", "--quiet", ref, ok_codes=(0, 1)).strip():
        return False
    out = _git(cwd, "rev-list", "-1", ref, "--not", "--branches",
               "--exclude=%s/%s" % (remote, name), "--remotes")
    return bool(out.strip())


def base_dir(payload_cwd: object) -> Optional[str]:
    """The hook payload's `cwd` when it is an absolute directory inside a git repository.

    None otherwise (absent, not a string, relative, missing, or an existing directory that
    is not a repo), so the caller's old CLAUDE_PROJECT_DIR / getcwd() fallback applies.
    """
    if not isinstance(payload_cwd, str) or not os.path.isabs(payload_cwd):
        return None
    if not os.path.isdir(payload_cwd):
        return None
    try:
        _git(payload_cwd, "rev-parse", "--git-dir")
    except StateUnreadable:
        return None
    return payload_cwd


def has_remote_refs(cwd: str) -> bool:
    return bool(_git(cwd, "for-each-ref", "--count=1", "refs/remotes").strip())


def _ahead_of_base(cwd: str):
    """Function rev -> commits not yet on the shared base, or None when no base is known.

    The base is every remote-tracking ref; with none (no remote, or never fetched) it is the
    local `main`/`master`, since "unpushed" would otherwise be the whole history.
    """
    if has_remote_refs(cwd):
        return lambda rev: unpushed(cwd, rev)
    trunk = next((b for b in ("main", "master") if branch_exists(cwd, b)), None)
    if trunk is None:
        return None
    return lambda rev: _rev_list(cwd, rev, "--not", "refs/heads/" + trunk)


def _local_branches(cwd: str) -> List[str]:
    out = _git(cwd, "for-each-ref", "--format=%(refname)", "refs/heads")
    return [r[len("refs/heads/"):] for r in out.splitlines()]
