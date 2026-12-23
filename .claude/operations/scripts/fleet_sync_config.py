"""fleet-sync constants: paths, the per-repo stack table, the superseded-skill map and the
routing lines carried into code-reviewer.md."""
import json
import os
import sys

ROOT = os.path.expanduser("~/IdeaProjects")
KIT = os.path.join(ROOT, "claudekit")
KIT_SKILLS = os.path.join(KIT, ".claude", "skills")

# Measured 2026-08-25 from tracked files, .claude/ excluded. The plan's matrix said
# AppiumLens was Kotlin (it is 2054 Java files to 2 .kts build scripts) and did not
# give qaforge-ai or AppiumLens their second stack. Threshold: >=20 tracked files.
STACKS = {
    "ai-agent-system":     ["python"],
    "ApiForge":            ["java"],
    "AppiumLens":          ["java", "python"],
    "AutomationApp":       ["java"],
    "Eatizaz":             ["java"],
    "Lean":                ["java"],
    "LeanApis":            ["java"],
    "MobileUIAutomator":   ["java"],
    "qa-agents":           ["python"],
    "qaforge-ai":          ["java", "python"],
}

# Work repos are kept out of this repo: list them in ~/.claude/fleet-private.json
# as {"<repo>": ["<stack>", ...]}. The file is machine-local and optional.
_PRIVATE = os.path.expanduser("~/.claude/fleet-private.json")

SUPERSEDED = {
    "autonomous-loops": "autonomous-loop",
    "context-priming": "context-keeper",
    "session-continuity": "context-keeper",
    "dependency-audit": "supply-chain-audit",
    "verification-loop": "verification-before-completion",
    "i18n-workflow": "i18n-patterns",
}
NOVELTY_ABORT_PCT = 20.0

ROUTING_ANCHOR = ("- **differential-security-review** — load when reviewing a diff or PR "
                  "for security regressions")
GAP_LENS_LINES = (
    "\n- **verification-gap-lens** — load when the diff changes behavior and you must "
    "judge whether any\n  test would fail if that behavior regressed (dimension 5, and "
    'every "has no test" claim)')
CHECKLIST_LINE = {
    "python":     "\n- **python-review-checklist** — load when the diff contains `.py`/`.pyi` files",
    "typescript": "\n- **typescript-review-checklist** — load when the diff contains `.ts`/`.tsx`/`.mts`/`.cts`/`.js`/`.mjs`/`.cjs`/`.jsx` files",
    "java":       "\n- **java-review-checklist** — load when the diff contains `.java` files",
    "kotlin":     "\n- **kotlin-review-checklist** — load when the diff contains `.kt`/`.kts` files",
}


def _entry_problem(name, stacks):
    """Why one private entry is unusable, or None."""
    if not isinstance(name, str) or not name or name in (".", "..") or "/" in name:
        return "bad repo name %r" % (name,)
    ok = isinstance(stacks, list) and stacks and all(
        isinstance(s, str) and s in CHECKLIST_LINE for s in stacks)
    return None if ok else "%s: stacks must be a non-empty list of %s" % (
        name, "/".join(sorted(CHECKLIST_LINE)))


def load_private_stacks(path):
    """Read the machine-local private stack table: (clean dict, warnings). Never raises."""
    if not os.path.isfile(path):
        return {}, []
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:  # ValueError covers JSON and UnicodeDecodeError
        return {}, ["unreadable (%s)" % e]
    if not isinstance(data, dict):
        return {}, ["top level is not an object"]
    clean, warnings = {}, []
    for name, stacks in data.items():
        problem = _entry_problem(name, stacks)
        if problem:
            warnings.append("dropped " + problem)
        else:
            clean[name] = stacks
    return clean, warnings


PRIVATE_STACKS, _PRIVATE_WARNINGS = load_private_stacks(_PRIVATE)
for _w in _PRIVATE_WARNINGS:
    print("fleet-sync: ignoring fleet-private.json: " + _w, file=sys.stderr)
STACKS.update(PRIVATE_STACKS)
