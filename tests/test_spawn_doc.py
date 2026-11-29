"""F1: spawn.md documents the real worktree cap and real agents."""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SPAWN = REPO / ".claude" / "commands" / "spawn.md"
MANAGER = REPO / ".claude" / "operations" / "scripts" / "worktree-manager.py"
AGENTS = REPO / ".claude" / "agents"


def _spawn():
    return SPAWN.read_text(encoding="utf-8")


def test_documented_max_equals_max_worktrees():
    cap = int(re.search(r"(?m)^MAX_WORKTREES\s*=\s*(\d+)", MANAGER.read_text("utf-8")).group(1))
    text = _spawn()
    found = []
    found += re.findall(r"default (\d+)", text)
    found += re.findall(r'default: "(\d+)"', text)
    found += re.findall(r'"max_concurrent":\s*(\d+)', text)
    found += re.findall(r"Maximum (\d+)", text)
    found += re.findall(r"max limit \(default (\d+)\)", text)
    assert len(found) >= 4, found
    assert {int(n) for n in found} == {cap}, (found, cap)


def test_every_persona_names_a_real_agent():
    text = _spawn()
    table = text.split("## Agent Type Auto-Detection", 1)[1].split("## Actions", 1)[0]
    names = []
    for line in table.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and re.fullmatch(r"`[\w-]+`", cells[1]):
            names.append(cells[1].strip("`"))
    assert len(names) >= 8, names
    for name in names:
        assert (AGENTS / ("%s.md" % name)).is_file(), name


def test_brief_contract_and_return_cap_present():
    text = _spawn()
    for heading in ("## Objective", "## Done when", "## Scope", "## Report"):
        assert heading in text, heading
    assert "at most 300 words" in text
    assert "scratchpad" in text
    assert "Effort scaling" in text
