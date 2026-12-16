"""Per-subcommand victim logic: which local branches a git command would destroy."""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from git_state_args import _flags


def _head_name(ref: str) -> Optional[str]:
    """Local branch name (or `*` pattern, or `HEAD`) a ref spelling denotes, else None."""
    if ref.startswith("refs/heads/"):
        ref = ref[len("refs/heads/"):]
    elif ref.startswith("refs/"):
        return None
    return ref or None


def _update_ref_victims(args: Sequence[str]) -> List[str]:
    # Plain moves (`update-ref <ref> <sha>`) are judged by `moved_branches`.
    shorts, longs, operands = _flags(args, "update-ref")
    if "--stdin" in longs:
        # The batch commands arrive on stdin, which the hook cannot see: judge every branch.
        return ["*"]
    if not ("d" in shorts or "--delete" in longs):
        return []
    if not operands or not (operands[0] == "HEAD" or operands[0].startswith("refs/heads/")):
        return []
    return [n for n in [_head_name(operands[0])] if n]


def _long_prefix(longs: Sequence[str], name: str, floor: int = 3) -> bool:
    """True when a long flag is `name` or git's unambiguous abbreviation of it (`--del`)."""
    for tok in longs:
        base = tok.split("=", 1)[0]
        if len(base) >= floor and name.startswith(base):
            return True
    return False


def moved_branches(sub: str, args: Sequence[str]) -> List[Tuple[str, str]]:
    """(branch, new value) pairs a plain `update-ref <ref> <new>` moves; deletes are elsewhere."""
    if sub != "update-ref":
        return []
    shorts, longs, operands = _flags(args, "update-ref")
    if "--stdin" in longs or "d" in shorts or "--delete" in longs or len(operands) < 2:
        return []
    ref = operands[0]
    if ref == "HEAD" and "--no-deref" in longs:
        return []                     # only HEAD detaches; the branch keeps its commits
    if not (ref == "HEAD" or ref.startswith("refs/heads/")):
        return []
    name = _head_name(ref)
    return [(name, operands[1])] if name else []


def remote_deleted_branches(sub: str, args: Sequence[str]) -> List[Tuple[str, str]]:
    """(remote, branch) pairs `push <remote> --delete X` or `push <remote> :X` removes."""
    if sub != "push":
        return []
    shorts, longs, operands = _flags(args, "push")
    if "n" in shorts or "--dry-run" in longs or not operands:
        return []
    if operands[0] == ".":
        return []                     # local targets are `_refspec_victims`' job
    delete = "d" in shorts or _long_prefix(longs, "--delete")
    names: List[str] = []
    for spec in operands[1:]:
        if delete:
            names.append(spec)
            continue
        src, colon, dst = spec.lstrip("+").partition(":")
        if colon and not src:
            names.append(dst)
    return [(operands[0], n) for n in (_head_name(x) for x in names) if n]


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
