"""fleet-sync constants: paths, the per-repo stack table, the superseded-skill map and the
routing lines carried into code-reviewer.md."""
import json
import os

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
PRIVATE_STACKS = json.load(open(_PRIVATE)) if os.path.isfile(_PRIVATE) else {}
STACKS.update(PRIVATE_STACKS)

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
    "typescript": "\n- **typescript-review-checklist** — load when the diff contains `.ts`/`.tsx`/`.mts`/`.cts` files",
    "java":       "\n- **java-review-checklist** — load when the diff contains `.java` files",
    "kotlin":     "\n- **kotlin-review-checklist** — load when the diff contains `.kt`/`.kts` files",
}
