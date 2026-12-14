"""Read-only git state helper for concurrency-guard.py (stdlib only, Python 3.9 syntax).

Pure functions taking `cwd`; no module-level mutable state. Every git call is a list argv
(no shell) with a timeout and `GIT_OPTIONAL_LOCKS=0`. Any failure other than "not a git
repository" raises `StateUnreadable`, which the guard turns into a fail-closed deny.
"""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from types import MappingProxyType
from typing import Dict, List, Optional, Sequence

TIMEOUT = 5
REV_CAP = 5000
OWNER_RE = re.compile(r"^(?:WIP on|On) ([^:]+): ")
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


def stash_foreign(cwd: str, ref: Optional[str]) -> bool:
    """True when the stash entry `ref` names is not the current branch's (or HEAD is detached)."""
    if len(worktrees(cwd)) <= 1 or not stash_entries(cwd):
        return False
    current = current_branch(cwd)
    return current is None or stash_owner(cwd, ref) != current


def rebase_dependent(cwd: str, target: Optional[str]) -> bool:
    """True when another worktree's unpushed commits overlap the ones a rebase would move."""
    if len(worktrees(cwd)) <= 1:
        return False
    ahead = _ahead_of_base(cwd)
    if ahead is None:
        return False
    mine = set(ahead(target or current_branch(cwd) or "HEAD"))
    return bool(mine) and any(mine & set(ahead(head)) for head in other_heads(cwd))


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


def _expand(cwd: str, names: Sequence[str]) -> List[str]:
    """`HEAD` -> the current branch; a `*` pattern -> every matching local branch."""
    found: List[str] = []
    for n in names:
        if n == "HEAD":
            found += [b for b in [current_branch(cwd)] if b]
        elif "*" in n:
            found += [b for b in _local_branches(cwd) if fnmatch.fnmatchcase(b, n)]
        else:
            found.append(n)
    return found


def any_only_on_branch(cwd: str, names: Sequence[str]) -> bool:
    return any(branch_exists(cwd, n) and only_on_branch(cwd, n) for n in _expand(cwd, names))


def _head_name(ref: str) -> Optional[str]:
    """Local branch name (or `*` pattern, or `HEAD`) a ref spelling denotes, else None."""
    if ref.startswith("refs/heads/"):
        ref = ref[len("refs/heads/"):]
    elif ref.startswith("refs/"):
        return None
    return ref or None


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


def _update_ref_victims(args: Sequence[str]) -> List[str]:
    # Plain moves (`update-ref <ref> <sha>`) stay a documented residual.
    shorts, longs, operands = _flags(args, "update-ref")
    if "--stdin" in longs:
        # The batch commands arrive on stdin, which the hook cannot see: judge every branch.
        return ["*"]
    if not ("d" in shorts or "--delete" in longs):
        return []
    if not operands or not (operands[0] == "HEAD" or operands[0].startswith("refs/heads/")):
        return []
    return [n for n in [_head_name(operands[0])] if n]


def _refspec_victims(sub: str, args: Sequence[str]) -> List[str]:
    """Refspecs that force-overwrite or delete a local branch: `push .` and any `fetch`."""
    shorts, longs, operands = _flags(args, sub)
    # `-n` is dry-run for push only (for fetch it is --no-tags).
    if "--dry-run" in longs or (sub == "push" and "n" in shorts):
        return []
    # A push to any other repository writes THAT repository, not a local branch.
    if not operands or (sub == "push" and operands[0] != "."):
        return []
    force = ("f" in shorts or "--force" in longs
             or any(t.startswith("--force-with-lease") for t in longs))
    delete = sub == "push" and ("d" in shorts or "--delete" in longs)
    names: List[str] = []
    for spec in operands[1:]:
        plus = spec.startswith("+")
        src, colon, dst = spec.lstrip("+").partition(":")
        if delete and not colon:
            dst, colon = src, ":"
        if not colon:
            continue
        if plus or force or (sub == "push" and (delete or not src)):
            names.append(dst)
    return [n for n in (_head_name(x) for x in names) if n]


def _branch_victims(args: Sequence[str]) -> List[str]:
    shorts, longs, operands = _flags(args, "branch")
    if "-r" in args or "--remotes" in longs or "r" in shorts:
        return []
    force = "f" in shorts or "--force" in longs
    if "D" in shorts or (force and ("d" in shorts or "--delete" in longs)):
        return operands
    if {"m", "M", "c", "C"} & set(shorts) or "--move" in longs or "--copy" in longs:
        # Rename/copy overwrites the LAST operand; git itself refuses unless forced.
        return operands[-1:] if operands and ("M" in shorts or "C" in shorts or force) else []
    if force and operands:
        return operands[:1]
    return []


def destroyed_branches(sub: str, args: Sequence[str]) -> List[str]:
    """Branch names a destructive branch/checkout -B/switch -C/update-ref -d/push .//fetch .
    would overwrite or delete (only those; git refuses the rest itself)."""
    if sub == "branch":
        return _branch_victims(args)
    if sub == "update-ref":
        return _update_ref_victims(args)
    if sub in ("push", "fetch"):
        return _refspec_victims(sub, args)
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
