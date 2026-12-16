#!/usr/bin/env python3
"""Single source of truth for ClaudeKit component counts.

The filesystem is authoritative. This script:

  * computes the real counts of agents / commands / skills / hooks, and
  * regenerates the "component inventory" block in README.md (between the
    ``<!-- BEGIN GENERATED:inventory -->`` / ``<!-- END GENERATED:inventory -->``
    markers), and
  * with ``--check``, verifies both that the generated block is current and that
    no doc hard-codes a stale count (the docs-drift gate used by CI).

Usage:
    python3 scripts/gen-docs.py            # rewrite generated blocks in place
    python3 scripts/gen-docs.py --check    # exit 1 if anything is stale
    python3 scripts/gen-docs.py --count-hooks [DIR]  # print the hook count for DIR (default .claude/hooks)
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BEGIN = "<!-- BEGIN GENERATED:inventory -->"
END = "<!-- END GENERATED:inventory -->"

# Files whose prose is scanned for stale "<n> <noun>" counts.
DRIFT_FILES = [
    "README.md",
    "src/claudekit/cli/main.py",
    "AGENTS.md",       # root: carries counts, and was drifting unseen -- it still
                       # said "42 commands" after batch 1 moved the number to 55
    "docs/AGENTS.md",
    "docs/ARCHITECTURE.md",
    "docs/SKILLS.md",
    "docs/HOOKS.md",
]

# Generated *code* block: `ck doctor` asserts an installed tree carries the full
# shipped inventory, so its floors are counts and are generator-owned exactly like
# the README table (CLAUDE.md hard rule 8). Hooks are excluded on purpose: a
# `--minimal` install legitimately ships a subset.
PY_BEGIN = "# BEGIN GENERATED:counts"
PY_END = "# END GENERATED:counts"
PY_BLOCK_FILE = "src/claudekit/cli/main.py"

# Prose auto-fix rewrites a bare number in place. That is safe in Markdown but not
# in Python: a literal like `>= 9` in a comparison has no noun beside it, so only
# its message twin would be rewritten and the check would silently disagree with
# what it prints. Code counts must move into the generated block by hand instead.
NO_AUTOFIX = {PY_BLOCK_FILE}

# A number followed by (optionally one adjective) one of the tracked nouns:
#   "28 agents", "39 slash commands", "73 domain skills", "18 workflow hooks".
_DRIFT_RE = re.compile(r"(\d+)\s+(?:[\w-]+\s+)?(agents?|commands?|skills?|hooks?)\b")

# "34 are reachable": hooks something actually invokes. Must stay on one line, and must
# be present in every REACH_FILES entry -- a deleted phrase would pass the check vacuously.
_REACH_RE = re.compile(r"(\d+)\s+are\s+reachable\b")
REACH_FILES = ["README.md", "docs/HOOKS.md"]

# Escape hatch: a line carrying this marker is neither drift-checked nor rewritten
# (for genuine examples like "add 2 hooks of your own").
IGNORE_MARKER = "gen-docs:ignore"


def count_agents() -> int:
    d = ROOT / ".claude" / "agents"
    return len([p for p in d.glob("*.md")
                if p.name not in ("HANDOFF_PROTOCOL.md", "QUICK_START.md")])


def count_commands() -> int:
    return len(list((ROOT / ".claude" / "commands").glob("*.md")))


def count_skills() -> int:
    return len(list((ROOT / ".claude" / "skills").glob("*/SKILL.md")))


# Hooks ship as shell OR python (`reflection-gate.py` is wired in settings.json).
HOOK_GLOBS = ("*.sh", "*.py")


def _hook_files(hooks_dir=None) -> list:
    d = Path(hooks_dir) if hooks_dir else ROOT / ".claude" / "hooks"
    return sorted({p for pat in HOOK_GLOBS for p in d.glob(pat)})


def _is_helper_module(path, siblings) -> bool:
    """True when another hook sources/imports `path` (so it is a library, not a hook).

    Structural, not a hard-coded name list: `lib.sh` is sourced by every shell hook
    and `reflection.py` is imported by `reflection-gate.py`, so both drop out
    automatically, and a future helper needs no edit here.
    """
    if path.suffix == ".sh":
        # re.M so a line-initial `source "$SCRIPT_DIR/lib.sh"` is detected too; without
        # it a helper could masquerade as a hook and inflate the published count.
        pat = re.compile(r"(?:^|[;&|]\s*)(?:\.|source)\s+\S*" + re.escape(path.name), re.M)
    else:
        # A Python helper is reached two ways: imported by another hook
        # (`reflection.py` <- `reflection-gate.py`), or INVOKED BY PATH from a SHELL
        # hook (`dispatch_resolve.py` <- `dispatch.sh`). Recognising only the import
        # form counted an invoked helper as a hook and inflated the published count.
        #
        # Two false-positive shapes were measured before this settled, both of which
        # silently took the count 22 -> 21 while every test stayed green:
        #   1. matching the bare filename anywhere -- a neighbouring hook discusses
        #      `reflection-gate.py` in five comments, so a real hook became a helper;
        #   2. requiring an interpreter on the same line -- still matched PROSE, in a
        #      comment or docstring, that happened to write `python3 <name>.py`.
        # Hence: the invoker must be a *.sh sibling (Python prose lives in .py), and
        # the line must not be commented. `test_dispatch_payload.py` asserts the
        # converse too -- every registered hook must still classify AS a hook.
        stem = re.escape(path.stem)
        import_pat = re.compile(
            r"^\s*(?:import\s+%s|from\s+%s\s+import)\b" % (stem, stem), re.M)
        # The invoker must write the interpreter as a LITERAL `python3` on the SAME
        # line as the filename. `"$PYTHON" "$SCRIPT_DIR/dispatch_resolve.py"`, or a
        # line-wrapped invocation, silently makes the helper a hook again. The failure
        # is loud rather than silent: `gen-docs.py --check` reds at 23. `ck doctor`'s
        # helper check is derived in the same SPIRIT but not by the same pattern -- it
        # additionally requires a literal `$SCRIPT_DIR/` -- so a change to the
        # invocation form can break one without the other. Measured: `${SCRIPT_DIR}/`
        # keeps this generator green at 22 while doctor drops to its warn branch. That
        # warn branch, which reds --strict, is the net under both.
        invoke_pat = re.compile(
            r"^[^#\n]*\bpython3?\b[^\n]*" + re.escape(path.name), re.M)
        for other in siblings:
            if other == path:
                continue
            try:
                text = other.read_text(errors="replace")
            except OSError:
                continue
            if import_pat.search(text):
                return True
            if other.suffix == ".sh" and invoke_pat.search(text):
                return True
        return False
    for other in siblings:
        if other == path:
            continue
        try:
            text = other.read_text(errors="replace")
        except OSError:
            continue
        if pat.search(text):
            return True
    return False


def count_hooks(hooks_dir=None) -> int:
    files = _hook_files(hooks_dir)
    return len([p for p in files if not _is_helper_module(p, files)])


def count_reachable_hooks() -> int:
    """Hooks something invokes: named in settings.json or a dispatch-registry `file`,
    or named inside a hook that is itself reachable (gate wrappers such as
    file-guard-gate.sh -> file-guard.sh). The rest ship unwired."""
    files = _hook_files()
    hooks = [p for p in files if not _is_helper_module(p, files)]
    settings = ROOT / ".claude" / "settings.json"
    wired = settings.read_text() if settings.exists() else ""
    registry = ROOT / ".claude" / "hooks" / "dispatch-registry.json"
    if registry.exists():
        doc = json.loads(registry.read_text())
        wired += "\n".join(row.get("file", "") for rows in doc.get("events", {}).values()
                           for row in rows)
    # Subagent frontmatter `hooks:` blocks wire a hook for that agent's lifetime.
    for agent in sorted((ROOT / ".claude" / "agents").glob("*.md")):
        text = agent.read_text(errors="replace")
        if text.startswith("---\n") and "\n---" in text[4:]:
            front = text[4:text.index("\n---", 4)]
            if re.search(r"(?m)^hooks:\s*$", front):
                wired += "\n" + front
    reach = {p for p in hooks if p.name in wired}
    while True:
        text = "\n".join(p.read_text(errors="replace") for p in reach)
        new = {p for p in hooks if p not in reach and p.name in text}
        if not new:
            return len(reach)
        reach |= new


def counts() -> dict:
    return {
        "agent": count_agents(),
        "command": count_commands(),
        "skill": count_skills(),
        "hook": count_hooks(),
        "reachable": count_reachable_hooks(),
    }


def render_block(c: dict) -> str:
    return (
        f"{BEGIN}\n"
        f"| Component | Count |\n"
        f"|-----------|------:|\n"
        f"| Agents    | {c['agent']} |\n"
        f"| Commands  | {c['command']} |\n"
        f"| Skills    | {c['skill']} |\n"
        f"| Hooks     | {c['hook']} |\n"
        f"{END}"
    )


def render_py_block(c: dict) -> str:
    """The CLI's doctor floors, as Python constants. Same contract as the README table."""
    return (
        f"{PY_BEGIN} - owned by scripts/gen-docs.py; never hand-edit.\n"
        f"# Regenerate with: python3 scripts/gen-docs.py\n"
        f"EXPECTED_AGENTS = {c['agent']}\n"
        f"EXPECTED_COMMANDS = {c['command']}\n"
        f"EXPECTED_SKILLS = {c['skill']}\n"
        f"{PY_END}"
    )


def _replace_block(text: str, block: str, begin: str = BEGIN, end: str = END) -> str:
    pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end), re.DOTALL)
    if pattern.search(text):
        return pattern.sub(lambda _m: block, text)
    return text  # no markers -> nothing to update


def scan_drift(c: dict) -> list:
    """Return a list of (file, line_no, text, found, expected) mismatches."""
    plural = {"agent": c["agent"], "command": c["command"],
              "skill": c["skill"], "hook": c["hook"]}
    problems = []
    for rel in DRIFT_FILES:
        path = ROOT / rel
        if not path.exists():
            continue
        for i, line in enumerate(path.read_text().splitlines(), 1):
            if IGNORE_MARKER in line:
                continue
            for m in _DRIFT_RE.finditer(line):
                found = int(m.group(1))
                noun = m.group(2).rstrip("s")
                expected = plural[noun]
                if found != expected:
                    problems.append((rel, i, line.strip(), found, expected))
            for m in _REACH_RE.finditer(line):
                if int(m.group(1)) != c["reachable"]:
                    problems.append((rel, i, line.strip(), int(m.group(1)), c["reachable"]))
    return problems


def missing_reach_phrase(c: dict) -> list:
    """REACH_FILES that no longer state the reachable count at all. A tree with no reachable
    hook (a scaffolded project) has no count to bind."""
    if not c["reachable"]:
        return []
    return [rel for rel in REACH_FILES
            if (ROOT / rel).exists() and not _REACH_RE.search((ROOT / rel).read_text())]


def _fix_line(line: str, c: dict) -> str:
    def repl(m):
        expected = c[m.group(2).rstrip("s")]
        return m.group(0).replace(m.group(1), str(expected), 1)
    line = _DRIFT_RE.sub(repl, line)
    return _REACH_RE.sub(lambda m: m.group(0).replace(m.group(1), str(c["reachable"]), 1),
                         line)


def fix_drift(c: dict) -> list:
    """Rewrite stale prose counts in DRIFT_FILES in place; return files changed.

    Counts are generator-owned (CLAUDE.md hard rule 8: never hand-edit them), so
    prose outside the generated block is corrected here rather than by a human.
    Only the matched number is replaced; the rest of the line is preserved.
    """
    changed = []
    for rel in DRIFT_FILES:
        if rel in NO_AUTOFIX:
            continue
        path = ROOT / rel
        if not path.exists():
            continue
        text = path.read_text()
        new = "".join(line if IGNORE_MARKER in line else _fix_line(line, c)
                      for line in text.splitlines(keepends=True))
        if new != text:
            path.write_text(new)
            changed.append(rel)
    return changed


def _print_hook_count(rest) -> int:
    d = rest[0] if rest else None
    if d is not None and not Path(d).is_dir():
        print(f"gen-docs: not a directory: {d}", file=sys.stderr)
        return 2
    print(count_hooks(d))
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--count-hooks"]:
        return _print_hook_count(argv[1:])
    check = "--check" in argv
    c = counts()

    readme = ROOT / "README.md"
    text = readme.read_text()
    new_text = _replace_block(text, render_block(c))

    py_path = ROOT / PY_BLOCK_FILE
    py_text = py_path.read_text() if py_path.exists() else ""
    # A missing marker must be an error, not a silent pass: `_replace_block` returns
    # the text unchanged when it finds no markers, so without this the whole gate
    # could be disabled by deleting the block it guards.
    py_missing = PY_BEGIN not in py_text
    new_py_text = _replace_block(py_text, render_py_block(c), PY_BEGIN, PY_END)

    block_stale = new_text != text
    py_stale = not py_missing and new_py_text != py_text
    drift = scan_drift(c)

    print(f"Counts: agents={c['agent']} commands={c['command']} "
          f"skills={c['skill']} hooks={c['hook']}")

    if check:
        rc = 0
        if block_stale:
            print("ERROR: README generated inventory block is out of date. "
                  "Run: python3 scripts/gen-docs.py", file=sys.stderr)
            rc = 1
        if py_missing:
            print(f"ERROR: {PY_BLOCK_FILE} has no {PY_BEGIN!r} block - the generated "
                  "count gate is not bound to anything. Restore the block.",
                  file=sys.stderr)
            rc = 1
        elif py_stale:
            print(f"ERROR: generated counts block in {PY_BLOCK_FILE} is out of date. "
                  "Run: python3 scripts/gen-docs.py", file=sys.stderr)
            rc = 1
        if drift:
            print("ERROR: stale component counts in docs:", file=sys.stderr)
            for rel, ln, txt, found, expected in drift:
                print(f"  {rel}:{ln}: says {found}, should be {expected} "
                      f"-> {txt}", file=sys.stderr)
            rc = 1
        for rel in missing_reach_phrase(c):
            print(f"ERROR: {rel} no longer states '<n> are reachable' on one line - "
                  "the reachable-hook count is not bound to anything.", file=sys.stderr)
            rc = 1
        if rc == 0:
            print("OK: docs counts are current.")
        return rc

    if block_stale:
        readme.write_text(new_text)
        print("Updated README generated inventory block.")
    else:
        print("README generated inventory block already current.")
    if py_missing:
        print(f"ERROR: {PY_BLOCK_FILE} has no {PY_BEGIN!r} block - nothing to "
              "regenerate. Restore the block.", file=sys.stderr)
        return 1
    if py_stale:
        py_path.write_text(new_py_text)
        print(f"Updated generated counts block in {PY_BLOCK_FILE}.")
    if drift:
        for rel in fix_drift(c):
            print(f"Updated stale counts in {rel}.")
        remaining = scan_drift(c)
        if remaining:
            print("ERROR: could not auto-fix these counts:", file=sys.stderr)
            for rel, ln, txt, found, expected in remaining:
                print(f"  {rel}:{ln}: says {found}, should be {expected}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
