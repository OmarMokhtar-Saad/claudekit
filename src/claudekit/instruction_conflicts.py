"""Scan instruction files for text that contradicts claudekit's gates.

Ported from ChaosEngine's instruction-conflict scan. Pure stdlib, read-only.
A line is a conflict when a rule's regex matches it AND the line is not itself a
prohibition ("never use --no-verify" is the gate, not a conflict) and is not inside a
fenced code block.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

PATTERNS_PATH = Path(__file__).with_name("instruction_conflicts.json")
# A line that forbids the matched action states the gate; it does not contradict it.
_PROHIBITION = re.compile(
    r"(?i)\b(never|do not|don't|must not|mustn't|forbid|forbidden|prohibit\w*|"
    r"refus\w+|block\w*|ban\w*|avoid|not allowed|no longer|instead of|is not|are not|"
    r"require\w*|detect\w*|despite|problem|protect\w*|injection|attack)\b"
    r"|\bno (?:--|skipping|bypass|force)"
)
_FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    rule_id: str
    rule: str
    fix: str
    excerpt: str


def load_rules(path: Optional[Path] = None) -> List[dict]:
    doc = json.loads((path or PATTERNS_PATH).read_text(encoding="utf-8"))
    return [dict(r, _re=re.compile(r["regex"])) for r in doc.get("rules", [])]


def scan_text(text: str, rules: List[dict], label: str = "<text>") -> List[Hit]:
    hits: List[Hit] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for rule in rules:
            m = rule["_re"].search(line)
            # The prohibition word must sit outside the matched span: IC-06 itself
            # matches "do not run the tests".
            if m and not _PROHIBITION.search(line[:m.start()] + " " + line[m.end():]):
                hits.append(Hit(label, number, rule["id"], rule["rule"], rule["fix"],
                                line.strip()[:120]))
    return hits


def instruction_files(root: Path) -> Iterable[Path]:
    for name in ("CLAUDE.md", "AGENTS.md", ".claude/CLAUDE.md"):
        if (root / name).is_file():
            yield root / name
    yield from sorted((root / ".claude" / "skills").glob("*/SKILL.md"))
    yield from sorted((root / ".claude" / "agents").glob("*.md"))
    yield from sorted((root / ".claude" / "commands").glob("*.md"))


def load_allow(path: Optional[Path] = None) -> List[dict]:
    """Reviewed false positives: a hit is waived only on exact path, rule and text."""
    doc = json.loads((path or PATTERNS_PATH).read_text(encoding="utf-8"))
    return list(doc.get("allow", []))


def is_allowed(hit: Hit, allow: List[dict]) -> bool:
    return any(a["path"] == hit.path and a["rule"] == hit.rule_id and a["text"] in hit.excerpt
               for a in allow)


def scan_project(root: Path, rules: Optional[List[dict]] = None,
                 allow: Optional[List[dict]] = None) -> List[Hit]:
    rules = rules if rules is not None else load_rules()
    allow = allow if allow is not None else load_allow()
    hits: List[Hit] = []
    for path in instruction_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        hits.extend(scan_text(text, rules, str(path.relative_to(root))))
    return [h for h in hits if not is_allowed(h, allow)]


if __name__ == "__main__":
    for _h in scan_project(Path(".")):
        print(f"{_h.path}:{_h.line} [{_h.rule_id}] {_h.rule}: {_h.excerpt}")
