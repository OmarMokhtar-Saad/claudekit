"""Read-only git state helper for concurrency-guard.py (stdlib only, Python 3.9 syntax).

Pure functions taking `cwd`; no module-level mutable state. Every git call is a list argv
(no shell) with a timeout and `GIT_OPTIONAL_LOCKS=0`. Any failure other than "not a git
repository" raises `StateUnreadable`, which the guard turns into a fail-closed deny.
"""
from __future__ import annotations

import os
import re
import subprocess
from typing import Dict, List, Optional, Sequence

TIMEOUT = 5
REV_CAP = 5000
OWNER_RE = re.compile(r"^(?:WIP on|On) ([^:]+): ")
REBASE_CONTROL = frozenset({
    "--abort", "--continue", "--skip", "--quit", "--edit-todo", "--show-current-patch",
})
REBASE_VALUE_LONG = frozenset({"--onto", "--strategy", "--strategy-option", "--exec"})
REBASE_VALUE_SHORT = "sXx"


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


def destroyed_branches(sub: str, args: Sequence[str]) -> List[str]:
    """Branch names a destructive `branch`/`checkout -B`/`switch -C` would overwrite."""
    if sub == "branch":
        shorts = "".join(t[1:] for t in args if t.startswith("-") and not t.startswith("--"))
        longs = [t for t in args if t.startswith("--")]
        operands = [t for t in args if not t.startswith("-")]
        if "-r" in args or "--remotes" in longs or "r" in shorts:
            return []
        force = "f" in shorts or "--force" in longs
        if "D" in shorts or (force and ("d" in shorts or "--delete" in longs)):
            return operands
        if force and not ({"m", "M", "c", "C"} & set(shorts)) and operands:
            return operands[:1]
        return []
    letter = "B" if sub == "checkout" else "C"
    names: List[str] = []
    for i, tok in enumerate(args):
        if tok == "--":
            break
        if sub == "switch" and tok.startswith("--force-create"):
            value = tok.partition("=")[2] or (args[i + 1] if i + 1 < len(args) else "")
            names.append(value)
        elif tok.startswith("-") and not tok.startswith("--") and letter in tok:
            rest = tok[tok.index(letter) + 1:]
            names.append(rest or (args[i + 1] if i + 1 < len(args) else ""))
    return [n for n in names if n]
