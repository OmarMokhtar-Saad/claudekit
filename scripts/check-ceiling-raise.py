#!/usr/bin/env python3
"""Gate: a PR may not raise a ratchet/budget ceiling (or lower a floor) without a named marker.

A "ceiling" is a number the repo promises not to exceed (or a floor it promises not to drop
under) that a PR can edit in the same diff that needs it, so the gate passes by construction.
This script compares each registered ceiling against the PR base and fails on a raise unless a
commit in `base..HEAD` carries a trailer line:

    Ceiling-Raise: <file> <reason>

Allowed raises are printed as `ALLOWED ...` so the log shows every approved raise.

Honest limit (hard rule 6: a speed bump, not a sandbox): the gate lives in the PR it checks, so
a PR can edit it, and the marker is self-grantable. Owner sign-off is branch protection /
CODEOWNERS on these paths. The gate turns a silent raise into a visible, greppable, named one.

Zero third-party dependencies; Python 3.9+.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

# (values, members): numeric ceilings by key, and a set whose added members are raises.
Extracted = Tuple[Dict[str, int], Set[str]]


def _json_map(text: str) -> Extracted:
    data = json.loads(text)
    values = {"command_lines." + k: int(v) for k, v in data.get("command_lines", {}).items()}
    if "new_command_budget" in data:
        values["new_command_budget"] = int(data["new_command_budget"])
    return values, set(data.get("skill_agent_waivers") or {})


def _py_literal(names: Tuple[str, ...]) -> Callable[[str], Extracted]:
    def extract(text: str) -> Extracted:
        values: Dict[str, int] = {}
        for node in ast.parse(text).body:
            target, value = None, None
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target, value = node.targets[0], node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                target, value = node.target, node.value
            if value is None or not (isinstance(target, ast.Name) and target.id in names):
                continue
            literal = ast.literal_eval(value)
            if isinstance(literal, dict):
                values.update({"%s.%s" % (target.id, k): int(v) for k, v in literal.items()})
            else:
                values[target.id] = int(literal)
        return values, set()
    return extract


def _regex_int(pattern: str, key: str) -> Callable[[str], Extracted]:
    def extract(text: str) -> Extracted:
        return {key: int(m) for m in re.findall(pattern, text)[:1]}, set()
    return extract


def _json_list_len(key: str) -> Callable[[str], Extracted]:
    def extract(text: str) -> Extracted:
        return {key: len(json.loads(text)[key])}, set()
    return extract


# (path, extractor, direction). `ceiling`: higher = raise. `floor`: lower = raise.
REGISTRY = (
    (".claude/lint-baseline.json", _json_map, "ceiling"),
    ("src/claudekit/context_floor.py", _py_literal(("BUDGETS",)), "ceiling"),
    ("src/claudekit/lint.py", _py_literal(("NEW_COMMAND_BUDGET",)), "ceiling"),
    (".github/workflows/ci.yml", _regex_int(r"--cov-fail-under=(\d+)", "cov-fail-under"), "floor"),
    (".bandit-baseline.json", _json_list_len("results"), "ceiling"),
)


def _git(root: Path, *args: str) -> Optional[str]:
    """Run git with list args (no shell); stdout on success, None on failure."""
    result = subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def resolve_base(root: Path, base: str) -> Optional[str]:
    """Resolve the base to a commit sha, or None. Never passes an unvalidated value on."""
    if base == "auto":
        for ref in ("origin/main", "main"):
            out = _git(root, "merge-base", ref, "HEAD")
            if out and out.strip():
                return out.strip()
        return None
    if not base or base.startswith("-"):
        return None
    out = _git(root, "rev-parse", "--verify", "--quiet", base + "^{commit}")
    return out.strip() if out and out.strip() else None


def markers(root: Path, base: str) -> Dict[str, str]:
    """Return {file: reason} for every Ceiling-Raise trailer in base..HEAD."""
    log = _git(root, "log", "--format=%B", base + "..HEAD") or ""
    found: Dict[str, str] = {}
    for line in log.splitlines():
        m = re.match(r"^Ceiling-Raise:[ \t]+(\S+)[ \t]+(\S.*)$", line)
        if m:
            found.setdefault(m.group(1), m.group(2).strip())
    return found


def _load(extractor: Callable, text: Optional[str]) -> Optional[Extracted]:
    return None if text is None else extractor(text)


def compare(path: str, direction: str, old: Extracted, new: Optional[Extracted]) -> List[Tuple[str, str]]:
    """Return (key, "old -> new") for each raise between two extracted states."""
    if new is None:
        return [("<file>", "ceiling file deleted")]
    raised = []
    for key, was in old[0].items():
        if key not in new[0]:
            raised.append((key, "%s -> (removed): ceiling removed" % was))
            continue
        now = new[0][key]
        if (direction == "ceiling" and now > was) or (direction == "floor" and now < was):
            raised.append((key, "%s -> %s" % (was, now)))
    for member in sorted(new[1] - old[1]):
        raised.append(("skill_agent_waivers." + member, "(absent) -> waiver added"))
    return raised


def self_check(root: Path) -> int:
    bad = 0
    for path, extractor, _direction in REGISTRY:
        file = root / path
        if not file.is_file():
            print("FAIL %s: registered ceiling file is missing" % path)
            bad += 1
            continue
        try:
            extractor(file.read_text(encoding="utf-8"))
        except (ValueError, SyntaxError, KeyError, TypeError) as exc:
            print("FAIL %s: unparseable (%s)" % (path, exc))
            bad += 1
    return 1 if bad else 0


def run(root: Path, base_arg: str, require_baseline: bool) -> int:
    skip_rc = 1 if require_baseline else 0
    base = resolve_base(root, base_arg)
    if not base:
        print("SKIP: could not resolve a baseline ref (%r)" % base_arg)
        return skip_rc
    head = _git(root, "rev-parse", "HEAD")
    if head is None or head.strip() == base:
        print("SKIP: baseline resolves to HEAD - nothing to compare")
        return skip_rc
    allowed = markers(root, base)
    failures = 0
    for path, extractor, direction in REGISTRY:
        try:
            old = _load(extractor, _git(root, "show", "%s:%s" % (base, path)))
        except (ValueError, SyntaxError, KeyError, TypeError) as exc:
            print("WARN: %s unparseable at base (%s); skipped" % (path, exc))
            continue
        if old is None:
            continue  # absent at base: a new file is not a raise
        file = root / path
        try:
            new = _load(extractor, file.read_text(encoding="utf-8") if file.is_file() else None)
        except (ValueError, SyntaxError, KeyError, TypeError) as exc:
            print("FAIL %s: unparseable at HEAD (%s)" % (path, exc))
            failures += 1
            continue
        for key, change in compare(path, direction, old, new):
            if path in allowed:
                print("ALLOWED %s %s: %s (reason: %s)" % (path, key, change, allowed[path]))
            else:
                print("FAIL %s %s: %s" % (path, key, change))
                failures += 1
    if failures:
        print("Add a commit trailer `Ceiling-Raise: <file> <reason>` per raised file, or revert the raise.")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="auto", help="git ref; 'auto' = merge-base with main")
    parser.add_argument("--require-baseline", action="store_true",
                        help="fail if the base cannot be resolved, instead of skipping")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--self-check", action="store_true",
                        help="parse every registered file in the working tree; no git")
    args = parser.parse_args()
    root = Path(args.root)
    if args.self_check:
        return self_check(root)
    return run(root, args.base, args.require_baseline)


if __name__ == "__main__":
    sys.exit(main())
