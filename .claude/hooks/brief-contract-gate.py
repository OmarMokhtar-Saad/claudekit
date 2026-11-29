#!/usr/bin/env python3
"""brief-contract-gate.py - PreToolUse (blocking, Agent/Task, strict profile only).

WHY: a subagent brief without an objective, a done-condition, a scope and a report
contract is the root of most wasted delegation. Strict-only: a PreToolUse hook cannot
advise (exit-0 stdout never reaches context), so blocking under the standard profile
would break every kit command that spawns without headings.

WHAT IT DOES
- ECC_HOOK_PROFILE != strict -> exit 0, silent.
- Not Agent/Task -> exit 0.
- plan-design-critic / plan-readiness-critic -> exit 0 (panel-guard.py owns their
  zero-context "Plan: <path>. Review it." contract; headings would break it).
- Otherwise the prompt needs `## Objective`, `## Done when`, `## Scope`, `## Report`
  and a line matching `at most N words` or mentioning `scratchpad`; missing -> exit 2
  with one stderr line naming each gap.
- Malformed payload (strict, Agent/Task) -> exit 2 (fail closed).
Complements context-budget-gate.py (unscoped general-purpose). stdlib, py3.9.
"""
import json
import os
import re
import sys

HEADINGS = ("## Objective", "## Done when", "## Scope", "## Report")
CAP_RE = re.compile(r"(?i)\bat most \d+ words\b|scratchpad")
EXEMPT = {"plan-design-critic", "plan-readiness-critic"}
GATED = {"Agent", "Task"}


def decide(payload):
    """(exit code, stderr)."""
    if not isinstance(payload, dict):
        return 2, "brief-contract-gate: unreadable payload; failing closed."
    if (payload.get("tool_name") or payload.get("name")) not in GATED:
        return 0, ""
    ti = payload.get("tool_input")
    if not isinstance(ti, dict) or not isinstance(ti.get("prompt"), str):
        return 2, "brief-contract-gate: Agent/Task payload has no prompt string; failing closed."
    if ti.get("subagent_type") in EXEMPT:
        return 0, ""
    prompt = ti["prompt"]
    missing = [h for h in HEADINGS
               if not re.search(r"(?m)^" + re.escape(h) + r"\s*$", prompt)]
    if not CAP_RE.search(prompt):
        missing.append("a return-size line (at most N words, or a scratchpad file)")
    if missing:
        return 2, ("brief-contract-gate: brief is missing " + "; ".join(missing)
                   + ". See .claude/commands/spawn.md (Brief Contract).")
    return 0, ""


def main():
    if (os.environ.get("ECC_HOOK_PROFILE") or "").strip().lower() != "strict":
        return 0
    try:
        payload = json.loads(sys.stdin.read() or "")
    except ValueError:
        payload = None
    code, err = decide(payload)
    if err:
        print(err, file=sys.stderr)
    if code == 2:
        sys.exit(2)
    return code


if __name__ == "__main__":
    sys.exit(main())
