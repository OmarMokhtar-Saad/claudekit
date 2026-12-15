#!/usr/bin/env python3
"""retry-receipt-gate.py - PreToolUse (blocking, Agent/Task): a redo needs a live-state receipt.

WHY: ported from ChaosEngine's VERIFY-DROPPED rule. A brief that says "redo / retry /
restart / recreate" a step that already failed is often wrong about the world: the step
half-landed, the PR exists, the branch was pushed. Repeating it blindly duplicates or
clobbers work. The rule: a redo brief must carry a fresh live-state check.

WHAT IT DOES
- Not Agent/Task -> exit 0.
- Prompt has no redo verb (redo, reopen, retry, restart, recreate, rerun, "try again";
  hyphenated, inflected, unicode-hyphen and zero-width variants too) -> exit 0. A read-only
  verb plus a redo word naming code ("review the retry logic") does not count as a redo.
- Redo verb AND a receipt -> exit 0. A receipt is one of: a line
  `Live state: <what you just observed>` (also `Verified live:` / `VERIFY-DROPPED:`);
  the phrase "already exists"; or a live-state command named in the brief
  (gh pr, gh issue, git ls-remote, git status, git log, git worktree list).
- Redo verb, no receipt -> exit 2 + one stderr line saying what to add.
- Malformed Agent/Task payload -> exit 2 (fail closed). Binds under every profile.
Deliberate difference from the source rule: a bare URL is NOT a receipt (too easy to
satisfy by accident), and the ChaosEngine-only "board owner" check is not ported.
Honest limit: a keyword check on the brief text, a speed bump not proof the check ran.
Owner wiring: PreToolUse row in dispatch-registry.json, blocking, matcher "Agent|Task".
stdlib only, py3.9.
"""
import json
import re
import sys

GATED = {"Agent", "Task"}
_REDO_SRC = (r"\b(?:re-?do(?:ing|ne)?|re-?open(?:s|ed|ing)?|re-?try(?:ing)?|retried"
             r"|re-?start(?:s|ed|ing)?|re-?creat(?:e|es|ed|ing)|re-?run(?:s|ning)?|reran"
             r"|(?:try|tried|trying|run|ran|running)\s+(?:(?:it|this|that|them)\s+)?again)\b")
REDO = re.compile(_REDO_SRC, re.I)
_NOUNS = (r"logic|code|loop|handler|policy|behaviou?r|mechanism|helper|decorator|wrapper|strategy"
          r"|backoff|implementation|function|module|middleware|semantics|works|behaves")
_VERBS = (r"review|explain|read|summari[sz]e|describe|audit|inspect|analy[sz]e|trace|understand"
          r"|explore|walk through|look at|grep|search|find|list")
# A read-only verb, then (without crossing a redo word) a redo word naming a descriptive noun.
READ_ONLY = re.compile(r"\b(?:%s)\b(?:(?!%s)[^.\n]){0,60}?%s\s+(?:%s)\b"
                       % (_VERBS, _REDO_SRC, _REDO_SRC, _NOUNS), re.I)
_NORMALISE = {c: None for c in (0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF)}
_NORMALISE.update({c: "-" for c in (*range(0x2010, 0x2016), 0x2212)})
RECEIPT_LINE = re.compile(
    r"(?im)^[ \t>*-]*(live state|verified live|verify-dropped)\s*:\s*\S")
RECEIPT_WORDS = re.compile(
    r"(?i)already exists|\bgh (pr|issue)\b|\bgit (ls-remote|status|log|worktree list)\b")
ADVICE = ("retry-receipt-gate: the brief asks to redo/retry a step without a live-state "
          "receipt. Check the current state first (gh pr list, git ls-remote, git status), "
          "then add a line `Live state: <what you observed>` to the brief.")


def decide(payload):
    """(exit code, stderr)."""
    if not isinstance(payload, dict):
        return 2, "retry-receipt-gate: unreadable payload; failing closed."
    if (payload.get("tool_name") or payload.get("name")) not in GATED:
        return 0, ""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict) or not isinstance(tool_input.get("prompt"), str):
        return 2, "retry-receipt-gate: Agent/Task payload has no prompt string; failing closed."
    prompt = tool_input["prompt"]
    seen = READ_ONLY.sub(" ", prompt.translate(_NORMALISE))
    if not REDO.search(seen):
        return 0, ""
    if RECEIPT_LINE.search(prompt) or RECEIPT_WORDS.search(prompt):
        return 0, ""
    return 2, ADVICE


def main():
    try:
        payload = json.loads(sys.stdin.read() or "")
    except ValueError:
        payload = None
    code, err = decide(payload)
    if err:
        print(err, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
