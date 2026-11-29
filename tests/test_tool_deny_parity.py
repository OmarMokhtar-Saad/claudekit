"""A tool that kit agents, commands or skills list must not be bare-denied in settings.json.

A bare `permissions.deny` entry removes the tool for every agent, whatever its own
frontmatter grants (BUG-1: "Glob" was denied while the prompts relied on it).
"""

import json
import re
from pathlib import Path

CLAUDE = Path(__file__).resolve().parent.parent / ".claude"
PROMPTS = ("agents/**/*.md", "commands/**/*.md", "skills/**/SKILL.md")
KEY = re.compile(r"^(tools|allowed-tools):(.*(?:\n[ \t]+-.*)*)", re.MULTILINE)


def bare_denied():
    deny = json.loads((CLAUDE / "settings.json").read_text())["permissions"]["deny"]
    return {entry for entry in deny if "(" not in entry}


def listed_tools(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return set()
    front = text[4:].split("\n---", 1)[0]
    return {name for m in KEY.finditer(front) for name in re.findall(r"\b[A-Z]\w+", m.group(2))}


def test_no_listed_tool_is_denied():
    denied = bare_denied()
    files = [p for pattern in PROMPTS for p in CLAUDE.glob(pattern)]
    assert any("Glob" in listed_tools(p) for p in files), "frontmatter parser found nothing"
    clashes = {
        str(p.relative_to(CLAUDE)): sorted(listed_tools(p) & denied)
        for p in files
        if listed_tools(p) & denied
    }
    assert not clashes
