"""review_risk_input.py - read changed paths and added lines from git, or paths from a plan.

Sibling of review-risk.py (which re-exports these names). stdlib only, py3.9.
"""
import fnmatch
import re
import subprocess
from pathlib import Path

DOCS = ("*.md", "docs/*", ".ai/*", ".claude/plans/*")
MAX_PATHSPECS = 2000  # one git call keeps rename pairs together and argv far under ARG_MAX


class InputError(Exception):
    pass


def _match(path, patterns):
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch("/" + path, p) for p in patterns)


def _git(*args):
    proc = subprocess.run(("git",) + args, capture_output=True)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()[:200]
        raise InputError("git %s failed: %s" % (args[0], err))
    return proc.stdout.decode("utf-8", "replace")


def _name_status(raw):
    """Parse `git diff --name-status -z`: status, then one path (two for R/C)."""
    tokens = raw.split("\0")
    files, i = [], 0
    while i < len(tokens) and tokens[i]:
        status = tokens[i]
        width = 2 if status[:1] in ("R", "C") else 1
        for path in tokens[i + 1:i + 1 + width]:
            files.append((path, status[:1] == "D"))
        i += 1 + width
    return files


def _added(out):
    return [ln[1:] for ln in out.splitlines() if ln.startswith("+") and not ln.startswith("+++")]


def read_range(rng):
    """Changed paths and the added lines of non-docs paths (docs prose is no keyword hit)."""
    if not rng or rng.startswith("-"):
        raise InputError("bad range %r" % rng)
    files = _name_status(_git("diff", "--name-status", "-z", rng, "--"))
    code = [p for p, _ in files if not _match(p, DOCS)]
    added: list = []
    if 0 < len(code) <= MAX_PATHSPECS:
        # :(top,literal): --name-status prints repo-root paths, a plain pathspec is cwd-relative
        added = _added(_git("diff", "-U0", rng, "--", *[":(top,literal)" + p for p in code]))
    elif code:  # too many paths for one call: keep the unfiltered diff (more keyword hits)
        added = _added(_git("diff", "-U0", rng, "--"))
    return files, added


_ANNOT = re.compile(r"\s*\(([^()]*)\)\s*$")


def _inline_items(rest):
    """Entries on the `Files:` line itself (the original behaviour)."""
    files = []
    for item in rest.split(","):
        item = item.strip()
        if item:
            files.append((item.replace("(delete)", "").strip(), item.endswith("(delete)")))
    return files


def _block_item(raw):
    """One bullet or continuation entry -> (path, deleted) or None; drops backticks and (...)."""
    item = raw.strip().strip("`").strip()
    deleted = False
    m = _ANNOT.search(item)
    if m:
        deleted = m.group(1).strip() == "delete"
        item = item[:m.start()].strip().strip("`").strip()
    return (item, deleted) if item else None


def _block_items(lines):
    """Entries on the lines after a bare `Files:`: bullets or indented comma lists."""
    items: list = []
    started = False
    for line in lines:
        text = line.strip()
        if not text:
            if started:
                break
            continue
        if text[:2] in ("- ", "* "):
            found = [_block_item(text[2:])]
        elif line[:1] in (" ", "\t"):
            found = [_block_item(part) for part in text.split(",")]
        else:
            break
        started = True
        items.extend(i for i in found if i)
    return items


def read_plan(path):
    try:
        text = Path(path).read_text()
    except OSError as exc:
        raise InputError("cannot read plan %s: %s" % (path, exc))
    lines = text.splitlines()
    for n, line in enumerate(lines):
        if line.startswith("Files:"):
            files = _inline_items(line[len("Files:"):]) or _block_items(lines[n + 1:])
            if not files:
                raise InputError("empty Files: list in %s" % path)
            return files, None
    raise InputError("no Files: line in %s" % path)
